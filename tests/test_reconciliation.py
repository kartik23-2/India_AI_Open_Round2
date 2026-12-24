"""Independent pandas-vs-DuckDB reconciliation & data integrity tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from download_data import resolve_data_dir  # noqa: E402

DB_PATH = REPO_ROOT / "data" / "zippto.duckdb"

CITY_MAP = {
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


@pytest.fixture(scope="module")
def con():
    assert DB_PATH.exists(), "Run scripts/build_warehouse.py before running tests."
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def pandas_clean():
    """Completely independent pure-pandas implementation of the cleaning pipeline."""
    raw_dir = resolve_data_dir()
    orders = pd.read_csv(raw_dir / "orders.csv", dtype=str)
    stores = pd.read_csv(raw_dir / "stores.csv")
    exp = pd.read_csv(raw_dir / "experiment_assignment.csv")
    rider_cost = pd.read_csv(raw_dir / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((raw_dir / "cost_sheet.json").read_text(encoding="utf-8"))

    orders["raw_row_num"] = np.arange(len(orders))
    orders["city_clean"] = orders["city"].str.strip().str.lower().map(CITY_MAP)
    assert orders["city_clean"].notna().all(), "Unmapped city value found!"

    is_utc = (orders["source_system"] == "legacy_pos") | orders["created_at"].str.endswith("Z")
    ts_naive = pd.to_datetime(
        orders["created_at"].str.replace("T", " ", regex=False).str.replace("Z", "", regex=False),
        format="mixed",
    )
    orders["created_at_ist"] = ts_naive + pd.to_timedelta(is_utc.astype(int) * 330, unit="m")
    orders["is_utc"] = is_utc
    orders["is_test_bool"] = orders["is_test"].str.lower() == "true"
    orders["gmv_num"] = orders["gmv"].astype(float)
    orders["discount_num"] = orders["discount"].astype(float)
    orders["delivery_fee_num"] = orders["delivery_fee"].astype(float)
    orders["promised_num"] = orders["promised_minutes"].astype(int)
    orders["delivered_num"] = pd.to_numeric(orders["delivered_minutes"], errors="coerce")

    orders_sorted = orders.assign(
        src_rank=np.where(orders["source_system"] == "app", 0, 1)
    ).sort_values(["order_id", "created_at_ist", "src_rank", "raw_row_num"])
    dedup = orders_sorted.drop_duplicates(subset=["order_id"], keep="first").copy()

    refunds = dedup[(~dedup["is_test_bool"]) & (dedup["status"] == "REFUNDED")].copy()
    refunds["base_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    ref_agg = refunds.groupby("base_id")["gmv_num"].apply(lambda s: s.abs().sum())

    deliv = dedup[(~dedup["is_test_bool"]) & (dedup["status"] == "DELIVERED")].copy()
    deliv["refund_gmv"] = deliv["order_id"].map(ref_agg).fillna(0.0)
    deliv["net_gmv"] = deliv["gmv_num"] - deliv["refund_gmv"]
    deliv["hour"] = deliv["created_at_ist"].dt.hour
    deliv["is_night"] = deliv["hour"] < 4
    deliv["since_launch"] = deliv["created_at_ist"] >= pd.Timestamp("2026-09-28 00:00:00")
    deliv["is_on_time"] = deliv["delivered_num"] <= deliv["promised_num"]
    deliv = deliv.merge(rider_cost, on="hour", how="left")
    deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")

    return {
        "raw_utc_count": int(is_utc.sum()),
        "dup_count_dedup_first": int(len(orders) - len(dedup)),
        "deliv": deliv,
        "stores": stores,
        "exp": exp,
        "cost_sheet": cost_sheet,
    }


def test_data_quality_invariants(con):
    assert con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0] == (
        con.execute("SELECT COUNT(DISTINCT order_id) FROM clean_delivered_orders").fetchone()[0]
    )
    assert con.execute(
        "SELECT COUNT(*) FROM clean_delivered_orders WHERE city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad')"
    ).fetchone()[0] == 0
    assert con.execute(
        "SELECT COUNT(*) FROM clean_delivered_orders WHERE delivered_minutes IS NULL"
    ).fetchone()[0] == 0
    assert con.execute(
        "SELECT COUNT(*) FROM clean_delivered_orders WHERE since_launch AND is_night AND night_enabled = FALSE"
    ).fetchone()[0] == 0
    # Zero orphan refunds
    orphans = con.execute(
        """
        SELECT COUNT(*) FROM stg_refunds_agg r
        LEFT JOIN clean_delivered_orders o ON r.base_order_id = o.order_id
        WHERE o.order_id IS NULL
        """
    ).fetchone()[0]
    assert orphans == 0
    # Store-night spine exact count and fixed cost conservation
    n_sn, tot_cost = con.execute(
        "SELECT COUNT(*), SUM(store_night_cost_inr) FROM store_night_spine"
    ).fetchone()
    assert n_sn == 16 * 56
    assert abs(tot_cost - 896 * 2300.0) < 1e-6
    alloc_sum = con.execute(
        "SELECT SUM(night_store_cost_allocated) FROM fact_order_economics WHERE since_launch AND is_night"
    ).fetchone()[0]
    assert abs(alloc_sum - tot_cost) < 1e-4


def test_all_12_questions_match_pandas(con, pandas_clean):
    d = pandas_clean["deliv"]
    sl = d[d["since_launch"]]
    cs = pandas_clean["cost_sheet"]
    stores = pandas_clean["stores"]
    exp = pandas_clean["exp"]

    # Q1: Delivered orders (all 16 weeks)
    q1_sql = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]
    assert q1_sql == len(d)

    # Q2: Net GMV by city since launch
    q2_sql = con.execute(
        """
        SELECT city, SUM(net_gmv) AS net_gmv
        FROM clean_delivered_orders WHERE since_launch GROUP BY city ORDER BY city
        """
    ).fetchdf()
    q2_pd = sl.groupby("city_clean")["net_gmv"].sum().sort_index()
    for _, row in q2_sql.iterrows():
        assert abs(row["net_gmv"] - q2_pd[row["city"]]) < 0.01

    # Q3: Night share %
    q3_sql = con.execute(
        "SELECT 100.0 * AVG(CASE WHEN is_night THEN 1.0 ELSE 0.0 END) FROM clean_delivered_orders WHERE since_launch"
    ).fetchone()[0]
    assert abs(q3_sql - 100.0 * sl["is_night"].mean()) < 1e-6

    # Q4: AOV night & day
    q4_sql = dict(
        con.execute(
            "SELECT is_night, AVG(gmv) FROM clean_delivered_orders WHERE since_launch GROUP BY is_night"
        ).fetchall()
    )
    assert abs(q4_sql[True] - sl[sl["is_night"]]["gmv_num"].mean()) < 0.01
    assert abs(q4_sql[False] - sl[~sl["is_night"]]["gmv_num"].mean()) < 0.01

    # Q5: On-time %
    q5_sql = dict(
        con.execute(
            "SELECT is_night, 100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) FROM clean_delivered_orders WHERE since_launch GROUP BY is_night"
        ).fetchall()
    )
    assert abs(q5_sql[True] - 100.0 * sl[sl["is_night"]]["is_on_time"].mean()) < 1e-4
    assert abs(q5_sql[False] - 100.0 * sl[~sl["is_night"]]["is_on_time"].mean()) < 1e-4

    # Q6: Contribution margin per order
    q6_sql = dict(
        con.execute(
            "SELECT is_night, AVG(contribution_margin_var_a) FROM fact_order_economics WHERE since_launch GROUP BY is_night"
        ).fetchall()
    )
    gm = cs["gross_margin_on_goods"]
    pkg = cs["packaging_cost_per_order"]
    store_cost_total = (stores["night_enabled"] == True).sum() * 56 * cs["night_store_cost_per_store_per_night_inr"]
    night_sl = sl[sl["is_night"]]
    day_sl = sl[~sl["is_night"]]
    night_cm_pd = (
        (gm * (night_sl["gmv_num"] - night_sl["discount_num"]) + night_sl["delivery_fee_num"]
         - night_sl["rider_cost_per_order"] - pkg).sum()
        - store_cost_total
    ) / len(night_sl)
    day_cm_pd = (
        gm * (day_sl["gmv_num"] - day_sl["discount_num"]) + day_sl["delivery_fee_num"]
        - day_sl["rider_cost_per_order"] - pkg
    ).mean()
    assert abs(q6_sql[True] - night_cm_pd) < 0.01
    assert abs(q6_sql[False] - day_cm_pd) < 0.01

    # Q8: Night repeat rate
    q8_sql = con.execute(
        """
        WITH c AS (SELECT customer_id, COUNT(*) AS n FROM clean_delivered_orders WHERE since_launch AND is_night GROUP BY 1)
        SELECT 100.0 * AVG(CASE WHEN n >= 2 THEN 1.0 ELSE 0.0 END) FROM c
        """
    ).fetchone()[0]
    counts = night_sl.groupby("customer_id").size()
    assert abs(q8_sql - 100.0 * (counts >= 2).mean()) < 1e-4

    # Q9: Refund rate
    q9_sql = dict(
        con.execute(
            "SELECT is_night, 100.0 * SUM(refund_gmv) / SUM(gmv) FROM clean_delivered_orders WHERE since_launch GROUP BY is_night"
        ).fetchall()
    )
    assert abs(q9_sql[True] - 100.0 * night_sl["refund_gmv"].sum() / night_sl["gmv_num"].sum()) < 1e-4
    assert abs(q9_sql[False] - 100.0 * day_sl["refund_gmv"].sum() / day_sl["gmv_num"].sum()) < 1e-4

    # Q10: Duplicates removed (dedup-first)
    q10_sql = con.execute("SELECT COUNT(*) FROM audit_duplicate_rows").fetchone()[0]
    assert q10_sql == pandas_clean["dup_count_dedup_first"]

    # Q11: Raw UTC rows
    q11_sql = con.execute("SELECT COUNT(*) FROM stg_orders_standardized WHERE is_utc_source").fetchone()[0]
    assert q11_sql == pandas_clean["raw_utc_count"]

    # Q12: Experiment night orders per assigned user
    q12_sql = dict(
        con.execute(
            "SELECT experiment_group, AVG(CAST(night_orders AS DOUBLE)) FROM exp_user_level GROUP BY 1"
        ).fetchall()
    )
    for grp in ("free_delivery", "control"):
        n_users = (exp["experiment_group"] == grp).sum()
        n_orders = (night_sl["experiment_group"] == grp).sum()
        assert abs(q12_sql[grp] - n_orders / n_users) < 1e-6
