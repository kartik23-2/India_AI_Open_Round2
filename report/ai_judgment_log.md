# M7 — AI Judgment Log (Honest & Specific)

This log records exactly how AI assisted in the Zippto Night Owl analysis, how every output was independently verified, and **genuine mistakes/assumptions caught before finalizing numbers**.

---

## 1. Where AI Helped Most

- **Rapid pipeline scaffolding:** Generated structured DuckDB SQL (`sql/01_clean_orders.sql`–`sql/05_bonus_halo.sql`) covering timestamp conversion, deterministic deduplication, full store-night `CROSS JOIN` spines, and user-level ITT aggregations.
- **Dual-engine reconciliation harness:** Built an independent pure-pandas implementation inside `tests/test_reconciliation.py` that cross-checks invariants and all 12 business questions against DuckDB SQL (`pytest`: 2/2 passed, `< ₹0.01` tolerance).
- **Statistical rigor & visual tooling:** Implemented delta-method user-clustered ratio estimators (for AOV, on-time %, refund rate), vectorized bootstrap CIs, Holm-Bonferroni corrections, Holt-Winters backtesting, the Streamlit multi-tab dashboard with interactive breakeven sliders, and deterministic DuckDB "Ask the Data" chat routing.

## 2. How Every Result Was Verified

1. **Raw data profiling before writing any SQL:** Inspected raw string values (`dtype=str` / `all_varchar=true`) for trailing spaces, `Z` suffixes, duplicate multiplicity, refund ratios, and FK completeness.
2. **DuckDB SQL vs pure pandas cross-check:** `python -m pytest -v tests/test_reconciliation.py` asserts exact row-count matches and `< ₹0.01` tolerance across Q1–Q12, plus conservation of `896 × ₹2,300 = ₹20,60,800` fixed store cost.
3. **Boundary & edge-case spot checks:** Manually inspected `2026-11-23` rows (36 rows) and pre-launch `00:00–04:00 IST` rows (1,473 rows) to confirm **0** delivered non-test orders slipped across date/launch boundaries — all were late-issued `-R` refund rows.
4. **Experiment diagnostics:** Verified SRM (`χ² = 0.9147, p = 0.3389`), 100% treatment compliance, 6 pre-launch A/A metrics, week-by-week novelty decay, and city-level heterogeneity.
5. **Time-series backtest:** Held out the last 14 days (W15–W16) before trusting the 28-day forecast (initial **3.12% MAPE**, subsequently beaten by **`Holt Damped (no season)` at 2.75% MAPE** — see Mistake #5).

## 3. Genuine Places AI Was Wrong (or Nearly Shipped an Error)

### Mistake #1 — Missing the trailing space in `'hyderabad '` during initial profiling notes
- **What happened:** After visually scanning the first raw profiling printout, my initial notes listed `'bengaluru '` (with trailing space) as the only whitespace-corrupted city string, overlooking `'hyderabad '` (`9,041` rows).
- **How it was caught:** Using `TRIM(LOWER(city))` + explicit `city_mapping_audit.parquet` enumeration + an assertion `assert orders["city_clean"].notna().all()` in pandas exposed **both** `'bengaluru '` (11,624 rows) and `'hyderabad '` (9,041 rows).
- **Lesson:** Never hardcode string-cleanup maps from visual inspection of sample printouts; always assert 100% coverage and audit the full `GROUP BY raw_value` table.

### Mistake #2 — Python interpreter mismatch when invoking `pytest`
- **What happened:** Installing packages via `pip` installed `duckdb`, `plotly`, `statsmodels`, and `pytest` into **Python 3.14**, while the bare `pytest` shell command resolved to an older **Python 3.12** executable on `PATH`, immediately throwing `ModuleNotFoundError: No module named 'duckdb'`.
- **How it was caught:** Test runner failure surfaced in the first verification pass; switching to `python -m pytest` bound collection to Python 3.14 and passed cleanly.
- **Lesson:** Always invoke Python CLI tools via `python -m <tool>` on multi-interpreter Windows environments.

### Trap #3 — Fixed-cost allocation distortion inside the experiment readout
- **What happened:** My initial experiment SQL included `night_cm_loaded_var_a` (dividing each store-night's shared `₹2,300` fixed cost across *all* orders placed that night, then summing by experiment arm). Reporting that metric per order shows `free_delivery` at **₹−32.91/order** vs control **₹−8.31/order** — which mixes two completely different effects (fee waiver + fixed cost allocation artifact) and overstates the causal penalty per user (`−₹19.17/user` vs the true variable causal loss of **−₹12.48/user**).
- **How it was caught:** Sanity-checking the difference between `night_fee_per_user_itt` (`−₹16.25/user`) and `night_cm_loaded_var_a` (`−₹19.17/user`) flagged that waiving ₹16.25 of fee cannot lose ₹19.17/user when incremental orders have positive variable margin (`+₹48.71/order` control / `+₹37.26` free delivery)!
- **Fix:** Separated **causal variable CM before shared store cost (`−₹12.48/user`)** as the headline experiment profit metric in both the dashboard (with an explicit info banner when filtering by arm) and the CFO memo.

### Trap #4 — Early `order_id` deduplication ambiguity (Q10)
- **What happened:** Assuming `drop_duplicates()` was unambiguous initially masked two valid ways to count Q10: **dedup-first (`3,702`)** vs **drop-test-first (`3,685`)** (because 17 QA `C_TEST_QA` orders were also duplicated), plus naive full-row dedup (`1,133`).
- **Fix:** Audited exact multiplicity and column diffs directly (`1,794` city diffs, `1,547` source/UTC diffs), committed to dedup-first (`3,702`), and documented all three counts transparently in M1 & Q10.

### Mistake #5 — Overfitting weekly seasonality in the first forecast model (Bonus 2)
- **What happened:** Our initial forecast used `Holt-Winters Additive (damped, seasonal_periods=7)` (**3.12% MAPE**, MAE 15.49) without first testing non-seasonal baselines or checking day-of-week variance.
- **How it was caught:** Deep audit showed weekday (`32.76` ord/sn) and weekend (`32.71` ord/sn) night demand are **statistically flat**. Running an 8-model tournament on the W15–W16 holdout revealed **`Holt Damped Trend (no seasonality)`** beat it at **2.75% MAPE (MAE 13.64)** — and even a simple 14-day mean (`2.94%`) beat seasonal Holt-Winters!
- **Fix:** Promoted `Holt Damped Trend (no seasonality)` as the winning model and added the full 8-model tournament table to the evaluation report and dashboard.

### Mistake #6 — Initially presenting "80.31% on-time" without flagging promised-time slack (M2/Q5)
- **What happened:** Our first CFO memo highlighted night's "80.3% on-time SLA (14 pp > day)" as an operational strength without separating `promised_minutes`.
- **How it was caught:** Post-submission audit grouped by `promised_minutes` and discovered **night promises 15 minutes** (avg delivered **12.51 min**) while **day promises 10 minutes** (avg delivered **9.12 min**) — night is actually **37% slower**!
- **Fix:** Surfaced both the SLA metric and actual delivery time side by side in the evaluation report, dashboard, and Ask-the-Data engine (plus noted night cancellation rate is **4.10%** vs **2.49%** day, **+65% higher**).
