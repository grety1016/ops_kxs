# 美团骑手运营报表 · 技术栈定位 SOP

> 配套文档：[DWH-SOP.md](./DWH-SOP.md)（数仓分层与建模）
> 数据库：PostgreSQL 18.7（`pgsql/docker-compose.yml`）
> 版本：v1.0 / 2026-11-27

---

## 0. 结论速览

> **采集约束（硬性）**：美团后台**只能走浏览器本地自动化**，禁止用 HTTP 客户端直接请求接口。
> 绕过浏览器直接打接口会被判定为爬虫，存在**罚款风险**。本文档所有采集方案均以 Playwright 为唯一入口。

| 技术 | 定位 | 用不用 | 一句话理由 |
|---|---|---|---|
| **Playwright** | 采集层（登录 + 页面渲染 + 下载） | **唯一入口** | 必须用真实浏览器，合规要求 |
| **httpx / requests** | 采集层 | **禁止** | 直接打接口会被判定爬虫，有罚款风险 |
| **pandas** | 解析层（xlsx → list[dict]） | **用** | 你的主路径是平台导出 xlsx，解析必经 |
| **polars** | 解析层（大 CSV 替代） | 可选 | 比 pandas 快，内存更省 |
| **psycopg3（async）** | 入库层 | **推荐** | 异步 + COPY + 内置 jsonb 适配 + 能被 SQLAlchemy 复用 |
| **asyncpg** | 入库层（纯吞吐） | 可选 | 最快，但类型适配要手工，SQLAlchemy 走另一套方言 |
| **SQLAlchemy 2.0 async** | API 层查询 | **用** | 连接池、参数绑定、可切 Core/ORM |
| **FastAPI** | API 层 | **用** | 异步原生、Pydantic 校验、自动 OpenAPI |
| **Vue 3 + Vite** | 展示层 | **用** | 前端只渲染，不做业务计算 |
| **ECharts** | 展示层图表 | 用 | 看板标配 |
| **APScheduler / cron** | 调度层 | **用** | 每天固定时间跑采集 → 转换 → 刷新 |
| **Docker Compose** | 运行时 | 已用 | PG 已在跑 |

**一句话架构**：

```
Playwright（浏览器登录 + 渲染 + 导出/下载） → 原始文件落盘
      ↓
Python 规范化（dict/JSON，不用 pandas）
      ↓
psycopg3 async + COPY  →  ods.*（jsonb）
      ↓
纯 SQL 转换  →  dwd.* → ads.*
      ↓
FastAPI + SQLAlchemy async  →  ads.* 视图
      ↓
Vue 3 + ECharts
```

**注意：采集层只有 Playwright 一个入口，没有 HTTP 客户端直连环节。**

---

## 1. 整体架构与职责边界

```
┌──────────────────────────────────────────────────────────────┐
│ 采集层（Collect）                                             │
│  Playwright：登录、验证码、页面渲染、导出/下载（唯一入口）      │
│  禁止：httpx / requests / curl 直接打接口（判定爬虫，罚款风险）  │
│  产出：原始导出文件 / 页面导出 JSON / xlsx（落盘存档，可重放）   │
└───────────────────────────┬──────────────────────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 规范化层（Normalize）                                         │
│  纯 Python：字段改名、类型转换、空值规范、加元数据              │
│  pandas：把 xlsx 读成 list[dict]（dtype=str，丢线程池）          │
│  产出：内存中的 list[dict]，准备入库                           │
└───────────────────────────┬──────────────────────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 入库层（Load）                                                │
│  psycopg3 async + COPY：批量写入 ods（jsonb）                  │
│  维护 meta.load_log 状态                                      │
└───────────────────────────┬──────────────────────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 转换层（Transform）                                           │
│  纯 SQL 文件：ods → dwd → dws → ads                           │
│  幂等：DELETE + INSERT / UPSERT                               │
└───────────────────────────┬──────────────────────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 服务层（Serve）                                               │
│  FastAPI + SQLAlchemy async：只读 ads 层视图                  │
│  Pydantic 响应模型，自动 OpenAPI                              │
└───────────────────────────┬──────────────────────────────────┘
                            ▼
┌──────────────────────────────────────────────────────────────┐
│ 展示层（Present）                                             │
│  Vue 3 + Vite + Pinia + ECharts                              │
│  只做渲染与交互，不参与任何业务计算                             │
└──────────────────────────────────────────────────────────────┘
```

**核心原则：每一层只信任上一层的产出，不越层访问。**

- 展示层**不**直连数据库
- API 层**不**查 dwd/ods
- 转换层**不**调用 Python（纯 SQL）
- 入库层**不**做业务清洗（清洗在 SQL 里做）

---

## 2. Playwright 的定位：本地浏览器自动化（合规硬约束）

### 2.0 为什么只能是 Playwright

**硬约束**：美团后台的接口有风控，**绕过浏览器直接发 HTTP 请求会被判定为爬虫**，存在罚款风险。

这意味着：

| 做法 | 判定 | 能不能用 |
|---|---|---|
| Playwright 真实浏览器操作页面 | 正常用户行为 | ✅ **唯一允许** |
| Playwright 登录后导出 cookie，用 httpx 打接口 | **爬虫特征**（无浏览器指纹、无页面轨迹）| ❌ **禁止** |
| requests / curl / scrapy 直接请求 | 爬虫 | ❌ **禁止** |
| 浏览器内点"导出"按钮下载 xlsx | 正常用户行为 | ✅ 推荐 |
| Playwright 在页面内读表格渲染结果 | 正常用户行为 | ✅ 可用 |

