"""Founder-friendly shareholding setup on top of the share ledger (server/shares.py). Nothing here calculates ownership
from the ledger or writes share transactions itself:

  * calculate()   - the allocation calculator behind the setup wizard: percentages -> whole shares or shares ->
                    percentages, with every rounding adjustment explained. Pure: it writes nothing.
  * setup()       - commits a confirmed setup through the existing ShareTransactionService (shares.record): an initial
                    allotment for a newly incorporated company, an opening balance for an existing one. The ledger's own
                    rules still apply (one starting shareholding per company, request_id de-duplication, face value
                    locking, capital checks, corporate events).
  * plans         - proposed ownership structures (share_plans, schema v9). Kept apart from the ledger: no cap table,
                    report or engine reads them. A plan can later be converted through setup().
  * read_table()  - reads an uploaded Excel cap table (.xlsx) as a plain table into a draft. No AI and no guessing:
                    every value carries its cell reference and doubtful rows are flagged for the user to check.
  * preview()     - "what would change" for a transaction the user has not recorded yet: the transaction is written
                    inside a database transaction, shares.preview_effect() runs on it, and everything is rolled back.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import zipfile
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import access as AC
from . import db as D
from . import evidence as EV
from . import security as S
from . import shares as SH

STAGES = {"new": "Newly incorporated", "existing": "Already incorporated", "planning": "Planning a company"}
STAGE_HELP = {"new": "The company has just been incorporated. The first shareholders are the people who signed the Memorandum (the subscribers).",
              "existing": "The company already has shareholders. Enter who holds what today; it is recorded as the opening position, not as new shares.",
              "planning": "Try out a split before you incorporate. It is saved as a proposal and never changes actual ownership."}
TEMPLATES = [
    {"id": "solo", "name": "Solo founder", "split": [100]},
    {"id": "two", "name": "Two co-founders", "split": [50, 50]},
    {"id": "three", "name": "Three co-founders", "split": [40, 30, 30]},
    {"id": "four", "name": "Four co-founders", "split": [40, 30, 20, 10]},
    {"id": "investor", "name": "Founder and investor", "split": [70, 30], "categories": ["founder", "investor"]},
    {"id": "custom", "name": "Custom", "split": []},
]
TEMPLATE_NOTE = "Templates are only a starting point you can change. They are not legal or financial advice."
HOLDER_TYPES = {"individual": "Individual", "company": "Corporate"}
DEFAULT_TOTAL = 10000
DEFAULT_FACE = 10
MAX_ROWS = 50
MAX_SHARES = 10 ** 12


def _today():
    return dt.date.today()


def _fmt(n):
    return f"{n:,}"


def _pct_text(f):
    """A Fraction percentage as text without false precision (40 -> '40', 100/3 -> '33.3333')."""
    if f.denominator == 1:
        return str(f.numerator)
    return f"{float(f):.4f}".rstrip("0").rstrip(".")


def _percent(v, key, e):
    if v in (None, ""):
        e[key] = "Enter the percentage."
        return None
    try:
        f = Fraction(str(v).strip().rstrip("%").replace(",", ""))
    except (ValueError, ZeroDivisionError):
        e[key] = "Enter a number, for example 40 or 33.33."
        return None
    if f <= 0 or f > 100:
        e[key] = "Enter a percentage above 0 and up to 100."
        return None
    if f.denominator > 10000 or (f * 10000).denominator != 1:
        e[key] = "Use at most four decimal places."
        return None
    return f


def _class_face(con, company_id):
    c = SH.default_class(con, company_id, create=False)
    return (c or {}).get("face_value")


# ---------------------------------------------------------------- calculator
def calculate(con, company, data):
    """The single allocation calculation for the wizard. Returns rows with shares and percentages, totals, capital,
    rounding adjustments (each explained), errors and missing information. Writes nothing."""
    e = {}
    mode = data.get("mode") if data.get("mode") in ("percent", "shares") else "percent"
    stage = data.get("stage") if data.get("stage") in STAGES else "new"
    locked_face = _class_face(con, company["id"])
    face = locked_face
    if face is None:
        face = S.clean_float(data.get("face_value") if data.get("face_value") not in (None, "") else DEFAULT_FACE, "face_value", e, min_v=0.01, max_v=10 ** 6)
    raw = data.get("rows") if isinstance(data.get("rows"), list) else []
    if len(raw) > MAX_ROWS:
        e["rows"] = f"Up to {MAX_ROWS} shareholders can be set up here. Add more later with a transaction."
        raw = raw[:MAX_ROWS]
    rows = []
    for i, r in enumerate(raw):
        r = r if isinstance(r, dict) else {}
        k = f"rows[{i}]"
        name = S.clean_text(r.get("name"), f"{k}.name", e, max_len=150)
        if not name:
            e.setdefault(f"{k}.name", "Enter the shareholder's name.")
        typ = r.get("type") if r.get("type") in HOLDER_TYPES else "individual"
        inv = None
        if r.get("investment") not in (None, ""):
            inv = S.clean_float(r.get("investment"), f"{k}.investment", e, min_v=0, max_v=10 ** 14)
        row = {"key": str(r.get("key") or i)[:40], "name": name or "", "type": typ, "type_label": HOLDER_TYPES[typ],
               "category": r.get("category") if r.get("category") in SH.HOLDER_CATEGORIES else None,
               "shareholder_id": r.get("shareholder_id") if isinstance(r.get("shareholder_id"), str) else None, "investment": inv}
        if mode == "percent":
            row["_pct"] = _percent(r.get("percent"), f"{k}.percent", e)
        else:
            row["_shares"] = S.clean_int(r.get("shares"), f"{k}.shares", e, min_v=1, max_v=MAX_SHARES)
            if row["_shares"] is None and f"{k}.shares" not in e:
                e[f"{k}.shares"] = "Enter the number of shares (a whole number above zero)."
        rows.append(row)
    if not rows:
        e["rows"] = "Add at least one shareholder."
    names = [r["name"].strip().lower() for r in rows if r["name"]]
    if len(set(names)) != len(names):
        e["rows"] = "The same name appears twice. Each shareholder should appear once."

    adjustments, suggested, unallocated, intended = [], None, Fraction(0), None
    if mode == "percent":
        total = S.clean_int(data.get("total_shares") or DEFAULT_TOTAL, "total_shares", e, min_v=1, max_v=MAX_SHARES)
        pcts = [r["_pct"] for r in rows]
        if total and all(p is not None for p in pcts) and rows:
            s = intended = sum(pcts)
            if s > 100:
                e["total_percent"] = f"The percentages add up to {_pct_text(s)}%. They can't be more than 100%."
            unallocated = max(Fraction(0), 100 - s)
            exact = [p * total / 100 for p in pcts]
            base = [int(x) for x in exact]                      # floor (all positive)
            left = total - sum(base) if s == 100 else 0         # whole shares still to place when 100% is allocated
            order = sorted(range(len(rows)), key=lambda i: (-(exact[i] - base[i]), i))   # largest remainder, then row order
            for i in order[:max(0, left)]:
                base[i] += 1
            for i, r in enumerate(rows):
                r["shares"] = base[i]
                if base[i] == 0:
                    e[f"rows[{i}].percent"] = f"{_pct_text(pcts[i])}% of {_fmt(total)} shares is less than one share. Use more shares in total."
                if exact[i] != base[i]:
                    adjustments.append({"key": r["key"], "name": r["name"], "intended_percent": _pct_text(pcts[i]),
                                        "exact_shares": f"{float(exact[i]):,.4f}".rstrip("0").rstrip("."), "shares": base[i]})
            if adjustments or unallocated:
                den = 1
                for p in pcts:
                    den = den * (p / 100).denominator // _gcd(den, (p / 100).denominator)
                if den <= MAX_SHARES:
                    t = -(-total // den) * den                   # smallest multiple of den that is at least the total
                    suggested = t if t != total and t <= MAX_SHARES and not unallocated else None
        issued = sum(r.get("shares") or 0 for r in rows)
    else:
        for r in rows:
            r["shares"] = r["_shares"]
        issued = sum(r["shares"] or 0 for r in rows)
        total = issued

    exact_pct = {r["key"]: (Fraction(r["shares"] * 100, issued) if issued and r.get("shares") else Fraction(0)) for r in rows}
    shown = SH._pcts({r["key"]: r.get("shares") or 0 for r in rows}, issued)       # same rounding as the cap table
    for i, r in enumerate(rows):
        r["percent"] = shown.get(r["key"], 0.0)
        r["percent_exact"] = _pct_text(exact_pct[r["key"]])
        r["nominal"] = (r["shares"] * face) if face and r.get("shares") else None
        r["issue_price"] = None
        if r["investment"] is not None and r.get("shares"):
            r["issue_price"] = round(r["investment"] / r["shares"], 4)
            if face and r["investment"] + 0.005 < r["shares"] * face:
                e[f"rows[{i}].investment"] = (
                    f"₹{r['investment']:,.2f} is less than the face value of these shares (₹{r['shares'] * face:,.2f}). Shares can't be issued below face value.")
        for k in ("_pct", "_shares"):
            r.pop(k, None)
    for a in adjustments:
        r = next(x for x in rows if x["key"] == a["key"])
        a["actual_percent"] = r["percent"]
        a["explain"] = (f"{a['intended_percent']}% of {_fmt(total)} shares is {a['exact_shares']} shares. Shares are whole numbers, so "
                        f"{a['name'] or 'this shareholder'} gets {_fmt(a['shares'])} ({a['actual_percent']:.2f}% of the issued shares).")

    nominal = issued * face if face and issued else None
    auth = company["authorised_share_capital"]
    warnings = []
    if nominal is not None and auth is not None and nominal > auth + 0.005 and stage != "planning":
        warnings.append(f"Issued capital would be ₹{nominal:,.0f}, above the authorised capital of ₹{auth:,.0f} in your company profile. "
                        "Check the figures, or update the authorised capital in Company Overview if it is out of date.")
    invest = [r["investment"] for r in rows if r["investment"] is not None]
    prices = {r["issue_price"] for r in rows if r["issue_price"] is not None}
    missing = []
    if stage != "planning" and not company["incorporation_date"]:
        missing.append("The incorporation date is not in Company Overview yet. It is needed to record the shareholding.")
    if auth is None:
        missing.append("Authorised capital is not in your company profile (optional, but it lets us check you stay within it).")
    if mode == "percent" and unallocated and not e.get("total_percent"):
        e["total_percent"] = f"{_pct_text(unallocated)}% is not allocated yet. Give it to a shareholder or adjust the percentages so they add up to 100%."
    return {"mode": mode, "stage": stage, "rows": rows, "total_shares": issued, "requested_total": total if mode == "percent" else None,
            "total_percent": float(intended) if intended is not None else (100.0 if issued else 0.0),
            "unallocated_percent": _pct_text(unallocated), "unallocated_shares": (total - issued) if mode == "percent" and total else 0,
            "face_value": face, "face_value_locked": locked_face is not None, "nominal_capital": nominal, "authorised_capital": auth,
            "share_class": "Equity shares", "investment_total": sum(invest) if invest else None,
            "issue_price": prices.pop() if len(prices) == 1 and len(invest) == len(rows) else None,
            "adjustments": adjustments, "needs_confirmation": bool(adjustments), "suggested_total": suggested,
            "rounding_note": ("Percentages can't always be met exactly with whole shares. We give the leftover shares, one each, to the "
                              "shareholders whose exact figure was closest to the next whole share, and show the result above. "
                              "Nothing changes until you confirm.") if adjustments else None,
            "warnings": warnings, "missing": missing, "errors": e, "ok": not e}


def _gcd(a, b):
    while b:
        a, b = b, a % b
    return a


# ---------------------------------------------------------------- wizard bootstrap
def context(con, user, company):
    """Everything the wizard needs to start: stages, templates, existing shareholders, profile holdings, plans, documents."""
    cid = company["id"]
    txs = SH._tx_rows(con, cid)
    started = any(t["type"] in ("initial_allotment", "opening_balance") and t["status"] not in ("rejected", "withdrawn") for t in txs)
    holders = D.rows(con, "SELECT id, shareholder_name, shareholder_type, holder_category, number_of_shares FROM company_shareholders "
                          "WHERE company_id = ? AND status = 'active' ORDER BY shareholder_name", (cid,))
    from . import documents as DOC
    return {"company": {"name": company["company_name"], "incorporation_date": company["incorporation_date"],
                        "authorised_capital": company["authorised_share_capital"], "paid_up_capital": company["paid_up_share_capital"]},
            "started": started, "stages": STAGES, "stage_help": STAGE_HELP, "templates": TEMPLATES, "template_note": TEMPLATE_NOTE,
            "holder_types": HOLDER_TYPES, "holder_categories": SH.HOLDER_CATEGORIES,
            "defaults": {"total_shares": DEFAULT_TOTAL, "face_value": _class_face(con, cid) or DEFAULT_FACE,
                         "face_value_locked": _class_face(con, cid) is not None, "date": company["incorporation_date"]},
            "holders": [{"id": h["id"], "name": h["shareholder_name"], "type": "company" if h["shareholder_type"] != "individual" else "individual",
                         "category": h["holder_category"], "profile_shares": h["number_of_shares"] or 0} for h in holders],
            "profile_holdings": any((h["number_of_shares"] or 0) > 0 for h in holders) and not SH.has_ledger(con, cid),
            "plans": plans(con, company), "documents": DOC.for_records(con, company, [("company", cid)]),
            "can_manage": AC.can(con, user, company, "governance.manage"), "can_upload": AC.can(con, user, company, "documents.manage")}


# ---------------------------------------------------------------- commit through the ledger
def setup(con, kb, user, company, data, ip=None):
    """Records a confirmed setup through shares.record(): an initial allotment (newly incorporated) or an opening
    balance (already incorporated). The server recalculates; the browser's figures are never used."""
    AC.require(con, user, company, "governance.manage")
    stage = data.get("stage")
    if stage not in ("new", "existing"):
        raise S.ValidationError({"stage": "Choose whether the company is newly incorporated or already has shareholders. A plan is saved separately."})
    calc = calculate(con, company, {**data, "stage": stage})
    e = dict(calc["errors"])
    if not company["incorporation_date"]:
        e["transaction_date"] = "Add the incorporation date in Company Overview first. Until then you can save a proposed structure."
    if calc["needs_confirmation"] and not data.get("confirm_rounding"):
        e["confirm_rounding"] = "Some percentages could not be met exactly with whole shares. Check the adjusted figures and confirm them."
    if not data.get("confirm"):
        e["confirm"] = "Confirm that the shareholding is correct."
    face_in = data.get("face_value")
    if calc["face_value_locked"] and face_in not in (None, "") and abs(float(face_in) - calc["face_value"]) > 0.0001:
        e["face_value"] = f"The face value of equity shares is already ₹{calc['face_value']:,.2f} and can't change once shares exist."
    plan = None
    if data.get("plan_id"):
        plan = D.row(con, "SELECT * FROM share_plans WHERE id = ? AND company_id = ?", (str(data["plan_id"]), company["id"]))
        if not plan or plan["status"] != "proposed":
            e["plan_id"] = "That proposed structure is no longer open."
    if e:
        raise S.ValidationError(e)
    active = {h["shareholder_name"].strip().lower(): h["id"] for h in
              D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ? AND status = 'active'", (company["id"],))}
    ids = set(active.values())
    parties = []
    for r in calc["rows"]:
        sid = r["shareholder_id"] if r["shareholder_id"] in ids else active.get(r["name"].strip().lower())   # reuse, never duplicate
        p = {"role": "holder", "quantity": r["shares"], "consideration_amount": r["investment"]}
        p.update({"shareholder_id": sid} if sid else {"new_holder": {"shareholder_name": r["name"], "shareholder_type": r["type"],
                                                                      "holder_category": r["category"]}})
        parties.append(p)
    ttype = "initial_allotment" if stage == "new" else "opening_balance"
    date = data.get("transaction_date") or company["incorporation_date"]
    body = {"transaction_type": ttype, "transaction_date": date, "parties": parties, "request_id": data.get("request_id"),
            "face_value": calc["face_value"], "notes": S.clean_text(data.get("notes"), "notes", {}, max_len=1000, multiline=True) or
            ("Initial shareholding recorded with the guided setup" if stage == "new" else "Opening shareholding recorded with the guided setup")}
    if ttype == "initial_allotment":
        body["issue_price"] = calc["issue_price"] or calc["face_value"]
        if calc["investment_total"] is not None:
            body.update(consideration_type="cash", consideration_amount=calc["investment_total"])
    with D.transaction(con):                    # the plan is marked converted in the same database transaction
        out = SH.record(con, kb, user, company, body, ip)
        if plan and not out.get("repeated_request"):
            con.execute("UPDATE share_plans SET status = 'converted', converted_transaction_id = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                        (out["id"], user["id"], D.now(), plan["id"]))
            D.audit(con, user["id"], company["id"], "share_plan.converted", "share_plan", plan["id"], {"transaction": out["ref"]}, ip)
    return {**out, "type": ttype, "cap_table": SH.cap_table(con, company["id"])}


# ---------------------------------------------------------------- proposed structures (share_plans)
def _plan_row(p):
    d = D.jload(p["data_json"]) or {}
    return {"id": p["id"], "name": p["name"], "status": p["status"], "status_label": {"proposed": "Proposed", "converted": "Converted", "discarded": "Discarded"}[p["status"]],
            "mode": d.get("mode"), "rows": d.get("rows", []), "total_shares": d.get("total_shares"), "face_value": d.get("face_value"),
            "nominal_capital": d.get("nominal_capital"), "requested_total": d.get("requested_total"), "notes": p["notes"],
            "converted_transaction_id": p["converted_transaction_id"], "created_at": p["created_at"], "updated_at": p["updated_at"]}


def plans(con, company, include_closed=False):
    sql = "SELECT * FROM share_plans WHERE company_id = ?" + ("" if include_closed else " AND status = 'proposed'") + " ORDER BY updated_at DESC"
    return [_plan_row(p) for p in D.rows(con, sql, (company["id"],))]


def save_plan(con, user, company, data, plan_id=None, ip=None):
    """A proposed ownership structure. Stored with the server's own calculation; it never touches the ledger."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    name = S.clean_text(data.get("name") or "Proposed ownership", "name", e, max_len=120)
    notes = S.clean_text(data.get("notes"), "notes", e, max_len=1000, multiline=True)
    calc = calculate(con, company, {**data, "stage": "planning"})
    blocking = {k: v for k, v in calc["errors"].items() if k != "total_percent"}   # a plan may leave some ownership open
    e.update(blocking)
    if e:
        raise S.ValidationError(e)
    keep = {"mode": calc["mode"], "total_shares": calc["total_shares"], "requested_total": calc["requested_total"], "face_value": calc["face_value"],
            "nominal_capital": calc["nominal_capital"], "unallocated_percent": calc["unallocated_percent"],
            "rows": [{k: r[k] for k in ("name", "type", "category", "shares", "percent", "percent_exact", "investment")} for r in calc["rows"]]}
    now = D.now()
    with D.transaction(con):
        if plan_id:
            p = D.row(con, "SELECT * FROM share_plans WHERE id = ? AND company_id = ?", (plan_id, company["id"]))
            if not p:
                from .store import NotFound
                raise NotFound()
            if p["status"] != "proposed":
                raise S.ValidationError({"plan": "This structure has been converted or discarded and can't be changed."})
            con.execute("UPDATE share_plans SET name = ?, notes = ?, data_json = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                        (name, notes, json.dumps(keep), user["id"], now, plan_id))
        else:
            plan_id = D.new_id()
            con.execute("INSERT INTO share_plans(id, company_id, name, status, data_json, notes, created_by, created_at, updated_by, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)", (plan_id, company["id"], name, "proposed", json.dumps(keep), notes, user["id"], now, user["id"], now))
        D.audit(con, user["id"], company["id"], "share_plan.saved", "share_plan", plan_id, {"name": name, "shareholders": len(keep["rows"])}, ip)
    return {**_plan_row(D.row(con, "SELECT * FROM share_plans WHERE id = ?", (plan_id,))), "warnings": calc["warnings"],
            "unallocated_percent": calc["unallocated_percent"]}


def discard_plan(con, user, company, plan_id, ip=None):
    AC.require(con, user, company, "governance.manage")
    with D.transaction(con):
        p = D.row(con, "SELECT * FROM share_plans WHERE id = ? AND company_id = ?", (plan_id, company["id"]))
        if not p:
            from .store import NotFound
            raise NotFound()
        if p["status"] != "proposed":
            raise S.ValidationError({"plan": "Only an open proposal can be discarded."})
        con.execute("UPDATE share_plans SET status = 'discarded', updated_by = ?, updated_at = ? WHERE id = ?", (user["id"], D.now(), plan_id))
        D.audit(con, user["id"], company["id"], "share_plan.discarded", "share_plan", plan_id, None, ip)
    return {"ok": True}


# ---------------------------------------------------------------- Excel cap table reading (no AI)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
H_NAME = re.compile(r"\b(name|shareholder|member|subscriber|holder|investor)s?\b", re.I)
H_SHARES = re.compile(r"(no\.?\s*of\s*shares|number\s*of\s*shares|shares\s*held|\bshares\b|quantity|\bholding\b(?!\s*%))", re.I)
H_PCT = re.compile(r"(%|percent|ownership|stake)", re.I)
H_CLASS = re.compile(r"\bclass\b", re.I)
H_TYPE = re.compile(r"\b(type|category)\b", re.I)
H_FACE = re.compile(r"face\s*value|nominal\s*value|par\s*value", re.I)
TOTAL_RE = re.compile(r"^\s*(grand\s*)?total\b", re.I)
MAX_XML = 20 * 1024 * 1024


def _xml(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_XML:
        raise ValueError("too large")
    raw = z.read(name)
    if b"<!DOCTYPE" in raw[:2048] or b"<!ENTITY" in raw:
        raise ValueError("unsupported")
    return ET.fromstring(raw)


def _col(ref):
    m = re.match(r"([A-Z]+)(\d+)", ref or "")
    if not m:
        return None, None
    n = 0
    for ch in m.group(1):
        n = n * 26 + ord(ch) - 64
    return n, int(m.group(2))


def _letter(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet(data):
    """First worksheet of an .xlsx as {(row, col): text}, plus the sheet name."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in _xml(z, "xl/sharedStrings.xml").findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = _xml(z, "xl/workbook.xml")
        first = wb.find("m:sheets/m:sheet", NS)
        if first is None:
            raise ValueError("no sheet")
        rid = first.get(f"{{{NS['r']}}}id")
        target = "worksheets/sheet1.xml"
        if "xl/_rels/workbook.xml.rels" in names:
            for rel in _xml(z, "xl/_rels/workbook.xml.rels").findall("pr:Relationship", NS):
                if rel.get("Id") == rid:
                    target = rel.get("Target").lstrip("/").removeprefix("xl/")
        path = "xl/" + target
        if path not in names:
            raise ValueError("no sheet")
        cells = {}
        for c in _xml(z, path).iter(f"{{{NS['m']}}}c"):
            col, row = _col(c.get("r"))
            if not col or row > 500 or col > 40:
                continue
            t, v = c.get("t"), c.find("m:v", NS)
            if t == "s" and v is not None and v.text and v.text.isdigit() and int(v.text) < len(shared):
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
            else:
                val = v.text if v is not None else None
            if val is not None and str(val).strip() != "":
                cells[(row, col)] = str(val).strip()
        return cells, first.get("name") or "Sheet1"


def _num(s):
    if s is None:
        return None
    t = str(s).replace(",", "").replace("₹", "").replace("%", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


def read_table(con, db_path, user, company, doc_id):
    """Reads an uploaded Excel cap table into draft rows for the wizard. Every value has its cell reference; rows the
    reader is unsure about carry the reasons. Nothing is saved."""
    e, data = EV.read(con, db_path, company, doc_id)
    out = {"document": {"id": e["id"], "name": e["file_name"], "type": e["file_type"]}, "rows": [], "readable": False}
    if e["file_type"] != "xlsx":
        out["message"] = ("This file can't be read automatically. It is kept with your company documents: open it next to the table "
                          "and type the figures in. Only Excel cap tables (.xlsx) are read.")
        return out
    try:
        cells, sheet = _sheet(data)
    except (zipfile.BadZipFile, KeyError, ValueError, ET.ParseError):
        out["message"] = "This Excel file could not be read. Check it opens in Excel, or type the figures in instead."
        return out
    head = None
    for r in range(1, 31):
        row = {c: v for (rr, c), v in cells.items() if rr == r}
        name_c = next((c for c, v in sorted(row.items()) if H_NAME.search(v) and not H_SHARES.search(v)), None)
        sh_c = next((c for c, v in sorted(row.items()) if H_SHARES.search(v) and not H_PCT.search(v) and c != name_c), None)
        if name_c and sh_c:
            head = (r, name_c, sh_c, next((c for c, v in sorted(row.items()) if H_PCT.search(v) and c not in (name_c, sh_c)), None),
                    next((c for c, v in sorted(row.items()) if H_CLASS.search(v)), None),
                    next((c for c, v in sorted(row.items()) if H_TYPE.search(v) and c not in (name_c, sh_c)), None))
            break
    out["sheet"] = sheet
    face = None
    for (r, c), v in cells.items():
        if H_FACE.search(v):
            n = _num(cells.get((r, c + 1))) if (r, c + 1) in cells else _num(cells.get((r + 1, c)))
            if n and n > 0:
                face = {"value": n, "cell": f"{_letter(c + 1)}{r}" if (r, c + 1) in cells else f"{_letter(c)}{r + 1}"}
                break
    out["face_value"] = face
    if not head:
        out["message"] = ("No table with a name column and a shares column was found in the first sheet. Add headings such as "
                          "\"Shareholder\" and \"Number of shares\", or type the figures in.")
        return out
    hr, nc, sc, pc, cc, tc = head
    out["header"] = {"row": hr, "name": f"{_letter(nc)}{hr}", "shares": f"{_letter(sc)}{hr}", "percent": f"{_letter(pc)}{hr}" if pc else None}
    rows, blank, total_row = [], 0, None
    for r in range(hr + 1, 501):
        nm, sv = cells.get((r, nc)), cells.get((r, sc))
        if not nm and not sv:
            blank += 1
            if blank >= 3:
                break
            continue
        blank = 0
        if nm and TOTAL_RE.match(nm):
            total_row = {"row": r, "shares": _num(sv), "cell": f"{_letter(sc)}{r}"}
            break
        issues = []
        n = _num(sv)
        shares = None
        if n is None:
            issues.append("Share count missing or not a number")
        elif n <= 0:
            issues.append("Share count is zero or negative")
        elif n != int(n):
            issues.append("Share count is not a whole number")
            shares = int(n)
        else:
            shares = int(n)
        if not nm:
            issues.append("Name missing")
        p = _num(cells.get((r, pc))) if pc else None
        cls = cells.get((r, cc)) if cc else None
        if cls and not re.search(r"equity|ordinary", cls, re.I):
            issues.append(f"Share class is \"{cls}\": only equity shares are set up here")
        typ = "individual"
        if tc and cells.get((r, tc)) and re.search(r"corp|company|ltd|llp|fund|trust|entity", cells[(r, tc)], re.I):
            typ = "company"
        elif nm and re.search(r"\b(ltd|limited|llp|pvt|private|inc|fund|trust|ventures|capital)\b", nm, re.I):
            typ = "company"
        rows.append({"name": (nm or "")[:150], "shares": shares, "percent_in_file": p, "type": typ, "share_class": cls,
                     "source": {"name": f"{_letter(nc)}{r}", "shares": f"{_letter(sc)}{r}", "percent": f"{_letter(pc)}{r}" if pc else None},
                     "issues": issues})
    total = sum(r["shares"] or 0 for r in rows)
    complete = all(r["shares"] is not None for r in rows)   # percentages can only be checked against a complete table
    for r in rows:
        if complete and r["percent_in_file"] is not None and r["shares"] and total:
            p = r["percent_in_file"] * (100 if r["percent_in_file"] <= 1 and all((x["percent_in_file"] or 0) <= 1 for x in rows) else 1)
            if abs(p - 100 * r["shares"] / total) > 0.05:
                r["issues"].append(f"The file says {p:g}%, but {r['shares']:,} of {total:,} shares is {100 * r['shares'] / total:.2f}%")
    if total_row and total_row["shares"] is not None and total and abs(total_row["shares"] - total) > 0.5:
        out["total_mismatch"] = f"The total in {total_row['cell']} is {total_row['shares']:,.0f}, but the rows add up to {total:,}."
    out.update(rows=rows, readable=True, total_shares=total, uncertain=sum(1 for r in rows if r["issues"]),
               message=None if rows else "The table has headings but no shareholder rows under them.")
    return out


# ---------------------------------------------------------------- dry-run preview for guided transactions
class _Rollback(Exception):
    pass


def preview(con, kb, user, company, data):
    """What a transaction would change, before it is recorded: validated and applied by the real ledger code inside a
    database transaction that is always rolled back. Returns the before/after cap table, warnings and problems."""
    AC.require(con, user, company, "governance.manage")
    ttype = data.get("transaction_type")
    if ttype not in ("allotment", "transfer", "correction"):
        raise S.ValidationError({"transaction_type": "A preview is available for allotments, transfers and adjustments."})
    out = {}
    try:
        with D.transaction(con):
            r = SH.record(con, kb, user, company, {**data, "status": "proposed", "request_id": None}, None)
            out = SH.preview_effect(con, company["id"], r["id"])
            out["warnings"] = r.get("warnings") or []
            raise _Rollback()
    except _Rollback:
        pass
    return out
