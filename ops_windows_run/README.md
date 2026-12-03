# Windows 运行指南（ops_windows_run）

本目录存放 **Windows 端运行 dw-ingest 所需的全部脚本与操作手册**。
目标：在 Mac 上开发、在 Windows 上运行，**一份源码、两套运行状态**，改完即生效，无需复制文件。

---

## 目录内容

| 文件 | 用途 |
|---|---|
| `env.ps1` | 注入环境变量，把运行状态全部指向 Windows 本地磁盘 |
| `bootstrap.ps1` | 首次初始化：装 uv → 同步依赖 → 检查浏览器 → 自检 |
| `run.ps1` | 日常运行入口，自动注入环境后透传 `dw-ingest` 参数 |
| `doctor.ps1` | 环境体检：打印实际路径、测试 PG 连接、判断环境隔离 |
| `run_all.ps1` | 多任务串行执行入口，供 Windows 定时任务调用 |

---

## 一、架构说明（先理解这个，再动手）

### 1.1 为什么要分「源码」和「状态」

共享目录（SMB / HGFS）对**文件锁**支持很差，而下面这些东西强依赖文件锁：

- Chrome 的 profile 目录（SQLite + 文件锁）→ 放共享目录会报 `disk I/O error` 或 `profile is in use`
- Python venv → 平台相关，Mac 的 venv 在 Windows 上完全不可用
- `__pycache__` → Mac 与 Windows 字节码格式不同，放一起会互相覆盖

所以采用**分层策略**：

```
源码（唯一副本，共享目录）         运行状态（各平台独立，本地磁盘）
┌────────────────────────┐        ┌──────────────────────────┐
│  Z:\ops_windows_run\   │        │  <状态根>\venv\          │
│  Z:\dw_ingest\         │  ───►  │  <状态根>\var\raw\       │
│                        │        │  <状态根>\var\logs\      │
│                        │        │  <状态根>\var\session\   │
└────────────────────────┘        └──────────────────────────┘
```

### 1.2 环境是怎么区分的

核心机制在 `dw_ingest/src/dw_ingest/core/config.py`：

```python
load_dotenv(env_file, override=False)
```

**`override=False` 意味着：已存在的系统环境变量优先于 `.env` 文件。**

于是同一份代码、同一个 `.env`，靠「有没有注入 `DW_*` 环境变量」来切换运行环境：

| 场景 | `DW_SESSION_DIR` 等 | 状态落在哪 |
|---|---|---|
| Mac 直接跑 | 未设置 | `dw_ingest/var/`（默认值） |
| Windows 跑（已 source `env.ps1`） | 指向状态根 | `<状态根>\var\` |
| Windows 跑（**忘了** source） | 未设置 → 回落默认 | `dw_ingest/var/` ← **危险，浏览器会失败** |

`doctor.ps1` 会主动检测第三种情况并报警。

### 1.3 为什么改完代码不用重新同步

`uv sync` 以 **editable 模式** 安装项目（`_editable_impl_dw_ingest.pth` 指向 `src`），Python 每次 import 都实时读取共享目录里的 `.py` 文件。所以：

- 改 `.py` / `flow.json` / `spec.py` → **立即生效**，不用重装
- 改 `pyproject.toml` 加依赖 → 需要重新 `uv sync`

---

## 二、环境变量清单

全部由 `env.ps1` 自动设置，**无需手动维护**：

| 变量 | 作用 | 代码位置 |
|---|---|---|
| `DW_WIN_HOME` | 状态根目录，默认 `D:\dw-win`（D 盘不存在则 `%USERPROFILE%\dw-win`） | `env.ps1` |
| `UV_PROJECT_ENVIRONMENT` | venv 位置，避免污染共享目录 | uv 官方 |
| `DW_RAW_DIR` | CSV 归档目录 | `config.py` |
| `DW_LOG_DIR` | 日志目录 | `config.py` |
| `DW_SESSION_DIR` | **浏览器登录态（最关键）** | `config.py` |
| `PLAYWRIGHT_BROWSERS_PATH` | chromium 安装位置 | Playwright 官方 |
| `PYTHONPYCACHEPREFIX` | `.pyc` 输出位置，避免共享目录产生 `__pycache__` | CPython 标准 |
| `UV_LINK_MODE` | 设为 `copy`，避免跨盘 hardlink 警告 | uv 官方 |
| `UV_PYTHON_ARCH` | 设为 `x86_64`，在 ARM 机器上走 Windows x64 模拟层（原因见 1.4） | uv 官方 |

以下为**可选**覆盖项，`env.ps1` 不设置，需要时自己 export：

| 变量 | 默认 | 作用 |
|---|---|---|
| `DW_LOGIN_RETRY` | `2` | 登录态失效后「刷新 → 点上次登录账号 → 重跑当前区间」的最大尝试次数 |
| `DW_DOWNLOAD_TIMEOUT` | `180` | 等待下载落盘的秒数 |
| `DW_HEADLESS` | 空 | 设为 `1` 等同加 `--headless` |

### 1.4 为什么 ARM 机器要强制 x64 解释器

`psycopg-binary` **全部版本（含最新 3.3.9）都不提供 `win_arm64` 轮子**，只提供 `win_amd64`。所以在原生 ARM64 解释器上 `uv sync` 必然失败：

```
error: Distribution `psycopg-binary==3.3.9` can't be installed because it doesn't
       have a source distribution or wheel for the current platform
