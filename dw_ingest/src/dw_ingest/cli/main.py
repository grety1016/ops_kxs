"""统一 CLI 入口。

    dw-ingest list
    dw-ingest run meituan_franchisee_partner_data
    dw-ingest run meituan_franchisee_partner_data --date 2026-11-29
    dw-ingest collect meituan_franchisee_partner_data --date 2026-11-29
    dw-ingest load meituan_franchisee_partner_data --file var/raw/xxx.csv
"""

import argparse
import sys
from pathlib import Path

from dw_ingest.core import pipeline, registry
from dw_ingest.core.config import load_settings
from dw_ingest.core.logger import get_logger


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("task", help="任务名，如 meituan_franchisee_partner_data")
    p.add_argument("--date", help="采集日期 YYYY-MM-DD，默认昨天")
    p.add_argument("--start", help="区间开始 YYYY-MM-DD（默认与 --date 相同）")
    p.add_argument("--end", help="区间结束 YYYY-MM-DD")
    p.add_argument("--headless", action="store_true", help="无头模式（需已有登录态）")
    p.add_argument("--non-interactive", action="store_true", help="失败时不等待人工介入")
    p.add_argument("--ignore-date-check", action="store_true",
                   help="日期设置校验失败也继续（导出区间可能不对）")
    p.add_argument("--env", help="指定 .env 路径")
    p.add_argument(
        "--max-span-days", type=int, default=None,
        help="单次导出的最大天数（超过则自动分段），默认用任务声明的 30 天",
    )


def cmd_list(args) -> int:
    registry.load_platforms()
    tasks = registry.all_tasks()
    if not tasks:
        print("没有注册任何任务")
        return 1
    width = max(len(t.name) for t in tasks)
    for t in tasks:
        print(f"{t.name.ljust(width)}  {t.platform:10s} {t.table}")
    return 0


def cmd_collect(args) -> int:
    registry.load_platforms()
    task = registry.get(args.task)
    settings = load_settings(Path(args.env) if args.env else None)
    start, end = pipeline.default_range(args.date)
    if args.start:
        start = args.start
    if args.end:
        end = args.end
    logger = get_logger(f"collect.{task.name}", settings.log_dir, task.platform, task.name)
    limit = args.max_span_days or task.max_span_days
    segments = pipeline.split_range(start, end, limit)
    if len(segments) > 1:
        logger.info("区间超过 %s 天，自动切成 %s 段（只下载，不入库）", limit, len(segments))
    last: Path | None = None
    failed: list[str] = []
    for i, (seg_start, seg_end) in enumerate(segments, 1):
        logger.info("—— 第 %s/%s 段：%s ~ %s ——", i, len(segments), seg_start, seg_end)
        try:
            last = pipeline.collect(
                task, settings, seg_start, seg_end,
                interactive=not args.non_interactive,
                headless=True if args.headless else None,
                ignore_date_check=args.ignore_date_check,
                logger=logger,
            )
        except Exception as e:
            logger.error("第 %s/%s 段失败（%s ~ %s）：%s", i, len(segments), seg_start, seg_end, e)
            failed.append(f"{seg_start}~{seg_end}")
            if len(segments) == 1:
                return 2
    if failed:
        logger.error("共 %s 段失败：%s", len(failed), ", ".join(failed))
        return 2
    print(last)
    return 0


def cmd_load(args) -> int:
    registry.load_platforms()
    task = registry.get(args.task)
    settings = load_settings(Path(args.env) if args.env else None)
    logger = get_logger(f"load.{task.name}", settings.log_dir, task.platform, task.name)
    path = Path(args.file)
    if not path.exists():
        logger.error("文件不存在：%s", path)
        return 2
    try:
        result = pipeline.load(task, settings, path, logger=logger)
    except Exception as e:
        logger.error("入库失败：%s", e)
        return 2
    print(f"{result.status}: {result.row_cnt} 行（跳过 {result.skipped}）")
    return 0


def cmd_run(args) -> int:
    registry.load_platforms()
    task = registry.get(args.task)
    settings = load_settings(Path(args.env) if args.env else None)
    start, end = pipeline.default_range(args.date)
    if args.start:
        start = args.start
    if args.end:
        end = args.end
    logger = get_logger(f"run.{task.name}", settings.log_dir, task.platform, task.name)
    try:
        pipeline.run(
            task, settings, start, end,
            interactive=not args.non_interactive,
            headless=True if args.headless else None,
            ignore_date_check=args.ignore_date_check,
            keep_raw=not args.no_keep_raw,
            logger=logger,
            max_span_days=args.max_span_days,
        )
    except Exception as e:
        logger.error("任务失败：%s", e)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dw-ingest", description="多平台数仓采集入库")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出所有任务").set_defaults(func=cmd_list)

    p_run = sub.add_parser("run", help="采集 + 入库")
    _add_common(p_run)
    p_run.add_argument("--no-keep-raw", action="store_true", help="入库后删除归档 CSV")
    p_run.set_defaults(func=cmd_run)

    p_collect = sub.add_parser("collect", help="只采集下载并归档")
    _add_common(p_collect)
    p_collect.set_defaults(func=cmd_collect)

    p_load = sub.add_parser("load", help="只导入已有 CSV")
    p_load.add_argument("task", help="任务名")
    p_load.add_argument("--file", required=True, help="CSV 路径")
    p_load.add_argument("--env", help="指定 .env 路径")
    p_load.set_defaults(func=cmd_load)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
