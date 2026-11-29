SELECT * FROM customers cst
JOIN orders ord ON cst.cust_id = ord.cust_id
JOIN products prd ON prd.prod_id = ord.prod_id;

SELECT industry,MAX(cust_id) FILTER(WHERE city IN('北京','上海','深圳','广州'))
FROM customers
GROUP BY industry;


BEGIN;
UPDATE customers cst
SET city = '北京2'
FROM  orders ord  
WHERE  
	cst.cust_id = ord.cust_id --目标表与源表的关联一定要加上!!!
	AND ord.order_id = 1;
ROLLBACK;

BEGIN;
-- ✅ 100%能跑！不用FROM子句，直接WHERE EXISTS
UPDATE customers cst
SET city = '北京2'
WHERE EXISTS (
  SELECT 1
  FROM orders ord
  JOIN products prod ON ord.prod_id = prod.prod_id
  WHERE
    ord.cust_id = cst.cust_id  -- ✅ 关联条件在EXISTS子查询里（和UPDATE目标表关联）
    AND prod.prod_name = '企业SaaS专业版' AND ord.order_id =2
);
ROLLBACK;

SELECT cust_id, cust_name, city FROM customers;
 

--ROLLBACK  COMMIT
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
DELETE FROM customers WHERE cust_id = 11;
ROLLBACK;

BEGIN;
INSERT INTO customers
VALUES(12,'福建快先森','厦门','外卖');
ROLLBACK;
