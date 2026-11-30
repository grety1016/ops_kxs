-- =============================================================================
-- 脚本：schema_init.sql
-- 用途：数仓基础环境初始化（新环境部署时第一个跑）
-- 执行顺序：先跑本脚本 → 再跑各平台ODS表DDL（sql/ods/meituan/data_table/*.sql）
-- 依赖：PostgreSQL 18+（和 pgsql_dwh/docker-compose.yml 镜像版本一致）
-- 内容：① 建5个数仓分层schema  ② 给schema加中文注释  ③ 建meta元数据表（column_map/load_log）
-- 影响：DROP TABLE IF EXISTS meta.column_map/load_log 会清空这两张表的现有数据！
--       已导入的ODS表数据不受影响（schema不删、其他表不动）
-- =============================================================================
-- 第一步：建 数仓分层所需schema（不带 COMMENT）
CREATE SCHEMA IF NOT EXISTS ods;
CREATE SCHEMA IF NOT EXISTS dwd;
CREATE SCHEMA IF NOT EXISTS dws;
CREATE SCHEMA IF NOT EXISTS ads;
CREATE SCHEMA IF NOT EXISTS meta;

-- 第二步：单独加注释（必须在 数仓分层schema 已存在之后）
COMMENT ON SCHEMA ods  IS '贴源层：Excel 原样落库';
COMMENT ON SCHEMA dwd  IS '明细层：清洗+按主题拆分';
COMMENT ON SCHEMA dws  IS '汇总层：按维度预聚合（起步可空）';
COMMENT ON SCHEMA ads  IS '应用层：看板宽表';
COMMENT ON SCHEMA meta IS '元数据：字段映射/批次日志/质量校验';

--维护数据表字典及导入流水表,用于导入校验
--meta.column_map = 翻译字典（Excel 中文表头 ↔ 英文列名）
--meta.load_log = 导入流水账（每次导入干了什么、成没成）

--meta建字段字典表
DROP TABLE IF EXISTS meta.column_map;
CREATE TABLE meta.column_map (
  table_name  text NOT NULL,
  src_header  text NOT NULL,
  col_name_en text,
  data_type   text,
  unit        text,
  transform   text,
  is_required bool DEFAULT false,
  remark      text,
  first_seen  date NOT NULL DEFAULT current_date,
  PRIMARY KEY (table_name, src_header)
);

--meta创建表注释
COMMENT ON TABLE  meta.column_map               IS 'Excel中文表头 → 英文列名 映射字典';
COMMENT ON COLUMN meta.column_map.table_name    IS '目标表名，如 meituan_franchisee_partner_data（只存表名，不带schema）';
COMMENT ON COLUMN meta.column_map.src_header    IS 'Excel 原始中文表头';
COMMENT ON COLUMN meta.column_map.col_name_en   IS '英文列名，留空表示暂不映射';
COMMENT ON COLUMN meta.column_map.data_type     IS '目标类型：int/numeric/text/date';
COMMENT ON COLUMN meta.column_map.unit          IS '单位：单/元/秒/%';
COMMENT ON COLUMN meta.column_map.transform     IS '清洗规则标识：trim/strip_comma/pct2rate';
COMMENT ON COLUMN meta.column_map.is_required   IS 'true=缺失则中断导入';

--meta日志表
DROP TABLE IF EXISTS meta.load_log;
CREATE TABLE meta.load_log (
  batch_id    text PRIMARY KEY,
  schema_name text NOT NULL DEFAULT 'ods',
  table_name  text NOT NULL,
  stat_date   date,
  src_file    text,
  row_cnt     int,
  status      text NOT NULL DEFAULT 'running',
  err_msg     text,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  CONSTRAINT chk_status CHECK (status IN ('running','success','failed'))
);

--meta日志表注释
COMMENT ON TABLE  meta.load_log              IS '导入批次日志';
COMMENT ON COLUMN meta.load_log.batch_id     IS '批次号，如 B20261126_01';
COMMENT ON COLUMN meta.load_log.schema_name  IS '目标schema：ods/dwd';
COMMENT ON COLUMN meta.load_log.table_name   IS '目标表名，如 meituan_franchisee_partner_data';
COMMENT ON COLUMN meta.load_log.status       IS 'running/success/failed';
COMMENT ON COLUMN meta.load_log.row_cnt      IS '本批导入行数';
COMMENT ON COLUMN meta.load_log.err_msg      IS '失败原因';

--按日期及状态创建索引
CREATE INDEX ON meta.load_log (schema_name, stat_date, status);

--meta相关确认
-- 1. schema 都在吗
SELECT nspname FROM pg_namespace WHERE nspname IN ('ods','dwd','dws','ads','meta') ORDER BY 1;

-- 2. 注释补上了吗（之前 comment 全是 NULL）
SELECT nspname, obj_description(oid,'pg_namespace') AS cmt
FROM pg_namespace WHERE nspname IN ('ods','dwd','dws','ads','meta') ORDER BY 1;

-- 3. meta 两张表建了吗
SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema='meta';