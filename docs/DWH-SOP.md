# 美团骑手运营报表 · 数仓分层与建模 SOP

> 适用场景：美团商家/配送后台导出的百列宽表 Excel → 清洗入库 → 运营看板（FastAPI 查询）
> 数据库：PostgreSQL 18.7（见 `pgsql/docker-compose.yml`）
> 版本：v1.0 / 2026-11-27

---

## 0. 先回答你的四个问题（结论先行）

| 你的问题 | 结论 |
|---|---|
| ODS 表字段直接用中文吗？ | **不要**。ODS 用 `jsonb` 原样兜底 + 少量英文关键列，中文只作为 jsonb 的 key 存在，不污染标识符 |
| DWD 只拉日常报表要用的字段吗？ | **是**。DWD 按主题域拆分，每张表只保留该主题需要的列（通常 10~20 列），不是 120 列全搬 |
| 还是把整表翻译成英文、每天全量同步？ | **不是**。"整表翻译"是错误思路。DWD 是**建模**（拆主题、定粒度、加主键），不是"逐列改名" |
| 还是都用中文？ | **表名/列名一律英文**，中文只出现在 `COMMENT ON COLUMN`、元数据映射表、前端展示层 |
| 运营看板分几层？ | **ODS → DWD → DWS → ADS → View**。起步阶段 `DWS` 可以跳过，先做 ODS/DWD/ADS 三层 |
| FastAPI 直接查报表视图？ | **是**，但只查 `ads` schema 下的视图/物化视图，**绝不**直连 ODS/DWD |

---

## 1. 分层设计

### 1.1 标准五层（大厂通用）

```
┌─────────────────────────────────────────────────────────────┐
│  Excel / CSV（美团后台导出，中文表头，百列宽表）              │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  ODS（贴源层 / Operational Data Store）                      │
│  · 原样落地，不翻译、不改语义                                 │
│  · 只做：类型转换、加元数据列（批次/日期/行号）、分区          │
│  · 作用：可重跑、可溯源、上游变更不影响下游                   │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  DWD（明细层 / Data Warehouse Detail）                       │
│  · 清洗（去空格、统一单位、空值规范）                         │
│  · 按主题域拆分宽表（骑手/运力/时效/质量/结算/考核）           │
│  · 统一英文命名、加主键唯一键、建索引                         │
│  · 粒度：一行 = 一个骑手 × 一天（或业务定义的最小单元）        │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  DWS（汇总层 / Data Warehouse Summary）                      │
│  · 按维度预聚合：站点日汇总、区域周汇总、骑手月汇总            │
│  · 作用：避免看板每次都从明细重算                             │
│  · 起步阶段可跳过，用 ADS 里的物化视图代替                    │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  ADS（应用层 / Application Data Service）                    │
│  · 面向具体看板页面的宽表，字段名可以"为展示优化"              │
│  · 一行 = 一个看板需要的完整数据                              │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  View（视图层）                                              │
│  · 在 ADS 之上建 view / materialized view                     │
│  · FastAPI 只读这一层                                        │
│  · 字段别名、格式化（百分比、金额单位）在这一层做              │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
                    FastAPI / 前端看板
```

### 1.2 你现在的起步建议：三层就够

团队小、数据源单一、看板不复杂时，**不要一开始就上五层**，会陷入"为了分层而分层"的空转。

```
ODS（jsonb 兜底）
  ↓
DWD（按主题拆分，5~6 张表）
  ↓
ADS（看板宽表，1~2 张）
  ↓
View / 物化视图
  ↓
FastAPI
```

**什么时候才需要加 DWS？** 当你发现同一个指标（比如"站点日均单量"）在 3 个以上看板页面被重复计算、且每次计算要扫百万行明细时，才把它固化成 DWS 汇总表。

### 1.3 PostgreSQL 用 schema 隔离各层

```sql
CREATE SCHEMA IF NOT EXISTS ods;   -- 贴源层
CREATE SCHEMA IF NOT EXISTS dwd;   -- 明细层
CREATE SCHEMA IF NOT EXISTS dws;   -- 汇总层（起步可空着）
CREATE SCHEMA IF NOT EXISTS ads;   -- 应用层
CREATE SCHEMA IF NOT EXISTS meta;  -- 元数据：字段映射、批次日志、数据质量
```