```

Windows on ARM 自带 x64 模拟层（和 Mac 的 Rosetta 2 同理），uv 官方支持强制使用模拟解释器：

```powershell
$env:UV_PYTHON_ARCH = "x86_64"   # uv sync 会用 x64 解释器，同时仍遵守项目的 Python 版本要求
```

这不是「换到 x64 机器」，而是在**当前 ARM 机器上**让 Python 走模拟层。`env.ps1` 已自动设置，无需手动干预。在真正的 x64 Windows 上该值与原生架构一致，无任何副作用，因此脚本无需为迁移做任何修改。

> 其余依赖都无需担心：`playwright`、`greenlet` 的 arm64 与 amd64 轮子都齐全，只有数据库驱动这一个包卡在架构上。

---

## 三、ARM Windows（当前环境）操作 SOP

> 适用：Apple Silicon Mac + Windows ARM 虚拟机 + SMB 共享目录

### 步骤 0：确认网络连通

```powershell
Test-NetConnection 192.168.0.2 -Port 5432
```

必须看到 `TcpTestSucceeded : True`。不通则检查虚拟机网络模式（需 NAT 或桥接）、Mac 防火墙。

### 步骤 1：确认共享路径

`Z:` 映射到 `\\192.168.0.2\ops_kxs`，即：

```
Z:\ops_windows_run\    ← 本目录
Z:\dw_ingest\          ← 项目代码
```

**如果 `Z:` 在当前 PowerShell 会话不可见**（管理员会话常见），改用 UNC 路径：

```powershell
Test-Path "\\192.168.0.2\ops_kxs\ops_windows_run\bootstrap.ps1"
```

### 步骤 2：首次初始化（只做一次）

```powershell
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\bootstrap.ps1"
```

若 `Z:` 盘在你的会话里可见（普通用户会话通常可见，管理员会话常不可见），也可以用 Z 盘：

```powershell
powershell -ExecutionPolicy Bypass -File Z:\ops_windows_run\bootstrap.ps1
```

> 上面的 UNC 写法是**最稳的**，不受会话类型影响，建议优先用。

脚本自动完成四步：装 uv → `uv sync --locked` → 检查浏览器 → 跑 `doctor.ps1`。

首次运行会**自动下载 x64 版本的托管 Python**（约 30MB，因为 ARM 机器要靠模拟层装 `psycopg-binary`，见 1.4）。看到类似输出属正常：

```
Using CPython 3.14.x interpreter at ...\uv\python\cpython-3.14.x-windows-x86_64-none
Creating virtual environment at: C:\Users\<你>\dw-win\venv
```

> 如果你之前用原生 arm64 解释器建过 venv，`bootstrap.ps1` 会检测到架构不符并自动删除重建，无需手工清理。

> 若报「禁止运行脚本」，先执行一次：
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force
> ```

### 步骤 3：核对自检输出

期望看到：

```
source  = \\192.168.0.2\ops_kxs\dw_ingest          ← 源码在共享目录（正常）
raw     = C:\Users\<你>\dw-win\var\raw            ← 状态在本地盘（关键）
log     = C:\Users\<你>\dw-win\var\logs
session = C:\Users\<你>\dw-win\var\session
db      = 192.168.0.2 5432 root ops_dwh
PG 连接+认证 OK
表存在  = True

== 环境归属判断 ==
OK：session 在 C:\Users\<你>\dw-win\var\session，已与源码 ... 隔离。
```

