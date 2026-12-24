-- ============================================================================
-- 03_business_questions.sql
-- M3: Standalone, copy-pasteable DuckDB SQL queries for all 12 business questions
-- ============================================================================

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_all_16w
FROM clean_delivered_orders;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY city
ORDER BY city_rank;

-- Q3: What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;

-- Q5: What is the on-time % (delivered within promised minutes) for night and day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;

-- Q6: Contribution margin per order for night and day orders since launch
-- Includes night store fixed cost from full store_night_spine (including 0-order store-nights)
WITH order_agg AS (
    SELECT
        CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
        COUNT(*) AS orders,
        SUM(net_revenue_var_a) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(cm_before_store_var_a) AS total_cm_before_store
    FROM fact_order_economics
    WHERE since_launch = TRUE
    GROUP BY 1
),
store_cost AS (
    SELECT
        'Night' AS period,
        SUM(store_night_cost_inr) AS total_night_store_cost
    FROM store_night_spine
)
SELECT
    o.period,
    o.orders,
    ROUND(o.total_net_revenue / o.orders, 2) AS net_revenue_per_order,
    ROUND(o.total_rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.total_packaging_cost / o.orders, 2) AS packaging_cost_per_order,
    ROUND(COALESCE(s.total_night_store_cost, 0.0) / o.orders, 2) AS night_store_cost_per_order,
    ROUND((o.total_cm_before_store - COALESCE(s.total_night_store_cost, 0.0)) / o.orders, 2) AS contribution_margin_per_order
FROM order_agg o
LEFT JOIN store_cost s ON o.period = s.period
ORDER BY o.period DESC;

-- Q7: Which city has the most negative contribution margin per night order?
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(cm_before_store_var_a) AS total_cm_before_store
    FROM fact_order_economics
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY city
),
city_store_cost AS (
    SELECT
        city,
        SUM(store_night_cost_inr) AS total_night_store_cost
    FROM store_night_spine
    GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    ROUND(o.total_cm_before_store / o.night_orders, 2) AS cm_before_store_per_order,
    ROUND(s.total_night_store_cost / o.night_orders, 2) AS store_cost_per_order,
    ROUND((o.total_cm_before_store - s.total_night_store_cost) / o.night_orders, 2) AS contribution_margin_per_order
FROM city_orders o
JOIN city_store_cost s ON o.city = s.city
ORDER BY contribution_margin_per_order ASC;

-- Q8: Night repeat rate (% of customers with >=1 night order since launch who placed 2 or more)
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 4) AS refund_rate_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;

-- Q10: How many duplicate order rows did you remove?
SELECT
    COUNT(*) AS duplicate_rows_removed_dedup_first,
    SUM(CASE WHEN is_test = FALSE THEN 1 ELSE 0 END) AS duplicate_rows_removed_excluding_test
FROM audit_duplicate_rows;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT COUNT(*) AS raw_utc_rows
FROM stg_orders_standardized
WHERE is_utc_source = TRUE;

-- Q12: Experiment — night orders per assigned user in free_delivery vs control, and % lift
WITH user_night AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(o.night_orders, 0) AS night_orders
    FROM raw_experiment_assignment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM clean_delivered_orders
        WHERE since_launch = TRUE AND is_night = TRUE
        GROUP BY customer_id
    ) o ON e.customer_id = o.customer_id
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(CAST(night_orders AS DOUBLE)) AS night_orders_per_user
    FROM user_night
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(100.0 * (
        MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_user END) OVER ()
        / NULLIF(MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER (), 0)
        - 1.0
    ), 2) AS lift_pct
FROM grp
ORDER BY experiment_group DESC;
