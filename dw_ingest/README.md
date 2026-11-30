# dw-ingest

多平台（美团 / 京东 / 闪购）数仓采集入库项目。采集下载走 Playwright 回放流程，
入库统一走 PostgreSQL `ON CONFLICT` 去重，一套 CLI 跑单任务或定时批量。

> 现状：美团「门店合伙人数据」已跑通（采集 → 归档 → 入库）。

---

## 目录结构

```
dw_ingest/
├── pyproject.toml                     # 包定义 + CLI 入口 dw-ingest
├── .python-version                    # 锁定 Python 3.14
├── .env.example                       # 配置模板（复制为 .env）
│
├── src/dw_ingest/
│   ├── __main__.py                    # python -m dw_ingest
│   ├── cli/main.py                    # argparse 入口：list / run / collect / load
│   │
│   ├── core/                          # 跨平台共用层
│   │   ├── config.py                  # .env → Settings（兼容 PG_* / POSTGRES_*）
│   │   ├── logger.py                  # 控制台 + var/logs/<平台>/<任务>-<日期>.log
│   │   ├── csv_utils.py               # 编码/分隔符自适应、空值清洗、按 PG 类型转换
│   │   ├── db.py                      # PG 连接、spec 驱动 UPSERT、meta.load_log
│   │   ├── browser.py                 # Playwright 持久化登录态、多通道回退
│   │   ├── page_ops.py                # 弹层感知定位、勾选校验、下载弹窗
│   │   ├── date_range.py              # 日期区间点选（双月历）
│   │   ├── downloader.py              # 目录监控、文件稳定检测、归档校验
│   │   ├── flow.py                    # 流程 JSON 回放（含 iframe / 标签页切换）
│   │   ├── registry.py                # 任务注册中心
│   │   └── pipeline.py                # 编排：collect → archive → load
│   │
│   └── platforms/
│       ├── meituan/
│       │   ├── __init__.py            # 自动发现 tables/ 并注册（不含业务逻辑）
│       │   └── tables/                # 每张表一个目录
│       │       └── franchisee_partner_data/
│       │           ├── task.py        # 报表 URL、菜单、账号 → 注册
│       │           ├── spec.py        # 字段清单（119 列，CSV 表头 ↔ PG 列名 ↔ 类型）
│       │           └── flow.json      # 该表专属的录制流程（13 步）
│       ├── jingdong/                  # 同结构，待建
│       └── shangou/
│
└── var/                               # 运行时产物（全部 gitignore）
    ├── raw/<平台>/<表>/              # 归档的原始 CSV，按平台+表分层
    ├── logs/
    └── session/                       # 浏览器登录态
```

---

## 分层设计

| 层 | 位置 | 职责 |
|---|---|---|
| 核心层 | `core/` | 浏览器、页面交互、日期、下载、入库、日志——所有平台共用，**只写一份** |
| 平台层 | `platforms/<平台>/` | 只放「这个平台特有的东西」：报表 URL、流程 JSON、字段清单、菜单名 |
| 声明层 | `spec.py` + `flow.json` | 纯数据，不含逻辑；页面改版只改 JSON 或表头清单，不动代码 |

新增一张报表 = 在 `platforms/<平台>/tables/` 下新建一个目录，放三个文件：

| 文件 | 内容 | 是否手写 |
|---|---|---|
| `task.py` | 报表 URL、门户菜单名、账号、去重键 | 手写，约 30 行 |
| `spec.py` | 字段清单（CSV 表头 ↔ PG 列名 ↔ 类型） | 按 DDL 生成 |
| `flow.json` | 该报表的录制流程 | 录制产出 |

平台 `__init__.py` 会自动扫描 `tables/*/task.py` 并注册，**不用改任何代码**。
采集、入库、日期、下载等逻辑全部复用 `core/`，表越多越省事。

### 为什么流程是 JSON 而不是代码

原脚本把 13 步点击写死在 `BUILTIN_FLOW_JSON` 常量里，页面一改版就要改 Python。
拆出来存成 `flow.json` 后：

- 回放逻辑（`core/flow.py`）与步骤数据（`flow.json`）彻底分离；
- 页面改版只需替换 JSON；
- 录制能力不进核心链路，回放只消费 JSON。

---

## 项目怎么跑起来的（一张图看懂）

不管目录拆得多细，**真正执行的只有一条线**，入口是 `cli/main.py`：