> 路径是 `D:\dw-win` 还是 `C:\Users\<你>\dw-win` 取决于这台机器有没有 D 盘：`env.ps1` 优先用 `D:\dw-win`，没有 D 盘就自动回退到用户目录。**两者都正常，不要手工去建 D 盘。**

**任何一项不符，不要继续往下跑。** 对照第七节排查。

### 步骤 4：初始化数据库（新环境必做）

`dw-ingest load` 不会自动建表，表不存在会直接报错。在**能连到 PG 的机器**上执行：

```powershell
psql -h 192.168.0.2 -p 5432 -U root -d ops_dwh -f "\\192.168.0.2\ops_kxs\pgsql\sql\common\schema_init.sql"
psql -h 192.168.0.2 -p 5432 -U root -d ops_dwh -f "\\192.168.0.2\ops_kxs\pgsql\sql\ods\meituan\data_table\ods_franchisee_partner_data.sql"
```

> **警告**：`schema_init.sql` 开头有 `DROP TABLE IF EXISTS meta.column_map / meta.load_log`。
> 新环境无影响；**已有数据的环境会清空这两张表**，生产环境执行前务必确认。

没有 psql 客户端的话，用 DBeaver / Navicat 连上去执行这两个文件也一样。

### 步骤 5：分步冒烟测试（**不要直接 `run`**）

按顺序跑，把三个独立故障域拆开验证：

```powershell
# ① 任务能读到吗（不碰浏览器、不碰数据库）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" list

# ② 采集+下载能跑通吗（不碰数据库）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" collect meituan_franchisee_partner_data --date 2026-11-29

# ③ 入库能跑通吗（不碰浏览器，复用上一步的 CSV）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" load meituan_franchisee_partner_data --file "%USERPROFILE%\dw-win\var\raw\meituan\franchisee_partner_data\meituan_franchisee_partner_data_2026-11-29_2026-11-29.csv"

# ④ 全链路
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" run meituan_franchisee_partner_data --date 2026-11-29
```

第 ② 步首次会弹浏览器：程序自动填账号，**你手动输密码/验证码**（最长等 600 秒）。登录态存到状态根下的 `var\session\`（本机为 `C:\Users\snl10\dw-win\var\session\`），之后可无头运行：

```powershell
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" run meituan_franchisee_partner_data --non-interactive --headless
```

### 步骤 6：日常开发闭环

```powershell
# Mac 上改代码，保存
# Windows 上直接跑，无需复制、无需 sync
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" collect meituan_franchisee_partner_data --date 2026-11-30
```

---

## 四、x64 Windows 迁移说明

### 4.1 结论：**几乎不麻烦，脚本无需修改**

x64 Windows 比 ARM Windows **更简单**，因为：

| 项目 | ARM Windows（当前） | x64 Windows |
|---|---|---|
| 依赖安装 | 有 arm64 wheel，可用 | 有 amd64 wheel，**更成熟** |
| 容器/WSL2 | ❌ 不支持（无嵌套虚拟化） | ✅ 完全支持 |
| QEMU 转译 | 需要（若跑 amd64 镜像） | 不需要，原生 |
| 本目录脚本 | 可用 | **原样可用，零改动** |

**`ops_windows_run` 里四个脚本都不需要改**，因为它们不涉及任何架构相关逻辑，只做路径重定向和命令透传。

### 4.2 唯一的决策点：数据库放哪

到 x64 Windows 后，你有两个选择：

**方案 A：数据库仍在 Mac（和现在一样）**

零改动。`.env` 保持 `PG_HOST=192.168.0.2`，Windows 通过局域网连过来。

**方案 B：数据库也搬到 Windows**

这是 x64 才解锁的能力。步骤：

1. 在 Windows 装 Docker Desktop（x64 原生，无需 WSL2 也可用 Hyper-V 后端）
2. 用仓库里的 compose 启动：

```powershell
cd D:\ops_kxs\pgsql\pgsql_dwh
# 先创建 .env（参考 .env.example），填 POSTGRES_PASSWORD
docker compose up -d
```

3. 修改 `dw_ingest\.env`：

```ini
PG_HOST=127.0.0.1        # 数据库和采集同机，用本机地址
```

4. 可选：把 `docker-compose.yml` 里的 `platform: linux/amd64` **删掉**。该行是为 ARM Mac 强制 amd64 镜像准备的，x64 宿主上留着也无害，但删掉更清晰。

> **注意**：`platform: linux/amd64` 在 ARM 宿主上靠 QEMU 转译（慢 1.5~2 倍），在 x64 宿主上是原生。所以 x64 上性能会明显更好。

### 4.3 共享目录方式的差异

| 场景 | Mac→Windows 共享 | 说明 |
|---|---|---|
| Mac 仍作为开发机 | 保持 SMB 共享 | 脚本零改动 |
| Windows 变成独立机器 | 建议 `git clone` 整仓 | 见 4.4 |

### 4.4 如果 Windows 是独立机器（不再连 Mac 共享）

```powershell
# 1. 克隆整个 monorepo（不是只克隆 dw_ingest）
git clone <仓库地址> D:\ops_kxs
cd D:\ops_kxs