**核心原则：所有数据获取动作都必须在真实浏览器会话内完成。** 不允许把浏览器只当作"登录工具"，然后拿 cookie 去外面打接口——这正是风控最容易识别、也最容易触发处罚的模式。

### 2.1 合规的三条边界

| 边界 | 要求 |
|---|---|
| **流量来源** | 只能来自 Playwright 驱动的真实浏览器（有完整指纹、TLS 握手、页面轨迹）|
| **请求节奏** | 模拟人工节奏，**不并发轰炸**。页与页之间留 2~5 秒随机间隔 |
| **数据获取方式** | 优先用平台自带的"导出/下载"按钮；其次读页面渲染结果；**不自行构造接口请求** |

**这三点直接改变了架构**：文档前面（以及常见教程里）"Playwright 登录 + httpx 批量拉"的经典方案，**在你的场景里不能用**。必须全程留在浏览器里。

### 2.2 正确的采集流程

```
Playwright 启动浏览器
      ↓
人工扫码/登录（或半自动，保留人工介入）
      ↓
进入报表页面
      ↓
① 点"导出"按钮 → 浏览器下载 xlsx      ← 首选，最合规
  或
② 逐页翻页 → 读表格渲染结果 → 导出 JSON
      ↓
原始文件落盘 data/raw/YYYY-MM-DD/
      ↓
关闭浏览器
```

**为什么"点导出按钮"是最优解**：

- 完全等同人工操作，风控无法区分
- 平台自己生成的文件，格式稳定、字段完整
- 不需要解析页面 DOM，后续处理简单
- **不需要维持长会话**，每天开一次浏览器、点几下、关掉

**只有当平台没有导出功能时，才退到"翻页 + 读 DOM"。**

### 2.3 浏览器会话的正确用法

**仍然可以用 `storage_state` 复用登录态**——但用途变了：**它是"省掉每天重新扫码"的工具，不是"拿去打接口"的工具。**

```python
# 首次：人工登录一次，保存会话
import asyncio
from playwright.async_api import async_playwright

async def save_session():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        ctx = await browser.new_context()
        page = await ctx.new_page()
        await page.goto("https://waimai.meituan.com/")
        await page.wait_for_url("**/dashboard**", timeout=120_000)   # 人工扫码
        await ctx.storage_state(path="data/session/meituan.json")
        await browser.close()

asyncio.run(save_session())
```

```python
# 每天：加载会话，在浏览器里点导出（不是打接口）
async def export_daily(date: str):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            storage_state="data/session/meituan.json",
            accept_downloads=True,
        )
        page = await ctx.new_page()
        await page.goto("https://waimai.meituan.com/report/rider")
        await page.fill("#date-picker", date)
        await page.click("button:has-text('查询')")
        await page.wait_for_timeout(3000)

        async with page.expect_download() as dl:
            await page.click("button:has-text('导出')")
        download = await dl.value
        await download.save_as(f"data/raw/{date}/骑手日报.xlsx")

        await browser.close()
```

**关键点：`headless=True` 也可以**——因为 cookie 已存在，不需要人工介入。但如果平台的风控对无头浏览器敏感，用 `headless=False` 更稳（代价是需要有显示环境）。

**会话过期怎么办**：`storage_state` 通常几天到几周失效。检测逻辑：

```python
await page.goto("https://waimai.meituan.com/report/rider")
if "login" in page.url:
    raise RuntimeError("会话失效，请重新运行 save_session() 人工登录")
```

**必须保留"人工重新登录"这个逃生通道**——不要试图全自动过验证码。

### 2.4 反爬的合规做法（不是对抗，是"看起来像人"）

| 做法 | 说明 |
|---|---|
| 页面间隔 2~5 秒随机 | `await asyncio.sleep(random.uniform(2,5))` |
| 不并发多窗口 | 一次只开一个页面，串行翻页 |
| 遵守平台频率限制 | 每天固定一次，不要一小时刷十次 |
| 不做指纹伪装/代理轮换 | 那是"对抗风控"，合规场景不需要 |
| 保留完整浏览器指纹 | 用真实 Chromium，不要改 `user-agent` 伪装 |

**核心：目标是"让自动化看起来像一个每天按时导报表的运营人员"，不是"骗过风控"。**

### 2.5 采集产出的"原始数据必须落盘"

不管后面怎么处理，**采集到的原始产物先落盘**：

```
data/raw/2026-11-26/骑手日报.xlsx         ← 平台导出的文件（首选）
data/raw/2026-11-26/rider_daily.json      ← 翻页读 DOM 后落盘的 JSON（无导出功能时）
data/raw/2026-11-26/rider_daily.html      ← 页面原始 HTML（排查用）
```

**三个理由**：

1. **可重放**：入库出错时不用重新开浏览器抓一遍
2. **可对账**：数据异常时能比对"原始长什么样"
3. **可回溯**：上游页面/导出格式改字段时，历史原始数据还在

这份原始数据的保留价值，比 `ods` 里的 jsonb 更原始——**它是"证据链的最底端"**。

---

## 3. ODS 用 jsonb 之后，还需要 pandas 吗？

### 3.1 结论：看数据源形态，不看 ODS 形态

**关键澄清**：ODS 用不用 jsonb，**和要不要 pandas 完全无关**。pandas 的价值在"解析非结构化文件"，不在"入库"。

| 数据源形态 | 需要 pandas？ | 替代方案 |
|---|---|---|
| **xlsx 导出文件（你的主路径）** | **需要** | pandas / openpyxl |
| 页面 DOM 读出后自己落盘的 JSON | **不需要** | 直接 `json.loads` → `list[dict]` → COPY |
| **大 CSV（>100MB）** | 建议 polars | polars 更快更省内存 |
| 小 CSV（几 MB） | 可用可不用 | `csv` 模块即可 |

