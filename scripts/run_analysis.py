"""Comprehensive analytics engine for Zippto Night Owl (M1–M4 + Bonus).

Reads the DuckDB warehouse built by scripts/build_warehouse.py, executes all
analyses, saves reproducible JSON/Parquet outputs to data/processed/, generates
report/answer_table.md, and renders publication-quality figures into
report/figures/ for the full report PDF and 1-page CFO memo.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.holtwinters import ExponentialSmoothing

REPO_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = REPO_ROOT / "data" / "zippto.duckdb"
SQL_DIR = REPO_ROOT / "sql"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
FIG_DIR = REPO_ROOT / "report" / "figures"
REPORT_DIR = REPO_ROOT / "report"

# Consistent Zippto Night Owl palette
NAVY = "#0F172A"
SLATE = "#475569"
INDIGO = "#4F46E5"
TEAL = "#0D9488"
AMBER = "#D97706"
CORAL = "#DC2626"
SKY = "#0284C7"
MUTED = "#94A3B8"
BG_LIGHT = "#F8FAFC"

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.edgecolor": "#CBD5E1",
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def bootstrap_diff_ci(
    x_treat: np.ndarray,
    x_ctrl: np.ndarray,
    n_boot: int = 4000,
    seed: int = 42,
    alpha: float = 0.05,
) -> tuple[float, float, float]:
    """Bootstrap CI for mean(treat) - mean(ctrl)."""
    rng = np.random.default_rng(seed)
    n1, n0 = len(x_treat), len(x_ctrl)
    # Vectorized chunked bootstrap to keep memory low
    diffs = np.empty(n_boot, dtype=np.float64)
    chunk = 200
    for i in range(0, n_boot, chunk):
        m = min(chunk, n_boot - i)
        idx1 = rng.integers(0, n1, size=(m, n1))
        idx0 = rng.integers(0, n0, size=(m, n0))
        diffs[i : i + m] = x_treat[idx1].mean(axis=1) - x_ctrl[idx0].mean(axis=1)
    est = float(x_treat.mean() - x_ctrl.mean())
    lo, hi = np.quantile(diffs, [alpha / 2, 1 - alpha / 2])
    return est, float(lo), float(hi)


def two_prop_z_test(k1: int, n1: int, k0: int, n0: int) -> dict:
    p1 = k1 / n1
    p0 = k0 / n0
    p_pool = (k1 + k0) / (n1 + n0)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n0))
    se_unpool = math.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    z = (p1 - p0) / se_pool if se_pool > 0 else 0.0
    p_val = float(2 * (1 - stats.norm.cdf(abs(z))))
    ci_lo = (p1 - p0) - 1.96 * se_unpool
    ci_hi = (p1 - p0) + 1.96 * se_unpool
    return {
        "treat": float(p1),
        "control": float(p0),
        "diff": float(p1 - p0),
        "rel_lift_pct": float(100.0 * (p1 / p0 - 1.0)) if p0 > 0 else None,
        "z_stat": float(z),
        "p_value": p_val,
        "ci_95_low": float(ci_lo),
        "ci_95_high": float(ci_hi),
    }


def holm_bonferroni(p_values: list[float]) -> list[float]:
    m = len(p_values)
    order = np.argsort(p_values)
    adj = np.empty(m, dtype=float)
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = (m - rank) * p_values[idx]
        running_max = max(running_max, val)
        adj[idx] = min(1.0, running_max)
    return adj.tolist()


def cluster_ratio_diff(
    df_treat: pd.DataFrame,
    df_ctrl: pd.DataFrame,
    num_col: str,
    den_col: str,
) -> dict:
    """Delta-method user-clustered ratio estimator (e.g., AOV = sum(gmv)/sum(orders))."""
    def stats_one(df: pd.DataFrame):
        y = df[num_col].to_numpy(dtype=np.float64)
        n = df[den_col].to_numpy(dtype=np.float64)
        k = len(df)
        mu_y, mu_n = y.mean(), n.mean()
        ratio = mu_y / mu_n
        # Influence function per user
        resid = (y - ratio * n) / mu_n
        var = float(np.var(resid, ddof=1) / k)
        return float(ratio), var

    r1, v1 = stats_one(df_treat)
    r0, v0 = stats_one(df_ctrl)
    diff = r1 - r0
    se = math.sqrt(v1 + v0)
    z = diff / se if se > 0 else 0.0
    p_val = float(2 * (1 - stats.norm.cdf(abs(z))))
    return {
        "treat": r1,
        "control": r0,
        "diff": diff,
        "rel_lift_pct": float(100.0 * (r1 / r0 - 1.0)) if r0 != 0 else None,
        "se": se,
        "z_stat": float(z),
        "p_value": p_val,
        "ci_95_low": float(diff - 1.96 * se),
        "ci_95_high": float(diff + 1.96 * se),
    }


def extract_sql_queries() -> dict[str, str]:
    text = (SQL_DIR / "03_business_questions.sql").read_text(encoding="utf-8")
    blocks: dict[str, str] = {}
    parts = text.split("-- Q")
    for part in parts[1:]:
        header, _, body = part.partition("\n")
        qnum = "Q" + header.split(":")[0].strip()
        sql_body = body.strip()
        # Strip trailing semicolons for display uniformity
        blocks[qnum] = sql_body
    return blocks


def run_all() -> dict:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    results: dict = {}

    try:
        # ------------------------------------------------------------------
        # M1: DATA QUALITY DEEP DIVE
        # ------------------------------------------------------------------
        raw_total = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
        dup_breakdown = con.execute(
            """
            WITH pair_stats AS (
                SELECT
                    order_id,
                    COUNT(DISTINCT city_raw) AS diff_city,
                    COUNT(DISTINCT source_system) AS diff_src,
                    COUNT(DISTINCT created_at_raw) AS diff_ts,
                    COUNT(DISTINCT gmv) AS diff_gmv,
                    COUNT(DISTINCT status) AS diff_status,
                    BOOL_OR(is_test) AS any_test,
                    MIN(status) AS order_status
                FROM stg_orders_standardized
                GROUP BY order_id
                HAVING COUNT(*) > 1
            )
            SELECT
                COUNT(*) AS total_dup_pairs,
                SUM(CASE WHEN diff_city = 1 AND diff_src = 1 AND diff_ts = 1 THEN 1 ELSE 0 END) AS exact_match_pairs,
                SUM(CASE WHEN diff_city > 1 THEN 1 ELSE 0 END) AS diff_city_pairs,
                SUM(CASE WHEN diff_src > 1 THEN 1 ELSE 0 END) AS diff_src_ts_pairs,
                SUM(CASE WHEN diff_gmv > 1 OR diff_status > 1 THEN 1 ELSE 0 END) AS diff_value_pairs,
                SUM(CASE WHEN any_test THEN 1 ELSE 0 END) AS test_dup_pairs,
                SUM(CASE WHEN order_status = 'DELIVERED' THEN 1 ELSE 0 END) AS deliv_dup_pairs,
                SUM(CASE WHEN order_status = 'REFUNDED' THEN 1 ELSE 0 END) AS ref_dup_pairs,
                SUM(CASE WHEN order_status = 'CANCELLED' THEN 1 ELSE 0 END) AS canc_dup_pairs
            FROM pair_stats
            """
        ).fetchdf().iloc[0].to_dict()

        utc_midnight_shift = con.execute(
            """
            WITH shifted AS (
                SELECT
                    is_utc_source,
                    EXTRACT(HOUR FROM CAST(REPLACE(REPLACE(created_at_raw, 'T', ' '), 'Z', '') AS TIMESTAMP)) AS raw_h,
                    EXTRACT(HOUR FROM created_at_ist) AS ist_h
                FROM stg_orders_dedup
                WHERE is_test = FALSE AND status = 'DELIVERED'
                  AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
            )
            SELECT
                COUNT(*) AS post_launch_deliv,
                SUM(CASE WHEN is_utc_source THEN 1 ELSE 0 END) AS post_launch_utc_deliv,
                SUM(CASE WHEN ist_h < 4 THEN 1 ELSE 0 END) AS true_night_ist,
                SUM(CASE WHEN raw_h < 4 THEN 1 ELSE 0 END) AS naive_night_unconverted,
                SUM(CASE WHEN is_utc_source AND ist_h < 4 AND raw_h >= 4 THEN 1 ELSE 0 END) AS rescued_into_night,
                SUM(CASE WHEN is_utc_source AND raw_h < 4 AND ist_h >= 4 THEN 1 ELSE 0 END) AS removed_from_night
            FROM shifted
            """
        ).fetchdf().iloc[0].to_dict()

        city_audit = con.execute(
            "SELECT city_raw, city AS city_canonical, COUNT(*) AS raw_rows FROM stg_orders_standardized GROUP BY 1, 2 ORDER BY 2, 3 DESC"
        ).fetchdf()

        test_audit = con.execute(
            """
            SELECT
                COUNT(*) AS raw_test_rows,
                SUM(CASE WHEN status = 'DELIVERED' THEN 1 ELSE 0 END) AS raw_test_deliv,
                SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS raw_test_canc
            FROM stg_orders_standardized WHERE is_test = TRUE
            """
        ).fetchdf().iloc[0].to_dict()

        test_dedup_audit = con.execute(
            "SELECT COUNT(*) AS dedup_test_rows FROM audit_test_rows"
        ).fetchone()[0]

        refund_audit = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM stg_orders_standardized WHERE status = 'REFUNDED' AND is_test = FALSE) AS raw_refund_rows,
                COUNT(*) AS unique_refund_rows,
                ROUND(MIN(r.refund_gmv / o.gmv), 4) AS min_ratio,
                ROUND(AVG(r.refund_gmv / o.gmv), 4) AS mean_ratio,
                ROUND(MAX(r.refund_gmv / o.gmv), 4) AS max_ratio,
                SUM(CASE WHEN ABS(r.refund_gmv / o.gmv - 1.0) < 0.001 THEN 1 ELSE 0 END) AS full_refunds,
                SUM(CASE WHEN ABS(r.refund_gmv / o.gmv - 1.0) >= 0.001 THEN 1 ELSE 0 END) AS partial_refunds
            FROM stg_refunds_agg r
            JOIN clean_delivered_orders o ON r.base_order_id = o.order_id
            """
        ).fetchdf().iloc[0].to_dict()

        cancelled_count = con.execute("SELECT COUNT(*) FROM stg_cancelled_orders").fetchone()[0]
        clean_deliv_count = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]
        raw_utc_rows = con.execute("SELECT COUNT(*) FROM stg_orders_standardized WHERE is_utc_source").fetchone()[0]
        dup_test_first = con.execute(
            "SELECT COUNT(*) FROM audit_duplicate_rows WHERE is_test = FALSE"
        ).fetchone()[0]

        # Pre-launch midnight check
        pre_launch_night_deliv = con.execute(
            "SELECT COUNT(*) FROM clean_delivered_orders WHERE since_launch = FALSE AND is_night = TRUE"
        ).fetchone()[0]
        pre_launch_raw_night = con.execute(
            "SELECT COUNT(*) FROM stg_orders_standardized WHERE created_at_ist < TIMESTAMP '2026-09-28 00:00:00' AND EXTRACT(HOUR FROM created_at_ist) < 4"
        ).fetchone()[0]

        # Check timestamps of duplicate pairs after IST conversion
        dup_ist_mismatch = con.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT order_id
                FROM stg_orders_standardized
                GROUP BY order_id
                HAVING COUNT(*) > 1 AND COUNT(DISTINCT created_at_ist) > 1
            )
            """
        ).fetchone()[0]

        results["m1"] = {
            "raw_total_rows": int(raw_total),
            "clean_delivered_all_16w": int(clean_deliv_count),
            "cancelled_non_test_dedup": int(cancelled_count),
            "raw_utc_rows": int(raw_utc_rows),
            "dup_removed_dedup_first": int(dup_breakdown["total_dup_pairs"]),
            "dup_removed_test_first": int(dup_test_first),
            "dup_ist_timestamp_mismatch_pairs": int(dup_ist_mismatch),
            "dup_breakdown": {k: int(v) for k, v in dup_breakdown.items()},
            "utc_midnight_shift": {k: int(v) for k, v in utc_midnight_shift.items()},
            "test_audit": {**{k: int(v) for k, v in test_audit.items()}, "dedup_test_rows": int(test_dedup_audit)},
            "refund_audit": {k: (float(v) if isinstance(v, (float, np.floating)) else int(v)) for k, v in refund_audit.items()},
            "pre_launch_night_deliv": int(pre_launch_night_deliv),
            "pre_launch_raw_night": int(pre_launch_raw_night),
            "city_variants_raw": int(len(city_audit)),
            "city_mapping": city_audit.to_dict(orient="records"),
        }

        # ------------------------------------------------------------------
        # M2: UNIT ECONOMICS (SINCE LAUNCH)
        # ------------------------------------------------------------------
        ue_period = con.execute(
            """
            SELECT
                CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (04-24)' END AS period,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS avg_gmv,
                ROUND(AVG(discount), 2) AS avg_discount,
                ROUND(AVG(gmv - discount), 2) AS avg_net_order_value,
                ROUND(AVG(gross_margin_on_goods * (gmv - discount)), 2) AS avg_goods_margin,
                ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(net_revenue_var_a), 2) AS avg_net_revenue,
                ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
                ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
                ROUND(AVG(cm_before_store_var_a), 2) AS avg_cm_before_store,
                ROUND(AVG(night_store_cost_allocated), 2) AS avg_store_cost,
                ROUND(AVG(contribution_margin_var_a), 2) AS avg_cm_var_a,
                ROUND(AVG(contribution_margin_var_b), 2) AS avg_cm_var_b,
                ROUND(AVG(contribution_margin_var_c), 2) AS avg_cm_var_c,
                ROUND(SUM(contribution_margin_var_a), 2) AS total_cm_var_a,
                ROUND(SUM(contribution_margin_var_b), 2) AS total_cm_var_b,
                ROUND(SUM(contribution_margin_var_c), 2) AS total_cm_var_c,
                ROUND(SUM(gmv), 2) AS total_gmv,
                ROUND(SUM(refund_gmv), 2) AS total_refund_gmv,
                ROUND(SUM(net_gmv), 2) AS total_net_gmv,
                ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
                ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
            FROM fact_order_economics
            WHERE since_launch = TRUE
            GROUP BY 1
            ORDER BY 1 DESC
            """
        ).fetchdf()

        ue_hour_band = con.execute(
            """
            SELECT
                hour_band,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(discount), 2) AS avg_discount,
                ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(net_revenue_var_a), 2) AS net_rev_per_order,
                ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
                ROUND(AVG(packaging_cost), 2) AS pkg_cost_per_order,
                ROUND(AVG(night_store_cost_allocated), 2) AS store_cost_per_order,
                ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
                ROUND(AVG(contribution_margin_var_b), 2) AS cm_var_b,
                ROUND(AVG(contribution_margin_var_c), 2) AS cm_var_c,
                ROUND(SUM(contribution_margin_var_a), 2) AS total_cm_var_a,
                ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
                ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
            FROM fact_order_economics
            WHERE since_launch = TRUE
            GROUP BY hour_band
            ORDER BY hour_band
            """
        ).fetchdf()

        ue_city_night = con.execute(
            """
            WITH sn AS (
                SELECT city, COUNT(*) AS store_nights, SUM(store_night_cost_inr) AS fixed_cost
                FROM store_night_spine GROUP BY city
            )
            SELECT
                o.city,
                COUNT(*) AS night_orders,
                sn.store_nights,
                ROUND(COUNT(*) * 1.0 / sn.store_nights, 2) AS orders_per_store_night,
                ROUND(AVG(o.gmv), 2) AS aov,
                ROUND(AVG(o.discount), 2) AS avg_discount,
                ROUND(AVG(o.delivery_fee), 2) AS avg_delivery_fee,
                ROUND(AVG(o.net_revenue_var_a), 2) AS net_rev_per_order,
                ROUND(AVG(o.rider_cost), 2) AS rider_cost,
                ROUND(AVG(o.packaging_cost), 2) AS pkg_cost,
                ROUND(AVG(o.cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(sn.fixed_cost / COUNT(*), 2) AS store_cost_per_order,
                ROUND((SUM(o.cm_before_store_var_a) - sn.fixed_cost) / COUNT(*), 2) AS cm_var_a,
                ROUND(AVG(o.contribution_margin_var_b), 2) AS cm_var_b,
                ROUND(AVG(o.contribution_margin_var_c), 2) AS cm_var_c,
                ROUND(SUM(o.cm_before_store_var_a) - sn.fixed_cost, 2) AS total_cm_var_a,
                ROUND(100.0 * AVG(CASE WHEN o.is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
                ROUND(100.0 * SUM(o.refund_gmv) / SUM(o.gmv), 2) AS refund_rate_pct
            FROM fact_order_economics o
            JOIN sn ON o.city = sn.city
            WHERE o.since_launch = TRUE AND o.is_night = TRUE
            GROUP BY o.city, sn.store_nights, sn.fixed_cost
            ORDER BY cm_var_a ASC
            """
        ).fetchdf()

        ue_city_hour_band = con.execute(
            """
            SELECT
                city,
                hour_band,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
                ROUND(SUM(contribution_margin_var_a), 2) AS total_cm_var_a
            FROM fact_order_economics
            WHERE since_launch = TRUE
            GROUP BY 1, 2
            ORDER BY 1, 2
            """
        ).fetchdf()

        ue_hourly = con.execute(
            """
            SELECT
                order_hour_ist AS hour,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(rider_cost), 2) AS rider_cost,
                ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
                ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM fact_order_economics
            WHERE since_launch = TRUE
            GROUP BY 1
            ORDER BY 1
            """
        ).fetchdf()

        ue_store_night = con.execute(
            """
            WITH sn AS (
                SELECT store_id, city, COUNT(*) AS store_nights, SUM(store_night_cost_inr) AS fixed_cost
                FROM store_night_spine GROUP BY 1, 2
            )
            SELECT
                o.store_id,
                o.city,
                COUNT(*) AS night_orders,
                ROUND(COUNT(*) * 1.0 / sn.store_nights, 2) AS orders_per_store_night,
                ROUND(AVG(o.gmv), 2) AS aov,
                ROUND(AVG(o.cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(sn.fixed_cost / COUNT(*), 2) AS store_cost_per_order,
                ROUND(AVG(o.contribution_margin_var_a), 2) AS cm_var_a,
                ROUND(SUM(o.contribution_margin_var_a), 2) AS total_cm_var_a,
                ROUND(100.0 * AVG(CASE WHEN o.is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM fact_order_economics o
            JOIN sn ON o.store_id = sn.store_id
            WHERE o.since_launch = TRUE AND o.is_night = TRUE
            GROUP BY o.store_id, o.city, sn.store_nights, sn.fixed_cost
            ORDER BY cm_var_a ASC
            """
        ).fetchdf()

        ue_weekly_night = con.execute(
            """
            SELECT
                week_num,
                COUNT(*) AS night_orders,
                ROUND(COUNT(*) / (16.0 * 7.0), 2) AS orders_per_store_night,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(discount), 2) AS avg_discount,
                ROUND(AVG(delivery_fee), 2) AS avg_fee,
                ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(AVG(night_store_cost_allocated), 2) AS store_cost_per_order,
                ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
                ROUND(SUM(contribution_margin_var_a), 2) AS total_cm_var_a,
                ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM fact_order_economics
            WHERE since_launch = TRUE AND is_night = TRUE
            GROUP BY week_num
            ORDER BY week_num
            """
        ).fetchdf()

        ue_promo_night = con.execute(
            """
            SELECT
                promo_code,
                COUNT(*) AS night_orders,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(discount), 2) AS avg_discount,
                ROUND(AVG(delivery_fee), 2) AS avg_fee,
                ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
                ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a
            FROM fact_order_economics
            WHERE since_launch = TRUE AND is_night = TRUE
            GROUP BY promo_code
            ORDER BY night_orders DESC
            """
        ).fetchdf()

        # Breakeven math for night orders
        n_row = ue_period[ue_period["period"] == "Night (00-04)"].iloc[0]
        cm_b_store = float(n_row["avg_cm_before_store"])
        store_fixed = 2300.0
        cur_orders_sn = float(n_row["orders"]) / 896.0
        be_orders_sn = store_fixed / cm_b_store if cm_b_store > 0 else float("inf")
        # Breakeven AOV holding current orders/store-night, discount, delivery fee, rider & pkg fixed
        avg_disc = float(n_row["avg_discount"])
        avg_fee = float(n_row["avg_delivery_fee"])
        avg_rider = float(n_row["avg_rider_cost"])
        avg_pkg = float(n_row["avg_packaging_cost"])
        avg_store = float(n_row["avg_store_cost"])
        be_aov_total = (avg_rider + avg_pkg + avg_store - avg_fee) / 0.22 + avg_disc
        be_aov_var = (avg_rider + avg_pkg - avg_fee) / 0.22 + avg_disc
        extra_fee_needed = -float(n_row["avg_cm_var_a"])

        results["m2"] = {
            "period": ue_period.to_dict(orient="records"),
            "hour_band": ue_hour_band.to_dict(orient="records"),
            "city_night": ue_city_night.to_dict(orient="records"),
            "city_hour_band": ue_city_hour_band.to_dict(orient="records"),
            "hourly": ue_hourly.to_dict(orient="records"),
            "store_night": ue_store_night.to_dict(orient="records"),
            "weekly_night": ue_weekly_night.to_dict(orient="records"),
            "promo_night": ue_promo_night.to_dict(orient="records"),
            "breakeven": {
                "current_orders_per_store_night": round(cur_orders_sn, 2),
                "breakeven_orders_per_store_night": round(be_orders_sn, 2),
                "volume_multiplier_needed": round(be_orders_sn / cur_orders_sn, 2) if cur_orders_sn > 0 else None,
                "current_aov": float(n_row["avg_gmv"]),
                "breakeven_aov_variable_only": round(be_aov_var, 2),
                "breakeven_aov_fully_loaded": round(be_aov_total, 2),
                "current_avg_delivery_fee": avg_fee,
                "breakeven_delivery_fee_total": round(avg_fee + extra_fee_needed, 2),
                "store_nights_total": 896,
                "total_fixed_store_cost_inr": 896 * 2300.0,
            },
        }

        # ------------------------------------------------------------------
        # M3: ALL 12 BUSINESS QUESTIONS
        # ------------------------------------------------------------------
        sql_blocks = extract_sql_queries()
        q1 = con.execute(sql_blocks["Q1"]).fetchdf()
        q2 = con.execute(sql_blocks["Q2"]).fetchdf()
        q3 = con.execute(sql_blocks["Q3"]).fetchdf()
        q4 = con.execute(sql_blocks["Q4"]).fetchdf()
        q5 = con.execute(sql_blocks["Q5"]).fetchdf()
        q6 = con.execute(sql_blocks["Q6"]).fetchdf()
        q7 = con.execute(sql_blocks["Q7"]).fetchdf()
        q8 = con.execute(sql_blocks["Q8"]).fetchdf()
        q9 = con.execute(sql_blocks["Q9"]).fetchdf()
        q10 = con.execute(sql_blocks["Q10"]).fetchdf()
        q11 = con.execute(sql_blocks["Q11"]).fetchdf()
        q12 = con.execute(sql_blocks["Q12"]).fetchdf()

        results["m3"] = {
            f"Q{i}": df.to_dict(orient="records")
            for i, df in enumerate([q1, q2, q3, q4, q5, q6, q7, q8, q9, q10, q11, q12], start=1)
        }
        results["m3_sql"] = sql_blocks

        # Save summary parquets for fast dashboard rendering
        ue_period.to_parquet(PROCESSED_DIR / "ue_period.parquet", index=False)
        ue_hour_band.to_parquet(PROCESSED_DIR / "ue_hour_band.parquet", index=False)
        ue_city_night.to_parquet(PROCESSED_DIR / "ue_city_night.parquet", index=False)
        ue_hourly.to_parquet(PROCESSED_DIR / "ue_hourly.parquet", index=False)
        ue_store_night.to_parquet(PROCESSED_DIR / "ue_store_night.parquet", index=False)
        ue_weekly_night.to_parquet(PROCESSED_DIR / "ue_weekly_night.parquet", index=False)

        # ------------------------------------------------------------------
        # M4: EXPERIMENT READOUT
        # ------------------------------------------------------------------
        exp_u = con.execute("SELECT * FROM exp_user_level").fetchdf()
        t_df = exp_u[exp_u["experiment_group"] == "free_delivery"]
        c_df = exp_u[exp_u["experiment_group"] == "control"]
        n_t, n_c = len(t_df), len(c_df)

        # 1. SRM chi-square test (50/50 split)
        chi2_srm, p_srm = stats.chisquare([n_t, n_c], f_exp=[(n_t + n_c) / 2, (n_t + n_c) / 2])

        # 2. Covariate balance (city + tenure)
        city_ct = pd.crosstab(exp_u["experiment_group"], exp_u["city"])
        chi2_city, p_city, _, _ = stats.chi2_contingency(city_ct)
        t_ten, p_ten = stats.ttest_ind(t_df["tenure_days_at_launch"], c_df["tenure_days_at_launch"], equal_var=False)

        # 3. Pre-launch A/A check (Weeks 1–8)
        aa_metrics = {}
        for col, label in [
            ("pre_day_orders", "Pre-launch orders / user"),
            ("pre_day_gmv", "Pre-launch GMV / user (INR)"),
            ("pre_day_discount", "Pre-launch discount / user (INR)"),
            ("pre_day_refund_gmv", "Pre-launch refund GMV / user (INR)"),
        ]:
            ts, pv = stats.ttest_ind(t_df[col], c_df[col], equal_var=False)
            aa_metrics[label] = {
                "treat_mean": round(float(t_df[col].mean()), 4),
                "control_mean": round(float(c_df[col].mean()), 4),
                "diff": round(float(t_df[col].mean() - c_df[col].mean()), 4),
                "t_stat": round(float(ts), 3),
                "p_value": round(float(pv), 4),
            }
        aa_aov = cluster_ratio_diff(t_df[t_df["pre_day_orders"] > 0], c_df[c_df["pre_day_orders"] > 0], "pre_day_gmv", "pre_day_orders")
        aa_ot = cluster_ratio_diff(t_df[t_df["pre_day_orders"] > 0], c_df[c_df["pre_day_orders"] > 0], "pre_day_on_time_orders", "pre_day_orders")
        aa_metrics["Pre-launch AOV (INR)"] = {
            "treat_mean": round(aa_aov["treat"], 2),
            "control_mean": round(aa_aov["control"], 2),
            "diff": round(aa_aov["diff"], 2),
            "t_stat": round(aa_aov["z_stat"], 3),
            "p_value": round(aa_aov["p_value"], 4),
        }
        aa_metrics["Pre-launch On-time rate"] = {
            "treat_mean": round(100 * aa_ot["treat"], 2),
            "control_mean": round(100 * aa_ot["control"], 2),
            "diff": round(100 * aa_ot["diff"], 2),
            "t_stat": round(aa_ot["z_stat"], 3),
            "p_value": round(aa_ot["p_value"], 4),
        }

        # 4. Compliance check (delivery_fee == 0 rate on night & day orders)
        compliance = con.execute(
            """
            SELECT
                experiment_group,
                is_night,
                COUNT(*) AS orders,
                ROUND(100.0 * AVG(CASE WHEN delivery_fee = 0 THEN 1.0 ELSE 0.0 END), 2) AS pct_zero_fee,
                ROUND(AVG(delivery_fee), 2) AS avg_fee
            FROM fact_order_economics
            WHERE since_launch = TRUE
            GROUP BY 1, 2
            ORDER BY 2 DESC, 1 DESC
            """
        ).fetchdf()

        # 5. Primary & Secondary ITT Effects
        def welch_metric(col: str, boot: bool = True) -> dict:
            vt = t_df[col].to_numpy(dtype=np.float64)
            vc = c_df[col].to_numpy(dtype=np.float64)
            ts, pv = stats.ttest_ind(vt, vc, equal_var=False)
            se = math.sqrt(vt.var(ddof=1) / n_t + vc.var(ddof=1) / n_c)
            diff = float(vt.mean() - vc.mean())
            mw_stat, mw_p = stats.mannwhitneyu(vt, vc, alternative="two-sided")
            out = {
                "treat": float(vt.mean()),
                "control": float(vc.mean()),
                "diff": diff,
                "rel_lift_pct": float(100.0 * (vt.mean() / vc.mean() - 1.0)) if vc.mean() != 0 else None,
                "se": float(se),
                "t_stat": float(ts),
                "p_value": float(pv),
                "mann_whitney_p": float(mw_p),
                "ci_95_low": float(diff - 1.96 * se),
                "ci_95_high": float(diff + 1.96 * se),
            }
            if boot:
                _, blo, bhi = bootstrap_diff_ci(vt, vc, n_boot=3000, seed=42)
                out["boot_ci_95_low"] = blo
                out["boot_ci_95_high"] = bhi
            return out

        m_freq = welch_metric("night_orders", boot=True)
        m_conv = two_prop_z_test(int(t_df["converted_night"].sum()), n_t, int(c_df["converted_night"].sum()), n_c)
        m_repeat_itt = two_prop_z_test(int(t_df["repeat_night"].sum()), n_t, int(c_df["repeat_night"].sum()), n_c)
        m_repeat_cond = two_prop_z_test(
            int(t_df["repeat_night"].sum()), int(t_df["converted_night"].sum()),
            int(c_df["repeat_night"].sum()), int(c_df["converted_night"].sum()),
        )
        m_gmv_user = welch_metric("night_gmv", boot=True)
        m_fee_user = welch_metric("night_delivery_fee", boot=False)
        m_cm_bstore_user = welch_metric("night_cm_before_store", boot=True)
        m_cm_loaded_a_user = welch_metric("night_cm_loaded_var_a", boot=False)
        m_cm_loaded_b_user = welch_metric("night_cm_loaded_var_b", boot=False)

        # User-clustered ratios (properly accounts for repeat orders within user!)
        t_nb = t_df[t_df["night_orders"] > 0]
        c_nb = c_df[c_df["night_orders"] > 0]
        m_aov_night = cluster_ratio_diff(t_nb, c_nb, "night_gmv", "night_orders")
        m_cond_freq = welch_metric("night_orders", boot=False)  # placeholder overwritten below
        t_cf = t_nb["night_orders"].to_numpy(dtype=np.float64)
        c_cf = c_nb["night_orders"].to_numpy(dtype=np.float64)
        cf_ts, cf_pv = stats.ttest_ind(t_cf, c_cf, equal_var=False)
        cf_se = math.sqrt(t_cf.var(ddof=1) / len(t_cf) + c_cf.var(ddof=1) / len(c_cf))
        m_cond_freq = {
            "treat": float(t_cf.mean()),
            "control": float(c_cf.mean()),
            "diff": float(t_cf.mean() - c_cf.mean()),
            "rel_lift_pct": float(100.0 * (t_cf.mean() / c_cf.mean() - 1.0)),
            "t_stat": float(cf_ts),
            "p_value": float(cf_pv),
            "ci_95_low": float((t_cf.mean() - c_cf.mean()) - 1.96 * cf_se),
            "ci_95_high": float((t_cf.mean() - c_cf.mean()) + 1.96 * cf_se),
        }
        m_cm_bstore_order = cluster_ratio_diff(t_nb, c_nb, "night_cm_before_store", "night_orders")
        m_cm_loaded_order = cluster_ratio_diff(t_nb, c_nb, "night_cm_loaded_var_a", "night_orders")
        m_ontime_night = cluster_ratio_diff(t_nb, c_nb, "night_on_time_orders", "night_orders")
        m_refund_night = cluster_ratio_diff(t_nb, c_nb, "night_refund_gmv", "night_gmv")

        # Holm-Bonferroni adjustment across key secondary metrics
        secondary_keys = [
            "conversion_itt", "repeat_itt", "aov_clustered",
            "cm_before_store_per_user", "ontime_clustered", "refund_rate_clustered",
        ]
        secondary_map = {
            "conversion_itt": m_conv,
            "repeat_itt": m_repeat_itt,
            "aov_clustered": m_aov_night,
            "cm_before_store_per_user": m_cm_bstore_user,
            "ontime_clustered": m_ontime_night,
            "refund_rate_clustered": m_refund_night,
        }
        p_adj = holm_bonferroni([secondary_map[k]["p_value"] for k in secondary_keys])
        for k, pa in zip(secondary_keys, p_adj):
            secondary_map[k]["p_value_holm"] = round(pa, 6)

        # Statistical Power & MDE for primary metric (orders per user, alpha=0.05, power=0.80)
        pooled_sd = math.sqrt((t_df["night_orders"].var(ddof=1) + c_df["night_orders"].var(ddof=1)) / 2)
        mde_abs = (1.96 + 0.8416) * pooled_sd * math.sqrt(1 / n_t + 1 / n_c)
        mde_rel_pct = 100.0 * mde_abs / c_df["night_orders"].mean()

        # 6. Weekly novelty effect (Weeks 9..16)
        exp_wk = con.execute("SELECT * FROM exp_weekly_user").fetchdf()
        wk_rows = []
        for wk in range(9, 17):
            sub = exp_wk[exp_wk["week_num"] == wk]
            wt = sub[sub["experiment_group"] == "free_delivery"]["night_orders"].to_numpy(dtype=np.float64)
            wc = sub[sub["experiment_group"] == "control"]["night_orders"].to_numpy(dtype=np.float64)
            wt_c = sub[sub["experiment_group"] == "free_delivery"]["converted"].to_numpy(dtype=np.float64)
            wc_c = sub[sub["experiment_group"] == "control"]["converted"].to_numpy(dtype=np.float64)
            diff = wt.mean() - wc.mean()
            se = math.sqrt(wt.var(ddof=1) / len(wt) + wc.var(ddof=1) / len(wc))
            _, pv = stats.ttest_ind(wt, wc, equal_var=False)
            wk_rows.append({
                "week_num": int(wk),
                "treat_orders_per_user": round(float(wt.mean()), 5),
                "control_orders_per_user": round(float(wc.mean()), 5),
                "diff": round(float(diff), 5),
                "ci_95_low": round(float(diff - 1.96 * se), 5),
                "ci_95_high": round(float(diff + 1.96 * se), 5),
                "rel_lift_pct": round(float(100.0 * (wt.mean() / wc.mean() - 1.0)), 2) if wc.mean() > 0 else None,
                "treat_conv_pct": round(float(100.0 * wt_c.mean()), 2),
                "control_conv_pct": round(float(100.0 * wc_c.mean()), 2),
                "p_value": round(float(pv), 6),
            })
        wk_df = pd.DataFrame(wk_rows)
        # Linear trend test on weekly relative lift % & absolute diff
        slope_lift, int_lift, r_lift, p_lift, se_lift = stats.linregress(wk_df["week_num"], wk_df["rel_lift_pct"])
        slope_diff, int_diff, r_diff, p_diff, se_diff = stats.linregress(wk_df["week_num"], wk_df["diff"])

        # 7. City heterogeneity
        city_het = []
        for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
            ct = t_df[t_df["city"] == city]
            cc = c_df[c_df["city"] == city]
            v1 = ct["night_orders"].to_numpy(dtype=np.float64)
            v0 = cc["night_orders"].to_numpy(dtype=np.float64)
            diff = v1.mean() - v0.mean()
            se = math.sqrt(v1.var(ddof=1) / len(v1) + v0.var(ddof=1) / len(v0))
            _, pv = stats.ttest_ind(v1, v0, equal_var=False)
            cm1 = ct["night_cm_before_store"].mean()
            cm0 = cc["night_cm_before_store"].mean()
            city_het.append({
                "city": city,
                "n_treat": int(len(ct)),
                "n_control": int(len(cc)),
                "treat_orders_per_user": round(float(v1.mean()), 4),
                "control_orders_per_user": round(float(v0.mean()), 4),
                "diff": round(float(diff), 4),
                "ci_95_low": round(float(diff - 1.96 * se), 4),
                "ci_95_high": round(float(diff + 1.96 * se), 4),
                "rel_lift_pct": round(float(100.0 * (v1.mean() / v0.mean() - 1.0)), 2),
                "p_value": round(float(pv), 6),
                "cm_before_store_diff_per_user": round(float(cm1 - cm0), 2),
            })
        city_het_df = pd.DataFrame(city_het)

        # 8. SUTVA / Rider congestion diagnostic (correlation of store-night volume with delivered_minutes)
        sn_cong = con.execute(
            """
            WITH sn_vol AS (
                SELECT store_id, order_date_ist, COUNT(*) AS orders_sn
                FROM clean_delivered_orders
                WHERE since_launch AND is_night
                GROUP BY 1, 2
            )
            SELECT
                o.store_id, o.order_date_ist, v.orders_sn, o.delivered_minutes, o.is_on_time, o.experiment_group
            FROM clean_delivered_orders o
            JOIN sn_vol v ON o.store_id = v.store_id AND o.order_date_ist = v.order_date_ist
            WHERE o.since_launch AND o.is_night
            """
        ).fetchdf()
        r_cong, p_cong = stats.pearsonr(sn_cong["orders_sn"], sn_cong["delivered_minutes"])
        # Control group only congestion correlation
        sn_ctrl = sn_cong[sn_cong["experiment_group"] == "control"]
        r_ctrl_cong, p_ctrl_cong = stats.pearsonr(sn_ctrl["orders_sn"], sn_ctrl["delivered_minutes"])

        results["m4"] = {
            "n_treat": int(n_t),
            "n_control": int(n_c),
            "srm": {"chi2": round(float(chi2_srm), 4), "p_value": round(float(p_srm), 4), "passed": bool(p_srm > 0.01)},
            "covariate_balance": {
                "city_chi2": round(float(chi2_city), 4),
                "city_p_value": round(float(p_city), 4),
                "tenure_t": round(float(t_ten), 4),
                "tenure_p_value": round(float(p_ten), 4),
                "city_table": city_ct.to_dict(),
            },
            "aa_pre_launch": aa_metrics,
            "compliance": compliance.to_dict(orient="records"),
            "metrics": {
                "night_orders_per_user_itt": m_freq,
                "conversion_itt": m_conv,
                "repeat_itt": m_repeat_itt,
                "repeat_among_buyers_cond": m_repeat_cond,
                "orders_per_buyer_cond": m_cond_freq,
                "aov_clustered": m_aov_night,
                "night_gmv_per_user_itt": m_gmv_user,
                "night_fee_per_user_itt": m_fee_user,
                "cm_before_store_per_user": m_cm_bstore_user,
                "cm_loaded_var_a_per_user": m_cm_loaded_a_user,
                "cm_loaded_var_b_per_user": m_cm_loaded_b_user,
                "cm_before_store_per_order_clustered": m_cm_bstore_order,
                "cm_loaded_per_order_clustered": m_cm_loaded_order,
                "ontime_clustered": m_ontime_night,
                "refund_rate_clustered": m_refund_night,
            },
            "power": {
                "mde_abs_orders_per_user": round(float(mde_abs), 4),
                "mde_rel_lift_pct": round(float(mde_rel_pct), 2),
                "alpha": 0.05,
                "power": 0.80,
            },
            "weekly_novelty": wk_rows,
            "novelty_regression": {
                "rel_lift_slope_per_week": round(float(slope_lift), 3),
                "rel_lift_p_value": round(float(p_lift), 4),
                "abs_diff_slope_per_week": round(float(slope_diff), 5),
                "abs_diff_p_value": round(float(p_diff), 4),
            },
            "city_heterogeneity": city_het,
            "sutva_diagnostic": {
                "all_orders_sn_vs_deliv_min_r": round(float(r_cong), 4),
                "all_orders_sn_vs_deliv_min_p": float(p_cong),
                "control_only_r": round(float(r_ctrl_cong), 4),
                "control_only_p": float(p_ctrl_cong),
            },
        }
        wk_df.to_parquet(PROCESSED_DIR / "exp_weekly_novelty.parquet", index=False)
        city_het_df.to_parquet(PROCESSED_DIR / "exp_city_het.parquet", index=False)

        # ------------------------------------------------------------------
        # BONUS 1: DO NIGHT USERS ORDER MORE DURING THE DAY? (HALO / CANNIBALIZATION)
        # ------------------------------------------------------------------
        halo_u = con.execute("SELECT * FROM bonus_halo_users").fetchdf()
        # Causal ITT test (free_delivery vs control on daytime orders)
        ht = halo_u[halo_u["experiment_group"] == "free_delivery"]
        hc = halo_u[halo_u["experiment_group"] == "control"]
        itt_day_orders = stats.ttest_ind(ht["post_day_orders"], hc["post_day_orders"], equal_var=False)
        itt_day_delta = stats.ttest_ind(ht["delta_day_orders"], hc["delta_day_orders"], equal_var=False)
        itt_day_gmv = stats.ttest_ind(ht["post_day_gmv"], hc["post_day_gmv"], equal_var=False)
        itt_day_cm = stats.ttest_ind(ht["post_day_cm"], hc["post_day_cm"], equal_var=False)

        # Observational DiD (night adopters vs non-adopters — with selection bias caveat!)
        ad = halo_u[halo_u["is_night_adopter"] == True]
        na = halo_u[halo_u["is_night_adopter"] == False]
        did_est = float(ad["delta_day_orders"].mean() - na["delta_day_orders"].mean())
        did_t, did_p = stats.ttest_ind(ad["delta_day_orders"], na["delta_day_orders"], equal_var=False)
        did_gmv = float(ad["delta_day_gmv"].mean() - na["delta_day_gmv"].mean())

        results["bonus_halo"] = {
            "causal_itt": {
                "post_day_orders_treat": round(float(ht["post_day_orders"].mean()), 4),
                "post_day_orders_control": round(float(hc["post_day_orders"].mean()), 4),
                "diff": round(float(ht["post_day_orders"].mean() - hc["post_day_orders"].mean()), 4),
                "rel_lift_pct": round(float(100.0 * (ht["post_day_orders"].mean() / hc["post_day_orders"].mean() - 1.0)), 2),
                "p_value": round(float(itt_day_orders.pvalue), 4),
                "delta_day_orders_diff": round(float(ht["delta_day_orders"].mean() - hc["delta_day_orders"].mean()), 4),
                "delta_day_orders_p": round(float(itt_day_delta.pvalue), 4),
                "post_day_gmv_diff": round(float(ht["post_day_gmv"].mean() - hc["post_day_gmv"].mean()), 2),
                "post_day_gmv_p": round(float(itt_day_gmv.pvalue), 4),
                "post_day_cm_diff": round(float(ht["post_day_cm"].mean() - hc["post_day_cm"].mean()), 2),
                "post_day_cm_p": round(float(itt_day_cm.pvalue), 4),
            },
            "observational_did": {
                "n_adopters": int(len(ad)),
                "n_non_adopters": int(len(na)),
                "adopters_pre_day_orders": round(float(ad["pre_day_orders"].mean()), 4),
                "adopters_post_day_orders": round(float(ad["post_day_orders"].mean()), 4),
                "adopters_delta": round(float(ad["delta_day_orders"].mean()), 4),
                "non_adopters_pre_day_orders": round(float(na["pre_day_orders"].mean()), 4),
                "non_adopters_post_day_orders": round(float(na["post_day_orders"].mean()), 4),
                "non_adopters_delta": round(float(na["delta_day_orders"].mean()), 4),
                "did_orders_estimate": round(did_est, 4),
                "did_p_value": float(did_p),
                "did_gmv_estimate": round(did_gmv, 2),
            },
        }

        # ------------------------------------------------------------------
        # BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (WEEKS 17–20)
        # ------------------------------------------------------------------
        daily_night = con.execute(
            """
            SELECT
                order_date_ist AS date,
                COUNT(*) AS orders,
                SUM(gmv) AS gmv,
                SUM(contribution_margin_var_a) AS cm_var_a,
                SUM(cm_before_store_var_a) AS cm_before_store
            FROM fact_order_economics
            WHERE since_launch = TRUE AND is_night = TRUE
            GROUP BY 1
            ORDER BY 1
            """
        ).fetchdf()
        daily_night["date"] = pd.to_datetime(daily_night["date"])
        daily_night = daily_night.set_index("date").asfreq("D")

        # Backtest on last 14 days (Weeks 15–16)
        train_bt = daily_night["orders"].iloc[:-14]
        test_bt = daily_night["orders"].iloc[-14:]
        hw_bt = ExponentialSmoothing(
            train_bt, trend="add", damped_trend=True, seasonal="add", seasonal_periods=7
        ).fit(optimized=True)
        pred_bt = hw_bt.forecast(14)
        mae_bt = float(np.mean(np.abs(test_bt - pred_bt)))
        rmse_bt = float(np.sqrt(np.mean((test_bt - pred_bt) ** 2)))
        mape_bt = float(np.mean(np.abs((test_bt - pred_bt) / test_bt)) * 100.0)

        # Full 28-day forecast (2026-11-23 .. 2026-12-20)
        hw_full = ExponentialSmoothing(
            daily_night["orders"], trend="add", damped_trend=True, seasonal="add", seasonal_periods=7
        ).fit(optimized=True)
        fc_mean = hw_full.forecast(28)
        resid_std = float(np.std(hw_full.resid, ddof=1))
        fc_dates = fc_mean.index
        # Horizon-growing uncertainty factor (mild sqrt growth capped)
        h_scale = np.sqrt(1.0 + np.arange(28) / 28.0)
        fc_df = pd.DataFrame({
            "date": fc_dates,
            "forecast_orders": fc_mean.values.round(1),
            "ci_80_low": np.maximum(0, (fc_mean.values - 1.2816 * resid_std * h_scale)).round(1),
            "ci_80_high": (fc_mean.values + 1.2816 * resid_std * h_scale).round(1),
            "ci_95_low": np.maximum(0, (fc_mean.values - 1.96 * resid_std * h_scale)).round(1),
            "ci_95_high": (fc_mean.values + 1.96 * resid_std * h_scale).round(1),
        })
        avg_cm_bstore_now = float(daily_night["cm_before_store"].sum() / daily_night["orders"].sum())
        avg_aov_now = float(daily_night["gmv"].sum() / daily_night["orders"].sum())
        fc_df["projected_gmv"] = (fc_df["forecast_orders"] * avg_aov_now).round(2)
        fc_df["projected_cm_var_a"] = (fc_df["forecast_orders"] * avg_cm_bstore_now - 16 * 2300.0).round(2)

        # City-level 28-day forecast
        city_daily = con.execute(
            """
            SELECT order_date_ist AS date, city, COUNT(*) AS orders
            FROM fact_order_economics
            WHERE since_launch = TRUE AND is_night = TRUE
            GROUP BY 1, 2
            ORDER BY 1, 2
            """
        ).fetchdf()
        city_daily["date"] = pd.to_datetime(city_daily["date"])
        city_fc_summary = []
        for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
            s = city_daily[city_daily["city"] == city].set_index("date")["orders"].asfreq("D")
            m = ExponentialSmoothing(s, trend="add", damped_trend=True, seasonal="add", seasonal_periods=7).fit(optimized=True)
            f = m.forecast(28)
            city_fc_summary.append({
                "city": city,
                "last_28d_orders": int(s.iloc[-28:].sum()),
                "forecast_next_28d_orders": int(round(f.sum())),
                "avg_daily_forecast": round(float(f.mean()), 1),
                "orders_per_store_night_forecast": round(float(f.mean() / 4.0), 2),
            })

        # Save forecast & history parquets for dashboard
        hist_out = daily_night.reset_index()
        hist_out["backtest_pred"] = np.nan
        hist_out.loc[hist_out["date"].isin(pred_bt.index), "backtest_pred"] = pred_bt.values.round(1)
        hist_out.to_parquet(PROCESSED_DIR / "night_daily_history.parquet", index=False)
        fc_df.to_parquet(PROCESSED_DIR / "night_demand_forecast.parquet", index=False)

        results["bonus_forecast"] = {
            "model": "Holt-Winters Additive (damped trend, 7-day seasonality)",
            "backtest_window": "Weeks 15–16 (last 14 days)",
            "backtest_mae": round(mae_bt, 2),
            "backtest_rmse": round(rmse_bt, 2),
            "backtest_mape_pct": round(mape_bt, 2),
            "next_28d_total_orders": int(round(fc_df["forecast_orders"].sum())),
            "next_28d_ci_95_low": int(round(fc_df["ci_95_low"].sum())),
            "next_28d_ci_95_high": int(round(fc_df["ci_95_high"].sum())),
            "next_28d_projected_gmv": round(float(fc_df["projected_gmv"].sum()), 2),
            "next_28d_projected_cm_var_a": round(float(fc_df["projected_cm_var_a"].sum()), 2),
            "by_city": city_fc_summary,
        }

        # Write full JSON results
        (PROCESSED_DIR / "analysis_results.json").write_text(
            json.dumps(results, indent=2, default=str), encoding="utf-8"
        )

        # Generate report/answer_table.md
        _write_answer_table(results)

        # Render high-resolution figures
        _render_figures(con, results, ue_period, ue_hour_band, ue_city_night, ue_hourly, ue_weekly_night, wk_df, city_het_df, hist_out, fc_df, halo_u)

        print("Analysis complete! Exported data/processed/analysis_results.json, report/answer_table.md, and report/figures/*.png")
    finally:
        con.close()

    return results


def _write_answer_table(results: dict) -> None:
    m3 = results["m3"]
    sqls = results["m3_sql"]
    q1 = m3["Q1"][0]["delivered_orders_all_16w"]
    q2_str = ", ".join(f"#{r['city_rank']} {r['city']}: ₹{r['net_gmv']:,.2f}" for r in m3["Q2"])
    q3_val = m3["Q3"][0]["night_order_share_pct"]
    q4_map = {r["period"]: r["aov_gmv"] for r in m3["Q4"]}
    q5_map = {r["period"]: r["on_time_pct"] for r in m3["Q5"]}
    q6_map = {r["period"]: r["contribution_margin_per_order"] for r in m3["Q6"]}
    q7_row = m3["Q7"][0]
    q8_row = m3["Q8"][0]
    q9_map = {r["period"]: r["refund_rate_pct"] for r in m3["Q9"]}
    q10_row = m3["Q10"][0]
    q11_val = m3["Q11"][0]["raw_utc_rows"]
    q12_map = {r["experiment_group"]: r["night_orders_per_user"] for r in m3["Q12"]}
    q12_lift = m3["Q12"][0]["lift_pct"]

    rows = [
        ("1", "Delivered orders after cleaning (all 16 weeks)", f"**{q1:,}**", "Q1", "Deduplicated on `order_id`, `is_test=FALSE`, `status='DELIVERED'`"),
        ("2", "Net GMV (GMV − refunds) by city since launch, ranked", q2_str, "Q2", "Refunds attributed via `-R` parent `order_id`"),
        ("3", "Share of orders since launch that are night (%)", f"**{q3_val:.2f}%** ({int(m3['Q3'][0]['night_orders']):,} / {int(m3['Q3'][0]['total_orders_since_launch']):,})", "Q3", "00:00–04:00 IST on/after 28 Sep 2026"),
        ("4", "AOV (GMV) of night and day orders since launch", f"Night: **₹{q4_map['Night']:,.2f}** · Day: **₹{q4_map['Day']:,.2f}**", "Q4", "Gross GMV before refunds"),
        ("5", "On-time % (delivered ≤ promised) night vs day", f"Night: **{_fmt_pct(q5_map['Night'])}** · Day: **{_fmt_pct(q5_map['Day'])}**", "Q5", "Promised: 15 min night vs 10 min day (actual avg 12.51 vs 9.12 min)"),
        ("6", "Contribution margin / order, night vs day since launch", f"Night: **₹{q6_map['Night']:,.2f}** · Day: **₹{q6_map['Day']:,.2f}**", "Q6", "Literal `cost_sheet.json` formula + full 896 store-night spine"),
        ("7", "City with most negative contribution margin / night order", f"**{q7_row['city']}** (**₹{q7_row['contribution_margin_per_order']:,.2f}**/order)", "Q7", "Full ranking: " + ", ".join(f"{r['city']} ₹{r['contribution_margin_per_order']:,.2f}" for r in m3["Q7"])),
        ("8", "Night repeat rate (≥2 night orders since launch)", f"**{q8_row['night_repeat_rate_pct']:.2f}%** ({int(q8_row['repeat_night_customers']):,} / {int(q8_row['night_customers']):,})", "Q8", "Customers with ≥1 delivered night order"),
        ("9", "Refund rate (refunded GMV % of GMV) night vs day", f"Night: **{_fmt_pct(q9_map['Night'])}** · Day: **{_fmt_pct(q9_map['Day'])}**", "Q9", "Joined via `-R` suffix to parent order"),
        ("10", "Duplicate order rows removed", f"**{int(q10_row['duplicate_rows_removed_dedup_first']):,}** *(dedup-first)*", "Q10", f"If `is_test` removed first: {int(q10_row['duplicate_rows_removed_excluding_test']):,}; exact-match only: {int(results['m1']['dup_breakdown']['exact_match_pairs']):,}"),
        ("11", "Raw rows with timestamps stamped in UTC", f"**{q11_val:,}**", "Q11", "All `legacy_pos` rows ending in `Z`"),
        ("12", "Night orders/assigned user (free delivery vs control) & % lift", f"Free: **{q12_map['free_delivery']:.4f}** · Ctrl: **{q12_map['control']:.4f}** · Lift: **+{q12_lift:.2f}%**", "Q12", "ITT denominator: 21,098 vs 20,902 users"),
    ]

    lines = [
        "# Zippto Night Owl — The 12 Business Questions (Answer Table)",
        "",
        "All answers are computed on **cleaned, delivered, non-test orders** in IST (`since_launch >= 2026-09-28 00:00 IST`, `night = 00:00–04:00 IST`) via DuckDB SQL (`sql/03_business_questions.sql`) and independently cross-verified in pure pandas (`pytest tests/test_reconciliation.py`).",
        "",
        "| # | Question | Answer | Notes |",
        "| :---: | :--- | :--- | :--- |",
    ]
    for qid, qtext, ans, _, note in rows:
        lines.append(f"| {qid} | {qtext} | {ans} | {note} |")

    lines.extend(["", "---", "", "## Exact SQL Queries (`sql/03_business_questions.sql`)", ""])
    for qid, qtext, _, key, _ in rows:
        lines.append(f"### Q{qid}. {qtext}")
        lines.append("```sql")
        lines.append(sqls[key])
        lines.append("```")
        lines.append("")

    (REPORT_DIR / "answer_table.md").write_text("\n".join(lines), encoding="utf-8")


def _fmt_pct(v: float) -> str:
    return f"{v:.2f}%"


def _render_figures(con, results, ue_period, ue_hour_band, ue_city_night, ue_hourly, ue_weekly_night, wk_df, city_het_df, hist_out, fc_df, halo_u):
    # Fig 1: Unit Economics Margin Waterfall (Night vs Day per order)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=False)
    for ax, period_name, color_accent in zip(axes, ["Night (00-04)", "Day (04-24)"], [INDIGO, TEAL]):
        row = ue_period[ue_period["period"] == period_name].iloc[0]
        labels = ["Goods\nMargin", "Delivery\nFee", "Rider\nCost", "Pack-\naging", "Store\nFixed", "Net CM\n/ Order"]
        vals = [
            float(row["avg_goods_margin"]),
            float(row["avg_delivery_fee"]),
            -float(row["avg_rider_cost"]),
            -float(row["avg_packaging_cost"]),
            -float(row["avg_store_cost"]),
            float(row["avg_cm_var_a"]),
        ]
        bottoms = [0, vals[0], vals[0] + vals[1] + vals[2], vals[0] + vals[1] + vals[2] + vals[3], vals[0] + vals[1] + vals[2] + vals[3] + vals[4], 0]
        heights = [vals[0], vals[1], abs(vals[2]), abs(vals[3]), abs(vals[4]), vals[5]]
        colors = [TEAL, SKY, CORAL, AMBER, "#991B1B", (TEAL if vals[5] >= 0 else CORAL)]
        x = np.arange(len(labels))
        bars = ax.bar(x, heights, bottom=bottoms, color=colors, width=0.62, edgecolor="white", linewidth=0.8)
        ax.axhline(0, color=NAVY, linewidth=0.9)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_title(f"{period_name} (n={int(row['orders']):,})")
        ax.set_ylabel("INR per order")
        for i, (b, v, h) in enumerate(zip(bottoms, vals, heights)):
            y_pos = (b + h + 2.5) if v >= 0 else (b - 4.5)
            va = "bottom" if v >= 0 else "top"
            if i == 5 and v < 0:
                y_pos = v - 3.0
                va = "top"
            ax.text(i, y_pos, f"₹{v:+.1f}" if i in (1, 2, 3, 4) else f"₹{v:.1f}", ha="center", va=va, fontsize=8, fontweight="bold", color=NAVY)
        ylo = min(0, vals[5]) - 22
        yhi = max(vals[0] + vals[1], 115) + 18
        ax.set_ylim(ylo, yhi)
    fig.suptitle("Contribution Margin Waterfall per Delivered Order (Since Launch, Variant A)", fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig1_margin_waterfall.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 2: Hourly Contribution Margin & Volume (0-23 IST)
    fig, ax1 = plt.subplots(figsize=(10.2, 4.0))
    colors = [CORAL if h < 4 else (AMBER if h in (4, 5, 22, 23) else TEAL) for h in ue_hourly["hour"]]
    ax1.bar(ue_hourly["hour"], ue_hourly["cm_var_a"], color=colors, alpha=0.88, width=0.72, label="CM / Order (INR)")
    ax1.axhline(0, color=NAVY, linewidth=0.9)
    ax1.set_xlabel("Order Hour (IST)")
    ax1.set_ylabel("Contribution Margin / Order (INR)", color=NAVY)
    ax1.set_xticks(range(24))
    ax2 = ax1.twinx()
    ax2.plot(ue_hourly["hour"], ue_hourly["orders"], color=NAVY, marker="o", markersize=3.8, linewidth=1.6, label="Orders")
    ax2.set_ylabel("Delivered Orders (W9–W16)", color=NAVY)
    ax2.spines["top"].set_visible(False)
    ax1.set_title("Contribution Margin per Order & Demand by Hour (IST, Since Launch)")
    from matplotlib.patches import Patch
    legend_handles = [
        Patch(color=CORAL, label="00–04 Night (₹58 rider + store)"),
        Patch(color=AMBER, label="04–06 / 22–24 Shoulder (₹42 rider)"),
        Patch(color=TEAL, label="06–22 Daytime (₹34 rider)"),
    ]
    ax1.legend(handles=legend_handles, loc="lower right", frameon=True, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig2_hourly_margin_volume.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 3: City Night Unit Economics (CM/order & Orders/store-night)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 3.8))
    c_sorted = ue_city_night.sort_values("cm_var_a")
    bar_c = [CORAL if v < 0 else TEAL for v in c_sorted["cm_var_a"]]
    ax1.barh(c_sorted["city"], c_sorted["cm_var_a"], color=bar_c, height=0.55)
    ax1.axvline(0, color=NAVY, linewidth=0.9)
    for i, (_, r) in enumerate(c_sorted.iterrows()):
        offset = -1.5 if r["cm_var_a"] < 0 else 1.5
        ha = "right" if r["cm_var_a"] < 0 else "left"
        ax1.text(r["cm_var_a"] + offset, i, f"₹{r['cm_var_a']:.2f}", va="center", ha=ha, fontsize=8.5, fontweight="bold")
    ax1.set_title("Night Contribution Margin / Order by City")
    ax1.set_xlabel("INR / order (after ₹2,300 store-night)")
    ax1.set_xlim(min(c_sorted["cm_var_a"].min() - 18, -10), max(c_sorted["cm_var_a"].max() + 18, 10))

    ax2.barh(c_sorted["city"], c_sorted["orders_per_store_night"], color=INDIGO, height=0.55)
    be = results["m2"]["breakeven"]["breakeven_orders_per_store_night"]
    if np.isfinite(be) and be < 200:
        ax2.axvline(be, color=CORAL, linestyle="--", linewidth=1.4, label=f"Breakeven (~{be:.0f} ord/sn)")
        ax2.legend(fontsize=8)
    for i, (_, r) in enumerate(c_sorted.iterrows()):
        ax2.text(r["orders_per_store_night"] + 0.6, i, f"{r['orders_per_store_night']:.1f}", va="center", fontsize=8.5, fontweight="bold")
    ax2.set_title("Night Store Utilization (Orders / Store-Night)")
    ax2.set_xlabel("Avg Delivered Night Orders per Store-Night")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig3_city_night_economics.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 4: Experiment Weekly Novelty Effect (W9-W16)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 3.9))
    ax1.plot(wk_df["week_num"], wk_df["treat_orders_per_user"], marker="o", color=INDIGO, linewidth=2, label="Free Delivery")
    ax1.plot(wk_df["week_num"], wk_df["control_orders_per_user"], marker="s", color=SLATE, linewidth=2, label="Control")
    ax1.set_title("Weekly Night Orders / Assigned User")
    ax1.set_xlabel("Week Number (W9 = Launch)")
    ax1.set_ylabel("Orders / Assigned User")
    ax1.set_xticks(wk_df["week_num"])
    ax1.legend(fontsize=8.5)

    ax2.bar(wk_df["week_num"], wk_df["rel_lift_pct"], color=TEAL, alpha=0.85, width=0.6)
    reg = results["m4"]["novelty_regression"]
    z = np.polyfit(wk_df["week_num"], wk_df["rel_lift_pct"], 1)
    ax2.plot(wk_df["week_num"], np.polyval(z, wk_df["week_num"]), color=CORAL, linestyle="--", linewidth=1.6,
             label=f"Trend: {reg['rel_lift_slope_per_week']:+.2f} pp/wk (p={reg['rel_lift_p_value']:.3f})")
    for _, r in wk_df.iterrows():
        ax2.text(r["week_num"], r["rel_lift_pct"] + 1.0, f"{r['rel_lift_pct']:.1f}%", ha="center", fontsize=8, fontweight="bold")
    ax2.set_title("Weekly Relative Lift % (Novelty Check)")
    ax2.set_xlabel("Week Number")
    ax2.set_ylabel("Relative Lift (%)")
    ax2.set_xticks(wk_df["week_num"])
    ax2.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_experiment_novelty.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 5: Experiment City Heterogeneity Forest Plot
    fig, ax = plt.subplots(figsize=(8.2, 3.4))
    y = np.arange(len(city_het_df))
    ax.errorbar(
        city_het_df["diff"], y,
        xerr=[city_het_df["diff"] - city_het_df["ci_95_low"], city_het_df["ci_95_high"] - city_het_df["diff"]],
        fmt="o", color=INDIGO, ecolor=INDIGO, elinewidth=2, capsize=4, markersize=7,
    )
    ax.axvline(0, color=CORAL, linestyle="--", linewidth=1.0)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r['city']} (+{r['rel_lift_pct']:.1f}%)" for _, r in city_het_df.iterrows()])
    ax.set_xlabel("Treatment Effect: Δ Night Orders per Assigned User (95% CI)")
    ax.set_title("Free Delivery Experiment — Effect Heterogeneity by City")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig5_experiment_city_forest.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 6: 4-Week Night Demand Forecast (Bonus 2)
    fig, ax = plt.subplots(figsize=(10.2, 3.9))
    ax.plot(hist_out["date"], hist_out["orders"], color=NAVY, linewidth=1.5, label="Actual Night Orders")
    bt = hist_out.dropna(subset=["backtest_pred"])
    ax.plot(bt["date"], bt["backtest_pred"], color=AMBER, linestyle="--", linewidth=1.5, label="Backtest (W15–W16)")
    ax.plot(fc_df["date"], fc_df["forecast_orders"], color=INDIGO, linewidth=2.0, label="Forecast (W17–W20)")
    ax.fill_between(fc_df["date"], fc_df["ci_95_low"], fc_df["ci_95_high"], color=INDIGO, alpha=0.14, label="95% PI")
    ax.fill_between(fc_df["date"], fc_df["ci_80_low"], fc_df["ci_80_high"], color=INDIGO, alpha=0.26, label="80% PI")
    bf = results["bonus_forecast"]
    ax.set_title(f"4-Week Night Demand Forecast (Backtest MAPE: {bf['backtest_mape_pct']:.1f}%, MAE: {bf['backtest_mae']:.1f} ord/day)")
    ax.set_ylabel("Daily Night Orders (All 4 Cities)")
    ax.legend(loc="upper left", fontsize=8, ncol=3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig6_night_demand_forecast.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 7: Bonus 1 — Day Halo (Causal ITT vs Observational DiD)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.6))
    itt = results["bonus_halo"]["causal_itt"]
    ax1.bar(["Control", "Free Delivery"], [itt["post_day_orders_control"], itt["post_day_orders_treat"]], color=[SLATE, INDIGO], width=0.52)
    ax1.set_title(f"Causal ITT: Post-Launch Day Orders/User\n(Δ={itt['diff']:+.3f}, p={itt['p_value']:.3f})")
    ax1.set_ylabel("Day Orders / Assigned User")
    for i, v in enumerate([itt["post_day_orders_control"], itt["post_day_orders_treat"]]):
        ax1.text(i, v + 0.08, f"{v:.3f}", ha="center", fontweight="bold", fontsize=9)

    od = results["bonus_halo"]["observational_did"]
    x = np.arange(2)
    w = 0.34
    ax2.bar(x - w / 2, [od["non_adopters_pre_day_orders"], od["non_adopters_post_day_orders"]], width=w, color=MUTED, label="Non-adopters")
    ax2.bar(x + w / 2, [od["adopters_pre_day_orders"], od["adopters_post_day_orders"]], width=w, color=TEAL, label="Night adopters")
    ax2.set_xticks(x)
    ax2.set_xticklabels(["Pre (W1–W8)", "Post (W9–W16)"])
    ax2.set_title(f"Observational DiD (Selection Bias Caveat)\n(DiD Δ={od['did_orders_estimate']:+.3f} orders/user)")
    ax2.set_ylabel("Day Orders / User")
    ax2.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig7_day_halo_comparison.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Fig 8: M1 Data Cleaning Waterfall
    wf = pd.read_parquet(PROCESSED_DIR / "m1_audit_waterfall.parquet")
    labels = ["Raw\nRows", "Dupes\nRemoved", "Test\nRemoved", "Cancelled\nExcluded", "Refunds\nLinked", "Clean\nDelivered"]
    vals = [
        results["m1"]["raw_total_rows"],
        -results["m1"]["dup_removed_dedup_first"],
        -results["m1"]["test_audit"]["dedup_test_rows"],
        -results["m1"]["cancelled_non_test_dedup"],
        -results["m1"]["refund_audit"]["unique_refund_rows"],
        results["m1"]["clean_delivered_all_16w"],
    ]
    running = vals[0]
    bottoms = [0]
    heights = [vals[0]]
    cols = [SKY]
    for v in vals[1:-1]:
        running += v
        bottoms.append(running)
        heights.append(abs(v))
        cols.append(CORAL)
    bottoms.append(0)
    heights.append(vals[-1])
    cols.append(TEAL)
    fig, ax = plt.subplots(figsize=(9.5, 3.6))
    ax.bar(range(len(labels)), heights, bottom=bottoms, color=cols, width=0.6)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=8.5)
    ax.yaxis.set_major_formatter(mtick.FuncFormatter(lambda x, _: f"{int(x/1000)}k"))
    for i, (b, h, v) in enumerate(zip(bottoms, heights, vals)):
        ax.text(i, b + h + 5000, f"{v:+,}" if i not in (0, 5) else f"{v:,}", ha="center", fontsize=8, fontweight="bold")
    ax.set_ylim(0, 385000)
    ax.set_title("M1 Data Cleaning Audit Waterfall (Raw orders.csv → Clean Delivered Orders)")
    ax.set_ylabel("Row Count")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig8_m1_waterfall.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    run_all()