好处：
- 权限好管：FastAPI 账号只授 `ads` 的 `SELECT`，连 `dwd` 都看不到
- 备份好管：`pg_dump -n ods` 可以单独备份某一层
- 定位好管：看表名就知道在哪一层

---

## 2. 命名规范

### 2.1 表命名

统一 `层前缀_主题_粒度_后缀`：

| 层 | 前缀 | 示例 |
|---|---|---|
| ODS | `ods_` | `ods_meituan_rider_raw` |
| DWD | `dwd_` | `dwd_rider_daily` / `dwd_rider_perf_daily` |
| DWS | `dws_` | `dws_station_daily` / `dws_region_month` |
| ADS | `ads_` | `ads_rider_ops_board` |
| 视图 | `v_` | `v_rider_ops_board` |
| 物化视图 | `mv_` | `mv_station_summary` |
| 临时/中间 | `tmp_` | `tmp_rider_import_staging` |

### 2.2 列命名

- **全小写 + 下划线**（snake_case）：`rider_id`、`order_cnt`、`ontime_rate`
- **禁止中文、禁止空格、禁止大小写混用**
- 布尔列用 `is_` / `has_` 前缀：`is_active`、`has_complaint`
- 数量列后缀 `_cnt`，比率列后缀 `_rate`，金额列后缀 `_amt`，时长列后缀 `_sec` / `_min`
- 日期列统一 `_date`（`date` 类型）或 `_at`（`timestamptz` 类型）

### 2.3 中文怎么保留？用 COMMENT

中文**不进标识符**，但**一定要进注释**。这是最关键的折中方案：

```sql
CREATE TABLE dwd.rider_daily (
  rider_id      text    NOT NULL,
  stat_date     date    NOT NULL,
  order_cnt     int,
  ontime_rate   numeric(5,4)
);

COMMENT ON TABLE  dwd.rider_daily              IS '骑手日粒度绩效明细';
COMMENT ON COLUMN dwd.rider_daily.rider_id     IS '骑手ID（美团众包唯一标识）';
COMMENT ON COLUMN dwd.rider_daily.stat_date    IS '统计日期';
COMMENT ON COLUMN dwd.rider_daily.order_cnt    IS '当日完成订单数';
COMMENT ON COLUMN dwd.rider_daily.ontime_rate  IS '准时率（0~1）';
```

**效果**：Navicat / DBeaver 里鼠标悬停或看表结构，直接显示中文说明；同时 SQL 里全是英文，代码可读、可审查、可进 git。

### 2.4 为什么坚决不用中文标识符

PG 技术上支持 `CREATE TABLE t ("骑手姓名" text)`，但代价很大：

| 问题 | 说明 |
|---|---|
| 必须永远加双引号 | `select "骑手姓名"`，漏一个引号就报错 |
| 全角/半角陷阱 | 中文输入法的空格、括号、冒号混进列名，肉眼极难发现 |
| 驱动/ORM 兼容 | FastAPI + SQLAlchemy / asyncpg 映射中文列名需要额外配置，容易踩坑 |
| 编码问题 | Excel 导出常见 GBK/UTF-8-BOM 混杂，入库时列名可能变乱码 |
| git diff 不可读 | 中文列名变更在 diff 里看不出差异（尤其长列名） |
| 大小写敏感 | 中文虽无大小写，但混入英文后（如 `骑手ID`）会触发 PG 的标识符折叠规则 |

**唯一例外**：`ads` 层如果确实要"零成本直接展示"，可以建中文别名视图（见 §6.3），但底层表仍用英文。

---

## 3. ODS 层规范

### 3.1 百列宽表怎么落？两种方案

**方案 A：宽表平铺（不推荐作为起步）**

```sql
CREATE TABLE ods.meituan_rider_raw (
  col_001 text, col_002 text, ... col_120 text,
  _batch_id  text,
  _stat_date date,
  _row_no    int,
  _loaded_at timestamptz DEFAULT now()
);
```
问题：120 列全建成 text 列，字段含义全靠一张外部映射表；美团下次改表头顺序，整表错位。

