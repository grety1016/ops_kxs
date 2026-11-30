"""美团平台：自动发现 tables/ 下的所有表定义并注册。

新增一张表 = 新建 tables/<表名>/ 目录，放 spec.py + flow.json + task.py，
这里不用改任何代码。
"""

import importlib
from pathlib import Path

PLATFORM = "meituan"
_DIR = Path(__file__).resolve().parent

for _d in sorted(_DIR.glob("tables/*/task.py")):
    _mod = f"dw_ingest.platforms.meituan.tables.{_d.parent.name}.task"
    importlib.import_module(_mod)