**你未来的主路径是"Playwright 点导出 → 拿到 xlsx"**，所以 **pandas 是必经环节**——但**只用于"解析文件"，不用于"入库"**。

### 3.2 pandas 剩下的三个真实用途

即使入库不用 pandas，它在三处仍然有用：

**① 解析 Excel（无法回避）**

```python
import pandas as pd
df = pd.read_excel("骑手日报.xlsx", dtype=str)   # dtype=str 禁止类型猜测
rows = df.to_dict("records")
```

`dtype=str` 很重要：不让 pandas 猜类型。否则 `"001"` 变 `1`（丢前导零）、`"98.5%"` 变 `float`（丢百分号语义）、`"2026-11-26"` 可能变 `datetime`（后面还得转回来）。

**② 探索性分析（人工一次性）**

第一次接触新数据源，用 pandas 快速看：

```python
df.describe()
df.isna().sum()
df.nunique()
```

这类操作是"人看数据"，不是"生产链路"，用 pandas 最省事。

**③ 数据质量核对（离线脚本）**

```python
# 抽样比对 ODS 和原始文件，确认 COPY 没吞行
df_src = pd.read_excel(...)
df_ods = pd.read_sql("select raw->>'骑手ID' as rider_id from ods.xxx", conn)
assert len(df_src) == len(df_ods)
```

### 3.3 不要用 pandas 做入库

| 做法 | 速度（1 万行 × 50 列）| 问题 |
|---|---|---|
| `df.to_sql()` | 10~30 秒 | 走 SQLAlchemy 多值 INSERT，**不走 COPY** |
| 逐行 `INSERT` | 30~60 秒 | 网络往返次数爆炸 |
| **`COPY` + `list[dict]`** | **0.3~1 秒** | 正确做法 |

**`to_sql` 是性能陷阱**：它看起来最省事，实际比 COPY 慢一到两个数量级。而且它内部走 SQLAlchemy，会额外引入一层依赖和类型转换。

### 3.4 推荐的数据流

```
数据源（全部来自 Playwright 浏览器会话）
 ├─ 平台"导出"按钮 → xlsx  → pandas → to_dict("records") ─┐
 ├─ 翻页读 DOM     → JSON  → json.loads → list[dict] ─────┤
 └─ 页面内复制表格 → CSV   → csv 模块 → list[dict] ───────┤
                                                          ▼
                                         psycopg3 COPY → ods(jsonb)
```

**pandas 只负责"把 xlsx 变成 list[dict]"，之后的入库与它无关。**

---

## 4. 入库驱动选型：psycopg3 vs asyncpg

### 4.1 三者的真实差别

| 维度 | psycopg3（async） | asyncpg | SQLAlchemy async |
|---|---|---|---|
| 本质 | 驱动 | 驱动 | 上层框架（需底层驱动）|
| 速度 | 快 | **最快** | 略慢（有抽象开销）|
| COPY 支持 | `cur.copy()` 流式写入 | `copy_records_to_table` | **不直接支持**（要拿 raw connection）|
| jsonb 适配 | **内置**，传 dict 即可 | 需手工 `set_type_codec` | 跟随底层驱动 |
| 占位符 | `%s` | `$1` | `:name` |
| SQLAlchemy 方言 | `postgresql+psycopg` | `postgresql+asyncpg` | — |
| 同步/异步 | **同一个包都支持** | 只有异步 | 都有 |
| 报错信息 | PG 原始错误，直观 | 原始，但类型转换报错偏晦涩 | 有时被包装 |
| 维护 | psycopg 官方，活跃 | 单人维护，活跃 | 团队维护，活跃 |

### 4.2 推荐：**psycopg3 async 统一驱动**

**理由一：一套驱动贯通"入库 + API"**

```python
# 入库：直接 psycopg3 async
import psycopg
async with await psycopg.AsyncConnection.connect(DSN) as conn: ...

# API：SQLAlchemy async 也用它当底层
engine = create_async_engine("postgresql+psycopg://...")
```

**同一套类型适配、同一套报错语义、同一个依赖。** 而 asyncpg 配 SQLAlchemy 是"两套方言、两套类型系统"，jsonb 和 numeric 的边界行为容易不一致。

**理由二：jsonb 开箱即用**

psycopg3 传 `dict` 到 jsonb 列自动序列化：

```python
await cur.execute(
    "INSERT INTO ods.t (raw) VALUES (%s)", ({"骑手ID": "R001"},)   # dict 直接进 jsonb
)
```

asyncpg 默认把 jsonb 当 `str` 处理，传 dict 会报错，必须：

```python
await conn.set_type_codec(
    "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
)
```

**理由三：COPY 在异步下是原生一等公民**

```python
async with cur.copy("COPY ods.t (raw) FROM STDIN") as cp:
    for r in rows:
        await cp.write_row((json.dumps(r, ensure_ascii=False),))
```

而 asyncpg 的 COPY 只支持"记录列表一次性提交"，**不支持流式边算边写**。数据量很大时，psycopg3 的流式更省内存。

**什么时候才选 asyncpg**：当入库成为明确瓶颈（每天千万行级），且你愿意为那 20~30% 的速度付出类型适配的手工成本。**你当前规模（每天几万行）完全用不到。**

### 4.3 关于"异步为未来扩展做准备"——诚实的收益分析

你说想用异步驱动"为未来扩展做准备"。这个想法方向对，但要说清**异步在哪里真的有用**：

