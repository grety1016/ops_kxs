"""PostgreSQL 连接与 ODS 入库。

入库逻辑是通用的：表定义（列顺序、列类型、唯一键）由平台 spec 提供，
这里只负责「读 CSV → 按类型转换 → 批量 UPSERT → 写导入日志」。

为什么不逐表写一套导入代码：119 列的表手写 INSERT 必然出错，
且新增一张表就要复制一遍。这里用 spec 驱动，新增表只加一个 spec 文件。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from dw_ingest.core.config import DbConfig
from dw_ingest.core.csv_utils import converter_for, read_table, to_date


@dataclass
class LoadResult:
    table: str
    src_file: Path
    row_cnt: int
    skipped: int
    status: str = "success"
    err_msg: str | None = None


def connect(cfg: DbConfig) -> psycopg.Connection:
    if not cfg.password:
        raise RuntimeError(
            "数据库密码为空：没找到 .env 或 .env 里没有 PG_PASSWORD / POSTGRES_PASSWORD。\n"
            "解决：复制 dw_ingest/.env.example 为 dw_ingest/.env 并填密码，\n"
            "     或用 --env 指定一个已有的 .env 文件。"
        )
    return psycopg.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        dbname=cfg.dbname,
        autocommit=False,
    )


def table_exists(conn: psycopg.Connection, schema: str, table: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT to_regclass(%s) IS NOT NULL",
            (f"{schema}.{table}",),
        )
        return bool(cur.fetchone()[0])


def _build_upsert(schema: str, table: str, columns: Sequence[str], keys: Sequence[str]) -> sql.Composed:
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in columns)
    placeholders = sql.SQL(", ").join(sql.Placeholder() * len(columns))
    conflict = sql.SQL(", ").join(sql.Identifier(k) for k in keys)
    updates = sql.SQL(", ").join(
        sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c))
        for c in columns
        if c not in keys
    )
    stmt = sql.SQL(
        "INSERT INTO {tbl} ({cols}) VALUES ({vals}) "
        "ON CONFLICT ({conflict}) DO UPDATE SET {updates}"
    ).format(
        tbl=sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table)),
        cols=cols,
        vals=placeholders,
        conflict=conflict,
        updates=updates,
    )
    return stmt


def _align_rows(
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    spec_columns: Sequence[tuple[str, str, str, str]],
) -> tuple[list[tuple[Any, ...]], int]:
    """按 spec 的列顺序取值并转成 PG 可接受的类型。

    spec 的第一项是 CSV 中文表头（不是 PG 列名），必须用它去 header 里定位。
    首个字段是 data_date（分区日期），为空说明这行不可用，计为 skipped。
    """
    index = {h: i for i, h in enumerate(header)}
    converters = [converter_for(typ) for _, _, typ, _ in spec_columns]
    out: list[tuple[Any, ...]] = []
    skipped = 0
    for row in rows:
        values: list[Any] = []
        for (csv_header, _, _, _), conv in zip(spec_columns, converters, strict=True):
            i = index.get(csv_header)
            values.append(conv(row[i] if i is not None and i < len(row) else None))
        if values and values[0] is None:
            skipped += 1
            continue
        out.append(tuple(values))
    return out, skipped


class LoadLog:
    """写 meta.load_log，便于事后追查「哪天的文件、导入多少行、成功还是失败」。"""

    def __init__(self, conn: psycopg.Connection, schema: str, table: str):
        self.conn = conn
        self.schema = schema
        self.table = table
        self.batch_id = f"B{datetime.now():%Y%m%d_%H%M%S}"

    def start(self, src_file: Path) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO meta.load_log (batch_id, schema_name, table_name, src_file, status) "
                "VALUES (%s, %s, %s, %s, 'running')",
                (self.batch_id, self.schema, self.table, src_file.name),
            )

    def finish(self, result: LoadResult) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "UPDATE meta.load_log SET stat_date = %s, row_cnt = %s, status = %s, "
                "err_msg = %s, finished_at = now() WHERE batch_id = %s",
                (date.today(), result.row_cnt, result.status, result.err_msg, self.batch_id),
            )


def load_csv(
    conn: psycopg.Connection,
    schema: str,
    spec_columns: Sequence[tuple[str, str, str, str]],
    table: str,
    unique_keys: Sequence[str],
    path: Path,
    logger=None,
) -> LoadResult:
    """把一份 CSV 按 spec 映射 UPSERT 进 ODS 表。表不存在会先建。"""
    header, rows = read_table(path)
    spec_headers = [c[0] for c in spec_columns]

    if header != spec_headers:
        missing = [h for h in spec_headers if h not in header]
        extra = [h for h in header if h not in spec_headers]
        if missing or extra:
            raise ValueError(
                f"CSV 表头与表定义不匹配（{path.name}）：缺列 {missing[:5]}，多列 {extra[:5]}"
            )

    columns = [c[1] for c in spec_columns]
    tuples, skipped = _align_rows(header, rows, spec_columns)

    if not table_exists(conn, schema, table):
        raise RuntimeError(f"表 {schema}.{table} 不存在，请先执行建表 SQL")

    log = LoadLog(conn, schema, table)
    log.start(path)
    result = LoadResult(table=table, src_file=path, row_cnt=len(tuples), skipped=skipped)

    try:
        stmt = _build_upsert(schema, table, columns, list(unique_keys))
        with conn.cursor() as cur:
            cur.executemany(stmt, tuples, returning=False)
        conn.commit()
        log.finish(result)
        conn.commit()
    except Exception as e:
        conn.rollback()
        result.status = "failed"
        result.err_msg = str(e)[:500]
        try:
            log.finish(result)
            conn.commit()
        except Exception:
            conn.rollback()
        raise

    if logger:
        logger.info(
            "入库 %s.%s：%s 行（跳过 %s 行）← %s",
            schema, table, result.row_cnt, skipped, path.name,
        )
    return result


def count_rows(conn: psycopg.Connection, schema: str, table: str, data_date: str | None = None) -> int:
    stmt = sql.SQL("SELECT count(*) FROM {}.{}").format(
        sql.Identifier(schema), sql.Identifier(table)
    )
    with conn.cursor() as cur:
        if data_date:
            cur.execute(sql.SQL("{} WHERE data_date = %s").format(stmt), (to_date(data_date),))
        else:
            cur.execute(stmt)
        return int(cur.fetchone()[0])