**方案 B：jsonb 兜底 + 关键列提取（推荐）**

```sql
CREATE TABLE ods.meituan_rider_raw (
  id          bigserial PRIMARY KEY,
  _batch_id   text        NOT NULL,
  _stat_date  date        NOT NULL,
  _src_file   text,
  _row_no     int,
  _loaded_at  timestamptz NOT NULL DEFAULT now(),
  raw         jsonb       NOT NULL
) PARTITION BY RANGE (_stat_date);
```

导入时把整行原样塞进 `raw`，中文表头直接成为 jsonb 的 key：

```json
{
  "统计日期": "2026-11-26",
  "骑手姓名": "张三",
  "所属站点": "望京站",
  "完成订单量": 42,
  "准时率": "98.5%",
  "超时单量": 1,
  ...
}
```

好处：
- **零信息损失**：120 列全在，将来发现需要某列时不用重新导入
- **表头顺序无关**：jsonb 按 key 取值，美团调列序不影响
- **新增列自动兼容**：多出来的列自动进 jsonb，不会导入失败
- **中文天然隔离**：中文只在 jsonb 的 key 里，标识符全是英文

代价：jsonb 查询比普通列慢。但 **ODS 极少被查询**，只有重跑和溯源时才用，完全可接受。

### 3.2 关键列要提取出来

即使走方案 B，也要把 3~5 个关键字段**提成真实列**，否则分区、检索、去重会很痛苦：

```sql
-- 在 jsonb 里提取，作为生成列（PG12+）
_rid  text GENERATED ALWAYS AS (raw->>'骑手ID') STORED,
_sid  text GENERATED ALWAYS AS (raw->>'所属站点ID') STORED
```

### 3.3 分区表（按日期）

日报数据天然按天追加，分区能带来三个好处：查询只扫相关分区、按天删除极快（`DROP PARTITION` 而非 `DELETE`）、单分区可独立 VACUUM。

```sql
CREATE TABLE ods.meituan_rider_raw (
  id         bigserial,
  _batch_id  text NOT NULL,
  _stat_date date NOT NULL,
  _src_file  text,
  _row_no    int,
  _loaded_at timestamptz NOT NULL DEFAULT now(),
  raw        jsonb NOT NULL,
  PRIMARY KEY (id, _stat_date)
) PARTITION BY RANGE (_stat_date);

-- 每月建一个分区
CREATE TABLE ods.meituan_rider_raw_2026_11
  PARTITION OF ods.meituan_rider_raw
  FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');

CREATE TABLE ods.meituan_rider_raw_2026_12
  PARTITION OF ods.meituan_rider_raw
  FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
```

分区命名统一 `_YYYY_MM`。每月初自动建下月分区（可用 `pg_partman` 扩展，或写个 cron）。

### 3.4 元数据表：字段映射（必建）

这是百列宽表的"翻译字典"，也是你 ODS 里唯一的"中文仓库"：

```sql
CREATE TABLE meta.column_map (
  table_name    text NOT NULL,
  src_header    text NOT NULL,      -- Excel 原始中文表头
  col_name_en   text NOT NULL,      -- DWD 里的英文列名
  data_type     text,               -- 目标类型
  unit          text,               -- 单位：单/元/秒/%
  transform     text,               -- 清洗规则：trim / pct2rate / wan2num
  is_required   bool DEFAULT false,
  remark        text,
  first_seen    date NOT NULL DEFAULT current_date,
  PRIMARY KEY (table_name, src_header)
);

COMMENT ON TABLE meta.column_map IS 'Excel中文表头 → 英文列名 映射字典';
```

每次导入前先读 Excel 表头，与这张表比对：
- 表里有、Excel 里没有 → 告警（上游删列）
- Excel 里有、表里没有 → 告警（上游加列，需人工补映射）
- 都在 → 正常

这一步是**防止"某天美团悄悄改了一个列名，你的看板悄悄算错数"**的关键防线。

### 3.5 批次日志

```sql
CREATE TABLE meta.load_log (
  batch_id    text PRIMARY KEY,
  table_name  text NOT NULL,
  stat_date   date,
  src_file    text,
  row_cnt     int,
  status      text,          -- running / success / failed
  err_msg     text,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
```

