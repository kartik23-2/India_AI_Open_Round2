"""Safe, read-only 'Ask the Data' DuckDB query engine for Zippto Night Owl.

Works 100% offline with zero external API keys using deterministic intent/entity
routing to parameterized, audited DuckDB SQL queries over the committed Parquet
snapshots in data/processed/. Always displays the exact SQL executed and returns
a structured DataFrame alongside the natural-language answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import duckdb
import pandas as pd


@dataclass
class AskResult:
    answer: str
    sql: str
    df: pd.DataFrame
    chart_type: Optional[str] = None  # "bar" | "line" | None
    x_col: Optional[str] = None
    y_col: Optional[str] = None


CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def _detect_cities(q: str) -> list[str]:
    found = []
    for alias, canon in CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", q) and canon not in found:
            found.append(canon)
    return found


def _detect_period(q: str) -> str:
    if any(k in q for k in ("night", "midnight", "late-night", "late night", "00:00", "00-04")):
        if "day" in q and any(k in q for k in ("vs", "versus", "compare", "and day")):
            return "both"
        return "night"
    if any(k in q for k in ("daytime", "day order", "day orders", "during the day")):
        return "day"
    return "all"


def _detect_scope(q: str) -> str:
    if any(k in q for k in ("all 16", "16 week", "entire", "overall period")):
        return "all_16w"
    if any(k in q for k in ("pre-launch", "pre launch", "before launch")):
        return "pre_launch"
    return "since_launch"


def _detect_week_filter(q: str) -> Optional[tuple[int, int]]:
    m = re.search(r"weeks?\s*(\d{1,2})\s*(?:to|-|through|–)\s*(\d{1,2})", q)
    if m:
        w1, w2 = max(1, int(m.group(1))), min(16, int(m.group(2)))
        return (min(w1, w2), max(w1, w2))
    m = re.search(r"week\s*(\d{1,2})\b", q)
    if m:
        w = max(1, min(16, int(m.group(1))))
        return (w, w)
    return None


def answer_question(question: str, con: duckdb.DuckDBPyConnection) -> AskResult:
    """Route a natural-language question to a validated read-only DuckDB SQL query."""
    q = question.strip().lower()
    if not q:
        return AskResult(
            answer="Ask me about **orders, GMV, AOV, margin, on-time %, refunds, repeat rate, cities, stores, experiment lift, duplicates, UTC, or forecast**.",
            sql="-- Enter a question above",
            df=pd.DataFrame(),
        )

    cities = _detect_cities(q)
    period = _detect_period(q)
    scope = _detect_scope(q)
    wk_range = _detect_week_filter(q)

    where_clauses = []
    if wk_range:
        where_clauses.append(f"week_num BETWEEN {wk_range[0]} AND {wk_range[1]}")
        scope_label = f"Weeks {wk_range[0]}–{wk_range[1]}"
    elif scope == "since_launch":
        where_clauses.append("since_launch = TRUE")
        scope_label = "Since launch (W9–W16)"
    elif scope == "pre_launch":
        where_clauses.append("since_launch = FALSE")
        scope_label = "Pre-launch (W1–W8)"
    else:
        scope_label = "All 16 weeks (W1–W16)"

    if cities:
        city_sql = ", ".join(f"'{c}'" for c in cities)
        where_clauses.append(f"city IN ({city_sql})")
    if period == "night":
        where_clauses.append("is_night = TRUE")
    elif period == "day":
        where_clauses.append("is_night = FALSE")

    where_str = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    # 1. Data quality / duplicates / UTC / test orders
    if any(k in q for k in ("duplicate", "dupe", "utc", "legacy_pos", "test order", "cleaning", "waterfall")):
        sql = "SELECT stage, rows FROM m1_waterfall"
        df = con.execute(sql).fetchdf()
        return AskResult(
            answer=(
                "Raw `orders.csv` has **340,249** rows. Cleaning removes **3,702** duplicate `order_id` rows "
                "(1,133 exact-match + 2,569 cross-format where `city` or `source_system`/UTC differs), **900** remaining "
                "`is_test=TRUE` rows, **8,661** cancelled orders, and links **10,005** `-R` refund rows to parent orders → "
                "**316,981** clean delivered orders. **102,224** raw rows were stamped in UTC (`legacy_pos`)."
            ),
            sql=sql,
            df=df,
        )

    # 2. Forecast / next 4 weeks
    if any(k in q for k in ("forecast", "predict", "next 4 week", "future", "week 17", "week 20")):
        sql = """
SELECT
    CAST(date AS DATE) AS date,
    forecast_orders,
    ci_95_low,
    ci_95_high,
    projected_gmv,
    projected_cm_var_a
