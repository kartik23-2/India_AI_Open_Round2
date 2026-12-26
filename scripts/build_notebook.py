"""Programmatically create and execute notebooks/zippto_analysis.ipynb."""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf
from nbconvert.preprocessors import ExecutePreprocessor

REPO_ROOT = Path(__file__).resolve().parent.parent
NB_PATH = REPO_ROOT / "notebooks" / "zippto_analysis.ipynb"


def build_notebook() -> Path:
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    nb = nbf.v4.new_notebook()
    cells = [
        nbf.v4.new_markdown_cell(
            "# Zippto Night Owl — End-to-End Analysis Notebook\n\n"
            "India AI Open, Round 2 · Reproducible walkthrough over the cleaned Parquet snapshots in `data/processed/` "
            "(generated from raw CSVs by `scripts/build_warehouse.py` and `scripts/run_analysis.py`)."
        ),
        nbf.v4.new_code_cell(
            "import json\n"
            "from pathlib import Path\n"
            "import duckdb\n"
            "import pandas as pd\n"
            "from IPython.display import display, Image\n\n"
            "ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()\n"
            "PROC = ROOT / 'data' / 'processed'\n"
            "FIGS = ROOT / 'report' / 'figures'\n"
            "res = json.loads((PROC / 'analysis_results.json').read_text(encoding='utf-8'))\n\n"
            "con = duckdb.connect(':memory:')\n"
            "for name, fname in [\n"
            "    ('orders_clean', 'orders_clean.parquet'),\n"
            "    ('store_night_spine', 'store_night_spine.parquet'),\n"
            "    ('exp_users', 'exp_user_level.parquet'),\n"
            "    ('exp_weekly', 'exp_weekly_novelty.parquet'),\n"
            "    ('m1_waterfall', 'm1_audit_waterfall.parquet'),\n"
            "    ('city_audit', 'city_mapping_audit.parquet'),\n"
            "]:\n"
            "    con.execute(f\"CREATE VIEW {name} AS SELECT * FROM read_parquet('{(PROC / fname).as_posix()}')\")\n"
            "print('Loaded views successfully.')"
        ),
        nbf.v4.new_markdown_cell("## 1. M1 — Data Quality & Cleaning Waterfall"),
        nbf.v4.new_code_cell(
            "display(con.execute('SELECT * FROM m1_waterfall').fetchdf())\n"
            "display(con.execute('SELECT * FROM city_audit').fetchdf())\n"
            "print('Duplicate breakdown:', res['m1']['dup_breakdown'])\n"
            "print('UTC midnight shift:', res['m1']['utc_midnight_shift'])"
        ),
        nbf.v4.new_markdown_cell("## 2. M2 — Unit Economics (Night vs Day, City & Breakeven)"),
        nbf.v4.new_code_cell(
            "display(pd.DataFrame(res['m2']['period']))\n"
            "display(pd.DataFrame(res['m2']['city_night']))\n"
            "display(pd.DataFrame(res['m2']['store_night']).head(5))\n"
            "print('Breakeven:', res['m2']['breakeven'])"
        ),
        nbf.v4.new_code_cell(
            "display(Image(filename=str(FIGS / 'fig1_margin_waterfall.png')))\n"
            "display(Image(filename=str(FIGS / 'fig3_city_night_economics.png')))"
        ),
        nbf.v4.new_markdown_cell("## 3. M3 — All 12 Business Questions (DuckDB Verification)"),
        nbf.v4.new_code_cell(
            "for qnum in [f'Q{i}' for i in range(1, 13)]:\n"
            "    print(f'=== {qnum} ===')\n"
            "    display(pd.DataFrame(res['m3'][qnum]))"
        ),
        nbf.v4.new_markdown_cell("## 4. M4 — Free-Delivery Experiment Readout & Novelty Check"),
        nbf.v4.new_code_cell(
            "print('SRM:', res['m4']['srm'])\n"
            "print('Covariate balance:', {k: v for k, v in res['m4']['covariate_balance'].items() if k != 'city_table'})\n"
            "print('Novelty regression:', res['m4']['novelty_regression'])\n"
            "display(pd.DataFrame(res['m4']['weekly_novelty']))\n"
            "display(pd.DataFrame(res['m4']['city_heterogeneity']))\n"
            "display(Image(filename=str(FIGS / 'fig4_experiment_novelty.png')))"
        ),
        nbf.v4.new_markdown_cell("## 5. Bonus & Deep Audit — Day Halo, Hour Cutoff, Cohort Retention & 8-Model Forecast Tournament"),
        nbf.v4.new_code_cell(
            "deep = json.loads((PROC / 'deep_audit_metrics.json').read_text(encoding='utf-8'))\n"
            "print('Causal ITT halo:', res['bonus_halo']['causal_itt'])\n"
            "print('Late-evening (22-24) check:', deep['late_evening_substitution'])\n"
            "print('SLA slack (promised vs actual min):')\n"
            "display(pd.DataFrame(deep['sla_slack']))\n"
            "print('Hour cutoff (00-02 vs 02-04 pro-rata):')\n"
            "display(pd.DataFrame(deep['hour_cutoff']))\n"
            "print('M4 robustness (HC3 cov-adj & CUPED):', deep['m4_robustness'])\n"
            "print('Clustered panel treat x week:', deep['panel_novelty'])\n"
            "print('8-Model Forecast Tournament (W15-W16 holdout):')\n"
            "display(pd.DataFrame(deep['forecast_tournament']['table']))\n"
            "print('Winner W17-W20 forecast:', {k: v for k, v in deep['forecast_tournament'].items() if k != 'table'})\n"
            "display(Image(filename=str(FIGS / 'fig6_night_demand_forecast.png')))\n"
            "display(Image(filename=str(FIGS / 'fig9_hour_cutoff_and_tournament.png')))\n"
            "display(Image(filename=str(FIGS / 'fig10_cohort_retention_and_sla.png')))"
        ),
    ]
    nb["cells"] = cells
    nb["metadata"]["kernelspec"] = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }

    ep = ExecutePreprocessor(timeout=120, kernel_name="python3")
    ep.preprocess(nb, {"metadata": {"path": str(NB_PATH.parent)}})

    nbf.write(nb, str(NB_PATH))
    print(f"Executed & saved notebook: {NB_PATH} ({NB_PATH.stat().st_size:,} bytes)")
    return NB_PATH


if __name__ == "__main__":
    build_notebook()
