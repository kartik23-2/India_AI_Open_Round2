# Zippto Night Owl — Analytical Report (India AI Open, Round 2)

**Repo:** https://github.com/kartik23-2/India_AI_Open_Round2 · **Dataset:** `zippto_night_owl_v1.1` (3 Aug–22 Nov 2026 IST; Night Owl launch: **28 Sep 2026, 00:00 IST**)

---

## Executive Summary

**Bottom line:** Night orders (`00:00–04:00 IST`) are **loss-making overall at ₹−21.52/order** (total **₹−6,31,513** across 29,343 delivered orders in Weeks 9–16), **not** because variable unit economics are broken — they earn **+₹48.71/order before fixed store costs** — but because **₹2,300/store-night** is spread over only **32.75 orders/store-night** on average (breakeven: **47.22 orders/store-night**). Meanwhile, the **free-delivery experiment** produced a headline **+14.85%** pooled lift that **decayed completely to −0.03% by Week 16** while burning **₹−12.48 extra variable CM per assigned user**.

**Recommendation:** End the blanket free-delivery waiver, pause `NIGHT15`, trim `02:00–04:00 IST` variable shifts (and/or consolidate Hyderabad and Gurugram from 4 to 2 night-enabled stores each), and run a margin-focused pricing test (₹35–₹40 fee or ₹600 MOV) in Bengaluru and Mumbai.

---

## M1. Data Quality & Cleaning Audit

Raw `orders.csv` contains **340,249 rows** over 16 weeks. Every planted issue was diagnosed, quantified, fixed deterministically in DuckDB SQL (`sql/01_clean_orders.sql`), and independently verified in pure pandas (`tests/test_reconciliation.py`).

### Audit Waterfall

| Step | Stage | Row Change | Remaining Rows | Rule / Rationale |
| :---: | :--- | ---: | ---: | :--- |
| 1 | Raw `orders.csv` | — | **340,249** | Loaded strictly as `VARCHAR` to preserve trailing spaces & `Z` timestamps |
| 2 | Duplicate `order_id` removed | **−3,702** | 336,547 | Deterministic `ROW_NUMBER()` after UTC→IST & city normalization (`app` preferred) |
| 3 | Test orders removed (`is_test=TRUE`) | **−900** | 335,647 | QA account `C_TEST_QA`, order prefix `T...` (917 raw; 17 duplicated pairs) |
| 4 | Cancelled orders excluded | **−8,661** | 326,986 | Stored in `stg_cancelled_orders` for funnel visibility |
| 5 | Refund rows linked (`-R` → parent) | **−10,005** | **316,981** | Stripped `-R`, aggregated `ABS(gmv)`, `LEFT JOIN` to parent `DELIVERED` order |

![M1 Data Cleaning Waterfall](figures/fig8_m1_waterfall.png)

### Every Issue Found & Fixed

1. **Non-exact duplicate `order_id` rows (3,702 extra rows; 100% multiplicity = 2):**
   - Naive exact-row `drop_duplicates()` catches only **1,133** pairs and **misses 2,569 duplicates**.
   - Breakdown: **1,794** pairs differ in `city` spelling; **1,547** pairs differ in `source_system`/`created_at` (one `app` IST row, one `legacy_pos` UTC row); **0** pairs differ in GMV, discount, delivery fee, status, customer, store, or rider.
   - After UTC→IST conversion, **0** duplicate pairs had mismatched timestamps — proving they are exact same-second ingestion duplicates.
   - *Order-of-operations note:* Dedup-first removes **3,702** duplicates then **900** test rows. Dropping `is_test` first removes **917** test rows then **3,685** duplicates. Both yield the exact same **316,981** clean delivered orders.
2. **Mixed UTC & IST timestamps (102,224 raw UTC rows):**
   - 100% of `legacy_pos` rows (**102,224**) end in `Z` (ISO-8601 UTC); 100% of `app` rows (**238,025**) are naive IST.
   - Shifting `legacy_pos` by `+05:30` prevents severe midnight-window misclassification: on post-launch delivered orders, naive unconverted parsing sees **23,876** night orders instead of the true **29,343** — **8,769 UTC orders rescued into night** and **3,302 moved out of night**.
3. **Inconsistent city spellings (13 raw variants → 4 canonical):**
   - `Bengaluru` (80,300), `bengaluru ` trailing space (11,624), `Bangalore` (11,578), `BLR` (11,501)
   - `Mumbai` (72,839), `Bombay` (15,687), `mumbai` (15,577)
   - `Gurugram` (42,640), `Gurgaon` (9,228), `gurugram` (9,088)
   - `Hyderabad` (42,111), `hyderabad ` trailing space (9,041), `Hyd` (9,035)
   - Fixed with `TRIM(LOWER(city))` + explicit `CASE` mapping. 0 unmapped values remain.
