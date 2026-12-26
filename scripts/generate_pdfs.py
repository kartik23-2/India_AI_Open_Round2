"""Generate polished executive PDFs for Zippto Night Owl:
  1. report/Zippto_CFO_Memo.pdf       (strictly 1 page)
  2. report/Zippto_Night_Owl_Report.pdf (complete report with embedded charts)
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = REPO_ROOT / "report"
FIG_DIR = REPORT_DIR / "figures"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"

# Palette
C_NAVY = colors.HexColor("#0F172A")
C_INDIGO = colors.HexColor("#4F46E5")
C_TEAL = colors.HexColor("#0D9488")
C_CORAL = colors.HexColor("#DC2626")
C_SLATE = colors.HexColor("#475569")
C_BG_LIGHT = colors.HexColor("#F1F5F9")
C_BG_DECISION = colors.HexColor("#EEF2FF")
C_BORDER = colors.HexColor("#CBD5E1")
C_MUTED = colors.HexColor("#64748B")


def _table_style(header_bg=C_NAVY, font_size=8.0, pad=4):
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), font_size),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C_BG_LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, C_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ])


def build_cfo_memo_pdf(res: dict) -> Path:
    out = REPORT_DIR / "Zippto_CFO_Memo.pdf"
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=1.25 * cm,
        rightMargin=1.25 * cm,
        topMargin=0.95 * cm,
        bottomMargin=0.85 * cm,
        title="Zippto Night Owl — CFO Decision Memo",
    )

    styles = getSampleStyleSheet()
    s_tag = ParagraphStyle("tag", fontName="Helvetica-Bold", fontSize=7.2, textColor=C_INDIGO, spaceAfter=1)
    s_title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=14.8, textColor=C_NAVY, spaceAfter=2, leading=17)
    s_meta = ParagraphStyle("meta", fontName="Helvetica", fontSize=7.2, textColor=C_MUTED, spaceAfter=4)
    s_h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=8.9, textColor=C_NAVY, spaceBefore=5, spaceAfter=2)
    s_body = ParagraphStyle("body", fontName="Helvetica", fontSize=7.8, textColor=C_NAVY, leading=10.2, spaceAfter=2.5)
    s_dec = ParagraphStyle("dec", fontName="Helvetica", fontSize=7.9, textColor=C_NAVY, leading=10.4)
    s_cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=7.1, textColor=C_NAVY, leading=9.0)
    s_cell_b = ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=7.1, textColor=colors.white, leading=9.0)
    s_kpi_val = ParagraphStyle("kpiv", fontName="Helvetica-Bold", fontSize=12, textColor=C_NAVY, alignment=1)
    s_kpi_lbl = ParagraphStyle("kpil", fontName="Helvetica", fontSize=6.5, textColor=C_SLATE, alignment=1)
    s_foot = ParagraphStyle("foot", fontName="Helvetica", fontSize=6.7, textColor=C_MUTED, spaceBefore=3.5, leading=8.8)

    story = [
        Paragraph("EXECUTIVE DECISION MEMO · ZIPPTO NIGHT OWL", s_tag),
        Paragraph("Late-Night Delivery Is Losing Rs. 6.32 L — Fix Footprint & End Free Delivery", s_title),
        Paragraph(
            "<b>To:</b> CFO, Zippto &nbsp;|&nbsp; <b>From:</b> Data Analytics &nbsp;|&nbsp; "
            "<b>Date:</b> 26 Dec 2026 &nbsp;|&nbsp; <b>Scope:</b> 16 wks (3 Aug–22 Nov 2026 IST; 316,981 clean delivered orders; 8 launch wks)",
            s_meta,
        ),
        HRFlowable(width="100%", thickness=1.1, color=C_INDIGO, spaceAfter=4.5),
    ]

    # Decision box
    dec_tbl = Table(
        [[Paragraph(
            "<b>RECOMMENDED DECISION:</b> &nbsp;<b>(1) End the free-delivery waiver immediately</b> (saves Rs. 2.63 L per 8 wks of incremental burn with zero durable lift by W16); "
            "<b>(2) Trim 02:00–04:00 IST variable shifts &amp; consolidate HYD/GUR from 4 to 2 night stores each</b> (02:00–04:00 drives 99% of loss pro-rata; 4→2 saves Rs. 5.15 L/8 wks); "
            "<b>(3) Keep Night Owl in Bengaluru &amp; Mumbai</b> on a Rs. 35–40 fee or Rs. 600 MOV test. "
            "<i>Orders earn <b>+Rs. 48.71/order variable margin</b> before store cost (note: 80.3% on-time hides a 15-min vs 10-min day promise — 37% slower actual delivery).</i>",
            s_dec,
        )]],
        colWidths=[18.5 * cm],
    )
    dec_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_BG_DECISION),
        ("BOX", (0, 0), (-1, -1), 0.8, C_INDIGO),
        ("LINEBEFORE", (0, 0), (0, -1), 3.0, C_INDIGO),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([dec_tbl, Spacer(1, 4.5)])

    # 4 Headline KPI cards
    kpi_tbl = Table(
        [
            [
                Paragraph("Rs. -21.52", s_kpi_val),
                Paragraph("Rs. +48.71", s_kpi_val),
                Paragraph("-0.03%", s_kpi_val),
                Paragraph("Rs. -12.48", s_kpi_val),
            ],
            [
                Paragraph("Night CM / Order (Var A)<br/><i>vs Day +Rs. 97.17</i>", s_kpi_lbl),
                Paragraph("Night CM Before Store<br/><i>Breakeven: 47.2 ord/sn</i>", s_kpi_lbl),
                Paragraph("W16 Free-Deliv Lift (p=0.99)<br/><i>Down from +36.6% in W9</i>", s_kpi_lbl),
                Paragraph("Var CM / User Impact<br/><i>Free delivery vs control</i>", s_kpi_lbl),
            ],
        ],
        colWidths=[4.625 * cm] * 4,
    )
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_BG_LIGHT),
        ("BOX", (0, 0), (0, -1), 0.5, C_BORDER),
        ("BOX", (1, 0), (1, -1), 0.5, C_BORDER),
        ("BOX", (2, 0), (2, -1), 0.5, C_BORDER),
        ("BOX", (3, 0), (3, -1), 0.5, C_BORDER),
        ("TOPPADDING", (0, 0), (-1, 0), 4),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 4),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.extend([kpi_tbl, Spacer(1, 2.5)])

    # Evidence 1
    story.append(Paragraph("EVIDENCE 1 · Losses Are Fixed-Cost Dilution Concentrated in Hyderabad & Gurugram", s_h2))
    story.append(Paragraph(
        "Across 29,343 post-launch night orders (16.9% of volume), net revenue averages <b>Rs. 113.71</b> (22% of Rs. 475.08 AOV minus Rs. 10.84 discount, plus Rs. 11.58 fee) "
        "against Rs. 58 rider and Rs. 7 packaging — yielding <b>+Rs. 48.71 before fixed store cost</b>. Spreading <b>Rs. 2,300/store-night</b> across 896 store-nights (Rs. 70.23/order) "
        "flips night CM to <b>Rs. -21.52</b> (sensitivity: Var B <i>Rs. -24.36</i>; Var C 100% refund write-off <i>Rs. -34.44</i>). "
        "<b>84% of losses (Rs. 5.29 L of Rs. 6.32 L)</b> come from Hyderabad and Gurugram:",
        s_body,
    ))
    city_rows = [["City", "Night Orders", "Orders / Store-Night", "CM Pre-Store", "Store Cost / Ord", "CM / Order (Var A)", "8-Wk Total CM"]]
    for r in res["m2"]["city_night"]:
        city_rows.append([
            r["city"],
            f"{r['night_orders']:,}",
            f"{r['orders_per_store_night']:.1f}",
            f"Rs. +{r['cm_before_store']:.2f}",
            f"Rs. {r['store_cost_per_order']:.2f}",
            f"Rs. {r['cm_var_a']:.2f}",
            f"Rs. {r['total_cm_var_a']:,.0f}",
        ])
    t_city = Table(city_rows, colWidths=[2.8 * cm, 2.3 * cm, 3.0 * cm, 2.5 * cm, 2.6 * cm, 2.7 * cm, 2.6 * cm])
    t_city.setStyle(_table_style(font_size=7.3, pad=2.5))
    story.extend([t_city, Spacer(1, 1.5)])
    story.append(Paragraph(
        "<i>Standout:</i> Bengaluru's <b>SBEN01</b> (46.2 ord/sn) is profitable (+Rs. 0.25/ord); <b>NIGHT15</b> cuts CM by Rs. 13.91/ord. "
        "Demand is flat Mon–Sun (32.76 vs 32.71 ord/sn) — under pro-rata staffing (Rs. 575/store-hr), <b>00:00–02:00 keeps 71.8% of orders near breakeven (-Rs. 6.5k)</b> while <b>02:00–04:00 causes 99% of loss (-Rs. 6.25 L)</b>.",
        s_body,
    ))

    # Evidence 2
    story.append(Paragraph("EVIDENCE 2 · Free Delivery Burned Rs. 2.63 L Extra With Complete Novelty Decay", s_h2))
    story.append(Paragraph(
        "The randomized experiment (21,098 free vs 20,902 control; SRM chi2=0.91, <b>p=0.339</b>; 100% compliance; all 6 pre-launch A/A checks balanced, p=0.08–0.83) "
        "looks positive pooled: <b>+14.85% night orders/user</b> (0.7467 vs 0.6501, p=1.7e-10). Disaggregated, it fails: "
        "first-time night conversion did <b>not</b> move (21.53% vs 21.18%, p=0.377); lift came from repeat buyers ordering more often and "
        "<b>decayed -4.26 pp/week (p=0.0022)</b> from <b>+36.6% (W9)</b> to <b>+7.5% (W15, p=0.062)</b> to <b>-0.03% (W16, p=0.994)</b>. "
        "Waiving the Rs. 25 fee cut variable CM by <b>Rs. -12.48/assigned user</b> (p=5.5e-48).",
        s_body,
    ))
    story.append(Image(str(FIG_DIR / "fig4_experiment_novelty.png"), width=15.6 * cm, height=5.4 * cm))
    story.append(Spacer(1, 1.5))

    # Evidence 3
    story.append(Paragraph("EVIDENCE 3 · No Daytime Halo & Projected Rs. 3.41 L Loss Next Month Without Action", s_h2))
    story.append(Paragraph(
        "<b>Daytime spillover:</b> Randomized ITT daytime orders/user were flat (3.454 vs 3.421, delta=+0.033, <b>p=0.275</b>; 22:00–24:00 p=0.555). "
        "Observational DiD (-0.053, p=0.089) shows no halo either. "
        "<b>4-Week Forecast (W17–W20, winning Holt Damped no-season model, 2.75% backtest MAPE):</b> <b>14,158 orders</b> (95% PI: 12,542–15,772) "
        "and <b>Rs. -3.41 L</b> loss if unchanged. <i>(Cancels: 4.10% night vs 2.49% day.)</i>",
        s_body,
    ))

    # Risks & 30/60-day plan (wrapped Paragraphs so zero horizontal overflow)
    story.append(Paragraph("RISKS, MITIGATIONS & 30/60-DAY ACTION PLAN", s_h2))
    risk_rows = [
        [Paragraph("Risk / Caveat", s_cell_b), Paragraph("Evidence & Severity", s_cell_b), Paragraph("Mitigation / Next Step (30–60 Days)", s_cell_b)],
        [Paragraph("<b>Churn on fee restoration</b>", s_cell), Paragraph("Moderate — W16 lift already ~0", s_cell), Paragraph("Swap blanket waiver for Rs. 0 fee only above Rs. 600 MOV (lifts AOV to breakeven).", s_cell)],
        [Paragraph("<b>SLA slack &amp; store cuts</b>", s_cell), Paragraph("15m night vs 10m day (37% slower)", s_cell), Paragraph("Cut HYD/GUR 4→2 stores (or 02–04 shifts); track 15-min SLA &amp; 12.5 min avg delivery.", s_cell)],
        [Paragraph("<b>Higher night refunds</b>", s_cell), Paragraph("2.72% GMV (on-time 4.68% vs late 4.40%)", s_cell), Paragraph("Fix picking/remorse QA (not rider speed); test Rs. 35–40 fee to buffer Var C loss.", s_cell)],
        [Paragraph("<b>Tenure imbalance</b>", s_cell), Paragraph("tenure_days t=-2.62, p=0.009", s_cell), Paragraph("Verified zero bias: HC3 cov-adj OLS matches within 0.2% (+0.09678 vs +0.09658).", s_cell)],
    ]
    t_risk = Table(risk_rows, colWidths=[3.8 * cm, 5.2 * cm, 9.5 * cm])
    t_risk.setStyle(_table_style(header_bg=C_SLATE, font_size=7.1, pad=2.5))
    story.append(t_risk)

    story.append(Paragraph(
        "<b>Estimated Monthly P&amp;L Swing:</b> Sunset free delivery &amp; pause NIGHT15 (+Rs. 2.5–3.0 L/mo) + consolidate HYD/GUR 4→2 night stores (+Rs. 2.6 L/mo) "
        "moves Night Owl from <b>~Rs. -3.4 L/mo loss</b> toward <b>breakeven / positive contribution</b> within 60 days. &nbsp;|&nbsp; "
        "Full SQL, audit & dashboard: github.com/kartik23-2/India_AI_Open_Round2",
        s_foot,
    ))

    doc.build(story)
    return out


def build_full_report_pdf(res: dict) -> Path:
    out = REPORT_DIR / "Zippto_Night_Owl_Report.pdf"
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.4 * cm,
        title="Zippto Night Owl — Full Analytical Report",
    )
    s_tag = ParagraphStyle("rtag", fontName="Helvetica-Bold", fontSize=8.5, textColor=C_INDIGO, spaceAfter=3)
    s_title = ParagraphStyle("rtitle", fontName="Helvetica-Bold", fontSize=22, textColor=C_NAVY, spaceAfter=6, leading=26)
    s_sub = ParagraphStyle("rsub", fontName="Helvetica", fontSize=10.5, textColor=C_SLATE, spaceAfter=14, leading=14)
    s_h1 = ParagraphStyle("rh1", fontName="Helvetica-Bold", fontSize=13.5, textColor=C_NAVY, spaceBefore=12, spaceAfter=5)
    s_h2 = ParagraphStyle("rh2", fontName="Helvetica-Bold", fontSize=10.5, textColor=C_INDIGO, spaceBefore=8, spaceAfter=3)
    s_body = ParagraphStyle("rbody", fontName="Helvetica", fontSize=9.0, textColor=C_NAVY, leading=12.6, spaceAfter=5)
    s_note = ParagraphStyle("rnote", fontName="Helvetica-Oblique", fontSize=7.8, textColor=C_MUTED, spaceAfter=6)

    m1, m2, m3, m4, bh, bf = res["m1"], res["m2"], res["m3"], res["m4"], res["bonus_halo"], res["bonus_forecast"]

    story = [
        Spacer(1, 3 * cm),
        Paragraph("INDIA AI OPEN · ROUND 2 · DATA ANALYST BUILD", s_tag),
        Paragraph("Zippto Night Owl:<br/>Are Late-Night Orders Making or Losing Money?", s_title),
        Paragraph(
            "Complete Analytical Report covering M1 Data Quality Audit, M2 Unit Economics & Breakeven, "
            "M3 All 12 Business Questions, M4 Free-Delivery Experiment Readout, Bonus Halo & 4-Week Forecast, "
            "and M7 AI Judgment Log.",
            s_sub,
        ),
        HRFlowable(width="100%", thickness=1.5, color=C_INDIGO, spaceAfter=12),
        Paragraph(
            "<b>Dataset:</b> zippto_night_owl_v1.1 (3 Aug – 22 Nov 2026 IST; launch: 28 Sep 2026, 00:00 IST)<br/>"
            "<b>Repository:</b> https://github.com/kartik23-2/India_AI_Open_Round2<br/>"
            "<b>Live Dashboard:</b> https://india-ai-open.streamlit.app/<br/>"
            "<b>Verification:</b> DuckDB SQL pipeline independently reconciled against pure pandas (pytest: 2/2 passed)<br/>"
            "<b>Date:</b> 26 December 2026",
            s_body,
        ),
        Spacer(1, 1.5 * cm),
        Table(
            [[Paragraph(
                "<b>HEADLINE FINDING:</b> Night orders lose <b>Rs. -21.52/order</b> (<b>Rs. -6.32 L</b> total over 8 wks) "
                "solely from fixed store-night dilution in Hyderabad and Gurugram — variable CM is <b>+Rs. 48.71/order</b>. "
                "The free-delivery experiment's pooled +14.85% lift <b>decayed to -0.03% by Week 16</b> while burning <b>Rs. -12.48 extra CM/user</b>.",
                ParagraphStyle("box", fontName="Helvetica", fontSize=9.5, textColor=C_NAVY, leading=13.5),
            )]],
            colWidths=[17.8 * cm],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), C_BG_DECISION),
                ("BOX", (0, 0), (-1, -1), 1.0, C_INDIGO),
                ("PADDING", (0, 0), (-1, -1), 12),
            ]),
        ),
        PageBreak(),
    ]

    # Embedded M6 — 1-Page CFO Decision Memo (so one public Report link contains everything)
    s_memo_cell = ParagraphStyle("mcell", fontName="Helvetica", fontSize=7.4, textColor=C_NAVY, leading=9.5)
    s_memo_cell_b = ParagraphStyle("mcellb", fontName="Helvetica-Bold", fontSize=7.4, textColor=colors.white, leading=9.5)
    story.extend([
        Paragraph("EXECUTIVE BRIEF · M6 — 1-PAGE CFO DECISION MEMO", s_tag),
        Paragraph("CFO Memo: End Free Delivery & Consolidate HYD/GUR Night Stores", s_h1),
        Paragraph(
            "<b>To:</b> CFO, Zippto &nbsp;|&nbsp; <b>From:</b> Data Analytics &nbsp;|&nbsp; "
            "<b>Date:</b> 26 Dec 2026 &nbsp;|&nbsp; <b>Scope:</b> 16 wks (3 Aug–22 Nov 2026 IST; 316,981 clean delivered orders; 8 launch wks)",
            s_note,
        ),
        Table(
            [[Paragraph(
                "<b>DECISION:</b> <b>(1) End the blanket free-delivery waiver immediately</b> (saves Rs. 2.63 L per 8 wks of incremental burn; lift decayed to zero by W16); "
                "<b>(2) Trim 02:00–04:00 IST variable shifts &amp; consolidate HYD/GUR from 4 to 2 night-enabled stores each</b> (02:00–04:00 drives 99% of loss pro-rata; 4→2 cuts Rs. 5.15 L/8 wks); "
                "<b>(3) Keep Night Owl operating in Bengaluru &amp; Mumbai</b> on a revised pricing test (Rs. 35–40 night fee or Rs. 600 MOV). "
                "<i>Orders earn <b>+Rs. 48.71/order variable margin</b> before store fixed cost (caveat: 80.3% on-time reflects a 15-min vs 10-min day promise — 37% slower actual delivery).</i>",
                ParagraphStyle("decbox", fontName="Helvetica", fontSize=8.4, textColor=C_NAVY, leading=11.4),
            )]],
            colWidths=[17.8 * cm],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), C_BG_DECISION),
                ("BOX", (0, 0), (-1, -1), 0.9, C_INDIGO),
                ("LINEBEFORE", (0, 0), (0, -1), 3.0, C_INDIGO),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]),
        ),
        Spacer(1, 6),
        Paragraph("Three Pieces of Evidence", s_h2),
        Paragraph(
            "<b>1. Losses are fixed-cost dilution concentrated in two cities:</b> Spreading Rs. 2,300/store-night across 896 store-nights flips "
            "+Rs. 48.71 variable CM to <b>Rs. -21.52/order</b> (Var B Rs. -24.36; Var C Rs. -34.44). "
            "<b>84% of losses (Rs. 5.29 L of Rs. 6.32 L)</b> come from Hyderabad (22.6 ord/sn, <b>Rs. -52.14/ord</b>) and Gurugram (23.4 ord/sn, <b>Rs. -50.65/ord</b>), "
            "vs Mumbai (40.1 ord/sn, Rs. -9.41) and Bengaluru (45.0 ord/sn, Rs. -1.77). <b>SBEN01</b> is already profitable (+Rs. 0.25/order). Breakeven: <b>47.2 ord/sn</b>.",
            s_body,
        ),
        Paragraph(
            "<b>2. Free delivery destroyed Rs. 12.48/user with complete novelty decay:</b> The randomized test (21,098 vs 20,902; SRM p=0.339; 100% compliance) "
            "looks positive pooled (+14.85%, p=1.7e-10), but first-time night conversion was flat (21.53% vs 21.18%, p=0.377) and lift decayed "
            "<b>-4.26 pp/week (p=0.0022)</b> from <b>+36.6% (W9)</b> to <b>+7.5% (W15, p=0.062)</b> to <b>-0.03% (W16, p=0.994)</b>. "
            "Waiving the Rs. 25 fee cut variable CM by <b>Rs. -12.48/assigned user</b> (p=5.5e-48; Rs. 2.63 L extra burn).",
            s_body,
        ),
        Paragraph(
            "<b>3. No daytime halo &amp; Rs. 3.41 L loss next month without action:</b> Causal ITT daytime orders/user were flat "
            "(3.454 vs 3.421, delta=+0.033, p=0.275; 22–24 p=0.555; DiD -0.053, p=0.089). Winning <b>Holt Damped (no season)</b> forecast (W17–W20, <b>2.75% backtest MAPE</b>): "
            "<b>14,158 orders</b> (95% PI: 12,542–15,772) and <b>Rs. -3.41 L</b> projected loss at status quo. NIGHT15 adds Rs. 13.91/order drag; cancels 4.10% vs 2.49% day.",
            s_body,
        ),
        Spacer(1, 4),
        Paragraph("Key Risks, Mitigations &amp; 30/60-Day Plan", s_h2),
        Table(
            [
                [Paragraph("Risk", s_memo_cell_b), Paragraph("Evidence / Severity", s_memo_cell_b), Paragraph("Mitigation &amp; Next Action", s_memo_cell_b)],
                [Paragraph("<b>Churn on ending free delivery</b>", s_memo_cell), Paragraph("Moderate — W16 lift already ~0", s_memo_cell), Paragraph("Replace blanket waiver with Rs. 0 fee only above Rs. 600 MOV.", s_memo_cell)],
                [Paragraph("<b>SLA slack &amp; store cuts</b>", s_memo_cell), Paragraph("15m night vs 10m day (37% slower)", s_memo_cell), Paragraph("Cut HYD/GUR 4→2 stores (or 02–04 shifts); track 15-min SLA &amp; 12.5m avg.", s_memo_cell)],
                [Paragraph("<b>Higher night refunds</b>", s_memo_cell), Paragraph("2.72% GMV (on-time 4.68% vs late 4.40%)", s_memo_cell), Paragraph("Audit picking/remorse QA; test Rs. 35–40 flat fee to buffer Var C.", s_memo_cell)],
                [Paragraph("<b>Tenure imbalance</b>", s_memo_cell), Paragraph("tenure_days t=-2.62, p=0.009", s_memo_cell), Paragraph("Zero bias: HC3 cov-adj OLS matches within 0.2% (+0.09678 vs +0.09658).", s_memo_cell)],
            ],
            colWidths=[3.8 * cm, 5.0 * cm, 9.0 * cm],
            style=_table_style(header_bg=C_SLATE, font_size=7.4, pad=3.2),
        ),
        Spacer(1, 6),
        Paragraph(
            "<b>Estimated Monthly P&amp;L Swing:</b> Ending free delivery &amp; pausing NIGHT15 (+Rs. 2.5–3.0 L/mo) plus consolidating HYD/GUR 4→2 night stores "
            "(+Rs. 2.6 L/mo) moves Night Owl from <b>~Rs. -3.4 L/mo loss</b> toward <b>breakeven / positive contribution</b> within 60 days. "
            "<i>Standalone 1-page PDF also saved at report/Zippto_CFO_Memo.pdf.</i>",
            s_body,
        ),
        PageBreak(),
    ])

    # Section M1
    story.append(Paragraph("1. M1 — Data Quality & Cleaning Audit", s_h1))
    story.append(Paragraph(
        f"Raw <b>orders.csv</b> contains <b>{m1['raw_total_rows']:,}</b> rows across 15 columns. "
        f"All cleaning steps ran deterministically in DuckDB SQL (<i>sql/01_clean_orders.sql</i>) with strict string ingestion "
        f"so trailing spaces and ISO-8601 UTC <b>Z</b> markers were preserved.",
        s_body,
    ))
    wf_rows = [
        ["Step", "Stage", "Delta Rows", "Remaining", "Fix / Rule"],
        ["1", "Raw orders.csv", "-", f"{m1['raw_total_rows']:,}", "Loaded all_varchar=true"],
        ["2", "Duplicate order_id removed", f"-{m1['dup_removed_dedup_first']:,}", "336,547", "1,133 exact + 2,569 cross-format"],
        ["3", "Test orders (is_test=TRUE)", f"-{m1['test_audit']['dedup_test_rows']:,}", "335,647", "C_TEST_QA / T... (917 raw, 17 dup pairs)"],
        ["4", "Cancelled excluded", f"-{m1['cancelled_non_test_dedup']:,}", "326,986", "Retained in stg_cancelled_orders"],
        ["5", "Refund rows linked (-R)", f"-{int(m1['refund_audit']['unique_refund_rows']):,}", f"{m1['clean_delivered_all_16w']:,}", "Joined on parent order_id (0 orphans)"],
    ]
    story.append(Table(wf_rows, colWidths=[1.0 * cm, 4.7 * cm, 2.3 * cm, 2.5 * cm, 7.3 * cm], style=_table_style(font_size=8.0)))
    story.append(Spacer(1, 6))
    story.append(Image(str(FIG_DIR / "fig8_m1_waterfall.png"), width=17.2 * cm, height=6.5 * cm))
    story.append(Paragraph(
        f"<b>UTC to IST impact:</b> {m1['raw_utc_rows']:,} raw <i>legacy_pos</i> rows shifted +05:30 IST. "
        f"On post-launch delivered orders, naive unconverted parsing sees {m1['utc_midnight_shift']['naive_night_unconverted']:,} night orders "
        f"vs the true <b>{m1['utc_midnight_shift']['true_night_ist']:,}</b> ({m1['utc_midnight_shift']['rescued_into_night']:,} rescued into night, "
        f"{m1['utc_midnight_shift']['removed_from_night']:,} shifted out). All {m1['city_variants_raw']} raw city spellings mapped cleanly to 4 cities.",
        s_body,
    ))
    story.append(Paragraph(
        f"<b>Refund nuance:</b> {int(m1['refund_audit']['unique_refund_rows']):,} unique -R rows (partial ratio mean {m1['refund_audit']['mean_ratio']:.2f}; "
        f"{int(m1['refund_audit']['full_refunds'])} full, {int(m1['refund_audit']['partial_refunds']):,} partial). "
        "36 rows on 2026-11-23 and 1,473 pre-launch midnight rows are late-issued -R refunds (0 delivered non-test orders).",
        s_body,
    ))

    # Section M2
    story.append(PageBreak())
    story.append(Paragraph("2. M2 — Unit Economics & Margin Build-Up", s_h1))
    story.append(Paragraph(
        "Formula per <i>cost_sheet.json</i>: <b>Net Revenue = 22% x (GMV - discount) + delivery fee</b>. "
        "<b>Contribution Margin = Net Revenue - rider cost - Rs. 7 packaging - Rs. 2,300/store-night fixed cost</b> "
        "across a complete 896 store-night spine (16 night-enabled stores x 56 launch nights).",
        s_body,
    ))
    story.append(Image(str(FIG_DIR / "fig1_margin_waterfall.png"), width=17.4 * cm, height=6.9 * cm))
    story.append(Spacer(1, 6))
    p_rows = [["Metric (Per Order, Since Launch)", "Night (00–04)", "Day (04–24)"]]
    n_p, d_p = m2["period"][0], m2["period"][1]
    for lbl, k in [
        ("Delivered Orders", "orders"),
        ("AOV (GMV)", "avg_gmv"),
        ("Avg Discount", "avg_discount"),
        ("Goods Margin (22%)", "avg_goods_margin"),
        ("Avg Delivery Fee", "avg_delivery_fee"),
        ("Net Revenue / Order", "avg_net_revenue"),
        ("Rider Cost", "avg_rider_cost"),
        ("Packaging Cost", "avg_packaging_cost"),
        ("CM Before Fixed Store Cost", "avg_cm_before_store"),
        ("Store Fixed Cost Allocated", "avg_store_cost"),
        ("CM / Order — Var A (Headline)", "avg_cm_var_a"),
        ("CM / Order — Var B (22% on refund)", "avg_cm_var_b"),
        ("CM / Order — Var C (100% refund loss)", "avg_cm_var_c"),
    ]:
        fmt = (lambda v: f"{int(v):,}") if k == "orders" else (lambda v: f"Rs. {v:,.2f}")
        p_rows.append([lbl, fmt(n_p[k]), fmt(d_p[k])])
    story.append(Table(p_rows, colWidths=[8.0 * cm, 4.9 * cm, 4.9 * cm], style=_table_style(font_size=8.2)))
    story.append(Spacer(1, 8))
    story.append(Image(str(FIG_DIR / "fig2_hourly_margin_volume.png"), width=17.2 * cm, height=6.7 * cm))

    story.append(PageBreak())
    story.append(Paragraph("2.2 City Night Economics, Store Drill-Down & Breakeven", s_h2))
    story.append(Image(str(FIG_DIR / "fig3_city_night_economics.png"), width=17.2 * cm, height=6.4 * cm))
    story.append(Spacer(1, 4))
    c_rows = [["City", "Orders", "Ord / SN", "AOV", "CM Pre", "Store / Ord", "CM Var A", "Var C", "Total CM (A)"]]
    for r in m2["city_night"]:
        c_rows.append([
            r["city"], f"{r['night_orders']:,}", f"{r['orders_per_store_night']:.1f}",
            f"Rs. {r['aov']:.1f}", f"Rs. {r['cm_before_store']:.2f}", f"Rs. {r['store_cost_per_order']:.2f}",
            f"Rs. {r['cm_var_a']:.2f}", f"Rs. {r['cm_var_c']:.2f}", f"Rs. {r['total_cm_var_a']:,.0f}",
        ])
    story.append(Table(c_rows, colWidths=[2.3 * cm, 1.6 * cm, 1.8 * cm, 1.8 * cm, 1.9 * cm, 2.1 * cm, 1.9 * cm, 1.8 * cm, 2.6 * cm], style=_table_style(font_size=7.6)))
    be = m2["breakeven"]
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"<b>Breakeven Levers:</b> Network avg is <b>{be['current_orders_per_store_night']:.2f}</b> ord/store-night vs "
        f"<b>{be['breakeven_orders_per_store_night']:.2f}</b> needed ({be['volume_multiplier_needed']:.2f}x volume). "
        f"Alternatively, avg delivery fee must rise from Rs. {be['current_avg_delivery_fee']:.2f} to <b>Rs. {be['breakeven_delivery_fee_total']:.2f}</b>, "
        f"or AOV from Rs. {be['current_aov']:.2f} to <b>Rs. {be['breakeven_aov_fully_loaded']:.2f}</b>. "
        "Only 1 of 16 stores (<b>SBEN01</b>, 46.2 ord/sn, <b>+Rs. 0.25/order</b>) is currently profitable.",
        s_body,
    ))

    # Section M3: 12 Questions
    s_rcell = ParagraphStyle("rcell", fontName="Helvetica", fontSize=7.7, textColor=C_NAVY, leading=9.8)
    s_rcell_b = ParagraphStyle("rcellb", fontName="Helvetica-Bold", fontSize=7.7, textColor=colors.white, leading=9.8)
    story.append(Paragraph("3. M3 — The 12 Business Questions (Verified Answer Table)", s_h1))
    q_rows = [[Paragraph("Q#", s_rcell_b), Paragraph("Question", s_rcell_b), Paragraph("Verified Answer", s_rcell_b)]]
    q2_s = ", ".join(f"#{r['city_rank']} {r['city']} Rs. {r['net_gmv']:,.0f}" for r in m3["Q2"])
    q_items = [
        ("1", "Delivered orders after cleaning (all 16 weeks)", f"{m3['Q1'][0]['delivered_orders_all_16w']:,}"),
        ("2", "Net GMV by city since launch, ranked", q2_s),
        ("3", "Share of orders since launch that are night (%)", f"{m3['Q3'][0]['night_order_share_pct']:.2f}% (29,343 / 173,726)"),
        ("4", "AOV (GMV) night vs day since launch", f"Night Rs. {m3['Q4'][0]['aov_gmv']:,.2f} | Day Rs. {m3['Q4'][1]['aov_gmv']:,.2f}"),
        ("5", "On-time % night vs day since launch", f"Night {m3['Q5'][0]['on_time_pct']:.2f}% | Day {m3['Q5'][1]['on_time_pct']:.2f}%"),
        ("6", "CM / order night vs day (Var A, full spine)", f"Night Rs. {m3['Q6'][0]['contribution_margin_per_order']:,.2f} | Day Rs. {m3['Q6'][1]['contribution_margin_per_order']:,.2f}"),
        ("7", "Most negative city CM / night order", f"{m3['Q7'][0]['city']} (Rs. {m3['Q7'][0]['contribution_margin_per_order']:,.2f}/order)"),
        ("8", "Night repeat rate (>=2 night orders)", f"{m3['Q8'][0]['night_repeat_rate_pct']:.2f}% (7,687 / 8,968)"),
        ("9", "Refund rate (refund GMV % of GMV)", f"Night {m3['Q9'][0]['refund_rate_pct']:.2f}% | Day {m3['Q9'][1]['refund_rate_pct']:.2f}%"),
        ("10", "Duplicate order rows removed", "3,702 dedup-first (3,685 test-first; 1,133 exact-only)"),
        ("11", "Raw rows stamped in UTC", f"{m3['Q11'][0]['raw_utc_rows']:,} (legacy_pos)"),
        ("12", "Experiment orders/user & % lift", f"Free {m3['Q12'][0]['night_orders_per_user']:.4f} vs Ctrl {m3['Q12'][1]['night_orders_per_user']:.4f} (+{m3['Q12'][0]['lift_pct']:.2f}%)"),
    ]
    q_rows.extend([[Paragraph(a, s_rcell), Paragraph(b, s_rcell), Paragraph(c, s_rcell)] for a, b, c in q_items])
    story.append(Table(q_rows, colWidths=[0.9 * cm, 7.2 * cm, 9.7 * cm], style=_table_style(font_size=7.7, pad=3.2)))
    story.append(Paragraph("Full copy-pasteable DuckDB SQL queries are in <i>sql/03_business_questions.sql</i> and <i>report/answer_table.md</i>.", s_note))

    # Section M4: Experiment
    story.append(PageBreak())
    story.append(Paragraph("4. M4 — Free-Delivery Experiment Readout", s_h1))
    story.append(Paragraph(
        f"<b>Randomization integrity:</b> {m4['n_treat']:,} free_delivery vs {m4['n_control']:,} control; "
        f"SRM chi2={m4['srm']['chi2']}, <b>p={m4['srm']['p_value']}</b> (PASS). City balance p={m4['covariate_balance']['city_p_value']}. "
        f"Minor tenure imbalance flagged (t={m4['covariate_balance']['tenure_t']}, p={m4['covariate_balance']['tenure_p_value']}). "
        f"All 6 pre-launch behavioral A/A metrics balanced (p=0.081–0.826). 100% treatment compliance; MDE = +/-{m4['power']['mde_rel_lift_pct']}%.",
        s_body,
    ))
    em_rows = [["Metric", "Free Delivery", "Control", "Diff", "Rel Lift", "p-value"]]
    for k, lbl in [
        ("night_orders_per_user_itt", "Night orders / user (ITT)"),
        ("conversion_itt", "Conversion rate (ITT)"),
        ("repeat_itt", "Repeat rate all users (ITT)"),
        ("orders_per_buyer_cond", "Orders / night buyer (cond.)"),
        ("aov_clustered", "Night AOV (user-clustered)"),
        ("cm_before_store_per_user", "Var CM pre-store / user (ITT)"),
        ("ontime_clustered", "On-time % (clustered)"),
        ("refund_rate_clustered", "Refund rate (clustered)"),
    ]:
        mv = m4["metrics"][k]
        em_rows.append([
            lbl,
            f"{mv['treat']:.4f}",
            f"{mv['control']:.4f}",
            f"{mv['diff']:+.4f}",
            f"{mv['rel_lift_pct']:+.2f}%",
            f"{mv['p_value']:.2e}" if mv["p_value"] < 0.001 else f"{mv['p_value']:.4f}",
        ])
    story.append(Table(em_rows, colWidths=[5.4 * cm, 2.5 * cm, 2.4 * cm, 2.4 * cm, 2.5 * cm, 2.6 * cm], style=_table_style(font_size=8.0, pad=3.5)))
    story.append(Spacer(1, 6))
    story.append(Image(str(FIG_DIR / "fig4_experiment_novelty.png"), width=17.4 * cm, height=6.4 * cm))
    story.append(Spacer(1, 4))
    story.append(Image(str(FIG_DIR / "fig5_experiment_city_forest.png"), width=15.0 * cm, height=6.1 * cm))
    sd = m4["sutva_diagnostic"]
    story.append(Paragraph(
        f"<b>SUTVA &amp; Deep Robustness Proofs:</b> Rider congestion r={sd['all_orders_sn_vs_deliv_min_r']:.4f} (p={sd['all_orders_sn_vs_deliv_min_p']:.3f}); "
        "control-only r=0.0064 (p=0.453). <b>HC3 cov-adj OLS</b> (+0.09678 vs +0.09658 unadj, 0.2% diff — tenure bias ruled out). "
        "<b>Clustered panel treat x week</b>: -0.0034/wk (z=-7.52, p&lt;1e-13), zero-lift <b>W16.08</b>. "
        "<b>W9 cohort retention:</b> converges from +5.02 pp (W10) to <b>-2.99 pp (W16)</b>. CUPED var red: 0.01%.",
        s_body,
    ))

    # Bonus & M7
    story.append(PageBreak())
    story.append(Paragraph("5. Bonus Analyses — Day Halo, Winning 4-Week Forecast &amp; Deep Audit", s_h1))
    story.append(Paragraph(
        f"<b>Bonus 1 (Daytime &amp; Late-Eve Halo):</b> Randomized ITT day orders/user: "
        f"{bh['causal_itt']['post_day_orders_treat']:.3f} vs {bh['causal_itt']['post_day_orders_control']:.3f} "
        f"(delta={bh['causal_itt']['diff']:+.3f}, p={bh['causal_itt']['p_value']:.3f}); 22:00–24:00 p=0.555. "
        f"Observational DiD ({bh['observational_did']['did_orders_estimate']:+.3f}, p={bh['observational_did']['did_p_value']:.3f}) agrees — no halo.",
        s_body,
    ))
    story.append(Image(str(FIG_DIR / "fig7_day_halo_comparison.png"), width=16.6 * cm, height=5.8 * cm))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "<b>Bonus 2 (4-Week Forecast, W17–W20):</b> 8-model holdout tournament (W15–W16) selected <b>Holt Damped Trend (no season)</b> — "
        "<b>MAPE 2.75%</b> (MAE 13.64 ord/day), beating seasonal Holt-Winters (3.12%) because Mon–Sun demand is flat (32.76 vs 32.71 ord/sn). "
        "Next 28 days: <b>14,158 orders</b> (95% PI: 12,542–15,772), GMV Rs. 67.26 L, projected CM <b>Rs. -3,40,805</b>.",
        s_body,
    ))
    story.append(Image(str(FIG_DIR / "fig6_night_demand_forecast.png"), width=16.8 * cm, height=5.8 * cm))

    story.append(Paragraph("6. M7 — AI Judgment Summary (All 6 Real Catches)", s_h1))
    ai_rows = [
        [Paragraph("Area", s_rcell_b), Paragraph("Specific Detail", s_rcell_b)],
        [Paragraph("<b>Where AI helped</b>", s_rcell), Paragraph("DuckDB SQL, dual pandas pytest harness, HC3/CUPED/clustered panel regressions, 8-model forecast tournament, Streamlit app + Ask-the-Data chat, PDF layout.", s_rcell)],
        [Paragraph("<b>How verified</b>", s_rcell), Paragraph("Raw VARCHAR profiling, pandas-vs-SQL pytest (2/2), store-night conservation, W15–W16 holdout backtest (2.75% MAPE), visual PDF review.", s_rcell)],
        [Paragraph("<b>Mistake #1–#2</b>", s_rcell), Paragraph("Missed trailing space in 'hyderabad ' (9,041 rows) via eyeballing; bare 'pytest' ran Python 3.12 without duckdb (fixed with 'python -m pytest').", s_rcell)],
        [Paragraph("<b>Trap #3–#4</b>", s_rcell), Paragraph("Fixed-cost CM/order distorted arm comparison (-32.91 vs -8.31); switched to variable CM/user (-12.48). Documented Q10 dedup-first (3,702) vs test-first (3,685).", s_rcell)],
        [Paragraph("<b>Mistake #5–#6</b>", s_rcell), Paragraph("Initial seasonal Holt-Winters overfit flat Mon–Sun demand (3.12% -&gt; 2.75% MAPE); initial SLA line omitted 15m vs 10m promise slack (37% slower).", s_rcell)],
    ]
    story.append(Table(ai_rows, colWidths=[3.4 * cm, 14.4 * cm], style=_table_style(header_bg=C_SLATE, font_size=7.4, pad=2.8)))
    story.append(Spacer(1, 4))
    story.append(Paragraph("See <i>report/Zippto_Evaluation_Audit.pdf</i> (130-pt rubric scorecard), <i>report/ai_judgment_log.md</i>, and <i>report/walkthrough_prep.md</i>.", s_note))

    doc.build(story)
    return out


if __name__ == "__main__":
    results = json.loads((PROCESSED_DIR / "analysis_results.json").read_text(encoding="utf-8"))
    p1 = build_cfo_memo_pdf(results)
    p2 = build_full_report_pdf(results)
    print(f"Generated: {p1} ({p1.stat().st_size:,} bytes)")
    print(f"Generated: {p2} ({p2.stat().st_size:,} bytes)")