| 场景 | 异步收益 | 说明 |
|---|---|---|
| **DB 批量 COPY** | **低** | COPY 本身是顺序流，并发意义不大 |
| **pandas 大文件处理** | **负收益** | CPU 密集，会阻塞事件循环 |
| **API 处理并发请求** | **高** | 每个请求等 DB 返回时可以让出事件循环 |
| **Playwright 并发抓多页** | **禁止** | 合规要求串行、模拟人工节奏，不能并发轰炸 |

**注意：采集侧因为合规约束必须串行**，所以"异步在采集上的并发收益"在你这里**不存在**。异步的价值收窄为两点：

1. **避免同步/异步混用** —— Playwright 和 FastAPI 都是异步的，DB 驱动也异步，就能一个事件循环跑完，不用 `asyncio.to_thread()` 包一层。**技术栈统一，这是最实际的收益。**
2. **API 并发** —— FastAPI 天然异步，驱动异步能避免线程池成为瓶颈。

**反过来的坑：**

- **CPU 密集任务不要直接放在 async 函数里**。pandas 解析大 xlsx 会阻塞整个事件循环，正确做法：
  ```python
  rows = await asyncio.to_thread(pd.read_excel, path, dtype=str)
  ```
- **不要为了"异步"而异步**。你的采集是"每天开一次浏览器、点几下导出"，几秒钟的事。如果只有这条链路，**同步脚本 + cron 更简单可靠**。异步的价值在 **API 并发**，不在采集。

**建议的落地节奏**：入库和 API 用异步（技术栈统一），**采集侧不要写并发**——串行操作页面才是合规的。

---

## 5. FastAPI + SQLAlchemy 的定位

### 5.1 用 Core 还是 ORM？

**结论：报表查询用 Core（`text()`），不要用 ORM。**

| | SQLAlchemy Core | SQLAlchemy ORM |
|---|---|---|
| 写法 | `conn.execute(text("SELECT ..."), {...})` | `session.query(Rider).filter(...)` |
| 适合 | **报表、聚合、宽表查询** | 对象增删改、领域模型 |
| 性能 | 接近裸驱动 | 有对象构造开销 |
| 复杂 SQL（窗口函数/CTE） | **原生支持** | 表达困难 |
| 你的场景 | ✅ **就是这个** | ❌ 用不上 |

**原因**：你的查询是"按日期/站点查 ads 宽表"，本质是**读一批行然后序列化成 JSON**。ORM 会把每行变成一个 Python 对象，再变回 dict，纯属绕路。而且窗口函数、CTE、`FILTER` 这些报表常用语法，ORM 表达起来很别扭。

**ORM 唯一有用的场景**：如果你将来要做"用户配置的看板管理"（增删改查配置表），那部分可以用 ORM。**报表查询部分永远用 Core。**

### 5.2 连接配置

```python
import os
from sqlalchemy.ext.asyncio import create_async_engine

# 凭据从环境变量拼，不写死在代码里
DATABASE_URL = (
    f"postgresql+psycopg://"
    f"{os.environ['BI_DB_USER']}:{os.environ['BI_DB_PASSWORD']}"
    f"@{os.getenv('BI_DB_HOST', '127.0.0.1')}:{os.getenv('BI_DB_PORT', '5432')}"
    f"/{os.getenv('BI_DB_NAME', 'meituan')}"
)

engine = create_async_engine(
    DATABASE_URL,
    pool_size=5,          # 常驻连接
    max_overflow=5,       # 峰值可临时扩到 10
    pool_pre_ping=True,   # 取连接前探活，防 PG 重启后拿到死连接
    pool_recycle=3600,    # 每小时回收，防长连接被中间设备掐断
    echo=False,
)
```

**密码里有特殊字符（`@`、`:`、`/`）时必须 URL 编码**，否则会被当成 DSN 分隔符：

```python
from urllib.parse import quote_plus
password = quote_plus(os.environ["BI_DB_PASSWORD"])
```

**连接数预算**（你的 PG 是 `max_connections=100`）：

```
FastAPI 连接池      10
采集/ETL 进程        5
Navicat/DBeaver      5
预留（手工运维）      10
────────────────────
合计                30 / 100   ← 余量充足
```

**注意：多进程部署时每个进程都建一个池**。`uvicorn --workers 4` + `pool_size=5` = 20 个连接。部署前算清楚，别超 `max_connections`。

### 5.3 只读查询的标准写法

```python
from fastapi import APIRouter, Query
from sqlalchemy import text
from pydantic import BaseModel

router = APIRouter()

class BoardRow(BaseModel):
    stat_date: str
    station_name: str
    finish_cnt: int
    ontime_rate: float

@router.get("/board", response_model=list[BoardRow])
async def get_board(d: str = Query(..., alias="date")):
    sql = text("""
        SELECT stat_date::text, station_name, finish_cnt, ontime_rate::float
        FROM ads.v_rider_board
        WHERE stat_date = :d
        ORDER BY finish_cnt DESC
    """)
    async with engine.connect() as conn:
        res = await conn.execute(sql, {"d": d})
        return [dict(r._mapping) for r in res]
```

**四个要点：**

1. **`text()` + 命名参数 `:d`** —— 防注入，别用 f-string 拼 SQL
2. **`conn.connect()` 而不是 `begin()`** —— 只读不需要事务
3. **`r._mapping`** —— Core 的 Row 转 dict 的正确方式
4. **`::float` / `::text` 显式转型** —— 避免 `Decimal`/`date` 在 JSON 序列化时报错

### 5.4 权限：API 必须用只读角色

