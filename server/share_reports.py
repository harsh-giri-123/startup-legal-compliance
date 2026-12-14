"""Shareholding reports (spec Part 16): CSV and PDF, built only from the share ledger services in shares.py.

Every report says it is a system-generated record and not a certified statutory register: the company's register of
members has its own legal form and authentication requirements, which this platform does not certify.
"""
from __future__ import annotations

import csv
import datetime as dt
import io

from . import pdf
from . import security as S
from . import shares as SH

LABEL = "System-generated record from the share ledger. Not a certified statutory register of members and not an MCA filing."
REPORTS = {"cap-table": "Current cap table", "historical": "Historical cap table", "holdings": "Shareholder-wise holding report",
           "transactions": "Share transaction register", "changes": "Ownership change report", "classes": "Share class distribution"}


def _safe(v):
    """Neutralise spreadsheet formula injection in exported text."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") and not v.lstrip("+-").replace(".", "", 1).replace(",", "").isdigit() else v


def _pct(v):
    return f"{v:.2f}%"


def build(con, company, kind, q):
    """(title, subtitle lines, column headings, rows) for one report."""
    if kind not in REPORTS:
        raise S.ValidationError({"report": "Unknown report."})
    cid = company["id"]
    e = {}
    today = dt.date.today().isoformat()
    as_of = S.clean_date(q.get("as_of"), "as_of", e, not_after=dt.date.today()) if q.get("as_of") else None
    if e:
        raise S.ValidationError(e)
    meta = [f"Company: {company['company_name']}" + (f" (CIN {company['cin']})" if company.get("cin") else ""),
            f"Report generated on {today}."]
    if company.get("is_sample"):
        meta.append("SAMPLE DATA - fictional company for demonstration only.")
    if kind in ("cap-table", "historical"):
        if kind == "historical" and not as_of:
            raise S.ValidationError({"as_of": "Choose the date to report on."})
        ct = SH.cap_table(con, cid, as_of if kind == "historical" else None)
        meta.append(f"Ownership effective on {as_of or today}. {ct['denominator']} Class percentages use the issued shares of that class.")
        rows = []
        for r in ct["rows"]:
            for c in r["classes"]:
                rows.append([r["name"], r["category_label"], c["class"], c["shares"], _pct(c["class_percentage"]), _pct(r["percentage"])])
        rows.append(["Total", "", "", ct["total_shares"], "", "100.00%" if ct["total_shares"] else ""])
        return REPORTS[kind], meta, ["Shareholder", "Category", "Share class", "Shares held", "% of class", "% of all issued shares"], rows
    if kind == "holdings":
        ct = SH.cap_table(con, cid)
        meta.append(f"Holdings effective on {today}. {ct['denominator']}")
        rows = []
        for h in SH.dashboard_contacts(con, cid):
            d = SH.holder_detail(con, company, h["id"])
            refs = ", ".join(t["ref"] for t in d["transactions"] if t["counts"])
            rows.append([d["holder"]["name"], d["holder"]["type"], d["holder"]["status_label"], d["became_shareholder"] or "",
                         d["total_acquired"], d["total_disposed"], d["shares"], _pct(d["percentage"]), refs])
        return REPORTS[kind], meta, ["Shareholder", "Type", "Status", "Shareholder since", "Shares acquired", "Shares transferred out",
                                     "Shares held", "% of all issued shares", "Transactions"], rows
    if kind == "transactions":
        rows = [[t["ref"], t["type_label"], t["date"], t["effective_date"] or "", t["summary"], t["class"], t["quantity"],
                 "" if t["issue_price"] is None else f"{t['issue_price']:.2f}", "" if t["consideration_amount"] is None else f"{t['consideration_amount']:.2f}",
                 t["status_label"]] for t in sorted(SH.transactions(con, cid, q), key=lambda t: t["ref_no"])]
        meta.append("Every transaction, including drafts, rejected, cancelled and reversed ones. Only effective (and reversed) transactions affect ownership.")
        return REPORTS[kind], meta, ["Reference", "Type", "Transaction date", "Effective date", "Details", "Class", "Shares",
                                     "Issue price (INR)", "Consideration (INR)", "Status"], rows
    if kind == "changes":
        frm, to = q.get("from"), q.get("to") or today
        if not frm:
            first = SH.history(con, cid)
            frm = first[0]["date"] if first else today
        c = SH.compare(con, cid, frm, to)
        meta.append(f"Ownership on {c['from']} compared with {c['to']}. {c['denominator']}")
        rows = [[r["name"], r["shares_before"], _pct(r["percentage_before"]), r["shares_after"], _pct(r["percentage_after"]),
                 f"{r['shares_change']:+,}", f"{r['percentage_change']:+.2f}%"] for r in c["rows"]]
        rows.append(["Total", c["total_before"], "", c["total_after"], "", f"{c['total_after'] - c['total_before']:+,}", ""])
        if c["transactions"]:
            rows.append(["Caused by: " + "; ".join(f"{t['ref']} {t['type_label']} ({t['effective_date']}) {t['summary']}" for t in c["transactions"]),
                         "", "", "", "", "", ""])
        return REPORTS[kind], meta, ["Shareholder", "Shares before", "% before", "Shares after", "% after", "Change in shares", "Change in %"], rows
    ct = SH.cap_table(con, cid, as_of)
    meta.append(f"Effective on {as_of or today}. Classes can carry different rights; percentages of all issued shares are shown for reference only.")
    rows = [[c["name"], c["code"] or "", "Preference" if c["type"] == "preference" else "Equity",
             "" if c["face_value"] is None else f"{c['face_value']:.2f}", c["issued"], _pct(c["percentage_of_all"]),
             "" if c["nominal"] is None else f"{c['nominal']:.2f}", c["voting_rights"] or "", c["dividend_rights"] or ""] for c in ct["classes"]]
    return REPORTS[kind], meta, ["Class", "Code", "Type", "Face value (INR)", "Issued shares", "% of all issued shares",
                                 "Nominal value (INR)", "Voting rights", "Dividend rights"], rows


def to_csv(title, meta, heads, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([title])
    for m in meta:
        w.writerow([_safe(m)])
    w.writerow([LABEL])
    w.writerow([])
    w.writerow(heads)
    for r in rows:
        w.writerow([_safe(v) if isinstance(v, str) else v for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_pdf(company, title, meta, heads, rows) -> bytes:
    blocks = [("title", title), *[("subtitle", m) for m in meta], ("note", LABEL),
              ("table", heads, [[f"{v:,}" if isinstance(v, int) else v for v in r] for r in rows])]
    return pdf.render_blocks(blocks, header=(company["company_name"], title), banner="SYSTEM-GENERATED RECORD - NOT A CERTIFIED REGISTER")