有了批次日志，才能回答"昨天那批数据到底有没有跑成功"。

---

## 4. DWD 层规范

### 4.1 核心原则：拆主题，不搬整表

**你问的"是不是只拉日常报表要用的字段"——是的，而且必须这样。**

一张 120 列的"骑手日报"Excel，实际是**多个业务主题被硬塞进一张表**。DWD 的职责就是把它拆开：

| 主题域 | 典型字段 | DWD 表 |
|---|---|---|
| 骑手基础 | 骑手ID、姓名、站点、入职日、等级、在职状态 | `dwd_rider_base`（缓慢变化维）|
| 运力/接单 | 完成单量、接单量、取消量、在线时长、活跃天数 | `dwd_rider_capacity_daily` |
| 时效 | 准时率、超时单量、平均配送时长、平均接单时长 | `dwd_rider_ontime_daily` |
| 质量 | 差评数、投诉数、违规扣分、异常单量 | `dwd_rider_quality_daily` |
| 结算 | 配送费、补贴、奖励、罚款、总收入 | `dwd_rider_income_daily` |
| 考核 | 等级、评分、排名、达标状态 | `dwd_rider_assess_daily` |

**120 列里真正被看板用到的可能只有 30~40 列**，剩下 80 列留在 ODS 的 jsonb 里，将来需要时再补建 DWD 表。这就是 ODS 兜底的价值。

### 4.2 为什么要拆而不是"整表翻译成英文"

| 整表翻译（错误做法） | 按主题拆分（正确做法） |
|---|---|
| 120 列原样搬到 DWD，只改列名 | 每张表 10~20 列，语义单一 |
| 表名无法体现业务含义 | 表名即主题，一眼看懂 |
| 一次查询要扫 120 列（PG 按行存，宽表 IO 放大） | 只扫需要的列，IO 少一个量级 |
| 不同主题的更新频率被迫绑定 | 结算 T+1、运力准实时，各自独立调度 |
| 加一个新指标就要改主表结构 | 新增一个主题 = 新建一张表，不动老表 |
| 无法做粒度差异（基础信息是"骑手维"，绩效是"骑手×日"） | 维表、事实表粒度天然分离 |

**关键区别**：DWD 不是"ODS 的英文版"，而是**重新建模**。

### 4.3 清洗规则（DWD 必做，ODS 不做）

| 问题 | 处理 |
|---|---|
| `"1,234"` | 去逗号 → `1234` |
| `"98.5%"` | 去 % → `0.985`（统一存 0~1 的 rate）|
| `"1.2万"` | 换算 → `12000` |
| `"-"` / `"无"` / `"N/A"` | → `NULL` |
| 前后空格、全角空格 | `trim()` + 正则替换 `\u3000` |
| 日期 `"2024/1/5"` / `"45292"` | 统一转 `date` |
| 合并单元格导致的空行 | 按主键剔除 |
| 重复行 | `DISTINCT` 或按业务规则去重 |

PG 里的写法示例：

```sql
-- 百分比 → rate
(regexp_replace(raw->>'准时率', '%', '')::numeric) / 100 AS ontime_rate
-- 带千分位的数字
(regexp_replace(raw->>'完成订单量', ',', ''))::int AS order_cnt
-- 空值规范
NULLIF(trim(raw->>'超时单量'), '-')::int AS timeout_cnt
```

### 4.4 DWD 表模板

```sql
CREATE TABLE dwd.rider_capacity_daily (
  rider_id      text NOT NULL,
  stat_date     date NOT NULL,
  station_id    text,
  online_min    int,
  accept_cnt    int,
  finish_cnt    int,
  cancel_cnt    int,
  active_flag   bool,
  _batch_id     text,
  _updated_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (rider_id, stat_date)
);

COMMENT ON TABLE  dwd.rider_capacity_daily IS '骑手日粒度运力明细';
COMMENT ON COLUMN dwd.rider_capacity_daily.rider_id   IS '骑手ID';
COMMENT ON COLUMN dwd.rider_capacity_daily.online_min IS '在线时长（分钟）';
COMMENT ON COLUMN dwd.rider_capacity_daily.finish_cnt IS '完成单量';

CREATE INDEX ON dwd.rider_capacity_daily (stat_date);
CREATE INDEX ON dwd.rider_capacity_daily (station_id, stat_date);
```