```sql
-- 密码不要写死在 SQL 里，用 psql 变量从环境变量注入：
--   PGPASSWORD=$BI_DB_PASSWORD psql -U root -d meituan -v pwd="$BI_DB_PASSWORD" -f role.sql
CREATE ROLE bi_reader LOGIN PASSWORD :'pwd';

GRANT USAGE ON SCHEMA ads TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ads TO bi_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA ads GRANT SELECT ON TABLES TO bi_reader;
REVOKE ALL ON SCHEMA ods, dwd, dws, meta FROM bi_reader;

ALTER ROLE bi_reader SET statement_timeout = '30s';
ALTER ROLE bi_reader SET search_path = ads, public;
```

**为什么必须单独建角色**：你的 compose 里 `statement_timeout=0`（报表库刻意放开的）。API 用 `root` 连接，一条写错的 SQL 就能占满连接池、拖死整个服务。**30s 超时是 API 的护栏。**

**注意 `:'pwd'` 是 psql 的变量替换语法**，它会做正确的字面转义；直接写 `'change_me'` 只是占位符，真实密码必须来自环境变量。

### 5.5 分页与限流

```python
@router.get("/board")
async def get_board(date: str, limit: int = Query(200, le=1000), offset: int = 0):
    ...
```

- `limit` 必须有**上限**（`le=1000`），禁止无限制拉全表
- 前端不要请求"全量数据然后自己分页"——**分页在 SQL 里做**
- 大表翻页用 keyset 分页（`WHERE id > :last_id`），不要 `OFFSET 100000`

---

## 6. Vue 的定位：只渲染，不计算

### 6.1 职责边界

| 层 | 允许做 | 禁止做 |
|---|---|---|
| PG | 存储、聚合、窗口函数 | — |
| FastAPI | 参数校验、权限、序列化、分页 | **不做复杂业务计算** |
| Vue | 渲染、交互、格式化、图表 | **不做指标计算、不做数据聚合** |

**核心原则：指标口径只存在一个地方——数据库 SQL。** 如果前端算一次、后端算一次，早晚会出现"两个页面数字不一样"。

### 6.2 推荐技术组合

| 用途 | 选型 | 理由 |
|---|---|---|
| 框架 | **Vue 3**（Composition API） | 生态成熟，`<script setup>` 简洁 |
| 构建 | **Vite** | 秒级启动，HMR 快 |
| 状态 | **Pinia** | Vue 3 官方推荐 |
| 请求 | **axios** 或 `fetch` | 拦截器统一处理错误 |
| 图表 | **ECharts** | 看板标配，支持大数据量 |
| 表格 | Element Plus / 自研 | 按需 |
| 类型 | TypeScript | 强烈建议，接口契约靠它 |

### 6.3 前后端契约

**后端返回英文 key + 前端字典映射中文**：

```json
{
  "stat_date": "2026-11-26",
  "station_name": "望京站",
  "finish_cnt": 92,
  "ontime_rate": 0.9905
}
```

```javascript
const LABELS = {
  stat_date: "统计日期",
  station_name: "站点",
  finish_cnt: "完成单量",
  ontime_rate: "准时率",
}
```

**为什么不直接在视图里给中文列名**：

- 中文 key 在 JS 里访问要用 `obj["统计日期"]`，不如 `obj.stat_date` 顺手
- 中文 key 在 TS 类型定义里很难维护
- 格式化（`0.9905` → `99.05%`）应该在前端做，后端返回**原始精度**

**格式化在前端，口径在后端** —— 这两件事不要混。

### 6.4 别让前端做这些事

| 反模式 | 正确做法 |
|---|---|
| 前端 `sum()` 算总量 | 后端 SQL `sum()` |
| 前端算环比 | 后端 ADS 表里已算好 |
| 前端过滤后再算平均 | 后端 `WHERE` + `avg()` |
| 一次拉 10 万行到前端分页 | 后端 `LIMIT/OFFSET` 或 keyset 分页 |
| 前端存业务口径常量 | 口径在 SQL 或 `meta.metric_def` |

---

## 7. 目录结构建议

```
meituan/
├── docs/
│   ├── DWH-SOP.md              # 数仓分层与建模
│   └── TECH-STACK-SOP.md       # 本文档
├── pgsql/
│   ├── docker-compose.yml
│   └── init/                   # 可选：首次建库脚本
├── collect/                    # 采集层（只有 Playwright，无 HTTP 客户端）
│   ├── login.py                # 人工登录一次，导出 storage_state
│   ├── export.py               # 加载会话 → 点"导出" → 下载 xlsx
│   ├── scrape.py               # 无导出功能时：翻页读 DOM（串行，带随机间隔）
│   └── run_collect.py          # 采集入口：登录态检查 → 导出 → 落盘
├── ingest/                     # 规范化 + 入库
│   ├── config.py               # 数据源登记表
│   ├── db.py                   # psycopg3 异步连接
│   ├── normalize.py            # dict 规范化（不依赖 pandas）
│   ├── parse_excel.py          # xlsx → list[dict]（用 pandas）
│   ├── inspect.py              # 表头校验 + column_map 同步
│   ├── load.py                 # COPY 入库 + load_log
│   └── run_daily.py            # 编排器（唯一入口）
├── transform/                  # 转换层（纯 SQL）
│   ├── 01_ods_to_dwd_capacity.sql
│   ├── 02_ods_to_dwd_ontime.sql
│   ├── 03_build_ads.sql
│   └── run.sh
├── api/                        # 服务层
│   ├── main.py
│   ├── db.py                   # SQLAlchemy async engine
│   ├── routers/
│   └── schemas.py              # Pydantic 模型
├── web/                        # 展示层
│   ├── src/
│   └── package.json
└── data/
    ├── raw/                    # 采集原始产出（按日期分目录）
    ├── session/                # Playwright storage_state
    └── backup/                 # pg_dump
```