4. **Refunds as separate negative `-R` rows (10,128 raw → 10,005 unique):**
   - 100% have negative `gmv`, `order_id` ending in `-R`, and map cleanly to a non-test `DELIVERED` parent (**0 orphans**).
   - Mostly **partial refunds**: `|refund|/gmv` ranges `0.20–1.00` (mean `0.6001`; **66 full**, **9,939 partial**).
   - Critical attribution check: `36` raw rows landed on `2026-11-23 IST` and `1,473` pre-launch raw rows fell in `00:00–04:00 IST` — **0** were delivered non-test orders; they were late-issued `-R` refunds. Joining on `base_order_id` ensures every refund is attributed to the **parent order's IST hour, date, city, store, and week**.
5. **Test orders (917 raw rows; 900 after dedup):**
   - All `is_test = TRUE` (`customer_id = C_TEST_QA`, prefix `T...`; 886 delivered / 31 cancelled raw). Excluded from all KPIs.
6. **Referential integrity & extra quality checks:** 0 missing `store_id`/`rider_id`/`customer_id`/`experiment_group` among non-test rows, 0 cross-table city mismatches (orders↔store/customer/rider), 0 `discount > gmv`, 0 `refund > gmv`, 0 post-launch signups, 0 night orders at non-night stores, 0 nulls in `delivered_minutes` for delivered orders, and **1,666 zero-order dormant customers** kept properly in the ITT denominator. **Cancellation rate:** Night **4.10%** vs Day **2.49%** (**+65% higher**).

---

## M2. Unit Economics & Margin Build-Up

Using `cost_sheet.json` (`22%` gross margin on `GMV − discount`, `₹7` packaging, `₹2,300/store-night` fixed cost) and `cost_rider_by_hour.csv` (`₹58` for 00–03, `₹42` for 04–05 & 22–23, `₹34` for 06–21) across the **complete 896 store-night spine** (`16` night-enabled stores × `56` launch nights; all 896 have ≥1 order):

### Night vs Day Waterfall (Since Launch, Per Delivered Order)

| Component | Night (00–04) | Day (04–24) |
| :--- | ---: | ---: |
| Delivered orders | 29,343 | 144,383 |
| Average Order Value (GMV) | ₹475.08 | ₹575.30 |
| Average Discount | −₹10.84 | −₹11.73 |
| Goods Margin (22% of GMV − discount) | ₹102.13 | ₹123.99 |
| Avg Delivery Fee Collected | +₹11.58 | +₹15.00 |
| **Net Revenue / Order** | **₹113.71** | **₹138.99** |
| Rider Cost / Order | −₹58.00 | −₹34.81 |
| Packaging Cost / Order | −₹7.00 | −₹7.00 |
| **CM Before Fixed Store Cost** | **+₹48.71** | **+₹97.17** |
| Allocated Night Store Cost (`₹2,300/sn`) | −₹70.23 | ₹0.00 |
| **CM / Order — Variant A (Headline)** | **₹−21.52** | **+₹97.17** |
| *Sensitivity — Variant B (22% margin lost on refund)* | *₹−24.36* | *+₹94.88* |
| *Sensitivity — Variant C (100% refund write-off)* | *₹−34.44* | *+₹86.76* |
| Total 8-Week Contribution Margin (Var A) | **₹−6,31,513** | **+₹1,40,30,314** |
| On-Time % / Refund Rate | 80.31% / 2.72% | 66.58% / 1.81% |

![Contribution Margin Waterfall](figures/fig1_margin_waterfall.png)

### By Hour Band & Hour (IST, Since Launch)

| Hour Band | Orders | AOV | Rider Cost | Store Cost | CM / Order (Var A) | On-Time % |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `00-04 Night` | 29,343 | ₹475.08 | ₹58.00 | ₹70.23 | **₹−21.52** | 80.31% |
| `06-22 Daytime` | 129,727 | ₹575.28 | ₹34.00 | ₹0.00 | **+₹97.98** | 66.50% |
| `22-24 Late Evening` | 14,656 | ₹575.48 | ₹42.00 | ₹0.00 | **+₹90.02** | 67.34% |

*(No delivered orders occurred in `04-06 Early Morning`.)*

![Hourly Margin and Volume](figures/fig2_hourly_margin_volume.png)

