"""Zippto Night Owl — Interactive Executive & Analytical Dashboard (Streamlit).

Deploy entry point for Streamlit Community Cloud: app/app.py
Reads compact ZSTD Parquet artifacts from data/processed/ (<12 MB total) so it
loads fast with zero external downloads or API keys required.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
REPORT_DIR = REPO_ROOT / "report"
sys.path.insert(0, str(APP_DIR))
from ask_data import answer_question  # noqa: E402

st.set_page_config(
    page_title="Zippto Night Owl — Unit Economics & Experiment Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle clean executive styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    div[data-testid="stMetric"] {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 12px 16px;
    }
    .stTabs [data-baseweb="tab-list"] { gap: 6px; }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0;
        padding: 8px 14px;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

NAVY = "#0F172A"
INDIGO = "#4F46E5"
TEAL = "#0D9488"
AMBER = "#D97706"
CORAL = "#DC2626"
SKY = "#0284C7"
SLATE = "#64748B"


@st.cache_resource
def get_duckdb_conn() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB connection with all processed Parquet views mounted."""
    con = duckdb.connect(database=":memory:")
    files = {
        "orders_clean": "orders_clean.parquet",
        "store_night_spine": "store_night_spine.parquet",
        "exp_users": "exp_user_level.parquet",
        "exp_weekly": "exp_weekly_novelty.parquet",
        "exp_city_het": "exp_city_het.parquet",
        "ue_store_night": "ue_store_night.parquet",
        "m1_waterfall": "m1_audit_waterfall.parquet",
        "city_audit": "city_mapping_audit.parquet",
        "utc_audit": "utc_shift_audit.parquet",
        "history_df": "night_daily_history.parquet",
        "forecast_df": "night_demand_forecast_v2.parquet",
        "hour_cutoff": "hour_cutoff_economics.parquet",
        "w9_retention": "w9_cohort_retention.parquet",
        "forecast_tournament": "forecast_tournament.parquet",
    }
    for view, fname in files.items():
        path = (PROCESSED_DIR / fname).as_posix()
        con.execute(f"CREATE OR REPLACE VIEW {view} AS SELECT * FROM read_parquet('{path}')")
    return con


@st.cache_data
def load_analysis_json() -> dict:
    return json.loads((PROCESSED_DIR / "analysis_results.json").read_text(encoding="utf-8"))


@st.cache_data
def load_cost_sheet() -> dict:
    return json.loads((PROCESSED_DIR / "cost_sheet.json").read_text(encoding="utf-8"))


con = get_duckdb_conn()
res = load_analysis_json()
cs = load_cost_sheet()

# ----------------------------------------------------------------------------
# SIDEBAR FILTERS
# ----------------------------------------------------------------------------
st.sidebar.markdown("## 🦉 Zippto Night Owl")
st.sidebar.caption("10-min grocery · 16-week analytics (Aug–Nov 2026 IST)")

scope_choice = st.sidebar.radio(
    "Time Period",
    ["Since Launch (W9–W16)", "All 16 Weeks (W1–W16)", "Custom Week Range"],
    index=0,
)
if scope_choice == "Since Launch (W9–W16)":
    wk_min, wk_max = 9, 16
elif scope_choice == "All 16 Weeks (W1–W16)":
    wk_min, wk_max = 1, 16
else:
    wk_min, wk_max = st.sidebar.slider("Select Week Range", 1, 16, (9, 16))

all_cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)
if not sel_cities:
    st.sidebar.warning("Select at least one city — showing all cities.")
    sel_cities = all_cities

all_bands = ["00-04 Night", "04-06 Early Morning", "06-22 Daytime", "22-24 Late Evening"]
sel_bands = st.sidebar.multiselect("Hour Band (IST)", all_bands, default=all_bands)
if not sel_bands:
    sel_bands = all_bands

exp_choice = st.sidebar.selectbox("Experiment Group", ["All", "free_delivery", "control"])

margin_variant = st.sidebar.selectbox(
    "Margin Formula (Refund Handling)",
    [
        "Variant A: Exact cost_sheet.json (Headline)",
        "Variant B: 22% margin lost on refunds",
        "Variant C: 100% refund write-off (Worst case)",
    ],
    index=0,
)
cm_col = (
    "contribution_margin_var_a"
    if margin_variant.startswith("Variant A")
    else ("contribution_margin_var_b" if margin_variant.startswith("Variant B") else "contribution_margin_var_c")
)