**为什么 `collect/` 和 `ingest/` 分开**：

- 采集失败 → 数据还没进库，`ods` 完好，重抓即可
- 入库失败 → 原始数据已落盘，不用重新登录抓，直接重放
- **两层的重试成本差一个数量级**（重抓要登录 + 抓页面，重放只要读本地文件）

---

## 8. 关键代码骨架

### 8.1 异步入库（psycopg3 + COPY）

```python
# ingest/load.py
import json
import os
import psycopg

# 密码从环境变量读，绝不写死在代码里（否则推 GitHub 就泄露）
DSN = (
    f"host={os.getenv('PGHOST', '127.0.0.1')} "
    f"port={os.getenv('PGPORT', '5432')} "
    f"dbname={os.getenv('PGDATABASE', 'meituan')} "
    f"user={os.getenv('PGUSER', 'root')} "
    f"password={os.environ['PGPASSWORD']}"      # 缺失就报错，不给默认值
)

async def load_batch(rows: list[dict], batch_id: str, stat_date: str, src_file: str) -> int:
    async with await psycopg.AsyncConnection.connect(DSN, autocommit=False) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO meta.load_log (batch_id, table_name, stat_date, src_file, status) "
                "VALUES (%s, %s, %s, %s, 'running')",
                (batch_id, "rider_raw", stat_date, src_file),
            )
        await conn.commit()

        try:
            async with conn.cursor() as cur:
                async with cur.copy(
                    "COPY ods.meituan_rider_raw "
                    "(_batch_id, _stat_date, _src_file, _row_no, raw) FROM STDIN"
                ) as cp:
                    for i, r in enumerate(rows, 1):
                        await cp.write_row(
                            (batch_id, stat_date, src_file, i,
                             json.dumps(r, ensure_ascii=False))
                        )
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE meta.load_log SET status='success', row_cnt=%s, finished_at=now() "
                    "WHERE batch_id=%s",
                    (len(rows), batch_id),
                )
            await conn.commit()
            return len(rows)

        except Exception as e:
            await conn.rollback()
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE meta.load_log SET status='failed', err_msg=%s, finished_at=now() "
                    "WHERE batch_id=%s",
                    (str(e)[:500], batch_id),
                )
            await conn.commit()
            raise
```

**要点**：

- `json.dumps(..., ensure_ascii=False)` —— 中文 key 原样存进 jsonb
- `write_row` 走 COPY 协议，比 `INSERT` 快 10~100 倍
- 失败时**先 rollback 再写 load_log**，两个动作互不影响

### 8.2 采集 → 解析 → 入库的编排

```python
# ingest/run_daily.py
import asyncio, json, uuid
from datetime import date
from . import load, inspect
from .parse_excel import parse_xlsx

async def run(source: str, stat_date: date, raw_path: str):
    if raw_path.endswith((".xlsx", ".xls")):
        rows = await parse_xlsx(raw_path)        # pandas 解析，丢线程池
    else:
        rows = json.load(open(raw_path))         # 采集层落盘的 JSON
    inspect.check(source, rows)                  # 表头/字段校验，缺必需字段就抛异常
    batch_id = f"B{stat_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:4]}"
    n = await load.load_batch(rows, batch_id, stat_date.isoformat(), raw_path)
    print(f"OK batch={batch_id} rows={n}")

if __name__ == "__main__":
    asyncio.run(run("rider_daily", date(2026, 11, 26), "data/raw/2026-11-26/骑手日报.xlsx"))
```

```python
# ingest/parse_excel.py
import asyncio
import pandas as pd

async def parse_xlsx(path: str) -> list[dict]:
    def _read():
        df = pd.read_excel(path, dtype=str).fillna("")
        return df.to_dict("records")
    return await asyncio.to_thread(_read)        # CPU 密集，必须丢线程池
```

**`dtype=str` + `fillna("")` 两个都不能少**：前者禁止类型猜测（保住 `001` 的前导零、`98.5%` 的百分号），后者避免 `NaN` 序列化进 jsonb 变 `null` 造成语义混淆。

### 8.3 FastAPI 查询 ads 视图

```python
# api/main.py
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

DATABASE_URL = (
    f"postgresql+psycopg://"
    f"{os.environ['BI_DB_USER']}:{os.environ['BI_DB_PASSWORD']}"
    f"@{os.getenv('BI_DB_HOST', '127.0.0.1')}:{os.getenv('BI_DB_PORT', '5432')}"
    f"/{os.getenv('BI_DB_NAME', 'meituan')}"
)

engine = create_async_engine(
    DATABASE_URL,
    pool_size=5, max_overflow=5, pool_pre_ping=True,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()

app = FastAPI(lifespan=lifespan, title="Meituan Rider Ops API")
```

```python
# api/routers/board.py
from fastapi import APIRouter, Query
from sqlalchemy import text
from ..db import engine

router = APIRouter(prefix="/api", tags=["board"])

@router.get("/board")
async def board(date: str = Query(..., alias="date"),
                limit: int = Query(200, le=1000),
                offset: int = 0):
    sql = text("""
        SELECT stat_date::text, station_id, station_name,
               finish_cnt, ontime_rate::float, income_amt::float
        FROM ads.v_rider_board
        WHERE stat_date = :d
        ORDER BY finish_cnt DESC
        LIMIT :lim OFFSET :off
    """)
    async with engine.connect() as conn:
        res = await conn.execute(sql, {"d": date, "lim": limit, "off": offset})
        return [dict(r._mapping) for r in res]
```