```
你敲的命令
  dw-ingest run meituan_franchisee_partner_data
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│ cli/main.py          argparse 解析参数，按子命令分发          │
│                      list / run / collect / load             │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│ core/registry.py     查任务表：名字 → Task 对象              │
│                      Task 里带着 URL、flow.json 路径、        │
│                      spec.py 字段清单、去重键                 │
└─────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│ core/pipeline.py     编排三段：collect → archive → load     │
└─────────────────────────────────────────────────────────────┘
        │
        ├──────── collect ────────┐
        │                        ▼
        │   core/browser.py    启动浏览器、复用登录态
        │   core/flow.py       读 flow.json，逐步回放点击
        │   core/page_ops.py   每一步「点哪儿」由它算
        │   core/date_range.py 先设好日期区间
        │   core/downloader.py 盯下载目录，拿到文件
        │                        │
        │                        ▼
        │                   归档到 var/raw/<平台>/<表>/
        │
        ├──────── load ───────────┐
        │                        ▼
        │   core/csv_utils.py  读 CSV、按类型转换
        │   core/db.py         按 spec 的列顺序 UPSERT 进 ODS
        │                      写 meta.load_log
        ▼
    完成
```

**关键点：`platforms/` 下没有一行"执行代码"。** 它只放三样数据：

| 文件 | 作用 | 谁读它 |
|---|---|---|
| `task.py` | 声明"有这么一张表"：URL、菜单名、去重键 | `registry.py` 注册 |
| `spec.py` | 字段清单：CSV 中文表头 ↔ PG 列名 ↔ 类型 | `db.py` 入库时用 |
| `flow.json` | 点击步骤清单 | `flow.py` 回放时用 |

所以你觉得"拆得太细"其实是因为**看图时以为每个文件都要串起来**。
实际是：`cli` 只调用 `pipeline`，`pipeline` 只调用 `core` 里的几个函数，
`platforms` 只是被读取的数据。**一条主线，三层，没有网状调用。**

目录数量多 ≠ 逻辑复杂。真要改代码，90% 的情况只碰 `core/` 里一个文件；
要加一张新表，只碰 `platforms/` 下新建的一个目录。

---

## 配置从哪来（.env 查找顺序）

程序按以下顺序找 `.env`，找到第一个就用：

1. `dw_ingest/.env`（推荐：从 `.env.example` 复制一份）
2. `pgsql/pgsql_dwh/.env`（同仓库里数据库容器自己的配置，含 `POSTGRES_*`）
3. 命令行 `--env <路径>` 指定的文件（优先级最高，覆盖上面）

变量名两套都认：`PG_PASSWORD` 或 `POSTGRES_PASSWORD` 均可。
都找不到密码时会直接报错并提示怎么做，不会抛出难懂的 `fe_sendauth`。

---

## 命令

```bash
# 列出所有任务
dw-ingest list

# 完整跑一遍（默认昨天）：采集 → 归档 → 入库
dw-ingest run meituan_franchisee_partner_data

# 指定日期 / 区间
dw-ingest run meituan_franchisee_partner_data --date 2026-11-29
dw-ingest run meituan_franchisee_partner_data --start 2026-11-01 --end 2026-11-29

# 只采集下载（归档到 var/raw/<平台>/<表>/）
dw-ingest collect meituan_franchisee_partner_data --date 2026-11-29

# 只导入已有 CSV（改表头/补数时用）
dw-ingest load meituan_franchisee_partner_data --file var/raw/meituan/franchisee_partner_data/xxx.csv

# 定时任务用法：不交互、无头、失败直接退出码非 0
dw-ingest run meituan_franchisee_partner_data --non-interactive --headless
```

首次运行会弹出浏览器，检测到 SSO 登录页会自动填账号，密码/验证码需手动完成，
之后登录态保存在 `var/session/<channel>/`，可无头运行。

---

## 日期区间与自动分段

美团报表**单次最多导出 30 天**，所以跨月补录必须分段。

`run` 和 `collect` 都会**自动切段**，不用你手动拆：

```powershell
# 补录全年：自动切成 12 段，逐段下载并入库
uv run dw-ingest run meituan_franchisee_partner_data --start 2026-01-01 --end 2026-11-30
```

切法是**按 30 天连续切**，不按自然月对齐。原因：31 天的月份若按自然月切，
会变成「30 天 + 1 天」两段，而每段都要完整走一次浏览器导出，那 1 天段纯属浪费。
连续切分让段数最少——全年 334 天只要 12 段，不是 17 段。

| 区间 | 段数 |
|---|---|
| 单日 | 1 |
| 一个月（≤30 天） | 1 |
| 2026-01-01 ~ 2026-11-30 | 12 |
| 2024-01-01 ~ 2026-11-30 | 36 |

分段行为：

- 每段独立归档为 `var/raw/<平台>/<表>/<任务名>_<段起>_<段止>.csv`，互不覆盖；
- 每段独立入库，走 UPSERT，重跑同一区间**不会重复**；
- 某段失败不影响已完成的段，日志会列出失败区间，重跑同一区间即可补齐；
- 全部段失败才返回非 0 退出码。

上限可覆盖（不同报表限制不同）：

```powershell
uv run dw-ingest run meituan_franchisee_partner_data ^
  --start 2026-01-01 --end 2026-11-30 --max-span-days 31
```

