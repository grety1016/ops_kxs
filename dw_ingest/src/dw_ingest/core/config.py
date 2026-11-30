"""配置加载：.env -> 数据类。

只用标准库 + python-dotenv，不引入 pydantic，保持轻量。
所有路径统一用 pathlib.Path，兼容 Windows。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
VAR_DIR = PROJECT_ROOT / "var"
RAW_DIR = VAR_DIR / "raw"
LOG_DIR = VAR_DIR / "logs"


@dataclass(frozen=True)
class DbConfig:
    host: str = "127.0.0.1"
    port: int = 5432
    user: str = "root"
    password: str = ""
    dbname: str = "ops_dwh"
    schema: str = "ods"

    def dsn(self) -> str:
        return (
            f"host={self.host} port={self.port} user={self.user} "
            f"dbname={self.dbname} password={self.password}"
        )


@dataclass(frozen=True)
class Settings:
    db: DbConfig
    raw_dir: Path = RAW_DIR
    log_dir: Path = LOG_DIR
    session_dir: Path = PROJECT_ROOT / "var" / "session"
    headless: bool = False
    interactive: bool = True
    download_timeout_s: int = 180
    browser_channels: tuple[str | None, ...] = field(
        default_factory=lambda: ("chrome", "msedge", None)
    )

    def raw_dir_for(self, platform: str, task: str) -> Path:
        """原始 CSV 按 平台/表 分层，避免多平台多表混在一个目录。"""
        return self.raw_dir / platform / task


def _env(*names: str, default: str = "") -> str:
    """按顺序取第一个非空的环境变量，兼容 PG_* 与 POSTGRES_* 两套命名。"""
    for n in names:
        v = os.getenv(n)
        if v:
            return v
    return default


def _channels() -> tuple[str | None, ...]:
    """DW_BROWSER_CHANNELS=chrome,msedge → ("chrome", "msedge", None)。

    末尾恒加 None，保证本机没装 Chrome/Edge 时还能回退到自带 chromium。
    """
    raw = os.getenv("DW_BROWSER_CHANNELS", "chrome,msedge")
    items = [c.strip() for c in raw.split(",") if c.strip()]
    return (*items, None)


def _candidate_env_files() -> list[Path]:
    """按优先级列出可用的 .env 位置。

    1. 本项目 dw_ingest/.env（推荐，独立维护）
    2. 同仓库的 pgsql/pgsql_dwh/.env（数据库容器自身的配置，含 POSTGRES_*）
    这样在统一仓库里不用复制密码，换个项目目录也能找到。
    """
    return [
        PROJECT_ROOT / ".env",
        PROJECT_ROOT.parent / "pgsql" / "pgsql_dwh" / ".env",
    ]


def _load_env(env_file: Path | None) -> Path | None:
    """加载第一个存在的 .env，返回实际使用的路径（都没有则返回 None）。

    override=False：已存在的系统环境变量优先，便于 CI / 定时任务用环境变量覆盖。
    """
    if env_file:
        load_dotenv(env_file, override=False)
        return env_file
    for cand in _candidate_env_files():
        if cand.is_file():
            load_dotenv(cand, override=False)
            return cand
    return None


def load_settings(env_file: Path | None = None) -> Settings:
    """读取环境变量；已存在的系统环境变量优先于 .env。"""
    _load_env(env_file)

    db = DbConfig(
        host=_env("PG_HOST", "POSTGRES_HOST", default="127.0.0.1"),
        port=int(_env("PG_PORT", "POSTGRES_PORT", default="5432")),
        user=_env("PG_USER", "POSTGRES_USER", default="root"),
        password=_env("PG_PASSWORD", "POSTGRES_PASSWORD"),
        dbname=_env("PG_DB", "POSTGRES_DB", default="ops_dwh"),
        schema=os.getenv("PG_SCHEMA", "ods"),
    )
    return Settings(
        db=db,
        raw_dir=Path(os.getenv("DW_RAW_DIR", str(RAW_DIR))),
        log_dir=Path(os.getenv("DW_LOG_DIR", str(LOG_DIR))),
        session_dir=Path(os.getenv("DW_SESSION_DIR", str(PROJECT_ROOT / "var" / "session"))),
        headless=os.getenv("DW_HEADLESS", "").lower() in ("1", "true", "yes"),
        download_timeout_s=int(os.getenv("DW_DOWNLOAD_TIMEOUT", "180")),
        browser_channels=_channels(),
    )