# 2. 复制 .env（它被 .gitignore 排除，不随 clone 走）
copy dw_ingest\.env.example dw_ingest\.env
notepad dw_ingest\.env

# 3. 跑初始化
powershell -ExecutionPolicy Bypass -File D:\ops_kxs\ops_windows_run\bootstrap.ps1
```

此时源码在本地盘，**`env.ps1` 的隔离机制仍然有效但不再必需**——状态和源码同盘，不会有文件锁问题。不过保留它没坏处，`doctor.ps1` 会显示 `source` 和 `session` 都在 `D:\`，属于正常。

---

## 五、命令速查

```powershell
# 首次初始化
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\bootstrap.ps1"

# 体检
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\doctor.ps1"

# 列出任务
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" list

# 只采集（弹浏览器）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" collect meituan_franchisee_partner_data --date 2026-11-29

# 只入库
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" load meituan_franchisee_partner_data --file "<csv路径>"

# 全链路
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" run meituan_franchisee_partner_data --date 2026-11-29

# 全链路（无头，需已有登录态）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" run meituan_franchisee_partner_data --non-interactive --headless

# 区间采集（超过 30 天自动分段）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run.ps1" collect meituan_franchisee_partner_data --start 2026-11-01 --end 2026-11-30
```

### 多任务批量执行（定时任务用这个）

`run_all.ps1` 会串行跑完所有已注册任务，**某个任务失败不影响后续任务**，最后汇总失败清单并以非零退出码结束，便于定时任务监控。

```powershell
# 全部任务，采集昨天（有头，首次或登录态不稳时用）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run_all.ps1"

# 全部任务，无头 + 失败不等人（日常定时任务）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run_all.ps1" --headless --non-interactive

