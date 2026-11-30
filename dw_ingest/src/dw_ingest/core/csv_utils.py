"""CSV 读取与值清洗。

美团导出的 CSV 有几个固定坑，集中在这里处理：
- 文件带 BOM（utf-8-sig），表头首列会残留 \\ufeff
- 空值被写成字符串 "NULL"，直接塞进 INTEGER/NUMERIC 会报错
- 数值列可能带千分位逗号或百分号
"""

import csv
from pathlib import Path

NULLISH = {"", "null", "none", "n/a", "na", "-", "--", "—", "nan", "\\n"}

_ENCODINGS = ("utf-8-sig", "gbk", "gb18030")


def read_table(path: Path) -> tuple[list[str], list[list[str]]]:
    """读取 CSV，返回 (表头, 数据行)。自动识别编码与分隔符。"""
    last_err: Exception | None = None
    for enc in _ENCODINGS:
        try:
            with open(path, encoding=enc, newline="") as f:
                sample = f.read(65536)
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
            except csv.Error:
                delim = ","
            with open(path, encoding=enc, newline="") as f:
                rows = [r for r in csv.reader(f, delimiter=delim) if any(c.strip() for c in r)]
            if not rows:
                raise ValueError(f"文件里没有数据行：{path}")
            header = [h.strip().lstrip("\ufeff") for h in rows[0]]
            return header, rows[1:]
        except (UnicodeDecodeError, UnicodeError) as e:
            last_err = e
            continue
    raise RuntimeError(f"无法识别文件编码：{path}（{last_err}）")


def is_nullish(value: str | None) -> bool:
    return str(value if value is not None else "").strip().lower() in NULLISH


def to_int(value: str | None) -> int | None:
    if is_nullish(value):
        return None
    s = str(value).strip().replace(",", "").rstrip("%")
    try:
        return int(float(s))
    except ValueError:
        return None


def to_numeric(value: str | None) -> float | None:
    if is_nullish(value):
        return None
    s = str(value).strip().replace(",", "").rstrip("%")
    try:
        return float(s)
    except ValueError:
        return None


def to_text(value: str | None) -> str | None:
    if value is None or str(value).strip().lower() == "null":
        return None
    return str(value)


def to_date(value: str | None) -> str | None:
    """统一成 YYYY-MM-DD；美团有时导出 20261129 这种紧凑格式。"""
    if is_nullish(value):
        return None
    s = str(value).strip().replace("/", "-").replace(".", "-")
    digits = s.replace("-", "")
    if len(digits) == 8 and digits.isdigit():
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    return s


_CONVERTERS = {
    "INTEGER": to_int,
    "BIGINT": to_int,
    "SMALLINT": to_int,
    "NUMERIC": to_numeric,
    "REAL": to_numeric,
    "DOUBLE PRECISION": to_numeric,
    "DATE": to_date,
    "TEXT": to_text,
}


def converter_for(pg_type: str):
    """按 PostgreSQL 列类型返回转换函数；未知类型按 TEXT 处理。"""
    return _CONVERTERS.get(pg_type.upper(), to_text)