要点：
- **必须有主键**（`rider_id + stat_date`），这是幂等重跑的基础
- 主键天然建了唯一索引，`ON CONFLICT` 才有依据
- 常用查询路径建二级索引（`stat_date`、`station_id + stat_date`）
- 保留 `_batch_id` 便于追溯"这行数据来自哪一批"

### 4.5 维表（骑手基础信息）用缓慢变化维

骑手会换站点、升级等级、离职又返聘。基础信息表不要每天全量覆盖，用**拉链**或**快照+有效区间**：

```sql
-- 方案一：有效区间（推荐，查询简单）
CREATE TABLE dwd.rider_base (
  rider_id     text NOT NULL,
  name         text,
  station_id   text,
  rider_level  text,
  hire_date    date,
  leave_date   date,
  valid_from   date NOT NULL,
  valid_to     date,                    -- NULL = 当前有效
  PRIMARY KEY (rider_id, valid_from)
);
```

查"某天某骑手在哪个站点"：
```sql
SELECT rider_id, station_id
FROM dwd.rider_base
WHERE valid_from <= '2026-11-26'
  AND (valid_to IS NULL OR valid_to > '2026-11-26');
```

报表里如果不需要"历史归属"，直接用每天的全量快照更省事（`dwd_rider_base_daily`，主键 `rider_id + stat_date`）。**起步阶段建议先用快照**，简单可靠，等真需要追溯历史归属再上拉链。

---

## 5. 每日增量更新与幂等

### 5.1 核心原则：同一天重跑必须得到同样结果

这是数仓最容易翻车的地方。**绝对不能用"简单 append"**，否则重跑一次数据就翻倍。

### 5.2 三种幂等模式

**模式 A：先删后插（最简单，推荐起步）**

```sql
BEGIN;
DELETE FROM dwd.rider_capacity_daily WHERE stat_date = '2026-11-26';
INSERT INTO dwd.rider_capacity_daily
SELECT ... FROM ods.meituan_rider_raw
WHERE _stat_date = '2026-11-26'
  AND _batch_id = 'B20261126_01';
COMMIT;
```

**模式 B：UPSERT（`ON CONFLICT`，适合增量修正）**

```sql
INSERT INTO dwd.rider_capacity_daily (rider_id, stat_date, ...)
SELECT ...
ON CONFLICT (rider_id, stat_date) DO UPDATE SET
  online_min = EXCLUDED.online_min,
  finish_cnt = EXCLUDED.finish_cnt,
  _updated_at = now();
```

**模式 C：分区级替换（大表最快）**

```sql
-- 用独立 staging 表算好，再 ATTACH 成新分区（PG 里用分区交换）
```

**起步选 A**，因为逻辑最直白、出错最容易发现。等表大到 `DELETE` 变慢（几十万行以上）再换 B。

### 5.3 调度顺序（每天固定跑）

```
1. 上传 Excel/CSV → tmp_rider_import_staging
2. 表头校验（比对 meta.column_map）  ← 失败则中止并告警
3. 写入 ods.meituan_rider_raw（记 batch_id）
4. 更新 dwd.rider_base_daily（快照）
5. 更新 dwd.rider_capacity_daily / ontime / quality / income / assess
6. REFRESH MATERIALIZED VIEW ads / view
7. 数据质量校验（行数环比、关键字段空值率、汇总值对账）
8. 写 meta.load_log（status=success）
```

### 5.4 数据质量校验（必做，至少 3 条）

```sql
-- 1. 行数环比：今天 vs 昨天，波动超过 30% 告警
-- 2. 主键唯一性
SELECT count(*) FROM (
  SELECT rider_id, stat_date FROM dwd.rider_capacity_daily
  GROUP BY 1,2 HAVING count(*) > 1
) t;
-- 3. 关键指标对账：DWD 汇总值 vs ODS 原始值
SELECT sum(order_cnt) FROM dwd.rider_capacity_daily WHERE stat_date = '2026-11-26';
```

---

## 6. ADS 层 + View + FastAPI

### 6.1 ADS 表设计