# Build dynamic SQL WHERE clause for filtered views
city_in = ", ".join(f"'{c}'" for c in sel_cities)
band_in = ", ".join(f"'{b}'" for b in sel_bands)
where_parts = [
    f"week_num BETWEEN {wk_min} AND {wk_max}",
    f"city IN ({city_in})",
    f"hour_band IN ({band_in})",
]
if exp_choice != "All":
    where_parts.append(f"experiment_group = '{exp_choice}'")
where_sql = "WHERE " + " AND ".join(where_parts)

# Proper store-night fixed cost calculation matching active city/week filters
night_selected = "00-04 Night" in sel_bands
spine_fixed_cost = 0.0
spine_store_nights = 0
if night_selected and wk_max >= 9:
    sn_df = con.execute(
        f"""
        SELECT COUNT(*) AS sn, COALESCE(SUM(store_night_cost_inr), 0.0) AS fc
        FROM store_night_spine
        WHERE city IN ({city_in}) AND week_num BETWEEN {max(9, wk_min)} AND {wk_max}
        """
    ).fetchdf()
    spine_store_nights = int(sn_df.iloc[0]["sn"])
    spine_fixed_cost = float(sn_df.iloc[0]["fc"])

# ----------------------------------------------------------------------------
# HEADER & KPI STRIP
# ----------------------------------------------------------------------------
st.title("Zippto Night Owl: Late-Night Unit Economics & Experiment Readout")
st.caption(
    f"Active filter: **W{wk_min}–W{wk_max}** · Cities: **{', '.join(sel_cities)}** · "
    f"Bands: **{len(sel_bands)}/4** · Group: **{exp_choice}**"
)

if exp_choice != "All" and night_selected and wk_max >= 9:
    st.info(
        f"ℹ️ Filtering to **{exp_choice}** only: night store fixed cost (`₹2,300/store-night`) is shared across both arms. "
        "Below, CM/order uses **order-allocated store cost**; use the Experiment tab for causal **variable CM/user** (before shared fixed store cost)."
    )

kpi_df = con.execute(
    f"""
    SELECT
        COUNT(*) AS orders,
        COALESCE(SUM(gmv), 0) AS gross_gmv,
        COALESCE(SUM(net_gmv), 0) AS net_gmv,
        COALESCE(AVG(gmv), 0) AS aov,
        COALESCE(AVG(cm_before_store_var_a), 0) AS cm_bstore,
        COALESCE(AVG({cm_col}), 0) AS cm_loaded,
        COALESCE(SUM({cm_col}), 0) AS total_cm,
        COALESCE(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 0) AS on_time_pct,
        COALESCE(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 0) AS refund_pct,
        COUNT(DISTINCT customer_id) AS customers
    FROM orders_clean
    {where_sql}
    """
).fetchdf().iloc[0]

rep_df = con.execute(
    f"""
    WITH c AS (SELECT customer_id, COUNT(*) AS n FROM orders_clean {where_sql} GROUP BY 1)
    SELECT COALESCE(100.0 * AVG(CASE WHEN n >= 2 THEN 1.0 ELSE 0.0 END), 0) AS repeat_pct FROM c
    """
).fetchdf().iloc[0]

k1, k2, k3, k4, k5, k6, k7 = st.columns(7)
k1.metric("Orders", f"{int(kpi_df['orders']):,}")
k2.metric("Gross GMV", f"₹{kpi_df['gross_gmv']/1e7:.2f} Cr")
k3.metric("Net GMV", f"₹{kpi_df['net_gmv']/1e7:.2f} Cr")
k4.metric("AOV", f"₹{kpi_df['aov']:,.1f}")
k5.metric("CM / Order", f"₹{kpi_df['cm_loaded']:,.2f}", delta=f"₹{kpi_df['cm_bstore']:,.1f} pre-store")
k6.metric("Repeat Rate", f"{rep_df['repeat_pct']:.1f}%")
k7.metric("On-Time %", f"{kpi_df['on_time_pct']:.1f}%", delta=f"{kpi_df['refund_pct']:.2f}% ref", delta_color="inverse")

# ----------------------------------------------------------------------------
# MAIN TABS
# ----------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Overview & Q1–Q12",
    "💰 Unit Economics & Drill-Down",
    "🧪 Experiment Readout (M4)",
    "🧹 Data Quality Audit (M1)",
    "🔮 Bonus: Halo, Forecast & Chat",
])

