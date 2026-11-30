"""通用流水线：采集下载 → 归档 → 入库。

所有平台共用这一套编排，平台差异全部收敛在 Task 定义与 spec 文件里。
"""

from datetime import date, timedelta
from pathlib import Path

from dw_ingest.core import db, downloader, flow
from dw_ingest.core.browser import BrowserSession, is_login_page, open_url, wait_login
from dw_ingest.core.config import Settings
from dw_ingest.core.logger import get_logger
from dw_ingest.core.registry import Task


def default_range(day: str | None = None) -> tuple[str, str]:
    """默认取昨天整天（定时任务直接用）。"""
    if day:
        return day, day
    d = date.today() - timedelta(days=1)
    return d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d")


def split_range(start: str, end: str, max_days: int = 30) -> list[tuple[str, str]]:
    """把区间切成不超过 max_days 的若干段，用于绕开报表的单次天数上限。

    按固定 max_days 连续切分（不按自然月对齐），原因是：
    按自然月切会让 31 天的月份变成「30 天 + 1 天」两段，
    而每段都要完整走一次浏览器导出，多出来的 1 天段纯属浪费。
    连续切分能让段数最少，补录全年只要 12 段而不是 17 段。

    >>> split_range("2026-01-01", "2026-11-30")
    12 段，每段不超过 30 天
    """
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    if e < s:
        s, e = e, s
    if max_days < 1:
        max_days = 1

    out: list[tuple[str, str]] = []
    cur = s
    while cur <= e:
        seg_end = min(cur + timedelta(days=max_days - 1), e)
        out.append((cur.isoformat(), seg_end.isoformat()))
        cur = seg_end + timedelta(days=1)
    return out



def collect(
    task: Task,
    settings: Settings,
    start: str,
    end: str,
    interactive: bool = True,
    headless: bool | None = None,
    ignore_date_check: bool = False,
    logger=None,
) -> Path:
    """打开报表 → 设日期 → 回放流程 → 拿到文件 → 归档到 var/raw/<平台>/<表>。"""
    log = logger or get_logger(f"collect.{task.name}", settings.log_dir, task.platform, task.name)
    raw_dir = settings.raw_dir_for(task.platform, task.name)
    raw_dir.mkdir(parents=True, exist_ok=True)

    download_dirs = list(task.download_dirs) or [raw_dir]
    for d in download_dirs:
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            log.warning("下载目录不可用：%s（%s）", d, e)

    target = raw_dir / f"{task.name}_{start}_{end}.csv"
    fl = flow.load_flow(task.flow_path)

    with BrowserSession(
        settings.session_dir,
        settings.browser_channels,
        headless=settings.headless if headless is None else headless,
        logger=log,
    ) as ctx:
        page = BrowserSession.page(ctx)
        open_url(page, task.page_url, settle_ms=3000)
        if is_login_page(page):
            wait_login(page, task.account, logger=log)
            open_url(page, task.page_url, settle_ms=5000)

        got = flow.replay_flow(
            page,
            fl,
            start,
            end,
            target,
            download_dirs,
            ctx=ctx,
            menu_texts=task.menu_texts,
            interactive=interactive,
            ignore_date_check=ignore_date_check,
            logger=log,
            download_timeout_ms=settings.download_timeout_s * 1000,
        )

    archived = downloader.archive(got, raw_dir, logger=log)
    log.info("采集完成：%s", archived)
    return archived


def load(
    task: Task,
    settings: Settings,
    csv_path: Path,
    logger=None,
) -> db.LoadResult:
    """把归档 CSV 入库到 ODS。"""
    log = logger or get_logger(f"load.{task.name}", settings.log_dir, task.platform, task.name)
    conn = db.connect(settings.db)
    try:
        return db.load_csv(
            conn,
            settings.db.schema,
            task.columns,
            task.table,
            task.unique_keys,
            csv_path,
            logger=log,
        )
    finally:
        conn.close()


def run(
    task: Task,
    settings: Settings,
    start: str,
    end: str,
    interactive: bool = True,
    headless: bool | None = None,
    ignore_date_check: bool = False,
    keep_raw: bool = True,
    logger=None,
    max_span_days: int | None = None,
) -> Path | None:
    """完整跑一遍：采集 → 归档 → 入库。

    区间超过报表上限（默认 30 天）时自动按月切段，逐段采集入库。
    每段独立归档、独立 UPSERT，任一段失败不影响已完成的段，
    重跑同一区间不会产生重复数据。
    """
    log = logger or get_logger(f"run.{task.name}", settings.log_dir, task.platform, task.name)
    limit = max_span_days or task.max_span_days
    segments = split_range(start, end, limit)
    if len(segments) > 1:
        span = (date.fromisoformat(segments[-1][1]) - date.fromisoformat(segments[0][0]).days + 1)
        log.info(
            "区间 %s ~ %s 共 %s 天，超过单次 %s 天上限，自动切成 %s 段",
            start, end, span, limit, len(segments),
        )

    total_rows = 0
    last_raw: Path | None = None
    failed: list[str] = []
    for i, (seg_start, seg_end) in enumerate(segments, 1):
        log.info("—— 第 %s/%s 段：%s ~ %s ——", i, len(segments), seg_start, seg_end)
        try:
            raw = collect(
                task, settings, seg_start, seg_end,
                interactive=interactive, headless=headless,
                ignore_date_check=ignore_date_check, logger=log,
            )
            result = load(task, settings, raw, logger=log)
            total_rows += result.row_cnt
            last_raw = raw
            log.info("第 %s/%s 段完成：%s 行", i, len(segments), result.row_cnt)
            if not keep_raw:
                raw.unlink(missing_ok=True)
        except Exception as e:
            log.error("第 %s/%s 段失败（%s ~ %s）：%s", i, len(segments), seg_start, seg_end, e)
            failed.append(f"{seg_start}~{seg_end}")
            if len(segments) == 1:
                raise

    if failed:
        log.error("共 %s 段失败：%s。可重跑同一区间补齐（已成功的段不会重复入库）",
                  len(failed), ", ".join(failed))
        raise RuntimeError(f"{len(failed)}/{len(segments)} 段失败：{', '.join(failed)}")

    log.info("任务 %s 完成：共 %s 段，累计 %s 行入库", task.name, len(segments), total_rows)
    return last_raw