FROM forecast_df
ORDER BY date
""".strip()
        df = con.execute(sql).fetchdf()
        tot = df["forecast_orders"].sum()
        cm = df["projected_cm_var_a"].sum()
        return AskResult(
            answer=(
                f"Over the next 4 weeks (W17–W20: Nov 23 – Dec 20, 2026), Holt-Winters forecasts "
                f"**{tot:,.0f} night orders** (projected CM: **₹{cm:,.0f}** at current unit economics)."
            ),
            sql=sql,
            df=df,
            chart_type="line",
            x_col="date",
            y_col="forecast_orders",
        )

    # 3. Experiment / free delivery / lift / novelty / SRM
    if any(k in q for k in ("experiment", "free delivery", "control", "lift", "a/b", "srm", "novelty", "conversion")):
        if "week" in q or "novelty" in q or "trend" in q:
            sql = "SELECT week_num, treat_orders_per_user, control_orders_per_user, rel_lift_pct, p_value FROM exp_weekly ORDER BY week_num"
            df = con.execute(sql).fetchdf()
            return AskResult(
                answer="Weekly free-delivery experiment performance across launch weeks (W9–W16), showing relative lift % over control:",
                sql=sql,
                df=df,
                chart_type="bar",
                x_col="week_num",
                y_col="rel_lift_pct",
            )
        sql = """
SELECT
    experiment_group,
    COUNT(*) AS assigned_users,
    SUM(night_orders) AS total_night_orders,
    ROUND(AVG(CAST(night_orders AS DOUBLE)), 4) AS night_orders_per_user,
    ROUND(100.0 * AVG(CASE WHEN converted_night THEN 1.0 ELSE 0.0 END), 2) AS conversion_pct,
    ROUND(AVG(night_cm_before_store), 2) AS cm_before_store_per_user
FROM exp_users
GROUP BY 1
ORDER BY 1 DESC
""".strip()
        df = con.execute(sql).fetchdf()
        t_val = df.loc[df["experiment_group"] == "free_delivery", "night_orders_per_user"].iloc[0]
        c_val = df.loc[df["experiment_group"] == "control", "night_orders_per_user"].iloc[0]
        lift = (t_val / c_val - 1.0) * 100.0
        return AskResult(
            answer=(
                f"**Free delivery** generated **{t_val:.4f}** night orders/assigned user vs **{c_val:.4f}** in control "
                f"(**+{lift:.2f}% lift**, ITT across 42,000 randomized users)."
            ),
            sql=sql,
            df=df,
            chart_type="bar",
            x_col="experiment_group",
            y_col="night_orders_per_user",
        )

    # 4. Halo / cannibalization (day orders of night users)
    if any(k in q for k in ("halo", "cannibal", "more during the day", "night user")):
        sql = """
SELECT
    experiment_group,
    ROUND(AVG(pre_day_orders), 4) AS pre_day_orders_per_user,
    ROUND(AVG(post_day_orders), 4) AS post_day_orders_per_user,
    ROUND(AVG(post_day_orders - pre_day_orders), 4) AS delta_day_orders
FROM exp_users
GROUP BY 1
ORDER BY 1 DESC
""".strip()
        df = con.execute(sql).fetchdf()
        return AskResult(
            answer="Randomized ITT comparison of **daytime** orders/user between `free_delivery` and `control` (unbiased halo vs cannibalization test):",
            sql=sql,
            df=df,
            chart_type="bar",
            x_col="experiment_group",
            y_col="post_day_orders_per_user",
        )

    # 5. Store-level ranking / drill-down
    if any(k in q for k in ("store", "dark store", "worst store", "best store")):
        order_dir = "ASC" if any(k in q for k in ("worst", "lowest", "most negative", "lose", "losing")) else "DESC"
        sql = f"""
SELECT
    store_id,
    city,
    night_orders,
    orders_per_store_night,
    aov,
    cm_before_store,
    store_cost_per_order,
    cm_var_a,
    total_cm_var_a,
    on_time_pct
FROM ue_store_night
ORDER BY cm_var_a {order_dir}
LIMIT 16
""".strip()
        df = con.execute(sql).fetchdf()
        top = df.iloc[0]
        label = "worst" if order_dir == "ASC" else "best"
        return AskResult(
            answer=f"The **{label}** performing night store by margin/order is **{top['store_id']} ({top['city']})** at **₹{top['cm_var_a']:,.2f}**/order ({top['orders_per_store_night']:.1f} orders/store-night).",
            sql=sql,
            df=df,
            chart_type="bar",
            x_col="store_id",
            y_col="cm_var_a",
        )

    # 6. Promo code breakdown
    if "promo" in q or "discount" in q or "save15" in q or "night15" in q:
        sql = f"""
SELECT
    promo_code,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
    ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a
