-- ============================================================================
-- 02_unit_economics.sql
-- M2: Store-Night Spine + Order-Level Contribution Margin Build-Up
-- Cost sheet parameters loaded in raw_cost_sheet (0.22 margin, 7.0 pkg, 2300 store-night)
-- ============================================================================

-- Full store-night spine: 16 night-enabled stores x 56 nights (2026-09-28 .. 2026-11-22 IST)
CREATE OR REPLACE TABLE store_night_spine AS
WITH night_dates AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM GENERATE_SERIES(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
night_stores AS (
    SELECT store_id, city
    FROM raw_stores
    WHERE night_enabled = TRUE
),
night_order_counts AS (
    SELECT
        store_id,
        order_date_ist AS night_date,
        COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY 1, 2
)
SELECT
    ns.store_id,
    ns.city,
    nd.night_date,
    CAST(FLOOR(DATEDIFF('day', DATE '2026-08-03', nd.night_date) / 7) AS INTEGER) + 1 AS week_num,
    COALESCE(noc.night_orders, 0) AS night_orders,
    cs.night_store_cost_per_store_per_night_inr AS store_night_cost_inr,
    CASE
        WHEN COALESCE(noc.night_orders, 0) > 0
            THEN cs.night_store_cost_per_store_per_night_inr / noc.night_orders
        ELSE NULL
    END AS allocated_cost_per_order_inr
FROM night_stores ns
CROSS JOIN night_dates nd
CROSS JOIN raw_cost_sheet cs
LEFT JOIN night_order_counts noc
    ON ns.store_id = noc.store_id AND nd.night_date = noc.night_date;

-- Enriched order-level economics table (all 16 weeks; night store cost applies only since launch)
CREATE OR REPLACE TABLE fact_order_economics AS
SELECT
    o.*,
    cs.gross_margin_on_goods,
    cs.packaging_cost_per_order AS packaging_cost,
    rc.rider_cost_per_order AS rider_cost,
    CASE
        WHEN o.since_launch AND o.is_night
            THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0)
        ELSE 0.0
    END AS night_store_cost_allocated,
    -- Variant A (Primary - exact cost_sheet.json formula): 22% * (GMV - discount) + delivery_fee
    (cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue_var_a,
    (cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order
        - cs.packaging_cost_per_order AS cm_before_store_var_a,
    (cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order
        - cs.packaging_cost_per_order
        - CASE WHEN o.since_launch AND o.is_night THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0) ELSE 0.0 END
        AS contribution_margin_var_a,
    -- Variant B (Sensitivity: 22% margin lost on refunded GMV)
    (cs.gross_margin_on_goods * (o.gmv - o.refund_gmv - o.discount) + o.delivery_fee) AS net_revenue_var_b,
    (cs.gross_margin_on_goods * (o.gmv - o.refund_gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order
        - cs.packaging_cost_per_order
        - CASE WHEN o.since_launch AND o.is_night THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0) ELSE 0.0 END
        AS contribution_margin_var_b,
    -- Variant C (Sensitivity: worst-case 100% unrecovered refund write-off)
    (cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.refund_gmv)
        - rc.rider_cost_per_order
        - cs.packaging_cost_per_order
        - CASE WHEN o.since_launch AND o.is_night THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0) ELSE 0.0 END
        AS contribution_margin_var_c
FROM clean_delivered_orders o
CROSS JOIN raw_cost_sheet cs
LEFT JOIN raw_cost_rider_by_hour rc
    ON o.order_hour_ist = rc.hour
LEFT JOIN store_night_spine sn
    ON o.store_id = sn.store_id
    AND o.order_date_ist = sn.night_date
    AND o.since_launch = TRUE
    AND o.is_night = TRUE;