任务默认值写在 `task.py` 的 `max_span_days` 字段，当前是 30。

## CSV 是否保留

**保留。** 理由：

- ODS 虽然与源数据同构，但入库过程有类型转换（`NUMERIC`、`DATE`）和空值清洗，
  一旦转换逻辑有 bug，原始 CSV 是唯一能回溯的证据；
- 源文件在文梳虚拟盘里，可能被清理，归档副本在 `var/raw` 才可靠；
- 补数/重跑时不必重新登录抓一遍。

所以 `run` 默认保留归档文件，只有显式 `--no-keep-raw` 才删除。
`var/raw` 已被 `.gitignore` 忽略，不进版本库。

归档目录按 **平台 / 表** 分层，多平台多表不会混在一起：

```
var/raw/
├── meituan/
│   └── franchisee_partner_data/
│       ├── franchisee_partner_data_2026-01-01_2026-01-30.csv
│       └── franchisee_partner_data_2026-01-31_2026-03-01.csv
├── jingdong/
│   └── order_detail/
│       └── order_detail_2026-01-01_2026-01-30.csv
└── shangou/
    └── ...
```

路径由 `Settings.raw_dir_for(平台, 表)` 统一生成，新增平台/表自动落到对应子目录，
不需要手工建目录，也不会覆盖其他表的文件。

---

## 入库规则

- 列映射由 `spec.py` 驱动，按 CSV 中文表头定位，不依赖列顺序；
- 表头与 spec 不一致时直接报错，不做静默猜测（避免错位入库）；
- 冲突键 `UNIQUE (data_date, franchisee, station)`，重复导入走
  `ON CONFLICT DO UPDATE`，同一份文件重跑结果幂等；
- 每次导入写 `meta.load_log`（批次号、行数、状态、错误信息）。

---

## Windows 怎么运行

### 首次准备（只做一次）

```powershell
# 1. 装 uv（如果没有）
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# 2. 进项目目录装依赖（会自动按 .python-version 装 Python 3.14）
cd D:\path\to\dw_ingest
uv sync

# 3. 装浏览器驱动
uv run playwright install chromium

# 4. 建配置：复制 .env.example 为 .env，填数据库密码
copy .env.example .env
notepad .env
```

`.env` 里至少要填：

```ini
PG_HOST=127.0.0.1
PG_PORT=5432
PG_USER=root
PG_PASSWORD=你的密码
PG_DB=ops_dwh
PG_SCHEMA=ods
```

### 日常运行

```powershell
# 列出任务
uv run dw-ingest list

# 采集 + 入库（默认昨天）
uv run dw-ingest run meituan_franchisee_partner_data

# 指定日期
uv run dw-ingest run meituan_franchisee_partner_data --date 2026-11-29

# 只导入已有 CSV（不打开浏览器）
uv run dw-ingest load meituan_franchisee_partner_data --file var\raw\meituan\franchisee_partner_data\xxx.csv
```

> `uv run` 会自动用项目虚拟环境，不用手动 activate。
> 如果已经 `uv sync` 过，也可以直接 `.\.venv\Scripts\dw-ingest.exe list`。

### 首次采集会弹浏览器

第一次跑 `collect` / `run` 时浏览器会打开，跳到美团 SSO 登录页：

1. 程序自动填好账号；
2. 你手动输密码 / 扫验证码；
3. 登录成功后程序继续，登录态存到 `var\session\chrome\`。

**之后**就可以无头运行（不弹窗口），适合定时任务：

```powershell
uv run dw-ingest run meituan_franchisee_partner_data --non-interactive --headless
```

### 定时任务（Windows 任务计划程序）

1. 打开「任务计划程序」→ 创建基本任务；
2. 操作选「启动程序」；
3. 程序填 `D:\path\to\dw_ingest\.venv\Scripts\dw-ingest.exe`；
4. 参数填 `run meituan_franchisee_partner_data --non-interactive --headless`；
5. 「起始于」填 `D:\path\to\dw_ingest`（**这行必须填**，否则找不到 `.env` 和 `var`）。

失败时退出码非 0，日志在 `var\logs\meituan\`。

### Windows 上踩过的坑（代码里已处理）

- 全部路径用 `pathlib.Path`，没有硬编码 `/`；
- 归档用「读字节 + 写文件 + 哈希校验」，绕开文梳虚拟盘对 `CopyFileW` 的拦截；
- 浏览器按 Chrome → Edge → 内置 chromium 回退，不依赖单独下载 chromium；
- 中文文件名在 Windows 下正常（全程 UTF-8 读写）。

---

## 开发

```bash
uv sync                      # 建环境
uv run ruff check src        # lint
uv run python -m dw_ingest list
```

原脚本 `/Users/grety/KXS/ops_kxs/ops_old/meituan/下载py脚本/franchisee_partner_data.py`
保留不动，用于出问题时对照排查。