### By City (Night Orders Since Launch) & Breakeven Analysis

| City | Night Orders | Orders / Store-Night | CM Before Store | Store Cost / Order | **CM / Order (Var A)** | 8-Wk Total CM |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Hyderabad** | 5,061 | 22.59 | +₹49.65 | ₹101.80 | **₹−52.14** | ₹−2,63,896 |
| **Gurugram** | 5,239 | 23.39 | +₹47.68 | ₹98.34 | **₹−50.65** | ₹−2,65,380 |
| **Mumbai** | 8,973 | 40.06 | +₹48.01 | ₹57.42 | **₹−9.41** | ₹−84,422 |
| **Bengaluru** | 10,070 | 44.96 | +₹49.39 | ₹51.16 | **₹−1.77** | ₹−17,816 |

![City Night Economics](figures/fig3_city_night_economics.png)

**Store-level standout:** `SBEN01` (Bengaluru, 46.2 orders/sn, ₹482 AOV) is the **only profitable night store** at **+₹0.25/order** (`+₹637`). Worst store: `SHYD02` (Hyderabad, 22.1 orders/sn) at **₹−54.05/order**.

**Promo code drag:** `NIGHT15` orders (5,317 / 18.1% of night orders) average `₹59.82` discount → **₹−32.91/order** vs **₹−19.00/order** without promo.

**SLA Slack Illusion & Refund Root Cause:** Night's higher **80.31%** on-time % (vs **66.58%** day) is driven by **15-min promised SLA** vs **10-min day** — actual delivery averages **12.51 min** night vs **9.12 min** day (**37% slower**!). Higher night refunds (**4.64%** of orders / **2.72%** GMV vs **1.81%** day) are **not** caused by late deliveries (on-time night orders refund at **4.68%** vs late **4.40%**) — pointing to picking/fulfillment/remorse issues.

**Operating-Hour Cutoff & Flat Day-of-Week Demand:** Weekday (`32.76` ord/sn) and weekend (`32.71` ord/sn) demand are flat, so skipping weekdays fails. Under pro-rata store-hour staffing (`₹575/store-hr`), **`00:00–01:00` is profitable (+₹84,758)**, **`00:00–02:00` captures 71.8% of night orders near breakeven (−₹6,509)**, and **`02:00–04:00` drives 99% of total losses (−₹6.25 L)**. *(Applies to variable labor/power share, not sunk rent.)* All 60 night riders/city average only **1.51 (HYD) – 3.00 (BLR) orders/rider/night**.

![Hour Cutoff and Forecast Tournament](figures/fig9_hour_cutoff_and_tournament.png)

**Breakeven levers (network average):**
- **Volume:** **47.22 orders/store-night** (1.44× current 32.75) at current fee/AOV.
- **Delivery fee:** **₹33.10** avg fee (currently ₹11.58 blended, ₹25 control) to break even at current volume.
- **AOV:** **₹572.89** fully loaded (₹253.66 variable-only).

---

## M3. The 12 Business Questions (Answer Table)

See standalone [answer_table.md](answer_table.md) for the complete copy-pasteable DuckDB SQL queries alongside every answer.

| # | Question | Verified Answer |
| :---: | :--- | :--- |
| 1 | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| 2 | Net GMV by city since launch, ranked | #1 Bengaluru **₹3,21,23,772** · #2 Mumbai **₹2,91,64,027** · #3 Gurugram **₹1,70,17,373** · #4 Hyderabad **₹1,68,15,853** |
| 3 | Night share of orders since launch (%) | **16.89%** (29,343 / 173,726) |
| 4 | AOV (GMV) — Night vs Day since launch | Night **₹475.08** · Day **₹575.30** |
| 5 | On-time % — Night vs Day since launch | Night **80.31%** · Day **66.58%** |
| 6 | Contribution margin / order (Var A) | Night **₹−21.52** · Day **+₹97.17** |
| 7 | City with most negative CM / night order | **Hyderabad (₹−52.14/order)** |
| 8 | Night repeat rate (≥2 night orders) | **85.72%** (7,687 / 8,968) |
| 9 | Refund rate (refund GMV % of GMV) | Night **2.72%** · Day **1.81%** |
| 10 | Duplicate order rows removed | **3,702** *(dedup-first; 3,685 if test-first; 1,133 exact-only)* |
| 11 | Raw rows stamped in UTC | **102,224** |
| 12 | Experiment orders/user & % lift | Free **0.7467** · Ctrl **0.6501** · Lift **+14.85%** |

---

