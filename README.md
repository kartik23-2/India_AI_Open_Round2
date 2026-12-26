# Zippto Night Owl — Late-Night Unit Economics & Experiment Readout

**India AI Open, Round 2 · Data Analyst (Build)**

> **Bottom line:** Zippto's midnight-to-4 AM orders are **losing ₹−21.52/order** (**₹−6.32 L** over 8 launch weeks) — **not** because variable economics are broken (**+₹48.71/order before fixed store cost**), but because **₹2,300/store-night** is diluted across too few orders in **Hyderabad (22.6 ord/sn, ₹−52.14)** and **Gurugram (23.4 ord/sn, ₹−50.65)** — and under pro-rata staffing, **99% of losses occur in `02:00–04:00 IST`**. *(Night's **80.31%** on-time % hides a **15-min** promise vs **10-min** day: actual delivery is **37% slower**.)* The free-delivery test's pooled **+14.85%** lift **decayed to −0.03% by Week 16** (panel zero-lift `W16.08`, HC3 cov-adj bias `0.2%`) while burning **₹−12.48 extra CM/user**. Winning forecast model (8-model tournament): **`Holt Damped (no season)` at `2.75%` MAPE** (**14,158** orders, W17–W20).

---

## Deliverable Links

| Deliverable | Location / Link |
| :--- | :--- |
| **1-Page CFO Decision Memo (PDF)** | [report/Zippto_CFO_Memo.pdf](report/Zippto_CFO_Memo.pdf) · [Markdown](report/cfo_memo.md) |
| **Full Analytical Report (PDF)** | [report/Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf) · [Markdown](report/full_report.md) |
| **12 Business Questions Answer Table + SQL** | [report/answer_table.md](report/answer_table.md) · [sql/03_business_questions.sql](sql/03_business_questions.sql) |
| **Interactive Dashboard (Streamlit)** | [india-ai-open.streamlit.app](https://india-ai-open.streamlit.app/) · [app/app.py](app/app.py) |
| **Executed Narrative Notebook** | [notebooks/zippto_analysis.ipynb](notebooks/zippto_analysis.ipynb) |
| **Evaluation Audit & Rubric Scorecard (PDF)** | [report/Zippto_Evaluation_Audit.pdf](report/Zippto_Evaluation_Audit.pdf) · [Markdown](report/evaluation_audit.md) |
| **AI Judgment Log (M7)** | [report/ai_judgment_log.md](report/ai_judgment_log.md) |
| **Walkthrough Defense Cheat-Sheet** | [report/walkthrough_prep.md](report/walkthrough_prep.md) |
| **SQL Pipeline** | [sql/01_clean_orders.sql](sql/01_clean_orders.sql) · [02_unit_economics.sql](sql/02_unit_economics.sql) · [04_experiment.sql](sql/04_experiment.sql) · [05_bonus_halo.sql](sql/05_bonus_halo.sql) |
| **Reconciliation Tests (DuckDB vs pandas)** | [tests/test_reconciliation.py](tests/test_reconciliation.py) |

---

## Headline Answers to the 12 Business Questions

| # | Question | Verified Answer |
| :---: | :--- | :--- |
| 1 | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| 2 | Net GMV by city since launch, ranked | #1 Bengaluru **₹32,123,771.74** · #2 Mumbai **₹29,164,027.49** · #3 Gurugram **₹17,017,372.66** · #4 Hyderabad **₹16,815,852.52** |
| 3 | Night share of orders since launch (%) | **16.89%** (29,343 / 173,726) |
| 4 | AOV (GMV) — Night vs Day since launch | Night **₹475.08** · Day **₹575.30** |
| 5 | On-time % — Night vs Day since launch | Night **80.31%** · Day **66.58%** |
| 6 | Contribution margin / order (Var A, full 896 store-night spine) | Night **₹−21.52** · Day **+₹97.17** |
| 7 | Most negative city CM / night order | **Hyderabad (₹−52.14/order)** |
| 8 | Night repeat rate (≥2 night orders) | **85.72%** (7,687 / 8,968) |
| 9 | Refund rate (refund GMV % of GMV) | Night **2.72%** · Day **1.81%** |
| 10 | Duplicate order rows removed | **3,702** *(dedup-first; 3,685 if test-first; 1,133 exact-only)* |
| 11 | Raw rows stamped in UTC | **102,224** |
| 12 | Experiment orders/user & % lift | Free **0.7467** · Ctrl **0.6501** · Lift **+14.85%** *(decays to −0.03% in W16)* |

---

## Reproducing Locally

```bash
pip install -r requirements.txt
python scripts/download_data.py      # fetches zippto_night_owl_v1.1.zip
python scripts/build_warehouse.py    # builds DuckDB warehouse + data/processed/*.parquet
python -m pytest -v tests/           # verifies DuckDB SQL == independent pure pandas
python scripts/run_analysis.py       # exports JSON, answer_table.md, and figures
python scripts/generate_pdfs.py      # renders 1-page CFO memo PDF & full report PDF
python scripts/build_notebook.py     # executes notebooks/zippto_analysis.ipynb
streamlit run app/app.py             # launches interactive dashboard + Ask-the-Data chat
```

> Compact ZSTD Parquet snapshots in `data/processed/` are committed so **Streamlit Community Cloud** loads the dashboard (including 3-level City → Store → Order drill-down and "Ask the Data" chat) in under a second with zero external downloads or API keys.

---

## Repository Structure

```text
├── app/                     # Streamlit dashboard + offline-safe DuckDB Ask-the-Data engine
├── data/processed/          # Compact ZSTD Parquet snapshots & analysis_results.json
├── notebooks/               # Executed end-to-end Jupyter notebook
├── report/                  # CFO Memo PDF, Full Report PDF, Answer Table, AI Log, Walkthrough Notes, Figures
├── scripts/                 # Data download, DuckDB build, analytics engine, PDF & notebook builders
├── sql/                     # Standalone DuckDB SQL scripts (M1–M4 + Bonus)
└── tests/                   # DuckDB-vs-pandas reconciliation & integrity test suite
```