ADS 面向**具体看板页面**，可以适度冗余（为了查询快，接受数据重复）。

```sql
CREATE TABLE ads.rider_ops_board (
  stat_date      date NOT NULL,
  station_id     text,
  station_name   text,
  rider_cnt      int,
  finish_cnt     int,
  ontime_rate    numeric(5,4),
  avg_deliver_min numeric(10,2),
  complaint_cnt  int,
  income_amt     numeric(14,2),
  PRIMARY KEY (stat_date, station_id)
);
```

### 6.2 视图 vs 物化视图

| | 普通 view | 物化视图 |
|---|---|---|
| 是否存数据 | 否，每次查询重算 | 是，存结果 |
| 查询速度 | 取决于底层表 | 快（直接读结果）|
| 数据新鲜度 | 实时 | 需手动 `REFRESH` |
| 适用 | 简单 join、数据量小 | 复杂聚合、看板高频访问 |

**你的场景建议：看板主查询用物化视图，细节下钻用普通视图。**

```sql
CREATE MATERIALIZED VIEW ads.mv_rider_board AS
SELECT ... FROM dwd.rider_capacity_daily c
JOIN dwd.rider_ontime_daily o USING (rider_id, stat_date)
JOIN dwd.rider_base_daily b USING (rider_id, stat_date)
GROUP BY stat_date, station_id;

-- 必须有唯一索引才能 CONCURRENTLY 刷新（不锁读）
CREATE UNIQUE INDEX ON ads.mv_rider_board (stat_date, station_id);

-- 定时刷新（在 ETL 最后一步）
REFRESH MATERIALIZED VIEW CONCURRENTLY ads.mv_rider_board;
```

`CONCURRENTLY` 的关键价值：**刷新时看板不会白屏**。不加的话刷新期间整张视图被锁，前端查询会卡住。

### 6.3 中文展示名在哪做

前端要中文列名，但不要在数据库标识符里用中文。三个层次解决：

1. **视图里做英文别名**（推荐）：
```sql
CREATE VIEW ads.v_rider_board_cn AS
SELECT
  stat_date      AS "统计日期",
  station_name   AS "站点名称",
  rider_cnt      AS "骑手数",
  ontime_rate    AS "准时率"
FROM ads.rider_ops_board;
```
中文只存在于这个"展示视图"的列别名里，底层表全英文。

2. **FastAPI 层做字段映射**（最灵活）：
```python
FIELD_LABELS = {
    "stat_date": "统计日期",
    "station_name": "站点名称",
    "rider_cnt": "骑手数",
    "ontime_rate": "准时率",
}
```
接口返回英文 key + 中文 label，前端自己渲染。这样数据库和 API 都干净，只有展示层有中文。

3. **前端配置字典**（最彻底）：中文完全不进后端。

**推荐 1 + 2 组合**：视图别名方便人工排查，API 映射方便前端。

### 6.4 权限隔离（生产必备）

```sql
-- 建只读账号
CREATE ROLE bi_reader LOGIN PASSWORD 'xxx';

-- 只授 ads 的查询权限，连 dwd 都看不到
GRANT USAGE ON SCHEMA ads TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ads TO bi_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA ads GRANT SELECT ON TABLES TO bi_reader;

-- 明确收回其他层
REVOKE ALL ON SCHEMA ods, dwd, dws, meta FROM bi_reader;
```

FastAPI 用 `bi_reader` 连接，即使代码有 SQL 注入漏洞，也碰不到明细层。

### 6.5 FastAPI 查询注意事项

- **连接池必配**（`asyncpg` + `pool_size=5~10`），不要每请求建连接。你 PG 配的是 `max_connections=100`，留足余量
- **分页必须有上限**（`LIMIT 1000`），禁止无 `LIMIT` 的全表查询
- **加 `statement_timeout`**（在 `bi_reader` 角色上设，或连接时 `SET`），防止慢查询占满连接池
- 你当前 compose 里 `statement_timeout=0`（报表库放开的），**FastAPI 用独立角色设 30s 更安全**：
```sql
ALTER ROLE bi_reader SET statement_timeout = '30s';
```

---

## 7. Excel 导入踩坑清单

这是百列宽表导入最容易翻车的部分，逐条对照检查：