---

## 9. 依赖清单与凭据管理

### 9.1 凭据管理：一律走环境变量

**铁律：任何密码、用户名、连接串都不允许出现在会被提交的文件里。**

| 文件 | 是否提交 | 内容 |
|---|---|---|
| `pgsql/docker-compose.yml` | ✅ 提交 | 只有 `${VAR}` 引用，无明文 |
| `pgsql/.env.example` | ✅ 提交 | 占位值（`change_me_please`），字段说明 |
| `pgsql/.env` | ❌ **忽略** | 真实密码，本机独有 |
| `.gitignore` | ✅ 提交 | 确保 `.env` / `data/` / `*.xlsx` 被忽略 |
| `docs/*.md` | ✅ 提交 | 代码示例里只用 `os.environ[...]` |

**落地步骤**：

```bash
cd pgsql
cp .env.example .env          # 复制模板
# 编辑 .env，把 POSTGRES_PASSWORD 改成真实密码
docker compose up -d
```

**compose 里的写法要点**：

```yaml
environment:
  POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}
  POSTGRES_DB: ${POSTGRES_DB:-meituan}
ports:
  - "${POSTGRES_PORT:-5432}:5432"
```

- `${VAR:?msg}` —— **没有默认值，缺失直接报错**。密码这类关键项必须用这个，防止静默用弱默认值跑起来
- `${VAR:-default}` —— 有合理默认值的项（库名、端口、时区）用这个，少一处配置负担
- 验证：`docker compose config` 会打印插值后的最终配置，可直接确认变量是否生效

**重要陷阱：`POSTGRES_PASSWORD` 只在 initdb 时生效。** 数据卷已存在时改 `.env` 里的密码，**数据库里的密码不会变**。要真正改密码：

```sql
ALTER ROLE root WITH PASSWORD 'new_password';
```

然后再同步更新 `.env`，两边保持一致。

**Python 侧同样走环境变量**：

```python
import os
DSN = (
    f"host={os.getenv('PGHOST', '127.0.0.1')} "
    f"port={os.getenv('PGPORT', '5432')} "
    f"dbname={os.getenv('PGDATABASE', 'meituan')} "
    f"user={os.getenv('PGUSER', 'root')} "
    f"password={os.environ['PGPASSWORD']}"     # 缺失就 KeyError，不给默认值
)
```

- 密码用 `os.environ[...]` 而不是 `os.getenv(...)` —— **没有默认值**，配置缺失立刻暴露
- 连接串拼接时密码要 `urllib.parse.quote_plus()` 编码，否则 `@ : /` 会破坏 DSN
- 生产环境可进一步用 Docker secrets 或系统 keychain，`.env` 只适合单机自用
- **`.env` 的引号规则**：`!` `@` `$` 直接写不要加引号；含空格或 `#` 时才用单引号包住，否则 `#` 之后会被当注释截断

### 9.2 依赖清单

```toml
# pyproject.toml 片段
[project]
dependencies = [
    # 采集（唯一入口）
    "playwright>=1.40",
    # 入库
    "psycopg[binary,pool]>=3.1",
    # API
    "fastapi>=0.110",
    "uvicorn[standard]>=0.29",
    "sqlalchemy[asyncio]>=2.0",
    "pydantic>=2.6",
    # 解析（xlsx 必装）
    "pandas>=2.2",
    "openpyxl>=3.1",
    # 调度
    "apscheduler>=3.10",
]
```

**注意：清单里没有 `httpx` / `requests`。** 采集侧不装 HTTP 客户端，从依赖层面杜绝"顺手打接口"的可能。

安装 Playwright 浏览器：

```bash
pip install playwright
playwright install chromium     # 只装 chromium 就够
```

**关于 `psycopg[binary]` vs `psycopg[c]`**：macOS arm64 用 `binary`（预编译轮子，免装编译工具链）；生产 Linux 可以考虑 `c`（性能略好）。

**关于 asyncpg**：只有当你决定走"入库用 asyncpg、API 用 SQLAlchemy+asyncpg"时才装。**按第 4 节的结论，先不装。**

---

## 10. 常见坑清单

| # | 坑 | 表现 | 处理 |
|---|---|---|---|
| 1 | **用 cookie 去打接口** | **判定爬虫，罚款** | **所有请求留在浏览器内** |
| 2 | 采集并发/高频翻页 | 触发风控，账号受限 | 串行 + 2~5 秒随机间隔 |
| 3 | Playwright sync API 混进 asyncio | `It looks like you are using Sync API inside the asyncio loop` | 全程用 `async_api` |
| 4 | pandas 阻塞事件循环 | 采集任务全部卡住 | `await asyncio.to_thread(pd.read_excel, ...)` |
| 5 | `df.to_sql()` 入库 | 慢 10~100 倍 | 改 `COPY` |
| 6 | asyncpg 传 dict 到 jsonb | `expected str, got dict` | `set_type_codec` 或用 psycopg3 |
| 7 | 忘 `ensure_ascii=False` | jsonb 里中文变 `\uXXXX` | 序列化时显式指定 |
| 8 | 连接池总数超 `max_connections` | `too many clients already` | 算清多进程 × pool_size |
| 9 | PG 重启后 API 拿死连接 | 首次请求报错 | `pool_pre_ping=True` |
| 10 | `Decimal` 直接进 JSON | `Object of type Decimal is not JSON serializable` | SQL 里 `::float` |
| 11 | 无 `statement_timeout` | 慢查询占满池 | 角色级设 30s |
| 12 | 前端算指标 | 两处口径不一致 | 口径只在 SQL |
| 13 | 采集原始数据不落盘 | 入库出错只能重抓 | `data/raw/` 按日归档 |
| 14 | 会话失效没检测 | 静默抓到空数据 | 检查 URL 是否跳登录页 |
| 15 | `OFFSET` 大翻页 | 越翻越慢 | keyset 分页 |
| 16 | 每次请求新建 engine | 连接泄漏 | engine 全局单例 |
| 17 | 用 `root` 连 API | 越权风险 | `bi_reader` 只读角色 |