# 只跑指定几个任务（逗号分隔）
powershell -ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run_all.ps1" --tasks meituan_franchisee_partner_data,meituan_xxx
```

任务清单**自动取自 `dw-ingest list`**，以后新增表只要在平台模块里注册，本脚本与定时任务都无需改动。

### 配置 Windows 定时任务

「任务计划程序」里新建任务，操作填：

| 项 | 值 |
|---|---|
| 程序 | `powershell.exe` |
| 参数 | `-ExecutionPolicy Bypass -File "\\192.168.0.2\ops_kxs\ops_windows_run\run_all.ps1" --headless --non-interactive` |
| 起始于 | `C:\Windows\System32` |

建议时间：每天早上 8:00 跑昨天数据。勾选「不管用户是否登录都要运行」时注意：**无头模式必须已有有效登录态**，登录态过期会导致该次任务失败，需人工跑一次有头 `collect` 刷新。

### 常用参数

| 参数 | 说明 |
|---|---|
| `--date` | 采集日期，默认昨天 |
| `--start` / `--end` | 区间，优先于 `--date` |
| `--headless` | 无头模式，需已有登录态 |
| `--non-interactive` | 失败不等待人工介入，适合定时任务 |
| `--ignore-date-check` | 日期校验失败也继续（导出区间可能不对，仅排查用） |
| `--max-span-days` | 单次导出最大天数，超过自动分段 |
| `--env` | 指定 `.env` 路径 |

---

## 六、产物位置

| 类型 | 路径 |
|---|---|
| 原始 CSV | `<状态根>\var\raw\<平台>\<表>\` |
| 日志 | `<状态根>\var\logs\<平台>\` |
| 浏览器登录态 | `<状态根>\var\session\` |
| venv | `<状态根>\venv\` |

`<状态根>` = `D:\dw-win`（有 D 盘时）或 `%USERPROFILE%\dw-win`（无 D 盘时），由 `env.ps1` 自动决定。

排查问题时**先看最新的日志文件**。

---

## 七、故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `-File 参数不存在` / 找不到脚本 | `Z:` 对当前 PowerShell 会话不可见（管理员会话常见） | 改用 UNC 路径 `\\192.168.0.2\ops_kxs\ops_windows_run\...` |
| 中文输出乱码 | PowerShell 5.1 按 GBK 读 UTF-8 | 脚本已加 UTF-8 BOM，若仍乱码检查是否被编辑器改回无 BOM |
| `禁止运行脚本` | 执行策略限制 | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force` |
| `profile appears to be in use` / 浏览器启动失败 | `DW_SESSION_DIR` 没生效，profile 落在共享目录 | 跑 `doctor.ps1` 确认 session 落在状态根（`D:\dw-win` 或 `%USERPROFILE%\dw-win`）；检查是否 source 了 `env.ps1` |
| `uv sync` 报 I/O 或锁错误 | SMB 不支持文件锁 | 用 `uv sync --locked`（`bootstrap.ps1` 已内置） |
| `psycopg-binary ... doesn't have a wheel for the current platform` | 原生 ARM64 解释器缺 `win_arm64` 轮子 | 确认 `env.ps1` 里 `UV_PYTHON_ARCH=x86_64` 已生效；旧 venv 架构不符时删掉状态根下的 `venv` 重跑 `bootstrap.ps1`（脚本会自动检测并重建） |
| `chrome=False msedge=False` 但机器上明明装了 Edge | Edge/Chrome 不在 PATH，`Get-Command` 查不到 | 新版 `bootstrap.ps1` 已改为按安装路径探测；若仍误判，手动 `uv run playwright install chromium` |
| 改了代码但 Windows 没生效 | 项目不是 editable 装法 | 删除状态根下的 `venv` 后重跑 `bootstrap.ps1` |
| `数据库密码为空` | Windows 读到的 `.env` 不是目标文件 | 确认 `Z:\dw_ingest\.env` 存在且 `PG_PASSWORD` 非空 |
| `fe_sendauth: no password supplied` | 同上 | 同上 |
| 连接超时 / 拒绝连接 | 网络不通或 PG 不允许远程 | `Test-NetConnection 192.168.0.2 -Port 5432`；检查 `pg_hba.conf` |
| `表 ods.xxx 不存在` | DDL 没执行 | 执行第三节步骤 4 |
| `CSV 表头与表定义不匹配` | 美团页面改版，导出列变化 | 对比 `dw_ingest/src/dw_ingest/platforms/meituan/tables/franchisee_partner_data/spec.py` 的 `COLUMNS` |
| 卡在「等待登录完成」 | 未输密码/验证码，或 SSO 页 URL 关键字变了 | 检查 `dw_ingest/src/dw_ingest/core/browser.py` 的 `LOGIN_KEYWORDS` |
| 有头模式跑到一半跳回登录页 | 登录态过期 | 不用干预：程序自动刷新页面 → 点上次登录账号 → 重跑当前区间（次数由 `DW_LOGIN_RETRY` 控制，默认 2） |
| 无头模式报「无头模式下遇到登录页且无法自动登录」 | 登录态过期，且账号卡片点不进去（要密码/验证码） | 先跑一次有头 `collect` 手动登录刷新 `var\session\`，再恢复定时任务 |
| 无头模式明明已登录成功却仍报「无法自动登录」 | 登录成功是新开标签页、原登录页留在后台 | 已修复：`_login_done` 会认「等待期间新开的报表页」；仍报错就确认 Windows 侧跑的是最新代码 |
| 业务报错却被当成登录失效、白重试几轮 | 持久化 profile 里残留了一个后台登录页标签 | 已修复：`login_failure_page` 按「登录页是否变多 / 报表页是否消失」判断，残留登录页不再触发重试 |

---

## 八、注意事项

1. **不要直接跑 `run`**。先 `list` → `collect` → `load`，三个故障域分开验证。
2. **不要拷贝 `.venv`**。Mac 的 venv 是 arm64 + macOS 产物，Windows 必须重新 `uv sync`。
3. **不要删 Mac 上的 `.venv`**。Windows 用 `UV_PROJECT_ENVIRONMENT` 指向独立位置，两边互不干扰。
4. **`.env` 不进版本库**（`.gitignore` 已排除）。换机器需手动复制并填密码。
5. **`ops_old/` 与本项目无关**，364MB 历史产物，含明文密码和浏览器 cookie，不入库。
6. **登录态等同凭据**。状态根下的 `var\session\` 里是真实 cookie，不要外传或提交。
