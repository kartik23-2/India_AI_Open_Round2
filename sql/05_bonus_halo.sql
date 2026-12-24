-- ============================================================================
-- 05_bonus_halo.sql
-- Bonus 1: Day-order halo / cannibalization analysis
-- ============================================================================

-- User-level pre vs post day orders split by night adoption status AND experiment group
CREATE OR REPLACE TABLE bonus_halo_users AS
SELECT
    customer_id,
    experiment_group,
    city,
    converted_night AS is_night_adopter,
    night_orders,
    pre_day_orders,
    post_day_orders,
    (post_day_orders - pre_day_orders) AS delta_day_orders,
    pre_day_gmv,
    post_day_gmv,
    (post_day_gmv - pre_day_gmv) AS delta_day_gmv,
    post_day_cm
FROM exp_user_level;
