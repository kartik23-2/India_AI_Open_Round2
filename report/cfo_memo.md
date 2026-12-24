# CFO DECISION MEMO — Zippto Night Owl (00:00–04:00 IST)

**To:** Chief Financial Officer, Zippto · **From:** Data Analytics Team · **Date:** 24 Dec 2026 · **Data:** 16 weeks (3 Aug–22 Nov 2026 IST; 8 post-launch weeks, 316,981 clean delivered orders)

---

## DECISION

**End the free-delivery waiver immediately, consolidate night dark stores in Hyderabad and Gurugram (keep 1–2 hub stores each instead of 4), and retain Bengaluru + Mumbai on a revised pricing/MOV test (₹35–₹40 delivery fee or ₹550+ MOV).**

Do **not** shut down Night Owl wholesale — night orders are **variable-margin positive (+₹48.71/order before fixed store cost)** and deliver **80.31% on-time** (vs 66.58% day). The **₹6.32 lakh** 8-week loss stems from two fixable leaks: (1) under-utilized store-nights in Hyderabad/Gurugram, and (2) an unprofitable free-delivery subsidy whose volume lift decayed to **zero by Week 16**.

---

## THREE PIECES OF EVIDENCE

### 1. Losses Are a Fixed-Cost Dilution Problem Concentrated in Two Cities
Under `cost_sheet.json` (22% margin on `GMV − discount` + delivery fee, less ₹58 rider + ₹7 packaging + ₹2,300/store-night across 896 store-nights), night orders lose **₹−21.52/order** (vs **+₹97.17** day; **₹−24.36** if 22% margin lost on refunds, **₹−34.44** worst-case 100% write-off).

| City | Night Orders | Orders / Store-Night | CM Before Store | Store Cost / Order | **CM / Order** | 8-Wk Total Loss |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Hyderabad** | 5,061 | **22.6** | +₹49.65 | ₹101.80 | **₹−52.14** | ₹−2.64 L |
| **Gurugram** | 5,239 | **23.4** | +₹47.68 | ₹98.34 | **₹−50.65** | ₹−2.65 L |
| **Mumbai** | 8,973 | 40.1 | +₹48.01 | ₹57.42 | **₹−9.41** | ₹−0.84 L |
| **Bengaluru** | 10,070 | **45.0** | +₹49.39 | ₹51.16 | **₹−1.77** | ₹−0.18 L |

**84% of total losses (₹5.29 L of ₹6.32 L)** come from **Hyderabad + Gurugram**. Breakeven is **47.2 orders/store-night** at current economics; Bengaluru's `SBEN01` (46.2/sn) is already **+₹0.25/order profitable**.

### 2. Free Delivery Destroyed ₹12.48/User — and Its Lift Vanished by Week 16
The randomized experiment (`21,098` free vs `20,902` control; SRM `p = 0.339`, pre-launch A/A balanced) looks tempting in aggregate (**+14.85%** night orders/user, `0.7467` vs `0.6501`, `p = 1.7e-10`). **Disaggregated, it fails:**
- **Severe novelty decay:** Lift fell from **+36.6% (W9)** → **+27.2% (W10)** → **+12.1% (W11)** → **+7.5% (W15, p=0.062)** → **−0.03% (W16, p=0.994)** (slope **−4.26 pp/week**, `p = 0.0022`).
- **Did not expand trial:** First-time night conversion was statistically flat (`21.53%` vs `21.18%`, `p = 0.377`).
- **Negative incremental economics:** Waiving ₹25/order cut variable CM by **−₹12.48/assigned user** (`₹27.82` vs `₹40.30`, `p = 5.5e-48`) — **₹2.63 L in extra 8-week burn** for zero durable lift.

### 3. Status Quo Burns ~₹3.4 L Next Month, With No Proven Daytime Halo
- **No daytime spillover:** Causal ITT shows daytime orders/user were flat (`3.454` vs `3.421`, `Δ = +0.033`, `p = 0.275`). Observational DiD (`−0.053`, `p = 0.089`) also fails to support Growth's halo claim.
- **4-week forecast (W17–W20, 3.12% backtest MAPE):** **14,157** night orders (95% PI: 12,659–15,655) → **₹−3.41 L** projected loss without action. *(Caveat: `NIGHT15` promo cuts CM by a further ₹13.80/order; night refund rate is 2.72% vs 1.81% day.)*

---

## KEY RISKS & RECOMMENDED 30/60-DAY PLAN

| Risk | Mitigation |
| :--- | :--- |
| **Customer churn when ending free delivery** | Replace blanket waiver with MOV-gated free delivery (e.g. ₹0 fee only above ₹600) or ₹35 flat night fee. |
| **SLA drop from consolidating Hyderabad/Gurugram stores** | Cut 4 → 2 stores per city first (pushes utilization to ~45–47 ord/sn), monitor 10–15 min SLA (currently 80% on-time). |
| **Refund loss underestimation (2.72% night vs 1.81% day)** | Audit night-shift picking errors; even under Variant C worst-case refunds, **BLR reaches ~breakeven with a ₹35–₹40 fee**. |
| **Subtle randomization imbalance (tenure `p = 0.009`)** | Verify cohort-adjusted lift before future pricing tests (all 6 pre-launch behavioral A/A metrics were balanced, `p = 0.08–0.83`). |

**Next 30 days:** (1) Sunset free-delivery waiver & pause `NIGHT15` (~**₹2.5–3.0 L/month** swing including fee restoration); (2) Consolidate Hyderabad/Gurugram from 4→2 night stores (~**₹2.6 L/month** fixed cost saved); (3) Launch a 4-week ₹35/₹40 fee vs ₹600 MOV test in Bengaluru & Mumbai with **profit/user** as primary metric.
