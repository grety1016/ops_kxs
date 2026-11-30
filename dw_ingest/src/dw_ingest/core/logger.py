"""统一日志：控制台 + var/logs/<platform>/<task>-<date>.log。"""

import logging
import sys
from datetime import date
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-7s %(message)s"
_DATE_FMT = "%H:%M:%S"


def get_logger(name: str, log_dir: Path | None = None, platform: str = "", task: str = "") -> logging.Logger:
    """返回带控制台与文件双输出的 logger（重复调用不会重复加 handler）。"""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter(_FORMAT, _DATE_FMT))
    logger.addHandler(console)

    if log_dir is not None:
        sub = log_dir / platform if platform else log_dir
        sub.mkdir(parents=True, exist_ok=True)
        fname = f"{task or name}-{date.today():%Y%m%d}.log"
        file_handler = logging.FileHandler(sub / fname, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(_FORMAT, "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(file_handler)

    return logger