FROM orders_clean
{where_str}
GROUP BY 1
ORDER BY orders DESC
""".strip()
        df = con.execute(sql).fetchdf()
        return AskResult(
            answer=f"Promo code breakdown ({scope_label}, period={period}):",
            sql=sql,
            df=df,
            chart_type="bar",
            x_col="promo_code",
            y_col="cm_var_a",
        )

    # 7. Hourly or Hour-band breakdown
    if any(k in q for k in ("hour", "hourly", "hour band", "by time", "when")):
        sql = f"""
SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(contribution_margin_var_a), 2) AS cm_per_order,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_clean
{where_str}
GROUP BY 1
ORDER BY 1
""".strip()
        df = con.execute(sql).fetchdf()
        return AskResult(
            answer=f"Unit economics by **hour band** ({scope_label}):",
            sql=sql,
            df=df,
            chart_type="bar",
            x_col="hour_band",
            y_col="cm_per_order",
        )

    # 8. Weekly trend
    if any(k in q for k in ("weekly", "by week", "over time", "trend")):
        sql = f"""
SELECT
    week_num,
    COUNT(*) AS orders,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(contribution_margin_var_a), 2) AS cm_per_order,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_clean
{where_str}
GROUP BY 1
ORDER BY 1
""".strip()
        df = con.execute(sql).fetchdf()
        ycol = "cm_per_order" if "margin" in q else ("net_gmv" if "gmv" in q else "orders")
        return AskResult(
            answer=f"Weekly trend ({scope_label}, period={period}):",
            sql=sql,
            df=df,
            chart_type="line",
            x_col="week_num",
            y_col=ycol,
        )

    # 9. Repeat rate
    if "repeat" in q or "retention" in q:
        sql = f"""
WITH c AS (
    SELECT customer_id, COUNT(*) AS n
    FROM orders_clean
    {where_str}
    GROUP BY 1
)
SELECT
    COUNT(*) AS unique_customers,
    SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * AVG(CASE WHEN n >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct
FROM c
""".strip()
        df = con.execute(sql).fetchdf()
        r = df.iloc[0]
        return AskResult(
            answer=f"Repeat rate ({scope_label}, period={period}): **{r['repeat_rate_pct']:.2f}%** ({int(r['repeat_customers']):,} of {int(r['unique_customers']):,} customers placed ≥2 orders).",
            sql=sql,
            df=df,
        )

    # 10. City ranking / comparison (margin, GMV, AOV, on-time, refunds)
    if any(k in q for k in ("city", "cities", "which city", "rank", "worst", "best", "most negative")) or cities:
        sort_col = "cm_per_order" if any(k in q for k in ("margin", "negative", "profit", "loss", "cm", "lose")) else (
            "on_time_pct" if "on-time" in q or "ontime" in q or "sla" in q else (
                "refund_rate_pct" if "refund" in q else (
                    "aov" if "aov" in q else "net_gmv"
                )
            )
        )
        sort_dir = "ASC" if any(k in q for k in ("most negative", "worst", "lowest", "bottom")) else "DESC"
        sql = f"""
SELECT
    city,
    COUNT(*) AS orders,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(contribution_margin_var_a), 2) AS cm_per_order,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 2) AS refund_rate_pct
FROM orders_clean
{where_str}
GROUP BY city
ORDER BY {sort_col} {sort_dir}
""".strip()
        df = con.execute(sql).fetchdf()
        if not df.empty:
            lead = df.iloc[0]
            return AskResult(
                answer=f"By city ({scope_label}, period={period}), sorted by `{sort_col}` {sort_dir} — top row: **{lead['city']}** (`{sort_col}` = **{lead[sort_col]:,.2f}**).",
                sql=sql,
                df=df,
                chart_type="bar",
                x_col="city",
                y_col=sort_col,
            )

    # 11. Default comprehensive KPI summary (Night vs Day or selected period)
    group_expr = "CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (04-24)' END AS period,"
    sql = f"""
SELECT
    {group_expr}
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(net_revenue_var_a), 2) AS net_rev_per_order,
    ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
    ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
    ROUND(AVG(contribution_margin_var_b), 2) AS cm_var_b,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 2) AS refund_rate_pct
FROM orders_clean
{where_str}
GROUP BY 1
ORDER BY 1 DESC
""".strip()
    df = con.execute(sql).fetchdf()
    summary_parts = [
        f"**{r['period']}**: {int(r['orders']):,} orders, AOV ₹{r['aov']:,.2f}, CM/order ₹{r['cm_var_a']:,.2f}, on-time {r['on_time_pct']:.2f}%, refund {r['refund_rate_pct']:.2f}%"
        for _, r in df.iterrows()
    ]
    return AskResult(
        answer=f"Summary ({scope_label}): " + " · ".join(summary_parts),
        sql=sql,
        df=df,
        chart_type="bar" if len(df) > 1 else None,
        x_col="period",
        y_col="cm_var_a",
    )