## M4. Free-Delivery Experiment Readout

### Randomization, Balance & Compliance Checks
- **Sample Ratio Mismatch (SRM):** `21,098` `free_delivery` vs `20,902` `control` (`50.23% / 49.77%`), `χ² = 0.9147`, **`p = 0.3389`** → **PASS**.
- **City balance:** `χ² = 2.406`, `p = 0.4925` → **PASS**.
- **Tenure balance caveat ruled out:** `tenure_days_at_launch` showed `t = −2.618, p = 0.0088`. **HC3 covariate-adjusted OLS** (controlling for `city`, `tenure_days_at_launch`, `pre_day_orders`, `pre_day_gmv`) shifts the lift by only **0.2%** (`+0.09678` vs `+0.09658` unadjusted; variable CM/user `−₹12.4780` vs `−₹12.4774`), proving zero material bias. **CUPED** (`pre_day_orders`) yields `0.01%` variance reduction (`theta = 0.0042` — day orders barely predict night propensity). All 6 **behavioral pre-launch A/A checks (W1–W8)** passed: orders/user (`p = 0.826`), GMV/user (`p = 0.534`), discount/user (`p = 0.609`), refund GMV/user (`p = 0.136`), AOV (`p = 0.138`), on-time % (`p = 0.081`).
- **Compliance:** **100.00%** of `free_delivery` night orders paid ₹0 fee; **0.00%** of `control` night orders paid ₹0 (all ₹25); 100% of daytime orders paid ₹15 in both arms.
- **Statistical power:** At `α = 0.05, power = 0.80`, MDE on night orders/user is **±0.0423 (±6.51%)**.

### Treatment Effects (ITT & User-Clustered Ratios)

| Metric | Free Delivery | Control | Δ (Abs) | Rel Lift | 95% CI | p-value | Holm p |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| **Night orders / user (ITT)** | 0.7467 | 0.6501 | +0.0966 | **+14.85%** | [+0.0670, +0.1262] | 1.66e-10 | — |
| Conversion rate (ITT) | 21.53% | 21.18% | +0.35 pp | +1.67% | [−0.43, +1.14] pp | 0.3773 | 1.000 |
| Repeat rate among all users (ITT) | 18.97% | 17.63% | +1.34 pp | +7.59% | [+0.60, +2.08] pp | 0.0004 | 0.0019 |
| Orders / night buyer *(cond.)* | 3.4685 | 3.0703 | +0.3982 | +12.97% | [+0.3291, +0.4674] | 2.17e-29 | — |
| Night AOV *(clustered)* | ₹475.54 | ₹474.54 | +₹0.99 | +0.21% | [−₹4.21, +₹6.19] | 0.7081 | 1.000 |
| Night GMV / user (ITT) | ₹355.09 | ₹308.51 | +₹46.57 | +15.10% | [+₹32.03, +₹61.11] | 3.47e-10 | — |
| **Var CM before store / user (ITT)** | **₹27.82** | **₹40.30** | **−₹12.48** | **−30.96%** | [−₹14.16, −₹10.80] | **5.50e-48** | **0.0000** |
| Night on-time % *(clustered)* | 80.36% | 80.26% | +0.10 pp | +0.13% | [−0.81, +1.02] pp | 0.8227 | 1.000 |
| Night refund rate *(clustered)* | 2.70% | 2.73% | −0.03 pp | −1.10% | [−0.38, +0.32] pp | 0.8678 | 1.000 |

*(Bootstrap 95% CI for primary metric: `[+0.0663, +0.1263]`; Mann-Whitney U `p = 0.0160`.)*

### Novelty Effect — The Critical Finding

Pooled over 8 weeks, the experiment looks like a growth win. **Week-by-week, the lift collapses to zero:**

- **W9:** +36.57% (`p < 1e-4`) → **W10:** +27.19% → **W11:** +12.05% → **W12:** +14.42% → **W13:** +10.19% → **W14:** +12.51% → **W15:** +7.47% (`p = 0.062`) → **W16:** **−0.03% (`p = 0.994`)**.
- Linear decay regression (8 weekly pts): **−4.26 pp/week (`p = 0.0022`)**; absolute difference slope: **−0.00337 ord/user/wk (`p = 0.0018`)**.
- **User-clustered panel regression (`treat × wk_c`):** Initial W9 effect **`+0.0239` ord/user/wk (`z = 9.43`)**, decay **`−0.0034` ord/user/wk² (`z = −7.52, p < 1e-13`, CI `[−0.004, −0.002]`)**, control trend flat (`p = 0.120`), implied zero-lift week **`W16.08`**.
- **W9 Cohort Retention & Quantiles:** Of W9 night buyers, free delivery led by **`+5.02 pp` in W10** (`36.21%` vs `31.19%`) and **converged to `−2.99 pp` in W16** (`30.51%` vs `33.50%`). Lift is broad across repeat buyers (`p75: 5 vs 4`, `p90: 6 vs 5`, max `11 vs 11`; `≥5` orders: `5.53%` vs `3.85%`). `NIGHT15` share is balanced across arms (`18.01%` vs `18.25%`).