---

## 11. 分阶段落地 checklist

**阶段一：数据能进来（现在）**

- [ ] 1. 建 schema（`ods/dwd/dws/ads/meta`）+ 注释
- [ ] 2. 建 `meta.column_map` / `meta.load_log`
- [ ] 3. 拿真实数据源，确认字段清单
- [ ] 4. 建 `ods` 表（jsonb + 按月分区 + 关键生成列）
- [ ] 5. 填 `column_map` 初始映射
- [ ] 6. 写 `ingest/load.py`（psycopg3 async + COPY）
- [ ] 7. 写 `ingest/inspect.py`（表头校验）
- [ ] 8. **跑通第一次导入，核对行数**

**阶段二：数据能用（第一批报表）**

- [ ] 9. 建第一张 `dwd` 表 + 转换 SQL（幂等）
- [ ] 10. 建 `ads` 表 + 视图
- [ ] 11. 建 `bi_reader` 角色 + 权限
- [ ] 12. 写 `api/` 第一个接口，验证返回
- [ ] 13. 前端拉通一个页面

**阶段三：能自动跑（日常运营）**

- [ ] 14. `collect/` 接入 Playwright：人工登录一次 → 每天点导出（**不接 HTTP 客户端**）
- [ ] 15. 串成 `run_daily`（采集 → 校验 → 入库 → 转换 → 刷新视图）
- [ ] 16. 接 APScheduler / cron，每天定时
- [ ] 17. 数据质量校验（行数环比、主键唯一、汇总对账）
- [ ] 18. `pg_dump` 每日备份

**阶段四：能扩展（多数据源）**

- [ ] 19. `config.py` 加新数据源登记
- [ ] 20. 加 `dws` 汇总层（当实测年对比 > 5s）
- [ ] 21. 加 `dq_check` / `etl_job` 元数据表
- [ ] 22. 物化视图 + `REFRESH CONCURRENTLY`

---

## 12. 选型对照总表

| 需求 | 选什么 | 不要选 | 理由 |
|---|---|---|---|
| 登录后台 | Playwright（人工介入）| 全自动过验证码 | 保留人工逃生通道 |
| **获取数据** | **浏览器内点导出 / 读 DOM** | **httpx / requests / cookie 打接口** | **判定爬虫，罚款风险** |
| 翻多页 | 串行 + 2~5 秒随机间隔 | 并发/高频 | 触发风控 |
| 解析 xlsx | pandas / openpyxl | 纯手写解析 | 处理合并单元格等太麻烦 |
| 解析 JSON | `json` 标准库 | pandas | 多一层无收益 |
| 批量入库 | **psycopg3 + COPY** | `df.to_sql()` | 快 10~100 倍 |
| 大批量写（千万级） | asyncpg | — | 极致吞吐 |
| 报表查询 API | **SQLAlchemy Core (`text`)** | ORM | 宽表/窗口函数/聚合 |
| 配置表 CRUD | ORM（可选） | — | 对象模型有优势 |
| 前端展示 | Vue 3 + ECharts | 前端算指标 | 口径唯一在 SQL |
| 定时调度 | APScheduler / cron | 手工跑 | 稳定可追溯 |
| 服务部署 | uvicorn + 进程管理 | `--reload` 上生产 | reload 是开发用 |

---

## 13. 和 DWH-SOP 的衔接

| 本文档 | DWH-SOP 对应章节 |
|---|---|
| ODS jsonb 设计 | §3 ODS 层规范 |
| 入库驱动选型 | §7 Excel 导入踩坑清单 |
| 幂等转换 | §5 每日增量更新与幂等 |
| 汇总层时机 | §5.5 分区策略与汇总层设计 |
| ADS/View 设计 | §6 ADS 层 + View + FastAPI |
| 权限隔离 | §6.4 权限隔离 |

**分工**：DWH-SOP 讲"数据怎么组织"，本文档讲"用什么工具实现"。

---

## 附：一页纸速记

```
采集：Playwright 浏览器（人工登录一次 → 每天点导出/翻页读表）→ 原始文件落盘
      禁止：httpx / requests / cookie 打接口（判定爬虫，罚款风险）
解析：xlsx → pandas（dtype=str）；页面导出 JSON → json 标准库
入库：psycopg3 async + COPY → ods(jsonb)，写 meta.load_log
转换：纯 SQL，DELETE+INSERT 幂等，ods → dwd → ads
服务：FastAPI + SQLAlchemy async，Core 写法，只读 bi_reader，查 ads 视图
展示：Vue 3 + ECharts，只渲染不算数，中文映射在前端
```

**四条铁律**：

1. **采集只能走浏览器** —— 一切数据获取动作在 Playwright 会话内完成，不用 HTTP 客户端打接口
2. **原始数据必落盘** —— 采集产物按日期归档，可重放
3. **口径只在 SQL** —— 前端/API 都不算指标
4. **每层只读上一层** —— 展示不连库，API 不查 dwd