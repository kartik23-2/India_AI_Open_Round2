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
  1. **Severe novelty effect:** Pooled W9–W16 lift is `+14.85%`, **but week-by-week it decays −4.26 pp/week (`p = 0.0022`)**, hitting **+7.47% in W15 (`p = 0.062`)** and **−0.03% in W16 (`p = 0.994`)**!
  2. **It's frequency, not acquisition:** New night conversion is flat (`21.53%` vs `21.18%`, `p = 0.377`).
  3. **Wrong metric trap:** Evaluating *fixed-cost-allocated* CM/order exaggerates losses (`−₹32.91` vs `−₹8.31/order`) because both arms share the same 16 stores; the unbiased causal profitability metric is **variable CM before store per assigned user (`−₹12.48/user`, `p = 5.5e-48`)**.
  4. **Statistical hygiene checked:** SRM passed (`χ² = 0.91, p = 0.339`), 100% compliance, all 6 pre-launch behavioral A/A metrics balanced (`p = 0.08–0.83`), **user-clustered SEs** used for AOV/on-time/refund (avoiding order-level pseudo-replication!).
  5. **Subtle residual caveat:** `tenure_days_at_launch` showed a minor imbalance (`t = −2.62, p = 0.0088`). SUTVA rider-congestion correlation was negligible (`r = 0.001, p = 0.864`).
  6. **Longer-horizon caveat:** 8 weeks isn't enough to rule out a small delayed habit loop, though **no daytime halo** appeared yet (`Δ = +0.033` orders/user, `p = 0.275`).
