# Zippto Night Owl — The 12 Business Questions (Answer Table)

All answers are computed on **cleaned, delivered, non-test orders** in IST (`since_launch >= 2026-09-28 00:00 IST`, `night = 00:00–04:00 IST`) via DuckDB SQL (`sql/03_business_questions.sql`) and independently cross-verified in pure pandas (`pytest tests/test_reconciliation.py`).

| # | Question | Answer | Notes |
| :---: | :--- | :--- | :--- |
| 1 | Delivered orders after cleaning (all 16 weeks) | **316,981** | Deduplicated on `order_id`, `is_test=FALSE`, `status='DELIVERED'` |
| 2 | Net GMV (GMV − refunds) by city since launch, ranked | #1 Bengaluru: ₹32,123,771.74, #2 Mumbai: ₹29,164,027.49, #3 Gurugram: ₹17,017,372.66, #4 Hyderabad: ₹16,815,852.52 | Refunds attributed via `-R` parent `order_id` |
| 3 | Share of orders since launch that are night (%) | **16.89%** (29,343 / 173,726) | 00:00–04:00 IST on/after 28 Sep 2026 |
| 4 | AOV (GMV) of night and day orders since launch | Night: **₹475.08** · Day: **₹575.30** | Gross GMV before refunds |
| 5 | On-time % (delivered ≤ promised) night vs day | Night: **80.31%** · Day: **66.58%** | Promised: 15 min night vs 10 min day (actual avg 12.51 vs 9.12 min) |
| 6 | Contribution margin / order, night vs day since launch | Night: **₹-21.52** · Day: **₹97.17** | Literal `cost_sheet.json` formula + full 896 store-night spine |
| 7 | City with most negative contribution margin / night order | **Hyderabad** (**₹-52.14**/order) | Full ranking: Hyderabad ₹-52.14, Gurugram ₹-50.65, Mumbai ₹-9.41, Bengaluru ₹-1.77 |
| 8 | Night repeat rate (≥2 night orders since launch) | **85.72%** (7,687 / 8,968) | Customers with ≥1 delivered night order |
| 9 | Refund rate (refunded GMV % of GMV) night vs day | Night: **2.72%** · Day: **1.81%** | Joined via `-R` suffix to parent order |
| 10 | Duplicate order rows removed | **3,702** *(dedup-first)* | If `is_test` removed first: 3,685; exact-match only: 1,133 |
| 11 | Raw rows with timestamps stamped in UTC | **102,224** | All `legacy_pos` rows ending in `Z` |
| 12 | Night orders/assigned user (free delivery vs control) & % lift | Free: **0.7467** · Ctrl: **0.6501** · Lift: **+14.85%** | ITT denominator: 21,098 vs 20,902 users |

---

## Exact SQL Queries (`sql/03_business_questions.sql`)

### Q1. Delivered orders after cleaning (all 16 weeks)
```sql
SELECT COUNT(*) AS delivered_orders_all_16w
FROM clean_delivered_orders;
```

### Q2. Net GMV (GMV − refunds) by city since launch, ranked
```sql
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
```

### Q3. Share of orders since launch that are night (%)
```sql
SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE;
```

### Q4. AOV (GMV) of night and day orders since launch
```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;
```

### Q5. On-time % (delivered ≤ promised) night vs day
```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;
```

### Q6. Contribution margin / order, night vs day since launch
```sql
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
```

### Q7. City with most negative contribution margin / night order
```sql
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
```

### Q8. Night repeat rate (≥2 night orders since launch)
```sql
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
```

### Q9. Refund rate (refunded GMV % of GMV) night vs day
```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 4) AS refund_rate_pct
FROM clean_delivered_orders
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1 DESC;
```

### Q10. Duplicate order rows removed
```sql
SELECT
    COUNT(*) AS duplicate_rows_removed_dedup_first,
    SUM(CASE WHEN is_test = FALSE THEN 1 ELSE 0 END) AS duplicate_rows_removed_excluding_test
FROM audit_duplicate_rows;
```

### Q11. Raw rows with timestamps stamped in UTC
```sql
SELECT COUNT(*) AS raw_utc_rows
FROM stg_orders_standardized
WHERE is_utc_source = TRUE;
```

### Q12. Night orders/assigned user (free delivery vs control) & % lift
```sql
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
```