![W9 Cohort Retention and SLA Reality](figures/fig10_cohort_retention_and_sla.png)

![Weekly Novelty Effect](figures/fig4_experiment_novelty.png)

### City Heterogeneity & Threats to Validity

![City Heterogeneity Forest Plot](figures/fig5_experiment_city_forest.png)

- **All 4 cities lost incremental variable CM/user:** Bengaluru `−₹12.85`, Mumbai `−₹12.26`, Gurugram `−₹10.43`, Hyderabad `−₹14.23`.
- **SUTVA / Rider congestion diagnostic:** Store-night volume vs `delivered_minutes` correlation is negligible (`r = 0.0010, p = 0.864`; control-only `r = 0.0064, p = 0.453`), suggesting minimal rider-capacity spillover across arms.
- **Fixed cost allocation caveat:** Allocating shared `₹2,300/store-night` per order produces a *spurious* extra penalty on whichever arm orders more (`−₹32.91` vs `−₹8.31/order`); only **variable CM/user (`−₹12.48`)** is a valid causal readout of waiving the fee.

---

## Bonus Analyses (+30 pts)

### Bonus 1: Do Night Users Order More During the Day Too?
- **Causal ITT (unbiased):** `free_delivery` placed **3.4539** post-launch daytime orders/user vs **3.4213** `control` (`Δ = +0.0326`, `+0.95%`, `p = 0.275`; Δ day CM/user `+₹5.01`, `p = 0.106`). **Late-evening (`22:00–24:00`) substitution check:** `0.3508` vs `0.3471` (`p = 0.555`) — no halo or cannibalization.
- **Observational DiD (selection-biased caveat):** Night adopters changed day orders by `−0.0148` vs `+0.0382` for non-adopters (`DiD = −0.0530`, `p = 0.089`).

![Day Halo Comparison](figures/fig7_day_halo_comparison.png)

### Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20)
- **8-Model Holdout Tournament (W15–W16):** **`Holt Damped Trend (no season)` wins at `2.75% MAPE` (`MAE = 13.64` ord/day)** — beating initial seasonal `Holt-Winters` (`3.12%`, `MAE 15.49`), `Naive 14-day mean` (`2.94%`), `ARIMA(1,1,1)` (`3.46%`), `SARIMAX(1,0,1)(1,0,0,7)` (`3.49%`), and `Seasonal Naive` (`3.91%`), because weekday & weekend demand are flat (`32.76` vs `32.71` ord/sn).
- **Weeks 17–20 forecast (23 Nov–20 Dec 2026):** **14,158 orders** (95% PI: **12,542–15,772**), GMV **₹67.26 L**, projected CM **₹−3,40,805** at current economics.
- City baseline forecasts (28d): Bengaluru **4,754** (42.5/sn), Mumbai **4,404** (39.3/sn), Gurugram **2,527** (22.6/sn), Hyderabad **2,390** (21.3/sn).

![4-Week Night Demand Forecast](figures/fig6_night_demand_forecast.png)

### Bonus 3: Safe "Ask the Data" Chat
Implemented inside the Streamlit dashboard (`app/ask_data.py`), providing deterministic natural-language-to-DuckDB-SQL routing with zero API keys required (including deep-audit intents: `2am` cutoff, SLA slack, W9 cohort retention, forecast tournament, CUPED/panel robustness, weekday vs weekend, and rider utilization), transparent executed SQL, tables, and inline Plotly charts.

---

## M7. AI Judgment Summary

See full log in [ai_judgment_log.md](ai_judgment_log.md) detailing exactly where AI accelerated delivery, how every single number was independently verified (DuckDB SQL vs pure pandas `pytest`), and **six genuine pitfalls/mistakes** caught during execution (including missing `'hyderabad '` trailing space, Python 3.12 vs 3.14 `pytest`, fixed-cost experiment distortion, Q10 dedup ordering, overfit seasonal Holt-Winters `3.12% → 2.75%`, and unflagged `15-min` vs `10-min` SLA slack).
