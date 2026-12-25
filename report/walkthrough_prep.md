# Walkthrough Defense Cheat-Sheet

Concise, crisp answers to the three guaranteed walkthrough topics.

---

## 1. "Walk me through a cleaning decision."
- **Best choice: Non-exact duplicate `order_id` rows + UTC→IST conversion**
  - Raw `orders.csv` has **340,249** rows. Running naive `df.drop_duplicates()` only removes **1,133** rows — it silently leaves **2,569 duplicate orders** in the dataset!
  - Why? Duplicate pairs share identical `order_id`, `gmv`, `discount`, `delivery_fee`, `status`, `customer_id`, `store_id`, and `rider_id`, **but differ in `city` spelling (1,794 pairs) or `source_system`/`created_at` format (1,547 pairs — one `app` IST, one `legacy_pos` UTC).**
  - **My fix:** Standardize timestamps first (`legacy_pos` + `05:30` IST; **102,224** raw UTC rows), verify **0** duplicate pairs have mismatched IST instants after conversion, standardize cities (`TRIM(LOWER())` across 13 raw strings → 4 canonical, catching trailing spaces in `'bengaluru '` and `'hyderabad '`), then `ROW_NUMBER()` deduplicate on `order_id` preferring `app`.
  - **Impact:** Removes **3,702** duplicate rows (note: `3,685` if `is_test` dropped first). And UTC→IST rescues **8,769** post-launch delivered orders *into* `00:00–04:00 IST` and moves **3,302** *out*!
  - **Secondary talking point:** Joining `-R` refund rows (`10,005` unique, partial mean 60%) back to `base_order_id` so the 36 spillover rows on `2026-11-23` and 1,473 pre-launch midnight rows don't pollute the wrong hour/date.

## 2. "How did you compute contribution margin?"
- **Exact formula from `cost_sheet.json` (Variant A — Headline):**
  $$\text{Net Revenue} = 0.22 \times (\text{GMV} - \text{Discount}) + \text{Delivery Fee}$$
  $$\text{CM} = \text{Net Revenue} - \text{Rider Cost}_{\text{hour}} - \text{Packaging (₹7)} - \text{Night Store Cost}_{\text{allocated}}$$
- **Rider cost by hour:** ₹58 (`00–03`), ₹42 (`04–05`, `22–23`), ₹34 (`06–21`).
- **Store-night spine (critical!):** Built an explicit `CROSS JOIN` of **16 night-enabled stores × 56 launch nights = 896 store-nights** × ₹2,300 = **₹20,60,800** fixed cost (so 0-order store-nights can never disappear in filtered or city totals; verified conservation in `pytest`).
- **Result:** Night = **₹−21.52/order** (`+₹48.71` before store cost − `₹70.23` store cost) vs Day = **+₹97.17/order**. All 4 cities lose money on average, led by **Hyderabad (₹−52.14)** and **Gurugram (₹−50.65)**. Only `SBEN01` is profitable (`+₹0.25/order`, 46.2 ord/sn).
- **Refund sensitivity:** Because `cost_sheet.json` doesn't deduct refunds inside net revenue, I also reported **Variant B** (22% margin lost on refunds: **₹−24.36/order**) and **Variant C** (100% unrecovered refund write-off: **₹−34.44/order**). Conclusion holds under all three.

## 3. "Could the experiment result be wrong?"
- **YES — the headline "+14.85% lift" IS misleading if read naively!** Here's why:
  1. **Severe novelty effect:** Pooled W9–W16 lift is `+14.85%`, **but user-clustered panel regression (`treat × wk_c`) proves decay of `−0.0034` ord/user/wk² (`z = −7.52, p < 1e-13`)**, hitting implied zero lift at **`W16.08`** (matches empirical W16 Welch `t`: `−0.00002, p = 0.994`!).
  2. **It's frequency, not acquisition — and even early cohort converges:** New night conversion is flat (`21.53%` vs `21.18%`, `p = 0.377`), and **W9 adopter cohort retention drops from `+5.02 pp` (W10) to `−2.99 pp` (W16)**.
  3. **Wrong metric trap:** Evaluating *fixed-cost-allocated* CM/order exaggerates losses (`−₹32.91` vs `−₹8.31/order`) because both arms share the same 16 stores; the unbiased causal profitability metric is **variable CM before store per assigned user (`−₹12.48/user`, `p = 5.5e-48`)**.
  4. **Tenure imbalance ruled out:** `tenure_days_at_launch` showed minor imbalance (`t = −2.62, p = 0.0088`), so I ran **HC3 covariate-adjusted OLS** (controlling for city, tenure, pre-day orders & GMV): **`+0.09678`** vs **`+0.09658`** unadjusted (**0.2% change — zero bias!**). All 6 pre-launch behavioral A/A metrics balanced (`p = 0.08–0.83`), SRM passed (`p = 0.339`), 100% compliance, and **CUPED** showed only `0.01%` variance reduction (day orders barely predict night propensity).
  5. **SUTVA & promo balance:** Rider utilization is only `1.51–3.00` ord/rider/night (explains `r = 0.001, p = 0.864`). `NIGHT15` share is balanced (`18.01%` vs `18.25%`).
  6. **No halo or late-evening cannibalization:** Core day (`p = 0.275`) and `22:00–24:00` (`0.3508` vs `0.3471`) are flat.

## 4. Bonus Operational Hooks (If Asked "What Else Did You Notice?")
- **SLA Slack Illusion:** Night looks better on on-time % (`80.31%` vs `66.58%`) **only because night promises 15 min vs 10 min day!** Actual delivery averages **`12.51` min night vs `9.12` min day (37% slower)**.
- **Hour-Cutoff Lever (`02:00–04:00 IST`):** Demand is flat Mon–Sun (`32.76` vs `32.71` ord/sn), so skipping weekdays fails — but under pro-rata store-hour staffing (`₹575/store-hr`), **`00:00–02:00` keeps 71.8% of orders near breakeven (`−₹6.5k`)**, while **`02:00–04:00` causes 99% of losses (`−₹6.25 L`)**!
- **Refund Root Cause:** On-time night orders refund at **`4.68%`** vs late **`4.40%`** — higher night refunds are picking/remorse issues, **not** rider delays! Cancellation rate is also **65% higher at night** (`4.10%` vs `2.49%`).
- **Forecast Discipline:** Replaced initial seasonal Holt-Winters (`3.12%` MAPE) after an 8-model tournament proved **`Holt Damped Trend (no season)` wins at `2.75%` MAPE**.
