"""Outputs: Excel workbook for the AML team and committee, plus an HTML dashboard."""
import html
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.chart import BarChart, Reference
from .controls import REASONS, cad

HEAD = PatternFill("solid", fgColor="1F3A5F")
WHITE_BOLD = Font(bold=True, color="FFFFFF")


def _sheet(wb, title, headers, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font = HEAD, WHITE_BOLD
    for r in rows:
        ws.append(r)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    for i, w in enumerate(widths or [18] * len(headers), 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    return ws


def excel(res, m, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Committee Summary"
    ws["A1"] = "EFT Reporting Controls: Monthly Summary (synthetic data)"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Period: October 2026 · as of {m['as_of']}"
    rows = [
        ("Completeness", "Transactions in source systems", m["transactions_in_sources"]),
        ("Completeness", "Feed completeness before reconciliation (%)", m["feed_completeness_pct"]),
        ("Completeness", "Transactions missing from feed, recovered", m["missing_from_feed_recovered"]),
        ("Completeness", "...of which reportable", m["reportable_recovered_from_gap"]),
        ("Reporting", "Reportable EFTs", m["reportable_efts"]),
        ("Reporting", "Single EFTs of 10,000 CAD or more", m["reportable_single"]),
        ("Reporting", "EFTs reportable under the 24-hour rule", m["reportable_24h_rule"]),
        ("Data quality", "Reports that would have been rejected", m["would_be_rejected"]),
        ("Data quality", "Rejection rate before controls (%)", m["rejection_rate_before_pct"]),
        ("Data quality", "Fixed automatically", m["auto_corrected"]),
        ("Data quality", "Sent for manual review", m["manual_review"]),
        ("Data quality", "Rejection rate after auto-correction (%)", m["rejection_rate_after_pct"]),
        ("Data quality", "Duplicate submissions suppressed", m["duplicates_suppressed"]),
        ("Timeliness", "Manual items overdue or due within 2 working days", m["manual_at_risk_of_deadline"]),
        ("Investigations", "Suspicious-transaction indicators for analyst review", m["str_indicators"]),
        ("Investigations", "Listed person/entity matches escalated", m["listed_person_matches"]),
    ]
    ws.append([]); ws.append(["Area", "Metric", "Value"])
    for c in ws[4]:
        c.fill, c.font = HEAD, WHITE_BOLD
    for r in rows:
        ws.append(r)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 16, 52, 12
    start = ws.max_row + 2
    ws.cell(start, 1, "Rejection reason").font = Font(bold=True)
    ws.cell(start, 2, "Count").font = Font(bold=True)
    for i, (k, v) in enumerate(m["rejection_reasons"].items(), 1):
        ws.cell(start + i, 1, k); ws.cell(start + i, 2, v)
    ch = BarChart(); ch.type = "bar"; ch.title = "Rejection reasons (reportable EFTs)"; ch.legend = None
    n = len(m["rejection_reasons"])
    ch.add_data(Reference(ws, min_col=2, min_row=start, max_row=start + n), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=start + 1, max_row=start + n))
    ch.width, ch.height = 18, 7
    ws.add_chart(ch, "E4")

    rep = [x for x in res["records"] if x["reportable"]]
    _sheet(wb, "Reportable EFTs", ["Ref", "Source", "Value date/time", "Direction", "Amount", "Ccy", "CAD equiv.", "Basis",
                                   "Due date", "Outcome", "Recovered from feed gap"],
           [[x["fixed"]["ref"], x["fixed"]["source"], x["fixed"]["value_ts"], x["fixed"]["direction"],
             float(x["fixed"]["amount"]), x["fixed"]["currency"], round(cad(x["fixed"]), 2), x["reportable"], x["due"],
             x["outcome"], "yes" if x["recovered"] else ""] for x in rep],
           [11, 9, 18, 9, 14, 6, 14, 22, 12, 15, 12])
    _sheet(wb, "Auto-Corrected", ["Ref", "Rejection codes", "Corrections applied"],
           [[x["fixed"]["ref"], ", ".join(x["initial"]), "; ".join(x["changes"])] for x in rep if x["outcome"] == "auto-corrected"],
           [11, 16, 90])
    _sheet(wb, "Manual Review", ["Ref", "Open issues", "Due date", "Overdue / due within 2 days", "Action"],
           [[x["fixed"]["ref"], "; ".join(f"{c} {REASONS[c]}" for c in x["remaining"]), x["due"],
             "yes" if x.get("at_risk") else "", "Request missing information from the business unit, then resubmit"]
            for x in rep if x["outcome"] == "manual review"], [11, 40, 12, 14, 60])
    rec = res["reconciliation"]
    _sheet(wb, "Feed Reconciliation", ["Ref", "Source", "Sub-ledger", "Value date/time", "Amount", "Ccy"],
           [[r["ref"], r["source"], r.get("subledger", ""), r["value_ts"], r["amount"], r["currency"]] for r in rec["missing"]],
           [11, 9, 11, 18, 14, 6])
    _sheet(wb, "STR Indicators", ["Indicator", "Party", "Transaction refs", "Total CAD", "Status"],
           [[f["indicator"], f["party"], ", ".join(f["refs"]), f["total_cad"], "Analyst review"] for f in res["str_flags"]],
           [62, 28, 30, 14, 14])
    _sheet(wb, "Listed Person Matches", ["Ref", "Name on payment", "Listed name", "Side", "Amount CAD", "Action"],
           [[h["ref"], h["matched_name"], h["listed_name"], h["side"], h["amount_cad"], h["action"]] for h in res["screening"]],
           [11, 28, 28, 16, 14, 52])
    wb.save(path)


def dashboard(res, m, path):
    e = html.escape
    tiles = [(f"{m['feed_completeness_pct']}%", "feed completeness before reconciliation"),
             (m["missing_from_feed_recovered"], f"missing EFTs recovered ({m['reportable_recovered_from_gap']} reportable)"),
             (m["reportable_efts"], f"reportable EFTs ({m['reportable_24h_rule']} under the 24-hour rule)"),
             (f"{m['rejection_rate_before_pct']}% → {m['rejection_rate_after_pct']}%", "rejection rate before → after auto-correction"),
             (m["manual_review"], "items for manual review"),
             (m["str_indicators"], "STR indicators for analyst review"),
             (m["listed_person_matches"], "listed person/entity matches")]
    t = "".join(f"<div class='tile'><b>{e(str(v))}</b><span>{e(l)}</span></div>" for v, l in tiles)
    mx = max(m["rejection_reasons"].values())
    bars = "".join(f"<div class='row'><span>{e(k)}</span><span class='track'><span class='fill' style='width:{100*v/mx:.0f}%'></span></span><b>{v}</b></div>"
                   for k, v in m["rejection_reasons"].items())
    strs = "".join(f"<tr><td>{e(f['indicator'])}</td><td>{e(f['party'])}</td><td class='mono'>{e(', '.join(f['refs']))}</td><td>{f['total_cad']:,.0f}</td></tr>"
                   for f in res["str_flags"])
    hits = "".join(f"<tr><td class='mono'>{e(h['ref'])}</td><td>{e(h['matched_name'])}</td><td>{e(h['listed_name'])}</td><td>{h['amount_cad']:,.0f}</td></tr>"
                   for h in res["screening"])
    page = f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>EFT Reporting Controls</title><style>
body{{margin:0;font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;background:#f4f6f9;color:#1b2533}}
header{{background:#1f3a5f;color:#fff;padding:20px 28px}} header h1{{margin:0;font-size:21px}} header p{{margin:4px 0 0;opacity:.85}}
main{{max-width:1100px;margin:auto;padding:18px}} .tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}}
.tile{{background:#fff;border:1px solid #dde3ea;border-radius:10px;padding:14px}} .tile b{{display:block;font-size:24px;color:#1f3a5f}} .tile span{{font-size:13px;color:#5a6676}}
section{{background:#fff;border:1px solid #dde3ea;border-radius:10px;padding:16px 20px;margin:14px 0}} h2{{font-size:16px;margin:2px 0 12px}}
.row{{display:grid;grid-template-columns:260px 1fr 40px;gap:10px;align-items:center;margin:5px 0}} .track{{background:#eef1f5;height:14px;border-radius:4px;overflow:hidden}}
.fill{{display:block;height:100%;background:#2f6db5}} table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #e6eaef}}
.mono{{font-family:ui-monospace,monospace;font-size:12px}} @media(max-width:700px){{.row{{grid-template-columns:1fr 40px}} .track{{display:none}}}}
</style></head><body><header><h1>EFT Reporting Controls Dashboard</h1><p>Synthetic data · October 2026 · completeness, data quality, timeliness and investigations</p></header>
<main><div class='tiles'>{t}</div>
<section><h2>Why reports would be rejected (reportable EFTs, before controls)</h2>{bars}</section>
<section><h2>Suspicious-transaction indicators (for analyst investigation)</h2><table><tr><th>Indicator</th><th>Party</th><th>Refs</th><th>CAD</th></tr>{strs}</table></section>
<section><h2>Listed person / entity screening matches</h2><table><tr><th>Ref</th><th>Name on payment</th><th>Listed name</th><th>CAD</th></tr>{hits}</table></section>
</main></body></html>"""
    open(path, "w").write(page)
