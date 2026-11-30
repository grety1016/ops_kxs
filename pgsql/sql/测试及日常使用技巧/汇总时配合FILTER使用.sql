/* =============================================================================
 * 【文件说明】PostgreSQL 日期处理双模板（EXTRACT + date_trunc）
 * 【适用版本】PG 9.4+（你现在用的17完美支持）
 * 【关联项目】ops_kxs 美团骑手数仓（ODS/DWD/DWS/ADS全层通用）
 * 【⚠️ 重要提示】模板里的表名 = 你练手数据已有的表，直接跑！
 * =============================================================================
 * 
 * 【核心决策规则（先读这个！绝对不能忘！）】
 * ┌─────────────────────────────────────────────────────────────────────────────┐
 * │ 1. ✅ date_trunc 的定位：【GROUP BY 汇总聚合】（数仓99%的时间粒度场景）    │
 * │    ✅ 可以用于 GROUP BY！自动处理跨年周归组，无分裂坑，GROUP BY只用一个字段 │
 * │    ✅ 返回具体日期（比如date_trunc('week')返回本周周一'2026-11-23'）       │
 * │                                                                             │
 * │ 2. ✅ EXTRACT 的定位：【WHERE/CASE WHEN 过滤属性】（数仓日期属性判断）      │
 * │    ✅ 可以用于 WHERE / CASE WHEN / FILTER 的条件里（比如EXTRACT(DOW)判断周末）│
 * │    ✅ 返回数值（比如周几=6，小时=14），适合做条件判断                      │
 * │    ⚠️ EXTRACT 也能用于 GROUP BY，但绝对不要用！跨年周会分裂成两组（避坑！） │
 * │                                                                             │
 * │ 3. 生成报表标签（给运营看的「2026年11月23日-29日」） → 用 date_trunc       │
 * │    ✅ 直接拿起点日期+6天，不用手动拼接年份+周数+日期                        │
 * └─────────────────────────────────────────────────────────────────────────────┘
 * =============================================================================
 */

-- =============================================================================
-- 模板1：EXTRACT 函数 → 用来【WHERE/CASE WHEN 过滤日期属性】
-- 【返回值类型】数值（比如年份=2026，周几=6（周六），小时=14）
-- 【数仓核心场景】
--   ✅ 判断骑手订单是不是周末单：WHERE EXTRACT(DOW FROM order_date) IN (0, 6)
--   ✅ 判断骑手订单是不是早高峰：WHERE EXTRACT(HOUR FROM order_date) BETWEEN 7 AND 9
--   ✅ 区分平年/闰年：EXTRACT(DOY FROM '2026-02-28')=59，EXTRACT(DOY FROM '2024-02-29')=60
--   ❌ EXTRACT 绝对不要用来做 GROUP BY 汇总！跨年周会分裂成两组（避坑！）
-- =============================================================================
BEGIN;

SELECT 
    target_date,
    EXTRACT(YEAR FROM target_date) AS 年份,
    EXTRACT(MONTH FROM target_date) AS 月份,
    EXTRACT(DAY FROM target_date) AS 日期,
    EXTRACT(QUARTER FROM target_date) AS 季度,
    EXTRACT(WEEK FROM target_date) AS ISO周数,
    EXTRACT(DOW FROM target_date) AS 周几数字,  -- PG规则：0=周日，1=周一...6=周六
    TO_CHAR(target_date, 'TMDay') AS 周几中文,
    EXTRACT(DOY FROM target_date) AS 一年中的第几天,
    EXTRACT(HOUR FROM target_date) AS 小时,
    EXTRACT(MINUTE FROM target_date) AS 分钟,
    EXTRACT(SECOND FROM target_date) AS 秒钟
FROM (
    SELECT CURRENT_DATE::TIMESTAMP + (RANDOM() * INTERVAL '1 day') AS target_date UNION ALL  -- ① 自动取当天
    SELECT '2026-02-28'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ② 平年2月最后一天
    SELECT '2024-02-29'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ③ 闰年2月29日
    SELECT '2026-10-01'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ④ 2026年国庆节
    SELECT '2026-01-01'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ⑤ 2026年新年
    SELECT '2026-01-03'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ⑥ 新年第3天（周六）
    SELECT '2026-01-04'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ⑦ 新年第4天（周日）
    SELECT '2026-12-31'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ⑧ ★ 跨年边界（属于2027年第1周）
    SELECT '2026-07-15'::TIMESTAMP + (RANDOM() * INTERVAL '1 day') UNION ALL                 -- ⑨ 7月15日
    SELECT '2026-04-15'::TIMESTAMP + (RANDOM() * INTERVAL '1 day')                           -- ⑩ 4月15日
) AS v
ORDER BY target_date;

ROLLBACK;

-- =============================================================================
-- 模板2：date_trunc 函数 → 用来【GROUP BY 汇总聚合】（数仓99%的时间粒度场景）
-- 【返回值类型】具体日期（起点） → date_trunc('week', '2026-11-28') 返回 '2026-11-23'（本周周一）
-- 【数仓核心场景】
--   ✅ 统计骑手周KPI：GROUP BY date_trunc('week', order_date)
--   ✅ 统计骑手月KPI：GROUP BY date_trunc('month', order_date)
--   ✅ 自动处理跨年周归组！2026-12-31和2027-01-01同属2027年第1周，自动归为一组
-- =============================================================================
BEGIN;

