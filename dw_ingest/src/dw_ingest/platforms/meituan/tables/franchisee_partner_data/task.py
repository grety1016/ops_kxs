"""美团「门店合伙人数据」任务声明。

一张表一个目录：spec.py 放字段清单（生成产物），flow.json 放录制流程，
本文件放报表入口配置。新增表只要复制这个目录并改三处常量，无需改平台 __init__.py。
"""

from pathlib import Path

from dw_ingest.core.registry import Task, register
from dw_ingest.platforms.meituan.tables.franchisee_partner_data import spec

DIR = Path(__file__).resolve().parent

PAGE_URL = (
    "https://readata.meituan.com/pages/105/1504367877665329162/6358"
    "?RPType=MoShu&RPId=205227"
)
MENU_TEXTS = ("履约运营监控-数据宝",)
SSO_ACCOUNT = "15345923407"


register(
    Task(
        name="meituan_franchisee_partner_data",
        platform="meituan",
        table=spec.TABLE,
        columns=spec.COLUMNS,
        unique_keys=spec.UNIQUE_KEYS,
        flow_path=DIR / "flow.json",
        page_url=PAGE_URL,
        source_pattern=spec.SOURCE_FILE_PATTERN,
        menu_texts=MENU_TEXTS,
        account=SSO_ACCOUNT,
    )
)
