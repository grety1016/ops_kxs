"""任务注册中心：平台 + 表 → 任务定义。

新增一张表 = 加一个 spec 文件 + 在平台模块里注册一行，
采集/入库代码完全复用，不需要复制一份脚本。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Task:
    name: str
    platform: str
    table: str
    columns: Sequence[tuple[str, str, str, str]]
    unique_keys: Sequence[str]
    flow_path: Path
    page_url: str
    source_pattern: str
    menu_texts: tuple[str, ...] = ()
    account: str | None = None
    download_dirs: tuple[Path, ...] = ()
    max_span_days: int = 30

    @property
    def csv_headers(self) -> tuple[str, ...]:
        return tuple(c[0] for c in self.columns)

    @property
    def pg_columns(self) -> tuple[str, ...]:
        return tuple(c[1] for c in self.columns)


_REGISTRY: dict[str, Task] = {}


def register(task: Task) -> Task:
    if task.name in _REGISTRY:
        raise ValueError(f"任务重名：{task.name}")
    _REGISTRY[task.name] = task
    return task


def get(name: str) -> Task:
    if name not in _REGISTRY:
        raise KeyError(f"未知任务：{name}（可用：{', '.join(sorted(_REGISTRY))}）")
    return _REGISTRY[name]


def all_tasks() -> list[Task]:
    return sorted(_REGISTRY.values(), key=lambda t: (t.platform, t.name))


def by_platform(platform: str) -> list[Task]:
    return [t for t in all_tasks() if t.platform == platform]


def load_platforms() -> None:
    """导入各平台模块，触发注册（幂等）。

    自动发现 platforms/ 下所有子包，新增平台只要建目录，
    不用再回来改这一行。
    """
    import importlib
    from pathlib import Path

    pkg_dir = Path(__file__).resolve().parent.parent / "platforms"
    for d in sorted(pkg_dir.iterdir()):
        if d.is_dir() and (d / "__init__.py").is_file() and not d.name.startswith("_"):
            importlib.import_module(f"dw_ingest.platforms.{d.name}")
