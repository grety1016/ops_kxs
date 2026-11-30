-- =============================================================================
-- 表：ods.meituan_franchisee_merchant_data
-- 业务含义：美团数仓「加盟商家」ODS表（贴源层，Excel原样落库）
-- 数据来源：美团加盟商家后台 → Playwright采集Excel → importers/run_import.py导入
-- 前置依赖：先跑 common/schema_init.sql（建ods schema + meta表）
-- 执行：DROP TABLE IF EXISTS + CREATE TABLE + COMMENT + 索引，可重复执行
-- 字段映射：Excel中文表头 → 本表英文字段，规则存在 meta.column_map
-- =============================================================================

DROP TABLE IF EXISTS ods.meituan_franchisee_merchant_data;
CREATE TABLE ods.meituan_franchisee_merchant_data (
    id                                         BIGSERIAL  NOT NULL,
    data_date                                  DATE       NOT NULL,
    city                                       TEXT       NOT NULL,
    city_name                                  TEXT,
    merchant                                   TEXT       NOT NULL,
    merchant_name                              TEXT,
    merchant_category_l1                       TEXT,
    merchant_category_l1_name                  TEXT,
    station                                    TEXT       NOT NULL,
    station_name                               TEXT,
    station_type                               TEXT,
    station_type_name                          TEXT,
    merchant_push_order_cnt_fulfill            BIGINT,
    order_push_rate_complete                   NUMERIC(13,5),
    order_pickup_rate_complete                 NUMERIC(13,5),
    order_pickup_rate                          BIGINT,
    order_cnt_push                             BIGINT,
    order_cnt_push_avg_daily                   BIGINT,
    order_push_rate_complete_v2                NUMERIC(13,5),
    order_push_rate_complete_excluded          NUMERIC(13,5),
    is_discount_merchant_push_rate_excl        NUMERIC(13,5),
    order_cnt_pickup                           BIGINT,
    order_cnt_pickup_avg_daily                 BIGINT,
    order_pickup_rate_complete_v2              NUMERIC(13,5),
    order_cnt_complete                         BIGINT,
    order_cnt_complete_avg_daily               BIGINT,
    order_cnt_complete_normal                  BIGINT,
    order_cnt_complete_reserve                 BIGINT,
    duration_delivery_avg_normal               NUMERIC(13,5),
    pickup_rate_5min_excluded                  NUMERIC(13,5),
    on_time_rate_absolute                      NUMERIC(13,5),
    on_time_rate_relative                      NUMERIC(13,5),
    order_cnt_on_time_relative                 BIGINT,
    order_cnt_on_time_rel_normal               BIGINT,
    order_cnt_on_time_rel_reserve              BIGINT,
    overtime_rate_mild_relative                NUMERIC(13,5),
    order_cnt_overtime_mild                    BIGINT,
    order_cnt_overtime_mild_normal             BIGINT,
    order_cnt_overtime_mild_reserve            BIGINT,
    overtime_rate_severe_relative              NUMERIC(13,5),
    order_cnt_overtime_severe                  BIGINT,
    order_cnt_overtime_severe_normal           BIGINT,
    order_cnt_overtime_severe_reserve          BIGINT,
    order_cnt_overtime_mild_severe             BIGINT,
    order_cnt_overtime_ms_normal               BIGINT,
    order_cnt_overtime_ms_reserve              BIGINT,
    order_cnt_cancel_before_delivery           BIGINT,
    order_cnt_cancel_not_before                BIGINT,
    order_cnt_cancel_delivery_reason           BIGINT,
    order_cnt_cancel_not_delivery              BIGINT,
    order_cnt_customer_rated                   BIGINT,
    order_cnt_customer_satisfied               BIGINT,
    order_cnt_customer_unsatisfied             BIGINT,
    customer_unsatisfaction_rate               NUMERIC(13,5),
    order_complaint_rate_delivery              NUMERIC(13,5),
    order_cnt_complaint                        BIGINT,
    order_cnt_complaint_delivery               BIGINT,
    order_cnt_merchant_rated                   BIGINT,
    merchant_delivery_rating                   BIGINT,
    order_cnt_rating_5star                     BIGINT,
    order_cnt_rating_4star                     BIGINT,
    order_cnt_rating_3star                     BIGINT,
    order_cnt_rating_2star                     BIGINT,
    order_cnt_rating_1star                     BIGINT,
    order_cnt_complete_peak                    BIGINT,
    duration_merchant_to_dispatch              NUMERIC(13,5),
    duration_dispatch_to_pickup                NUMERIC(13,5),
    duration_rider_to_arrive                   NUMERIC(13,5),
    duration_arrive_to_pickup                  NUMERIC(13,5),
    duration_pickup_to_deliver                 NUMERIC(13,5),
    original_order_price_avg_gmv               NUMERIC(13,5),
    actual_order_price_avg_gmv                 NUMERIC(13,5),
    subsidy_order_price_avg_gmv                NUMERIC(13,5),
    original_delivery_fee_avg_gmv              NUMERIC(13,5),
    actual_delivery_fee_avg_gmv                NUMERIC(13,5),
    gmv_original_complete                      NUMERIC(13,5),
    gmv_actual_complete                        NUMERIC(13,5),
    subsidy_rate_gmv                           NUMERIC(13,5),
    merchant_subsidy_rate_gmv                  NUMERIC(13,5),
    merchant_subsidy_amt                       NUMERIC(13,5),
    meituan_subsidy_rate_gmv                   NUMERIC(13,5),
    meituan_subsidy_amt                        NUMERIC(13,5),
    gmv_product_complete                       NUMERIC(13,5),
    gmv_product_price_avg                      NUMERIC(13,5),
    distance_delivery_avg                      NUMERIC(13,5),
    import_date                                DATE       NOT NULL DEFAULT now(),

    PRIMARY KEY (id),
    UNIQUE (data_date, merchant, station)
);

