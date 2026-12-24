"""Build the DuckDB analytical warehouse and export compact Parquet files.

Executes sql/01_clean_orders.sql, sql/02_unit_economics.sql,
sql/04_experiment.sql, and sql/05_bonus_halo.sql against the raw CSV/JSON files,
then writes compact ZSTD-compressed Parquet snapshots to data/processed/ for fast
Streamlit Community Cloud loading.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from download_data import resolve_data_dir  # noqa: E402

SQL_DIR = REPO_ROOT / "sql"
DATA_DIR = REPO_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
DB_PATH = DATA_DIR / "zippto.duckdb"


def build_warehouse() -> Path:
    raw_dir = resolve_data_dir()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # Reset DB cleanly for deterministic rebuild
    if DB_PATH.exists():
        DB_PATH.unlink()

    con = duckdb.connect(str(DB_PATH))
    try:
        # Load raw orders strictly as VARCHAR to preserve trailing spaces & Z timestamps
        orders_path = (raw_dir / "orders.csv").as_posix()
        cust_path = (raw_dir / "customers.csv").as_posix()
        stores_path = (raw_dir / "stores.csv").as_posix()
        riders_path = (raw_dir / "riders.csv").as_posix()
        exp_path = (raw_dir / "experiment_assignment.csv").as_posix()
        rider_cost_path = (raw_dir / "cost_rider_by_hour.csv").as_posix()
        cost_sheet = json.loads((raw_dir / "cost_sheet.json").read_text(encoding="utf-8"))

        con.execute(
            f"CREATE OR REPLACE TABLE raw_orders AS "
            f"SELECT * FROM read_csv_auto('{orders_path}', all_varchar=true, header=true)"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw_customers AS "
            f"SELECT customer_id, city, CAST(signup_date AS DATE) AS signup_date "
            f"FROM read_csv_auto('{cust_path}', header=true)"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw_stores AS "
            f"SELECT store_id, city, CAST(night_enabled AS BOOLEAN) AS night_enabled "
            f"FROM read_csv_auto('{stores_path}', header=true)"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw_riders AS "
            f"SELECT * FROM read_csv_auto('{riders_path}', header=true)"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw_experiment_assignment AS "
            f"SELECT customer_id, experiment_group, CAST(assigned_at AS DATE) AS assigned_at "
            f"FROM read_csv_auto('{exp_path}', header=true)"
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw_cost_rider_by_hour AS "
            f"SELECT CAST(hour AS INTEGER) AS hour, CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order "
            f"FROM read_csv_auto('{rider_cost_path}', header=true)"
        )
        con.execute(
            """
            CREATE OR REPLACE TABLE raw_cost_sheet AS
            SELECT
                ?::DOUBLE AS gross_margin_on_goods,
                ?::DOUBLE AS packaging_cost_per_order,
                ?::DOUBLE AS night_store_cost_per_store_per_night_inr
            """,
            [
                float(cost_sheet["gross_margin_on_goods"]),
                float(cost_sheet["packaging_cost_per_order"]),
                float(cost_sheet["night_store_cost_per_store_per_night_inr"]),
            ],
        )

        # Execute SQL transformation scripts in order
        for sql_file in (
            "01_clean_orders.sql",
            "02_unit_economics.sql",
            "04_experiment.sql",
            "05_bonus_halo.sql",
        ):
            sql_text = (SQL_DIR / sql_file).read_text(encoding="utf-8")
            con.execute(sql_text)
            print(f"Executed sql/{sql_file}")

        # Save cost sheet copy for dashboard portability
        (PROCESSED_DIR / "cost_sheet.json").write_text(
            json.dumps(cost_sheet, indent=2), encoding="utf-8"
        )

        # Export compact Parquet artifacts for dashboard & reproducibility
        exports = {
            "orders_clean.parquet": """
                SELECT
                    order_id,
                    customer_id,
                    store_id,
                    rider_id,
                    city,
                    order_date_ist,
                    CAST(order_hour_ist AS TINYINT) AS order_hour_ist,
                    CAST(week_num AS TINYINT) AS week_num,
                    iso_dow,
                    is_night,
                    hour_band,
                    since_launch,
                    CAST(gmv AS FLOAT) AS gmv,
                    CAST(discount AS FLOAT) AS discount,
                    CAST(delivery_fee AS FLOAT) AS delivery_fee,
                    promo_code,
                    CAST(promised_minutes AS TINYINT) AS promised_minutes,
                    CAST(delivered_minutes AS FLOAT) AS delivered_minutes,
                    is_on_time,
                    CAST(refund_gmv AS FLOAT) AS refund_gmv,
                    is_refunded,
                    CAST(net_gmv AS FLOAT) AS net_gmv,
                    CAST(rider_cost AS FLOAT) AS rider_cost,
                    CAST(packaging_cost AS FLOAT) AS packaging_cost,
                    CAST(night_store_cost_allocated AS FLOAT) AS night_store_cost_allocated,
                    CAST(net_revenue_var_a AS FLOAT) AS net_revenue_var_a,
                    CAST(cm_before_store_var_a AS FLOAT) AS cm_before_store_var_a,
                    CAST(contribution_margin_var_a AS FLOAT) AS contribution_margin_var_a,
                    CAST(contribution_margin_var_b AS FLOAT) AS contribution_margin_var_b,
                    CAST(contribution_margin_var_c AS FLOAT) AS contribution_margin_var_c,
                    night_enabled,
                    experiment_group
                FROM fact_order_economics
            """,
            "store_night_spine.parquet": "SELECT * FROM store_night_spine",
            "exp_user_level.parquet": "SELECT * FROM exp_user_level",
            "cost_rider_by_hour.parquet": "SELECT * FROM raw_cost_rider_by_hour ORDER BY hour",
            "city_mapping_audit.parquet": """
                SELECT
                    city_raw,
                    city AS city_canonical,
                    COUNT(*) AS raw_rows
                FROM stg_orders_standardized
                GROUP BY 1, 2
                ORDER BY 2, 3 DESC
            """,
            "utc_shift_audit.parquet": """
                SELECT
                    CAST(EXTRACT(HOUR FROM CAST(REPLACE(REPLACE(created_at_raw, 'T', ' '), 'Z', '') AS TIMESTAMP)) AS INTEGER) AS raw_hour,
                    CAST(EXTRACT(HOUR FROM created_at_ist) AS INTEGER) AS ist_hour,
                    is_utc_source,
                    COUNT(*) AS raw_rows
                FROM stg_orders_standardized
                GROUP BY 1, 2, 3
                ORDER BY 3, 1, 2
            """,
        }

        for filename, query in exports.items():
            out_path = (PROCESSED_DIR / filename).as_posix()
            con.execute(
                f"COPY ({query}) TO '{out_path}' (FORMAT PARQUET, COMPRESSION ZSTD)"
            )
            size_mb = (PROCESSED_DIR / filename).stat().st_size / (1024 * 1024)
            print(f"Exported data/processed/{filename} ({size_mb:.2f} MB)")

        # Build & print M1 Audit Waterfall summary
        waterfall = con.execute(
            """
            SELECT '1. Raw orders.csv' AS stage, COUNT(*) AS rows FROM raw_orders
            UNION ALL
            SELECT '2. Duplicate order_id removed (dedup-first)', -COUNT(*) FROM audit_duplicate_rows
            UNION ALL
            SELECT '3. After deduplication', COUNT(*) FROM stg_orders_dedup
            UNION ALL
            SELECT '4. Test orders removed (is_test=TRUE)', -COUNT(*) FROM audit_test_rows
            UNION ALL
            SELECT '5. Cancelled orders excluded', -COUNT(*) FROM stg_cancelled_orders
            UNION ALL
            SELECT '6. Refund rows linked (-R -> parent)', -COUNT(*) FROM stg_orders_dedup WHERE is_test = FALSE AND status = 'REFUNDED'
            UNION ALL
            SELECT '7. Clean delivered orders (all 16w)', COUNT(*) FROM clean_delivered_orders
            """
        ).fetchdf()
        waterfall.to_parquet(PROCESSED_DIR / "m1_audit_waterfall.parquet", index=False)
        print("\n=== M1 AUDIT WATERFALL ===")
        print(waterfall.to_string(index=False))

    finally:
        con.close()

    return DB_PATH


if __name__ == "__main__":
    build_warehouse()