| # | 坑 | 表现 | 处理 |
|---|---|---|---|
| 1 | 中文表头带换行/空格 | `"骑手\n姓名"` | `regexp_replace(header, E'\\s+', '')` |
| 2 | 全角字符 | `（`、`：`、`１` | 统一转半角 |
| 3 | 数字被识别为文本 | `"1,234"`、`"1.2万"` | 去分隔符/换算 |
| 4 | 百分比 | `"98.5%"` | 转 `0.985` |
| 5 | 空值写法不统一 | `"-"` / `""` / `"无"` / `"N/A"` | `NULLIF` 统一转 NULL |
| 6 | 日期格式混杂 | `2024/1/5`、`2024-01-05`、`45292` | 统一解析（Excel 序列号需换算）|
| 7 | 合并单元格 | 首列大量空值 | 向下填充或按业务规则补 |
| 8 | 多 sheet | 只读了第一个 | 遍历所有 sheet |
| 9 | 编码问题 | GBK / UTF-8-BOM | 统一转 UTF-8 无 BOM |
| 10 | 表头在第 N 行 | 前几行是标题/说明 | 动态探测表头行 |
| 11 | 尾部汇总行 | 最后一行是"合计" | 过滤掉（会污染统计）|
| 12 | 隐藏列/隐藏行 | 导入后列错位 | 导入前取消隐藏 |

**强烈建议**：不要直接解析 `.xlsx` 入库。用 Python 先转成 **UTF-8 CSV**，再用 PG 的 `COPY` 高速导入：

```python
import pandas as pd

df = pd.read_excel("骑手日报.xlsx", sheet_name=None, dtype=str)
for name, sheet in df.items():
    sheet.to_csv(f"{name}.csv", index=False, encoding="utf-8")
```

```sql
COPY tmp_rider_import_staging FROM '/data/rider.csv'
  WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');
```

`COPY` 比逐行 `INSERT` 快一到两个数量级。

---

## 8. 落地步骤 Checklist

按顺序做，每步做完验证再进下一步：

- [ ] **1. 建 schema**：`ods` / `dwd` / `dws` / `ads` / `meta`
- [ ] **2. 建 ODS 表**：`ods.meituan_rider_raw`（jsonb + 按日分区）
- [ ] **3. 建元数据表**：`meta.column_map`、`meta.load_log`
- [ ] **4. 拿一份真实 Excel，统计表头**：有多少列、哪些是核心、哪些是噪音
- [ ] **5. 填 `meta.column_map`**：把要用的 30~40 列的中文表头 → 英文列名映射填进去
- [ ] **6. 写导入脚本**：Excel → CSV → `COPY` 到 ODS，写 `load_log`
- [ ] **7. 建第一张 DWD 表**：建议从 `dwd_rider_capacity_daily`（运力）开始，字段少、逻辑简单
- [ ] **8. 写 ODS → DWD 转换 SQL**，验证清洗规则（尤其百分比、千分位、空值）
- [ ] **9. 建第二、三张 DWD 表**：时效、结算
- [ ] **10. 建 ADS 表 + 物化视图**，验证看板查询 SQL
- [ ] **11. 建 `bi_reader` 角色 + 权限隔离**
- [ ] **12. FastAPI 接 `bi_reader`**，加连接池、`LIMIT`、`statement_timeout`
- [ ] **13. 加数据质量校验**（行数环比、主键唯一、汇总对账）
- [ ] **14. 把 1~13 串成每日调度**（cron / Airflow / 或最简单的 shell + `meta.load_log`）
- [ ] **15. 加备份**（`pg_dump` 每日，参考 `pgsql/` 目录）

---

## 9. 常见误区速查