COMMENT ON TABLE ods.meituan_franchisee_merchant_data IS 'franchisee_merchant_data ODS贴源层';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.id IS 'id';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.data_date IS '天';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.city IS '配送城市';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.city_name IS '配送城市名称';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant IS '商家';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_name IS '商家名称';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_category_l1 IS '配送商家一级品类';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_category_l1_name IS '配送商家一级品类名称';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.station IS '配送站点';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.station_name IS '配送站点名称';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.station_type IS '站点类型';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.station_type_name IS '站点类型名称';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_push_order_cnt_fulfill IS '商家推单订单量（履约）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_push_rate_complete IS '订单推单完成率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_pickup_rate_complete IS '订单接单完成率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_pickup_rate IS '订单接单率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_push IS '推单运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_push_avg_daily IS '日均_推单运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_push_rate_complete_v2 IS '运单推单完成率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_push_rate_complete_excluded IS '运单推单完成率（剔除）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.is_discount_merchant_push_rate_excl IS '是折扣商家_运单推单完成率（剔除）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_pickup IS '接单运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_pickup_avg_daily IS '日均_接单运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_pickup_rate_complete_v2 IS '运单接单完成率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complete IS '配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complete_avg_daily IS '配送完成运单量（日均）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complete_normal IS '普通单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complete_reserve IS '预约单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_delivery_avg_normal IS '普通单_单均配送时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.pickup_rate_5min_excluded IS '5分钟及时接单率（剔除）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.on_time_rate_absolute IS '绝对准时率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.on_time_rate_relative IS '相对准时率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_on_time_relative IS '相对准时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_on_time_rel_normal IS '相对准时_普通单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_on_time_rel_reserve IS '相对准时_预约单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.overtime_rate_mild_relative IS '相对一般超时率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_mild IS '一般超时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_mild_normal IS '一般超时_普通单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_mild_reserve IS '一般超时_预约单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.overtime_rate_severe_relative IS '相对严重超时率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_severe IS '严重超时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_severe_normal IS '严重超时_普通单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_severe_reserve IS '严重超时_预约单_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_mild_severe IS '一般超时_严重超时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_ms_normal IS '普通单_一般超时_严重超时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_overtime_ms_reserve IS '预约单_一般超时_严重超时_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_cancel_before_delivery IS '送达前取消_取消运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_cancel_not_before IS '非送达前取消_取消运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_cancel_delivery_reason IS '配送原因取消_取消运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_cancel_not_delivery IS '非配送原因取消_取消运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_customer_rated IS '顾客评价运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_customer_satisfied IS '顾客评价骑手满意_顾客评价运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_customer_unsatisfied IS '顾客评价骑手不满意_顾客评价运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.customer_unsatisfaction_rate IS '顾客不满意率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_complaint_rate_delivery IS '配送原因订单投诉率';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complaint IS '投诉订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complaint_delivery IS '配送原因投诉_投诉订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_merchant_rated IS '商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_delivery_rating IS '商家评价配送总评分';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_rating_5star IS '五星_商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_rating_4star IS '四星_商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_rating_3star IS '三星_商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_rating_2star IS '二星_商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_rating_1star IS '一星_商家评价配送订单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.order_cnt_complete_peak IS '午高峰_晚高峰_配送完成运单量';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_merchant_to_dispatch IS '普通单_配送完成运单_单均商家接单到调度时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_dispatch_to_pickup IS '普通单_配送完成运单_单均调度到接单时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_rider_to_arrive IS '普通单_配送完成运单_单均骑手接单到到店时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_arrive_to_pickup IS '普通单_配送完成运单_单均到店到取餐时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.duration_pickup_to_deliver IS '普通单_配送完成运单_单均取餐到送达时长';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.original_order_price_avg_gmv IS '原价单均价（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.actual_order_price_avg_gmv IS '实付单均价（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.subsidy_order_price_avg_gmv IS '补贴单均价（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.original_delivery_fee_avg_gmv IS '单均原价配送费（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.actual_delivery_fee_avg_gmv IS '单均实付配送费（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.gmv_original_complete IS '美团配送完成订单_原价交易额（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.gmv_actual_complete IS '美团配送完成订单_实付交易额（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.subsidy_rate_gmv IS '补贴率（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_subsidy_rate_gmv IS '商家补贴率（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.merchant_subsidy_amt IS '商家补贴金额';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.meituan_subsidy_rate_gmv IS '美团补贴率（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.meituan_subsidy_amt IS '美团补贴金额';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.gmv_product_complete IS '美团配送完成订单_商品交易额';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.gmv_product_price_avg IS '商品单均价（GMV）';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.distance_delivery_avg IS '单均配送距离';
COMMENT ON COLUMN ods.meituan_franchisee_merchant_data.import_date IS 'import_time';

CREATE INDEX IF NOT EXISTS idx_franchi_main_station_day ON ods.meituan_franchisee_merchant_data (merchant, station, data_date);
CREATE INDEX IF NOT EXISTS idx_franchi_data_date         ON ods.meituan_franchisee_merchant_data (data_date);
CREATE INDEX IF NOT EXISTS idx_franchi_import_date       ON ods.meituan_franchisee_merchant_data (import_date);
CREATE INDEX IF NOT EXISTS idx_franchi_merchant            ON ods.meituan_franchisee_merchant_data (merchant);
CREATE INDEX IF NOT EXISTS idx_franchi_city              ON ods.meituan_franchisee_merchant_data (city);