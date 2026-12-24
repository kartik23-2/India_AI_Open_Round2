-- ============================================================================
-- 04_experiment.sql
-- M4: User-level ITT table, Pre-launch A/A table, and Weekly Novelty cohorts
-- ============================================================================

-- User-level experiment dataset (denominator = all 42,000 assigned users)
CREATE OR REPLACE TABLE exp_user_level AS
WITH pre AS (
    SELECT
        customer_id,
        COUNT(*) AS pre_day_orders,
        SUM(gmv) AS pre_day_gmv,
        SUM(discount) AS pre_day_discount,
        SUM(refund_gmv) AS pre_day_refund_gmv,
        SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS pre_day_on_time_orders
    FROM fact_order_economics
    WHERE since_launch = FALSE
    GROUP BY customer_id
),
post_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv,
        SUM(discount) AS night_discount,
        SUM(delivery_fee) AS night_delivery_fee,
        SUM(refund_gmv) AS night_refund_gmv,
        SUM(net_revenue_var_a) AS night_net_revenue,
        SUM(rider_cost) AS night_rider_cost,
        SUM(packaging_cost) AS night_packaging_cost,
        SUM(cm_before_store_var_a) AS night_cm_before_store,
        SUM(contribution_margin_var_a) AS night_cm_loaded_var_a,
        SUM(contribution_margin_var_b) AS night_cm_loaded_var_b,
        SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS night_on_time_orders,
        SUM(CASE WHEN delivery_fee = 0 THEN 1 ELSE 0 END) AS night_free_fee_orders
    FROM fact_order_economics
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
),
post_day AS (
    SELECT
        customer_id,
        COUNT(*) AS post_day_orders,
        SUM(gmv) AS post_day_gmv,
        SUM(cm_before_store_var_a) AS post_day_cm
    FROM fact_order_economics
    WHERE since_launch = TRUE AND is_night = FALSE
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    e.assigned_at,
    c.city,
    c.signup_date,
    DATEDIFF('day', c.signup_date, e.assigned_at) AS tenure_days_at_launch,
    COALESCE(p.pre_day_orders, 0) AS pre_day_orders,
    COALESCE(p.pre_day_gmv, 0.0) AS pre_day_gmv,
    COALESCE(p.pre_day_discount, 0.0) AS pre_day_discount,
    COALESCE(p.pre_day_refund_gmv, 0.0) AS pre_day_refund_gmv,
    COALESCE(p.pre_day_on_time_orders, 0) AS pre_day_on_time_orders,
    COALESCE(n.night_orders, 0) AS night_orders,
    (COALESCE(n.night_orders, 0) >= 1) AS converted_night,
    (COALESCE(n.night_orders, 0) >= 2) AS repeat_night,
    COALESCE(n.night_gmv, 0.0) AS night_gmv,
    COALESCE(n.night_discount, 0.0) AS night_discount,
    COALESCE(n.night_delivery_fee, 0.0) AS night_delivery_fee,
    COALESCE(n.night_refund_gmv, 0.0) AS night_refund_gmv,
    COALESCE(n.night_net_revenue, 0.0) AS night_net_revenue,
    COALESCE(n.night_rider_cost, 0.0) AS night_rider_cost,
    COALESCE(n.night_packaging_cost, 0.0) AS night_packaging_cost,
    COALESCE(n.night_cm_before_store, 0.0) AS night_cm_before_store,
    COALESCE(n.night_cm_loaded_var_a, 0.0) AS night_cm_loaded_var_a,
    COALESCE(n.night_cm_loaded_var_b, 0.0) AS night_cm_loaded_var_b,
    COALESCE(n.night_on_time_orders, 0) AS night_on_time_orders,
    COALESCE(n.night_free_fee_orders, 0) AS night_free_fee_orders,
    COALESCE(d.post_day_orders, 0) AS post_day_orders,
    COALESCE(d.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(d.post_day_cm, 0.0) AS post_day_cm
FROM raw_experiment_assignment e
JOIN raw_customers c ON e.customer_id = c.customer_id
LEFT JOIN pre p ON e.customer_id = p.customer_id
LEFT JOIN post_night n ON e.customer_id = n.customer_id
LEFT JOIN post_day d ON e.customer_id = d.customer_id;

-- Weekly experiment table (Weeks 9..16) for novelty-effect analysis
CREATE OR REPLACE TABLE exp_weekly_user AS
WITH weeks AS (
    SELECT UNNEST(RANGE(9, 17)) AS week_num
),
wk_orders AS (
    SELECT
        customer_id,
        week_num,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv,
        SUM(cm_before_store_var_a) AS night_cm_before_store,
        SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS night_on_time_orders
    FROM fact_order_economics
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id, week_num
)
SELECT
    e.customer_id,
    e.experiment_group,
    w.week_num,
    COALESCE(o.night_orders, 0) AS night_orders,
    (COALESCE(o.night_orders, 0) >= 1) AS converted,
    COALESCE(o.night_gmv, 0.0) AS night_gmv,
    COALESCE(o.night_cm_before_store, 0.0) AS night_cm_before_store,
    COALESCE(o.night_on_time_orders, 0) AS night_on_time_orders
FROM raw_experiment_assignment e
CROSS JOIN weeks w
LEFT JOIN wk_orders o
    ON e.customer_id = o.customer_id AND w.week_num = o.week_num;
