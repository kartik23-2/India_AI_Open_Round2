-- ============================================================================
-- 01_clean_orders.sql
-- M1: Data Quality & Cleaning Pipeline (DuckDB SQL)
-- Raw tables loaded by scripts/build_warehouse.py:
--   raw_orders, raw_customers, raw_stores, raw_riders,
--   raw_experiment_assignment, raw_cost_rider_by_hour, raw_cost_sheet
-- ============================================================================

-- Step 1: Parse raw timestamps to IST, standardize city spellings, assign raw_row_num
CREATE OR REPLACE TABLE stg_orders_standardized AS
SELECT
    ROW_NUMBER() OVER () AS raw_row_num,
    TRIM(order_id) AS order_id,
    TRIM(customer_id) AS customer_id,
    TRIM(store_id) AS store_id,
    TRIM(rider_id) AS rider_id,
    city AS city_raw,
    CASE TRIM(LOWER(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE TRIM(city)
    END AS city,
    created_at AS created_at_raw,
    source_system,
    (source_system = 'legacy_pos' OR created_at LIKE '%Z') AS is_utc_source,
    CASE
        WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z'
            THEN CAST(REPLACE(REPLACE(created_at, 'T', ' '), 'Z', '') AS TIMESTAMP) + INTERVAL 330 MINUTE
        ELSE CAST(REPLACE(created_at, 'T', ' ') AS TIMESTAMP)
    END AS created_at_ist,
    TRIM(UPPER(status)) AS status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    NULLIF(TRIM(promo_code), '') AS promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    TRY_CAST(delivered_minutes AS DOUBLE) AS delivered_minutes,
    CAST(is_test AS BOOLEAN) AS is_test
FROM raw_orders;

-- Step 2: Deduplicate on order_id (handles BOTH exact & cross-format duplicates!)
-- Deterministic tie-break: prefer 'app' (native IST) over 'legacy_pos', then earliest row
CREATE OR REPLACE TABLE stg_orders_ranked AS
SELECT
    *,
    ROW_NUMBER() OVER (
        PARTITION BY order_id
        ORDER BY
            created_at_ist ASC,
            CASE WHEN source_system = 'app' THEN 0 ELSE 1 END ASC,
            raw_row_num ASC
    ) AS dup_rn
FROM stg_orders_standardized;

CREATE OR REPLACE TABLE stg_orders_dedup AS
SELECT * EXCLUDE (dup_rn)
FROM stg_orders_ranked
WHERE dup_rn = 1;

-- Step 3: Archive duplicate rows & test rows for full auditability
CREATE OR REPLACE TABLE audit_duplicate_rows AS
SELECT * FROM stg_orders_ranked WHERE dup_rn > 1;

CREATE OR REPLACE TABLE audit_test_rows AS
SELECT * FROM stg_orders_dedup WHERE is_test = TRUE;

-- Step 4: Separate valid non-test records by status
CREATE OR REPLACE TABLE stg_cancelled_orders AS
SELECT * FROM stg_orders_dedup
WHERE is_test = FALSE AND status = 'CANCELLED';

CREATE OR REPLACE TABLE stg_refunds_agg AS
SELECT
    REGEXP_REPLACE(order_id, '-R$', '') AS base_order_id,
    COUNT(*) AS refund_row_count,
    SUM(ABS(gmv)) AS refund_gmv,
    MIN(created_at_ist) AS refund_created_at_ist,
    MAX(source_system) AS refund_source_system
FROM stg_orders_dedup
WHERE is_test = FALSE AND status = 'REFUNDED'
GROUP BY 1;

-- Step 5: Clean delivered orders with refund attribution joined on parent order_id
CREATE OR REPLACE TABLE clean_delivered_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.city_raw,
    o.created_at_raw,
    o.created_at_ist,
    o.source_system,
    o.is_utc_source,
    CAST(o.created_at_ist AS DATE) AS order_date_ist,
    CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) AS order_hour_ist,
    CAST(FLOOR(DATEDIFF('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7) AS INTEGER) + 1 AS week_num,
    DATE_TRUNC('week', CAST(o.created_at_ist AS DATE)) AS week_start_date,
    DAYNAME(o.created_at_ist) AS day_of_week,
    EXTRACT(ISODOW FROM o.created_at_ist) AS iso_dow,
    (EXTRACT(HOUR FROM o.created_at_ist) >= 0 AND EXTRACT(HOUR FROM o.created_at_ist) < 4) AS is_night,
    CASE
        WHEN EXTRACT(HOUR FROM o.created_at_ist) < 4  THEN '00-04 Night'
        WHEN EXTRACT(HOUR FROM o.created_at_ist) < 6  THEN '04-06 Early Morning'
        WHEN EXTRACT(HOUR FROM o.created_at_ist) < 22 THEN '06-22 Daytime'
        ELSE '22-24 Late Evening'
    END AS hour_band,
    (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS since_launch,
    o.gmv,
    o.discount,
    o.delivery_fee,
    COALESCE(o.promo_code, 'NONE') AS promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
    COALESCE(r.refund_gmv, 0.0) AS refund_gmv,
    COALESCE(r.refund_row_count, 0) AS refund_row_count,
    (COALESCE(r.refund_gmv, 0.0) > 0) AS is_refunded,
    r.refund_created_at_ist,
    (o.gmv - COALESCE(r.refund_gmv, 0.0)) AS net_gmv,
    s.night_enabled,
    c.signup_date,
    e.experiment_group,
    e.assigned_at
FROM stg_orders_dedup o
LEFT JOIN stg_refunds_agg r ON o.order_id = r.base_order_id
LEFT JOIN raw_stores s ON o.store_id = s.store_id
LEFT JOIN raw_customers c ON o.customer_id = c.customer_id
LEFT JOIN raw_experiment_assignment e ON o.customer_id = e.customer_id
WHERE o.is_test = FALSE AND o.status = 'DELIVERED';