SELECT 
    target_date,
    date_trunc('year', target_date) AS 年粒度起点,
    date_trunc('quarter', target_date) AS 季度粒度起点,
    date_trunc('month', target_date) AS 月粒度起点,
    date_trunc('week', target_date) AS 周粒度起点,       -- ★ 最常用！本周的周一
    date_trunc('day', target_date) AS 天粒度起点,
    TO_CHAR(date_trunc('week', target_date), 'YYYY-MM-DD TMDay') AS 本周周一中文
FROM (
    SELECT CURRENT_DATE::DATE AS target_date UNION ALL  -- ① 自动取当天（2026-11-28 周六）
    SELECT '2026-11-23'::DATE UNION ALL  -- ② 上周周一
    SELECT '2026-11-24'::DATE UNION ALL  -- ③ 上周周二（和11-23同周）
    SELECT '2026-11-28'::DATE UNION ALL  -- ④ 今天（周六，还是和11-23同周！）
    SELECT '2026-11-29'::DATE UNION ALL  -- ⑤ 明天（周日，还是和11-23同周！）
    SELECT '2026-11-30'::DATE UNION ALL  -- ⑥ ★ 新周一！date_trunc变成11-30
    SELECT '2026-03-30'::DATE UNION ALL  -- ⑦ 3月最后一周
    SELECT '2026-04-05'::DATE UNION ALL  -- ⑧ 清明节
    SELECT '2026-05-01'::DATE UNION ALL  -- ⑨ 劳动节
    SELECT '2026-10-01'::DATE UNION ALL  -- ⑩ 国庆节
    SELECT '2026-12-31'::DATE            -- ⑪ ★ 跨年边界（属于2027年第1周）
) AS v(target_date)
ORDER BY target_date;

ROLLBACK;

-- =============================================================================
-- 【核心区别实战演示】（100%用你练手已有的sales表，直接跑！）
-- 目的：让你亲眼看到 date_trunc 能做 GROUP BY，EXTRACT 主要做 WHERE 过滤
-- =============================================================================
BEGIN;

-- ✅ 演示1：date_trunc 用来【GROUP BY 汇总】（统计每周销售总额）
SELECT 
    date_trunc('week', sale_date) AS 本周周一,  -- ✅ date_trunc 返回日期，直接GROUP BY！
    COUNT(*) AS 销售记录数,
    SUM(amount) AS 销售总额
FROM sales
GROUP BY date_trunc('week', sale_date)  -- ✅ 完美！GROUP BY只用一个字段，跨年周自动归组
ORDER BY 本周周一;

-- ✅ 演示2：EXTRACT 用来【WHERE 过滤属性】（统计华北区1月工作日的销售）
SELECT 
    emp_id,
    sale_date,
    amount,
    region,
    -- EXTRACT 用来做 CASE WHEN 判断属性
    CASE 
        WHEN EXTRACT(DOW FROM sale_date) BETWEEN 1 AND 5 THEN '工作日'  -- ✅ EXTRACT判断工作日
        ELSE '周末'
    END AS 日期类型
FROM sales
WHERE 
    region = '华北'
    AND EXTRACT(YEAR FROM sale_date) = 2025      -- ✅ EXTRACT用来过滤年份
    AND EXTRACT(MONTH FROM sale_date) = 1        -- ✅ EXTRACT用来过滤月份
    AND EXTRACT(DOW FROM sale_date) BETWEEN 1 AND 5  -- ✅ EXTRACT用来过滤工作日
ORDER BY sale_date;

-- ✅ 演示3：EXTRACT 用来【GROUP BY 的对比】（为什么用date_trunc？看跨年周坑！）
-- ❌ 用EXTRACT做周分组：跨年周会分裂！（如果数据有跨年的话）
SELECT 
    EXTRACT(YEAR FROM sale_date) AS 年份,
    EXTRACT(WEEK FROM sale_date) AS 周数,
    SUM(amount) AS 销售总额
FROM sales
GROUP BY EXTRACT(YEAR FROM sale_date), EXTRACT(WEEK FROM sale_date);  -- ❌ 要GROUP BY两个字段，跨年周会分裂！

-- ✅ 用date_trunc做周分组：完美归组！
SELECT 
    date_trunc('week', sale_date) AS 本周周一,
    SUM(amount) AS 销售总额
FROM sales
GROUP BY date_trunc('week', sale_date);  -- ✅ 只用一个字段，跨年周自动归组！

ROLLBACK;

-- =============================================================================
-- 【ops_kxs 骑手数仓 迁移后的直接复用示例】
-- 当你建好数仓表后，把下面的 dwd.orders_detail / dwd.rider_info 替换成你的实际数仓表名
-- =============================================================================

-- 示例：统计骑手周KPI（date_trunc做GROUP BY，EXTRACT做WHERE过滤）
/*
SELECT 
    r.rider_name,
    date_trunc('week', o.order_date) AS 统计周周一,  -- ✅ date_trunc做GROUP BY
    COUNT(*) FILTER (WHERE EXTRACT(DOW FROM o.order_date) BETWEEN 1 AND 5) AS 本周工作日单量,  -- ✅ EXTRACT做FILTER过滤
    COUNT(*) FILTER (WHERE EXTRACT(DOW FROM o.order_date) IN (0, 6)) AS 本周周末单量,
    SUM(o.order_amount) AS 本周总收入
FROM dwd.orders_detail o
JOIN dwd.rider_info r ON o.rider_id = r.rider_id
WHERE o.order_date BETWEEN '2026-01-01' AND '2026-12-31'
GROUP BY r.rider_id, date_trunc('week', o.order_date)  -- ✅ date_trunc做GROUP BY
ORDER BY r.rider_name, 统计周周一;
*/