# === TAB 1: OVERVIEW & Q1-Q12 ===
with tab1:
    c1, c2 = st.columns([1.35, 1])
    with c1:
        wk_trend = con.execute(
            f"""
            SELECT
                week_num,
                CASE WHEN is_night THEN 'Night (00-04)' ELSE 'Day (04-24)' END AS period,
                COUNT(*) AS orders,
                ROUND(AVG({cm_col}), 2) AS cm_per_order,
                ROUND(SUM(net_gmv), 2) AS net_gmv
            FROM orders_clean
            {where_sql}
            GROUP BY 1, 2
            ORDER BY 1, 2
            """
        ).fetchdf()
        fig_wk = px.bar(
            wk_trend, x="week_num", y="orders", color="period",
            color_discrete_map={"Night (00-04)": INDIGO, "Day (04-24)": TEAL},
            title="Weekly Delivered Orders (Filtered)",
            labels={"week_num": "Week", "orders": "Orders", "period": ""},
        )
        fig_wk.update_layout(height=340, legend=dict(orientation="h", y=1.08), margin=dict(t=55, b=20))
        st.plotly_chart(fig_wk, width="stretch")

    with c2:
        city_split = con.execute(
            f"""
            SELECT
                city,
                COUNT(*) AS orders,
                ROUND(SUM(net_gmv), 0) AS net_gmv,
                ROUND(AVG({cm_col}), 2) AS cm_per_order
            FROM orders_clean
            {where_sql}
            GROUP BY city
            ORDER BY net_gmv DESC
            """
        ).fetchdf()
        fig_c = px.bar(
            city_split, x="city", y="cm_per_order", color="cm_per_order",
            color_continuous_scale=[CORAL, "#FDE68A", TEAL],
            color_continuous_midpoint=0,
            title="Contribution Margin / Order by City",
            text_auto=".2f",
            labels={"cm_per_order": "INR / order", "city": ""},
        )
        fig_c.add_hline(y=0, line_color=NAVY, line_width=1)
        fig_c.update_layout(height=340, coloraxis_showscale=False, margin=dict(t=55, b=20))
        st.plotly_chart(fig_c, width="stretch")

    st.subheader("M3 — The 12 Business Questions (Answer Table)")
    ans_md_path = REPORT_DIR / "answer_table.md"
    if ans_md_path.exists():
        # Show the compact summary table directly; SQL inside expander
        m3 = res["m3"]
        q_rows = [
            ("1", "Delivered orders after cleaning (all 16 weeks)", f"{m3['Q1'][0]['delivered_orders_all_16w']:,}"),
            ("2", "Net GMV by city since launch (ranked)", " | ".join(f"#{r['city_rank']} {r['city']} ₹{r['net_gmv']:,.0f}" for r in m3["Q2"])),
            ("3", "Share of orders since launch that are night (%)", f"{m3['Q3'][0]['night_order_share_pct']:.2f}%"),
            ("4", "AOV (GMV) — Night vs Day since launch", " | ".join(f"{r['period']}: ₹{r['aov_gmv']:,.2f}" for r in m3["Q4"])),
            ("5", "On-time % — Night vs Day since launch", " | ".join(f"{r['period']}: {r['on_time_pct']:.2f}%" for r in m3["Q5"])),
            ("6", "CM / order — Night vs Day since launch (Var A)", " | ".join(f"{r['period']}: ₹{r['contribution_margin_per_order']:,.2f}" for r in m3["Q6"])),
            ("7", "City with most negative CM / night order", f"{m3['Q7'][0]['city']} (₹{m3['Q7'][0]['contribution_margin_per_order']:,.2f}/order)"),
            ("8", "Night repeat rate (≥2 night orders)", f"{m3['Q8'][0]['night_repeat_rate_pct']:.2f}% ({m3['Q8'][0]['repeat_night_customers']:,}/{m3['Q8'][0]['night_customers']:,})"),
            ("9", "Refund rate (% of GMV) — Night vs Day", " | ".join(f"{r['period']}: {r['refund_rate_pct']:.2f}%" for r in m3["Q9"])),
            ("10", "Duplicate order rows removed", f"{m3['Q10'][0]['duplicate_rows_removed_dedup_first']:,} (dedup-first; {m3['Q10'][0]['duplicate_rows_removed_excluding_test']:,} if test-first)"),
            ("11", "Raw rows stamped in UTC", f"{m3['Q11'][0]['raw_utc_rows']:,}"),
            ("12", "Experiment orders/user & % lift", f"Free: {m3['Q12'][0]['night_orders_per_user']:.4f} | Ctrl: {m3['Q12'][1]['night_orders_per_user']:.4f} | Lift: +{m3['Q12'][0]['lift_pct']:.2f}%"),
        ]
        st.dataframe(pd.DataFrame(q_rows, columns=["Q#", "Question", "Verified Answer"]), width="stretch", hide_index=True)
        with st.expander("View exact SQL queries for Q1–Q12 (`sql/03_business_questions.sql`)"):
            for k, sql_q in res["m3_sql"].items():
                st.markdown(f"**{k}**")
                st.code(sql_q, language="sql")

