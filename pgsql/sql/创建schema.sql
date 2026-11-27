-- 第一步：建 schema（不带 COMMENT）
-- CREATE SCHEMA IF NOT EXISTS ods;
-- CREATE SCHEMA IF NOT EXISTS dwd;
-- CREATE SCHEMA IF NOT EXISTS dws;
-- CREATE SCHEMA IF NOT EXISTS ads;
-- CREATE SCHEMA IF NOT EXISTS meta;

-- 第二步：单独加注释（必须在 schema 已存在之后）
-- COMMENT ON SCHEMA ods  IS '贴源层：Excel 原样落库';
-- COMMENT ON SCHEMA dwd  IS '明细层：清洗+按主题拆分';
-- COMMENT ON SCHEMA dws  IS '汇总层：按维度预聚合（起步可空）';
-- COMMENT ON SCHEMA ads  IS '应用层：看板宽表';
-- COMMENT ON SCHEMA meta IS '元数据：字段映射/批次日志/质量校验';

--查询对应的schema
SELECT nspname AS schema_name,
       pg_catalog.obj_description(oid, 'pg_namespace') AS comment
FROM pg_namespace
WHERE nspname IN ('ods','dwd','dws','ads','meta')
ORDER BY nspname;