| 误区 | 正确做法 |
|---|---|
| ODS 就用中文列名，省得翻译 | ODS 用 jsonb，中文只当 key；标识符全英文 |
| DWD 把 ODS 的 120 列全部搬过来 | DWD 按主题拆分，每张 10~20 列 |
| 每天全量覆盖 = 幂等 | 全量覆盖对**快照表**幂等，对**增量表**会翻倍，必须 `DELETE + INSERT` 或 `UPSERT` |
| `count(*)` 给看板显示总数 | 用 `pg_class.reltuples` 或 `pg_stat_user_tables.n_live_tup` 估算 |
| 物化视图直接 `REFRESH` | 用 `REFRESH ... CONCURRENTLY`（需唯一索引），否则刷新期间看板卡死 |
| FastAPI 用超级用户 `root` 连 | 建 `bi_reader` 只读角色，只授 `ads` schema |
| 一个看板一个 view 直接查 DWD | 看板查 ADS / 物化视图，DWD 只做 ETL 中间层 |
| 分层越多越专业 | 小团队起步 ODS/DWD/ADS 三层足够，DWS 按需再加 |

---

## 10. 参考：完整建库脚本骨架

```sql
-- ========== 1. schema ==========
CREATE SCHEMA IF NOT EXISTS ods;
CREATE SCHEMA IF NOT EXISTS dwd;
CREATE SCHEMA IF NOT EXISTS dws;
CREATE SCHEMA IF NOT EXISTS ads;
CREATE SCHEMA IF NOT EXISTS meta;

-- ========== 2. 元数据 ==========
CREATE TABLE meta.column_map (
  table_name  text NOT NULL,
  src_header  text NOT NULL,
  col_name_en text NOT NULL,
  data_type   text,
  unit        text,
  transform   text,
  is_required bool DEFAULT false,
  remark      text,
  first_seen  date NOT NULL DEFAULT current_date,
  PRIMARY KEY (table_name, src_header)
);

CREATE TABLE meta.load_log (
  batch_id    text PRIMARY KEY,
  table_name  text NOT NULL,
  stat_date   date,
  src_file    text,
  row_cnt     int,
  status      text,
  err_msg     text,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

-- ========== 3. ODS（jsonb 兜底，按日分区）==========
CREATE TABLE ods.meituan_rider_raw (
  id         bigserial,
  _batch_id  text NOT NULL,
  _stat_date date NOT NULL,
  _src_file  text,
  _row_no    int,
  _loaded_at timestamptz NOT NULL DEFAULT now(),
  raw        jsonb NOT NULL,
  PRIMARY KEY (id, _stat_date)
) PARTITION BY RANGE (_stat_date);

-- ========== 4. DWD（示例：运力）==========
CREATE TABLE dwd.rider_capacity_daily (
  rider_id    text NOT NULL,
  stat_date   date NOT NULL,
  station_id  text,
  online_min  int,
  finish_cnt  int,
  cancel_cnt  int,
  _batch_id   text,
  _updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (rider_id, stat_date)
);
COMMENT ON TABLE dwd.rider_capacity_daily IS '骑手日粒度运力明细';
CREATE INDEX ON dwd.rider_capacity_daily (stat_date);
CREATE INDEX ON dwd.rider_capacity_daily (station_id, stat_date);

-- ========== 5. ADS ==========
CREATE TABLE ads.rider_ops_board (
  stat_date       date NOT NULL,
  station_id      text,
  station_name    text,
  rider_cnt       int,
  finish_cnt      int,
  ontime_rate     numeric(5,4),
  avg_deliver_min numeric(10,2),
  income_amt      numeric(14,2),
  PRIMARY KEY (stat_date, station_id)
);

-- ========== 6. 只读角色 ==========
CREATE ROLE bi_reader LOGIN PASSWORD 'change_me';
GRANT USAGE ON SCHEMA ads TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ads TO bi_reader;
ALTER ROLE bi_reader SET statement_timeout = '30s';
```

---

## 附：术语对照

| 缩写 | 全称 | 中文 | 一句话 |
|---|---|---|---|
| ODS | Operational Data Store | 贴源层 | 原样存，可重跑 |
| DWD | Data Warehouse Detail | 明细层 | 清洗建模，按主题拆 |
| DWS | Data Warehouse Summary | 汇总层 | 预聚合，避免重复算 |
| ADS | Application Data Service | 应用层 | 面向看板，可冗余 |
| DIM | Dimension | 维度表 | 描述性数据（骑手、站点）|
| FACT | Fact | 事实表 | 度量数据（单量、金额）|
| SCD | Slowly Changing Dimension | 缓慢变化维 | 会变的基础信息怎么存历史 |