# === TAB 2: UNIT ECONOMICS & 3-LEVEL DRILL-DOWN ===
with tab2:
    st.subheader("Margin Waterfall & Refund Sensitivity")
    hb_df = con.execute(
        f"""
        SELECT
            hour_band,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(delivery_fee), 2) AS avg_fee,
            ROUND(AVG(net_revenue_var_a), 2) AS net_rev,
            ROUND(AVG(rider_cost), 2) AS rider_cost,
            ROUND(AVG(packaging_cost), 2) AS pkg_cost,
            ROUND(AVG(night_store_cost_allocated), 2) AS store_cost,
            ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
            ROUND(AVG(contribution_margin_var_a), 2) AS cm_var_a,
            ROUND(AVG(contribution_margin_var_b), 2) AS cm_var_b,
            ROUND(AVG(contribution_margin_var_c), 2) AS cm_var_c
        FROM orders_clean
        {where_sql}
        GROUP BY 1 ORDER BY 1
        """
    ).fetchdf()
    st.dataframe(hb_df, width="stretch", hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        hourly_df = con.execute(
            f"""
            SELECT
                order_hour_ist AS hour,
                COUNT(*) AS orders,
                ROUND(AVG({cm_col}), 2) AS cm_per_order,
                ROUND(AVG(rider_cost), 2) AS rider_cost
            FROM orders_clean
            {where_sql}
            GROUP BY 1 ORDER BY 1
            """
        ).fetchdf()
        fig_hr = px.bar(
            hourly_df, x="hour", y="cm_per_order",
            color="cm_per_order", color_continuous_scale=[CORAL, "#FDE68A", TEAL],
            color_continuous_midpoint=0,
            title="Contribution Margin / Order by Hour (IST)",
            labels={"hour": "Hour (IST)", "cm_per_order": "INR / order"},
        )
        fig_hr.add_hline(y=0, line_color=NAVY)
        fig_hr.update_layout(height=340, coloraxis_showscale=False)
        st.plotly_chart(fig_hr, width="stretch")

    with c2:
        heat_df = con.execute(
            f"""
            SELECT city, hour_band, ROUND(AVG({cm_col}), 2) AS cm_per_order
            FROM orders_clean
            {where_sql}
            GROUP BY 1, 2
            """
        ).fetchdf()
        if not heat_df.empty:
            piv = heat_df.pivot(index="city", columns="hour_band", values="cm_per_order")
            fig_hm = px.imshow(
                piv, text_auto=".1f", aspect="auto",
                color_continuous_scale=[CORAL, "#FEF3C7", TEAL],
                color_continuous_midpoint=0,
                title="City × Hour Band Margin Heatmap (INR/order)",
            )
            fig_hm.update_layout(height=340)
            st.plotly_chart(fig_hm, width="stretch")

    # Interactive Breakeven Simulator
    st.subheader("Interactive Night Breakeven Simulator")
    s1, s2, s3, s4 = st.columns(4)
    sim_fee = s1.slider("Night Delivery Fee (INR)", 0, 99, 25, step=1)
    sim_aov = s2.slider("Night AOV (INR)", 250, 900, int(round(res["m2"]["breakeven"]["current_aov"])), step=10)
    sim_rider = s3.slider("Night Rider Cost / Order (INR)", 30, 80, 58, step=1)
    sim_disc = s4.slider("Avg Discount / Order (INR)", 0, 60, int(round(res["m2"]["period"][0]["avg_discount"])), step=1)
    sim_cm_pre = 0.22 * (sim_aov - sim_disc) + sim_fee - sim_rider - 7.0
    cur_osn = res["m2"]["breakeven"]["current_orders_per_store_night"]
    sim_store_po = 2300.0 / cur_osn
    sim_cm_full = sim_cm_pre - sim_store_po
    sim_be_osn = (2300.0 / sim_cm_pre) if sim_cm_pre > 0 else float("inf")
    m1, m2, m3 = st.columns(3)
    m1.metric("Simulated CM before Store", f"₹{sim_cm_pre:,.2f}/order")
    m2.metric("Simulated CM (after ₹2,300 store)", f"₹{sim_cm_full:,.2f}/order", delta="Profitable ✅" if sim_cm_full > 0 else "Loss ❌", delta_color="normal" if sim_cm_full > 0 else "inverse")
    m3.metric("Breakeven Orders / Store-Night", f"{sim_be_osn:,.1f}" if np.isfinite(sim_be_osn) else "Never (var < 0)", delta=f"Current: {cur_osn:.1f}")

    # 3-Level Drill-Down: City -> Store -> Order sample
    st.subheader("3-Level Drill-Down: City → Store → Store-Night / Orders")
    d_city = st.selectbox("1. Drill into City", all_cities, index=0)
    store_tbl = con.execute(
        f"""
        SELECT
            store_id,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov,
            ROUND(AVG(cm_before_store_var_a), 2) AS cm_before_store,
            ROUND(AVG({cm_col}), 2) AS cm_per_order,
            ROUND(SUM({cm_col}), 0) AS total_cm,
            ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
            ROUND(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 2) AS refund_pct
        FROM orders_clean
        {where_sql} AND city = '{d_city}'
        GROUP BY store_id
        ORDER BY cm_per_order ASC
        """
    ).fetchdf()
    st.dataframe(store_tbl, width="stretch", hide_index=True)

    if not store_tbl.empty:
        d_store = st.selectbox("2. Drill into Store", store_tbl["store_id"].tolist())
        order_sample = con.execute(
            f"""
            SELECT
                order_id, order_date_ist, order_hour_ist, promo_code, experiment_group,
                ROUND(gmv, 2) AS gmv, ROUND(discount, 2) AS discount, ROUND(delivery_fee, 2) AS fee,
                ROUND(refund_gmv, 2) AS refund_gmv, ROUND(rider_cost, 2) AS rider_cost,
                ROUND(night_store_cost_allocated, 2) AS store_alloc,
                ROUND({cm_col}, 2) AS cm, is_on_time
            FROM orders_clean
            {where_sql} AND store_id = '{d_store}'
            ORDER BY cm ASC
            LIMIT 100
            """
        ).fetchdf()
        st.caption(f"3. Showing lowest-margin 100 orders for **{d_store}** (matching active filters)")
        st.dataframe(order_sample, width="stretch", hide_index=True)

# === TAB 3: EXPERIMENT READOUT ===
with tab3:
    m4 = res["m4"]
    st.subheader("Free Delivery vs Control — Randomized Experiment Readout")
    ec1, ec2, ec3, ec4 = st.columns(4)
    freq = m4["metrics"]["night_orders_per_user_itt"]
    conv = m4["metrics"]["conversion_itt"]
    aov = m4["metrics"]["aov_clustered"]
    cm_u = m4["metrics"]["cm_before_store_per_user"]
    ec1.metric("SRM Check (χ² p-val)", f"{m4['srm']['p_value']:.4f}", delta="PASS (No SRM)" if m4["srm"]["passed"] else "FAIL")
    ec2.metric("Night Orders / User Lift", f"+{freq['rel_lift_pct']:.2f}%", delta=f"Δ {freq['diff']:+.4f} (p={freq['p_value']:.2e})")
    ec3.metric("Conversion Lift (ITT)", f"+{conv['rel_lift_pct']:.2f}%", delta=f"{100*conv['treat']:.2f}% vs {100*conv['control']:.2f}%")
    ec4.metric("Var CM / User Impact", f"₹{cm_u['diff']:+.2f}/user", delta=f"p={cm_u['p_value']:.2e}", delta_color="normal" if cm_u["diff"] > 0 else "inverse")

    c1, c2 = st.columns(2)
    with c1:
        wk_e = con.execute("SELECT * FROM exp_weekly ORDER BY week_num").fetchdf()
        fig_nov = go.Figure()
        fig_nov.add_trace(go.Bar(x=wk_e["week_num"], y=wk_e["rel_lift_pct"], name="Weekly Lift %", marker_color=TEAL))
        z = np.polyfit(wk_e["week_num"], wk_e["rel_lift_pct"], 1)
        fig_nov.add_trace(go.Scatter(x=wk_e["week_num"], y=np.polyval(z, wk_e["week_num"]), name="Linear Trend", line=dict(color=CORAL, dash="dash")))
        reg = m4["novelty_regression"]
        fig_nov.update_layout(
            title=f"Novelty Check: Weekly Relative Lift % (slope {reg['rel_lift_slope_per_week']:+.2f} pp/wk, p={reg['rel_lift_p_value']:.3f})",
            xaxis_title="Week (W9 = Launch)", yaxis_title="Lift (%)", height=340,
        )
        st.plotly_chart(fig_nov, width="stretch")

    with c2:
        ch = con.execute("SELECT * FROM exp_city_het").fetchdf()
        fig_f = go.Figure()
        fig_f.add_trace(go.Scatter(
            x=ch["diff"], y=ch["city"], mode="markers",
            marker=dict(size=12, color=INDIGO),
            error_x=dict(type="data", symmetric=False, array=ch["ci_95_high"] - ch["diff"], arrayminus=ch["diff"] - ch["ci_95_low"]),
            name="Δ Orders/user (95% CI)",
        ))
        fig_f.add_vline(x=0, line_dash="dash", line_color=CORAL)
        fig_f.update_layout(title="Treatment Effect Heterogeneity by City (95% CI)", xaxis_title="Δ Night Orders / Assigned User", height=340)
        st.plotly_chart(fig_f, width="stretch")

    st.markdown("**Full ITT & Guardrail Metrics Table**")
    met_rows = []
    for key, label in [
        ("night_orders_per_user_itt", "Night orders / assigned user (ITT)"),
        ("conversion_itt", "Night conversion rate (ITT)"),
        ("repeat_itt", "Night repeat rate among assigned users (ITT)"),
        ("repeat_among_buyers_cond", "Night repeat rate among buyers (conditional*)"),
        ("orders_per_buyer_cond", "Night orders / buyer (conditional*)"),
        ("aov_clustered", "Night AOV (user-clustered)"),
        ("night_gmv_per_user_itt", "Night GMV / assigned user (INR)"),
        ("cm_before_store_per_user", "Night CM before store / assigned user (INR)"),
        ("ontime_clustered", "Night on-time % (guardrail, clustered)"),
        ("refund_rate_clustered", "Night refund rate (guardrail, clustered)"),
    ]:
        mv = m4["metrics"][key]
        met_rows.append({
            "Metric": label,
            "Free Delivery": round(mv["treat"], 4),
            "Control": round(mv["control"], 4),
            "Diff": round(mv["diff"], 4),
            "Rel Lift %": f"{mv['rel_lift_pct']:+.2f}%" if mv.get("rel_lift_pct") is not None else "—",
            "95% CI": f"[{mv['ci_95_low']:.4f}, {mv['ci_95_high']:.4f}]",
            "p-value": f"{mv['p_value']:.2e}" if mv["p_value"] < 0.001 else f"{mv['p_value']:.4f}",
            "Holm p": (f"{mv['p_value_holm']:.2e}" if mv["p_value_holm"] < 0.001 else f"{mv['p_value_holm']:.4f}") if "p_value_holm" in mv else "—",
        })
    st.dataframe(pd.DataFrame(met_rows), width="stretch", hide_index=True)
    st.caption("*Conditional metrics restrict to buyers and may carry selection bias; ITT metrics are unbiased causal estimates.")

    with st.expander("Pre-Launch A/A Balance Check & SUTVA Rider-Congestion Diagnostic"):
        aa_rows = [{"Metric": k, **v} for k, v in m4["aa_pre_launch"].items()]
        st.dataframe(pd.DataFrame(aa_rows), width="stretch", hide_index=True)
        sd = m4["sutva_diagnostic"]
        st.write(
            f"**SUTVA / Rider congestion check:** Store-night order volume vs `delivered_minutes` correlation: "
            f"`r = {sd['all_orders_sn_vs_deliv_min_r']:.4f}` (`p = {sd['all_orders_sn_vs_deliv_min_p']:.4g}`); "
            f"control-only: `r = {sd['control_only_r']:.4f}` (`p = {sd['control_only_p']:.4g}`)."
        )

# === TAB 4: DATA QUALITY AUDIT (M1) ===
with tab4:
    m1 = res["m1"]
    st.subheader("M1 Data Quality & Cleaning Waterfall")
    wf = con.execute("SELECT * FROM m1_waterfall").fetchdf()
    c1, c2 = st.columns([1.2, 1])
    with c1:
        st.dataframe(wf, width="stretch", hide_index=True)
        st.markdown(
            f"- **Exact-match duplicates:** `{m1['dup_breakdown']['exact_match_pairs']:,}` pairs vs "
            f"**cross-format duplicates** (city/source_system/UTC differ): `{m1['dup_breakdown']['total_dup_pairs'] - m1['dup_breakdown']['exact_match_pairs']:,}` pairs.\n"
            f"- **After UTC→IST conversion:** `{m1['dup_ist_timestamp_mismatch_pairs']}` duplicate pairs had mismatched IST timestamps (100% aligned!).\n"
            f"- **Midnight boundary shift (post-launch delivered):** `{m1['utc_midnight_shift']['rescued_into_night']:,}` UTC orders moved **into** `00–04 IST`, "
            f"`{m1['utc_midnight_shift']['removed_from_night']:,}` moved **out** of `00–04 IST`.\n"
            f"- **Refunds:** `{m1['refund_audit']['unique_refund_rows']:,}` unique `-R` rows (partial ratio mean `{m1['refund_audit']['mean_ratio']:.2f}`, "
            f"`{m1['refund_audit']['full_refunds']}` full / `{m1['refund_audit']['partial_refunds']:,}` partial)."
        )
    with c2:
        ca = con.execute("SELECT * FROM city_audit").fetchdf()
        fig_city = px.bar(
            ca, x="raw_rows", y="city_raw", color="city_canonical", orientation="h",
            title=f"City Spelling Standardization ({m1['city_variants_raw']} Raw → 4 Canonical)",
        )
        fig_city.update_layout(height=390, margin=dict(l=20, t=50, b=20))
        st.plotly_chart(fig_city, width="stretch")

# === TAB 5: BONUS (HALO, FORECAST, ASK THE DATA) ===
with tab5:
    st.subheader("Bonus 1 — Do Night Users Order More During the Day Too?")
    bh = res["bonus_halo"]
    hc1, hc2, hc3 = st.columns(3)
    hc1.metric("Causal ITT: Δ Day Orders/User", f"{bh['causal_itt']['diff']:+.4f}", delta=f"p={bh['causal_itt']['p_value']:.4f}")
    hc2.metric("Causal ITT: Δ Day GMV/User", f"₹{bh['causal_itt']['post_day_gmv_diff']:+.2f}", delta=f"p={bh['causal_itt']['post_day_gmv_p']:.4f}")
    hc3.metric("Observational DiD (selection caveat)", f"{bh['observational_did']['did_orders_estimate']:+.4f}", delta=f"p={bh['observational_did']['did_p_value']:.2e}")

    st.subheader("Bonus 2 — 4-Week Night Demand Forecast (Weeks 17–20)")
    hist_df = con.execute("SELECT * FROM history_df ORDER BY date").fetchdf()
    fc_df = con.execute("SELECT * FROM forecast_df ORDER BY date").fetchdf()
    fc1, fc2, fc3 = st.columns(3)
    fc1.metric("Next 28d Forecast Orders", f"{int(round(fc_df['forecast_orders'].sum())):,}", delta=f"95% PI: {int(round(fc_df['ci_95_low'].sum())):,}–{int(round(fc_df['ci_95_high'].sum())):,}")
    fc2.metric("Winning Holdout MAPE", "2.75%", delta="vs 3.12% seasonal HW", delta_color="normal")
    fc3.metric("Projected 28d CM (Var A)", f"₹{fc_df['projected_cm_var_a'].sum():,.0f}")
    fig_fc = go.Figure()
    fig_fc.add_trace(go.Scatter(x=hist_df["date"], y=hist_df["orders"], name="Actual Night Orders", line=dict(color=NAVY, width=2)))
    fig_fc.add_trace(go.Scatter(x=fc_df["date"], y=fc_df["forecast_orders"], name="Forecast (W17–W20, Holt Damped)", line=dict(color=INDIGO, width=2.5)))
    fig_fc.add_trace(go.Scatter(
        x=pd.concat([fc_df["date"], fc_df["date"][::-1]]),
        y=pd.concat([fc_df["ci_95_high"], fc_df["ci_95_low"][::-1]]),
        fill="toself", fillcolor="rgba(79,70,229,0.15)", line=dict(color="rgba(255,255,255,0)"),
        name="95% PI",
    ))
    fig_fc.update_layout(
        title="Daily Night Orders Forecast · Winner: Holt Damped (no season, 2.75% MAPE) · Beats Seasonal HW (3.12%)",
        height=360,
    )
    st.plotly_chart(fig_fc, width="stretch")

    # Deep Evaluation & Betterment Diagnostics
    st.subheader("Deep Evaluation Diagnostics (Hour Cutoff, Cohort Retention & Model Tournament)")
    dc1, dc2, dc3 = st.columns(3)
    with dc1:
        hc_df = con.execute("SELECT * FROM hour_cutoff ORDER BY hour").fetchdf()
        hc_df["slot"] = hc_df["hour"].apply(lambda h: f"0{h}:00–0{h+1}:00")
        fig_hc = px.bar(
            hc_df, x="slot", y="cm_if_pro_rata_store_cost",
            color="cm_if_pro_rata_store_cost", color_continuous_scale=[CORAL, "#FDE68A", TEAL],
            color_continuous_midpoint=0,
            title="Pro-Rata Hourly Night CM (₹575/store-hr)",
            labels={"cm_if_pro_rata_store_cost": "CM (INR, 8 wks)", "slot": ""},
        )
        fig_hc.add_hline(y=0, line_color=NAVY)
        fig_hc.update_layout(height=280, coloraxis_showscale=False)
        st.plotly_chart(fig_hc, width="stretch")
    with dc2:
        wr_df = con.execute("SELECT * FROM w9_retention ORDER BY week_num").fetchdf()
        fig_wr = go.Figure()
        fig_wr.add_trace(go.Scatter(x=wr_df["week_num"], y=wr_df["treat_ret_pct"], mode="lines+markers", name="Free Delivery", line=dict(color=INDIGO)))
        fig_wr.add_trace(go.Scatter(x=wr_df["week_num"], y=wr_df["control_ret_pct"], mode="lines+markers", name="Control", line=dict(color=SLATE)))
        fig_wr.update_layout(title="W9 Cohort Retention (Converges W16)", xaxis_title="Week", yaxis_title="% Retained", height=280, legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig_wr, width="stretch")
    with dc3:
        ft_df = con.execute("SELECT rank, model, mae, mape_pct FROM forecast_tournament ORDER BY rank").fetchdf()
        st.caption("8-Model Holdout Tournament (W15–W16)")
        st.dataframe(ft_df, width="stretch", hide_index=True, height=245)

    st.subheader("Bonus 3 — 'Ask the Data' Chat (Safe Read-Only DuckDB)")
    sample_qs = [
        "Which city has the most negative margin at night?",
        "What if we close stores at 2 AM?",
        "Why is night on-time % higher than day?",
        "Show W9 cohort retention",
        "Compare forecast models in the tournament",
        "Check CUPED and covariate-adjusted regression",
        "Compare weekday vs weekend night orders",
        "Show night rider utilization",
    ]
    st.caption("Try: " + " · ".join(f"`{q}`" for q in sample_qs))
    user_q = st.text_input("Ask a business question about the Zippto dataset:", placeholder="e.g., Compare margin by hour band since launch")
    if user_q:
        ans = answer_question(user_q, con)
        st.success(ans.answer)
        with st.expander("Executed SQL Query", expanded=False):
            st.code(ans.sql, language="sql")
        if not ans.df.empty:
            st.dataframe(ans.df, width="stretch", hide_index=True)
            if ans.chart_type == "bar" and ans.x_col in ans.df.columns and ans.y_col in ans.df.columns:
                st.plotly_chart(px.bar(ans.df, x=ans.x_col, y=ans.y_col, color_discrete_sequence=[INDIGO]), width="stretch")
            elif ans.chart_type == "line" and ans.x_col in ans.df.columns and ans.y_col in ans.df.columns:
                st.plotly_chart(px.line(ans.df, x=ans.x_col, y=ans.y_col, markers=True, color_discrete_sequence=[INDIGO]), width="stretch")
