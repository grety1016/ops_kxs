SELECT a.attnum                              AS "序号",
       a.attname                             AS "英文字段名",
       col_description(a.attrelid, a.attnum) AS "中文含义",
       format_type(a.atttypid, a.atttypmod)  AS "字段类型"
FROM pg_attribute a
         JOIN pg_class c ON a.attrelid = c.oid
         JOIN pg_namespace nsp ON nsp.oid = c.relnamespace
WHERE c.relname = 'load_log' -- 换成你的表名
  AND nsp.nspname = 'meta'   -- 换成你的schema名
  AND a.attnum > 0
  AND NOT a.attisdropped





