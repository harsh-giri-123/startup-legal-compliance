"""Shareholding ledger (Phase 4, Part 3).

Holdings are never edited directly. They are derived from *effective* share transactions:
  opening_balance (holder +), allotment (allottee +), transfer (transferor -, transferee +), correction (increase / decrease).
A proposed or approved transaction changes nothing. company_shareholders keeps the contact details of each holder; once a
ledger exists its number_of_shares / shareholding_percentage columns are a cache recomputed from the ledger, so the Phase 2
applicability engine keeps reading the same columns, unchanged.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import access as AC
from . import assessment as A
from . import corporate_events as CE
from . import db as D
from . import governance_rules as GR
from . import security as S
from . import store as ST
from . import tasks as T

TX_TYPE = {"opening_balance": "Opening shareholding", "allotment": "Allotment", "transfer": "Transfer", "correction": "Correction"}
TX_STATUS = {"proposed": "Proposed", "approved": "Approved internally", "effective": "Effective", "withdrawn": "Withdrawn"}
HOLDER_CATEGORIES = {"founder": "Founder", "investor": "Investor", "employee": "Employee / ESOP", "other": "Other"}
SIGN = {"holder": 1, "allottee": 1, "transferee": 1, "increase": 1, "transferor": -1, "decrease": -1}
CONSIDERATION = {"cash": "Cash", "other_than_cash": "Other than cash", "none": "No consideration (e.g. bonus)"}
SHARE_EVENT_CODES = {"ALLOTMENT_PRIVATE_PLACEMENT", "ALLOTMENT_RIGHTS", "ESOP_SCHEME_OR_EXERCISE", "SHARE_TRANSFER", "AUTHORISED_CAPITAL_INCREASE"}
EVENT_OF = {"opening_balance": "opening_balance_recorded", "allotment": "shares_allotted", "transfer": "shares_transferred",
            "correction": "shareholding_corrected"}


def _today():
    return dt.date.today()


# ---------------------------------------------------------------- classes
def default_class(con, company_id, create=True):
    c = D.row(con, "SELECT * FROM share_classes WHERE company_id = ? ORDER BY is_default DESC, created_at LIMIT 1", (company_id,))
    if c or not create:
        return c
    cid = D.new_id()
    con.execute("INSERT INTO share_classes(id, company_id, class_name, class_type, face_value, is_default, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)", (cid, company_id, "Equity shares", "equity", None, 1, D.now(), D.now()))
    return D.row(con, "SELECT * FROM share_classes WHERE id = ?", (cid,))


def classes(con, company_id):
    return D.rows(con, "SELECT * FROM share_classes WHERE company_id = ? ORDER BY is_default DESC, class_name", (company_id,))


def save_class(con, user, company, data, class_id=None, ip=None):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = {"class_name": S.clean_text(data.get("class_name"), "class_name", e, required=True, max_len=80),
         "class_type": S.clean_enum(data.get("class_type") or "equity", "class_type", e, ["equity", "preference"]),
         "face_value": S.clean_float(data.get("face_value"), "face_value", e, min_v=0.0001, max_v=10 ** 9),
         "voting_rights": S.clean_text(data.get("voting_rights"), "voting_rights", e, max_len=300),
         "dividend_rights": S.clean_text(data.get("dividend_rights"), "dividend_rights", e, max_len=300),
         "other_terms": S.clean_text(data.get("other_terms"), "other_terms", e, max_len=1000, multiline=True)}
    dup = D.row(con, "SELECT id FROM share_classes WHERE company_id = ? AND class_name = ?", (company["id"], f["class_name"]))
    if dup and dup["id"] != class_id:
        e["class_name"] = "A class with this name already exists."
    if class_id:
        old = D.row(con, "SELECT * FROM share_classes WHERE id = ? AND company_id = ?", (class_id, company["id"]))
        if not old:
            raise ST.NotFound()
        used = D.row(con, "SELECT 1 FROM share_transactions WHERE share_class_id = ? AND status = 'effective'", (class_id,))
        if used and old["face_value"] is not None and f["face_value"] != old["face_value"]:
            e["face_value"] = "Shares of this class have been issued, so the face value can't be changed here."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        if class_id:
            con.execute(f"UPDATE share_classes SET {', '.join(k + ' = ?' for k in f)}, updated_at = ? WHERE id = ?", (*f.values(), D.now(), class_id))
        else:
            class_id = D.new_id()
            first = not D.row(con, "SELECT 1 FROM share_classes WHERE company_id = ?", (company["id"],))
            con.execute(f"INSERT INTO share_classes(id, company_id, is_default, created_at, updated_at, {', '.join(f)}) VALUES (?,?,?,?,?,{','.join('?' * len(f))})",
                        (class_id, company["id"], 1 if first else 0, D.now(), D.now(), *f.values()))
        D.audit(con, user["id"], company["id"], "share_class.saved", "share_class", class_id, {"name": f["class_name"]}, ip)
    return class_id


# ---------------------------------------------------------------- ledger maths
def has_ledger(con, company_id):
    return bool(D.row(con, "SELECT 1 FROM share_transactions WHERE company_id = ? AND status = 'effective' LIMIT 1", (company_id,)))


def _effective_parties(con, company_id, as_of=None, extra_tx=None):
    sql = ("SELECT t.id AS tx, t.transaction_date AS date, t.created_at, t.share_class_id AS cls, p.shareholder_id AS holder, p.party_role AS role, "
           "p.quantity AS qty FROM share_transactions t JOIN share_transaction_parties p ON p.transaction_id = t.id "
           "WHERE t.company_id = ? AND (t.status = 'effective' OR t.id = ?)")
    args = [company_id, extra_tx or ""]
    if as_of:
        sql += " AND t.transaction_date <= ?"
        args.append(as_of)
    return D.rows(con, sql + " ORDER BY t.transaction_date, t.effective_at, t.created_at", args)


def holdings(con, company_id, as_of=None):
    """{(shareholder_id, class_id): quantity} from effective transactions (as of a date if given)."""
    h = defaultdict(int)
    for p in _effective_parties(con, company_id, as_of):
        h[(p["holder"], p["cls"])] += SIGN[p["role"]] * p["qty"]
    return {k: v for k, v in h.items() if v}


def _check_never_negative(con, company_id, tx_id):
    """Applying tx_id (with all effective transactions, in date order) must never leave any holder with a negative balance."""
    bal = defaultdict(int)
    by_date = defaultdict(list)
    for p in _effective_parties(con, company_id, extra_tx=tx_id):
        by_date[p["date"]].append(p)
    for date in sorted(by_date):
        for p in by_date[date]:            # increases first within a day so same-day allot-then-transfer works
            if SIGN[p["role"]] > 0:
                bal[(p["holder"], p["cls"])] += p["qty"]
        for p in by_date[date]:
            if SIGN[p["role"]] < 0:
                bal[(p["holder"], p["cls"])] -= p["qty"]
                if bal[(p["holder"], p["cls"])] < 0:
                    return p["holder"], date
    return None


def recompute_cache(con, company_id):
    """Writes ledger totals into company_shareholders (the columns the Phase 2 engine reads)."""
    if not has_ledger(con, company_id):
        return
    h = defaultdict(int)
    for (sid, _), q in holdings(con, company_id).items():
        h[sid] += q
    total = sum(h.values())
    for s in D.rows(con, "SELECT id, number_of_shares, shareholding_percentage, status FROM company_shareholders WHERE company_id = ? AND status = 'active'",
                    (company_id,)):
        q = h.get(s["id"], 0)
        pct = round(100.0 * q / total, 4) if total else 0
        if s["number_of_shares"] != q or s["shareholding_percentage"] != pct:
            con.execute("UPDATE company_shareholders SET number_of_shares = ?, shareholding_percentage = ?, updated_at = ? WHERE id = ?",
                        (q, pct, D.now(), s["id"]))


def _snapshot(con, company_id, date, tx_id):
    names = {s["id"]: s["shareholder_name"] for s in D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (company_id,))}
    cls = {c["id"]: c["class_name"] for c in classes(con, company_id)}
    h = holdings(con, company_id, as_of=date)
    total = sum(h.values())
    own = [{"shareholder_id": sid, "name": names.get(sid), "class": cls.get(c), "shares": q, "percentage": round(100.0 * q / total, 2) if total else 0}
           for (sid, c), q in sorted(h.items(), key=lambda x: -x[1])]
    con.execute("INSERT INTO shareholding_snapshots(id, company_id, effective_date, transaction_id, total_shares, ownership_json, created_at) "
                "VALUES (?,?,?,?,?,?,?)", (D.new_id(), company_id, date, tx_id, total, D.jdump(own), D.now()))


# ---------------------------------------------------------------- read models
def related_tasks(con, kb, user, company, codes, extra_keys=()):
    """Open compliance tasks for obligations whose decision trees read any of these event codes (from the KB, not hardcoded)."""
    keys = {oid for oid, d in kb.deps.items() if set(d.get("events") or []) & set(codes)} | set(extra_keys)
    return [r for r in T.list_tasks(con, kb, user, company) if r["key"] in keys and r["status"] in T.OPEN]


def _holder_row(s):
    return {"id": s["id"], "name": s["shareholder_name"], "type": s["shareholder_type"], "category": s["holder_category"],
            "category_label": HOLDER_CATEGORIES.get(s["holder_category"], "Not set"), "email": s["email"], "phone": s["phone"],
            "address": s["address"], "sample": bool(s["is_sample_party"])}


def _tx_rows(con, company_id, where="", args=()):
    names = {s["id"]: s["shareholder_name"] for s in D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (company_id,))}
    cls = {c["id"]: c for c in classes(con, company_id)}
    txs = D.rows(con, f"SELECT * FROM share_transactions WHERE company_id = ? {where} ORDER BY transaction_date DESC, created_at DESC", (company_id, *args))
    parties = defaultdict(list)
    if txs:
        for p in D.rows(con, f"SELECT * FROM share_transaction_parties WHERE transaction_id IN ({','.join('?' * len(txs))})", [t["id"] for t in txs]):
            parties[p["transaction_id"]].append({"shareholder_id": p["shareholder_id"], "name": names.get(p["shareholder_id"]), "role": p["party_role"],
                                                 "quantity": p["quantity"], "certificate_reference": p["certificate_reference"]})
    out = []
    for t in txs:
        ps = parties[t["id"]]
        qty = sum(p["quantity"] for p in ps if SIGN[p["role"]] > 0)
        c = cls.get(t["share_class_id"]) or {}
        out.append({"id": t["id"], "type": t["transaction_type"], "type_label": TX_TYPE[t["transaction_type"]], "date": t["transaction_date"],
                    "status": t["status"], "status_label": TX_STATUS[t["status"]], "class": c.get("class_name"), "class_id": t["share_class_id"],
                    "face_value": c.get("face_value"), "quantity": qty, "parties": ps,
                    "issue_method": t["issue_method"], "issue_method_label": GR.ISSUE_METHODS.get(t["issue_method"]) if t["issue_method"] else None,
                    "issue_price": t["issue_price"],
                    "premium": (t["issue_price"] - c["face_value"]) if t["issue_price"] is not None and c.get("face_value") else None,
                    "consideration_type": t["consideration_type"], "consideration_label": CONSIDERATION.get(t["consideration_type"]),
                    "consideration_amount": t["consideration_amount"], "application_money_received_on": t["application_money_received_on"],
                    "instrument_executed_on": t["instrument_executed_on"], "instrument_received_on": t["instrument_received_on"],
                    "approval_details": t["approval_details"], "resolution_id": t["resolution_id"], "reference": t["reference"], "notes": t["notes"],
                    "sample": bool(t["is_sample"]), "effective_at": t["effective_at"],
                    "summary": _summary(t["transaction_type"], ps, qty)})
    return out


def _summary(ttype, ps, qty):
    if ttype == "transfer":
        frm = [p["name"] for p in ps if p["role"] == "transferor"]
        to = [p["name"] for p in ps if p["role"] == "transferee"]
        return f"{qty:,} shares from {', '.join(frm)} to {', '.join(to)}"
    if ttype == "correction":
        return ", ".join(f"{p['name']} {'+' if SIGN[p['role']] > 0 else '−'}{p['quantity']:,}" for p in ps)
    return f"{qty:,} shares to {', '.join(p['name'] for p in ps)}"


def register(con, company_id, as_of=None):
    """Current (or as-of) register: one row per holder with shares, plus totals."""
    holders = {s["id"]: s for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status != 'removed'", (company_id,))}
    cls = {c["id"]: c for c in classes(con, company_id)}
    h = holdings(con, company_id, as_of)
    total = sum(h.values())
    per = defaultdict(lambda: {"shares": 0, "by_class": {}})
    for (sid, c), q in h.items():
        per[sid]["shares"] += q
        per[sid]["by_class"][cls[c]["class_name"]] = q
    rows = []
    for sid, v in sorted(per.items(), key=lambda x: -x[1]["shares"]):
        s = holders.get(sid)
        if not s:
            continue
        rows.append({**_holder_row(s), "shares": v["shares"], "by_class": v["by_class"],
                     "percentage": round(100.0 * v["shares"] / total, 2) if total else 0})
    nominal = None
    if h and all(cls[c]["face_value"] for (_, c) in h):
        nominal = sum(q * cls[c]["face_value"] for (_, c), q in h.items())
    cat = defaultdict(int)
    for r in rows:
        cat[r["category"] or "other"] += r["shares"]
    return {"rows": rows, "total_shares": total, "nominal_value": nominal,
            "by_category": {k: {"label": HOLDER_CATEGORIES.get(k, k), "shares": v, "percentage": round(100.0 * v / total, 2) if total else 0}
                            for k, v in cat.items()}}


def dashboard(con, kb, user, company):
    cid = company["id"]
    ledger = has_ledger(con, cid)
    reg = register(con, cid)
    contacts = [_holder_row(s) for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active' ORDER BY shareholder_name", (cid,))]
    legacy = None
    if not ledger:
        _, _, sh, _ = A.load_company_bundle(con, cid)
        legacy = {"ownership": ST.ownership_summary(sh),
                  "rows": [{"id": s["id"], "name": s["shareholder_name"], "shares": s["number_of_shares"], "percentage": s["shareholding_percentage"],
                            "acquired": s["date_of_acquisition"]} for s in sh if s["status"] == "active"],
                  "ready": bool(sh) and all((s["number_of_shares"] or 0) > 0 for s in sh if s["status"] == "active")}
    txs = _tx_rows(con, cid)
    pending = [t for t in txs if t["status"] in ("proposed", "approved")]
    tasks = related_tasks(con, kb, user, company, SHARE_EVENT_CODES)
    auth = company["authorised_share_capital"]
    return {"ledger": ledger, "register": reg, "contacts": contacts, "legacy": legacy,
            "classes": [{"id": c["id"], "name": c["class_name"], "type": c["class_type"], "face_value": c["face_value"], "voting_rights": c["voting_rights"],
                         "dividend_rights": c["dividend_rights"], "other_terms": c["other_terms"], "default": bool(c["is_default"])} for c in classes(con, cid)],
            "capital": {"authorised": auth, "paid_up": company["paid_up_share_capital"], "issued_nominal": reg["nominal_value"],
                        "headroom": (auth - reg["nominal_value"]) if auth is not None and reg["nominal_value"] is not None else None},
            "recent": [t for t in txs if t["status"] == "effective"][:5], "pending": pending, "transactions": txs, "tasks": tasks,
            "can_manage": AC.can(con, user, company, "governance.manage"), "options": options()}


def options():
    return {"types": TX_TYPE, "statuses": TX_STATUS, "holder_categories": HOLDER_CATEGORIES, "holder_types": ST.SH_TYPES,
            "issue_methods": GR.ISSUE_METHODS, "consideration": CONSIDERATION}


def history(con, company_id):
    snaps = D.rows(con, "SELECT * FROM shareholding_snapshots WHERE company_id = ? ORDER BY effective_date, created_at", (company_id,))
    txs = {t["id"]: t for t in _tx_rows(con, company_id)}
    return [{"date": s["effective_date"], "total_shares": s["total_shares"], "ownership": D.jload(s["ownership_json"]),
             "change": (txs.get(s["transaction_id"]) or {}).get("summary"), "type": (txs.get(s["transaction_id"]) or {}).get("type_label")}
            for s in snaps]


def holder_detail(con, company, sid):
    s = D.row(con, "SELECT * FROM company_shareholders WHERE id = ? AND company_id = ? AND status != 'removed'", (sid, company["id"]))
    if not s:
        raise ST.NotFound()
    txs = [t for t in _tx_rows(con, company["id"]) if any(p["shareholder_id"] == sid for p in t["parties"])]
    from . import documents as DOC
    return {"holder": _holder_row(s), "shares": sum(q for (h, _), q in holdings(con, company["id"]).items() if h == sid),
            "transactions": txs, "documents": DOC.for_records(con, company, [("shareholder", sid)] + [("share_transaction", t["id"]) for t in txs])}


# ---------------------------------------------------------------- shareholders (contact records)
def _contact_fields(data, e, partial=False):
    f = {}
    if not partial or "shareholder_name" in data:
        f["shareholder_name"] = S.clean_text(data.get("shareholder_name"), "shareholder_name", e, required=True, max_len=150)
    if not partial or "shareholder_type" in data:
        f["shareholder_type"] = S.clean_enum(data.get("shareholder_type") or "individual", "shareholder_type", e, ST.SH_TYPES)
    for k, n, pat, msg in (("email", 254, S.EMAIL_RE, "Enter a valid email address."), ("phone", 20, r"^[0-9+()\- ]{6,20}$", "Enter a valid phone number.")):
        if not partial or k in data:
            f[k] = S.clean_text(data.get(k), k, e, max_len=n, pattern=pat, pattern_msg=msg)
    if not partial or "address" in data:
        f["address"] = S.clean_text(data.get("address"), "address", e, max_len=500, multiline=True)
    if not partial or "holder_category" in data:
        f["holder_category"] = S.clean_enum(data.get("holder_category"), "holder_category", e, list(HOLDER_CATEGORIES))
    return f


def add_holder(con, user, company, data, ip=None, sample=False):
    """A new shareholder record without shares: shares come only from transactions."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = _contact_fields(data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        sid = ST._insert(con, "company_shareholders", {**f, "company_id": company["id"], "status": "active", "number_of_shares": 0,
                                                       "shareholding_percentage": 0, "is_sample_party": 1 if sample else 0})
        D.audit(con, user["id"], company["id"], "shareholder.added", "shareholder", sid, {"name": f["shareholder_name"]}, ip)
    return sid


def update_holder(con, user, company, sid, data, ip=None):
    """Contact details only. Shareholding history is unaffected (transactions point at the holder record)."""
    AC.require(con, user, company, "governance.manage")
    old = D.row(con, "SELECT * FROM company_shareholders WHERE id = ? AND company_id = ? AND status != 'removed'", (sid, company["id"]))
    if not old:
        raise ST.NotFound()
    e = {}
    f = _contact_fields(data, e, partial=True)
    if e:
        raise S.ValidationError(e)
    changed = {k: v for k, v in f.items() if old[k] != v}
    if changed:
        with D.transaction(con):
            con.execute(f"UPDATE company_shareholders SET {', '.join(k + ' = ?' for k in changed)}, updated_at = ? WHERE id = ?", (*changed.values(), D.now(), sid))
            D.audit(con, user["id"], company["id"], "shareholder.contact_updated", "shareholder", sid, {"fields": sorted(changed)}, ip)
    return holder_detail(con, company, sid)


def guard_profile_edit(con, company_id, data, sid=None):
    """Phase 2 profile hook: once a ledger exists, share counts and percentages change only through transactions."""
    if not has_ledger(con, company_id):
        return
    old = D.row(con, "SELECT number_of_shares, shareholding_percentage FROM company_shareholders WHERE id = ?", (sid,)) if sid else None
    for k in ("number_of_shares", "shareholding_percentage"):
        v = data.get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        cur = (old or {}).get(k) or 0
        if abs(v - cur) > 0.005:
            raise S.ValidationError({k: "Your share register is now kept as a ledger. Record an allotment, transfer or correction on the Shareholders page to change holdings."})


# ---------------------------------------------------------------- transactions
def _parties(con, company, data, ttype, e):
    holders = {s["id"] for s in D.rows(con, "SELECT id FROM company_shareholders WHERE company_id = ? AND status = 'active'", (company["id"],))}
    allowed = {"opening_balance": {"holder"}, "allotment": {"allottee"}, "transfer": {"transferor", "transferee"},
               "correction": {"increase", "decrease"}}[ttype]
    out = []
    raw = data.get("parties") if isinstance(data.get("parties"), list) else []
    for i, p in enumerate(raw[:200]):
        if not isinstance(p, dict):
            continue
        pe = {}
        sid = p.get("shareholder_id")
        if sid not in holders:
            pe["shareholder_id"] = "Choose a shareholder."
        role = S.clean_enum(p.get("role"), "role", pe, sorted(allowed), required=True)
        qty = S.clean_int(p.get("quantity"), "quantity", pe, min_v=1, max_v=10 ** 12)
        if qty is None:
            pe["quantity"] = "Enter the number of shares."
        cert = S.clean_text(p.get("certificate_reference"), "certificate_reference", pe, max_len=60)
        for k, v in pe.items():
            e[f"parties[{i}].{k}"] = v
        out.append({"shareholder_id": sid, "role": role, "quantity": qty, "certificate_reference": cert})
    if not out:
        e["parties"] = "Add at least one shareholder."
    if ttype == "transfer" and not e:
        frm = [p for p in out if p["role"] == "transferor"]
        to = [p for p in out if p["role"] == "transferee"]
        if len(frm) != 1 or not to:
            e["parties"] = "A transfer has one transferor and at least one transferee."
        elif sum(p["quantity"] for p in to) != frm[0]["quantity"]:
            e["parties"] = "The shares received must equal the shares transferred."
        elif any(p["shareholder_id"] == frm[0]["shareholder_id"] for p in to):
            e["parties"] = "The transferor and transferee must be different."
    if not e and len({(p["shareholder_id"], p["role"]) for p in out}) != len(out):
        e["parties"] = "The same shareholder is listed twice."
    return out


def record(con, kb, user, company, data, ip=None, sample=False):
    """Records a share transaction. Allotments and transfers start as proposed (or approved) unless the user records one that
    has already taken effect. Opening balances and corrections take effect immediately and need a manager."""
    AC.require(con, user, company, "governance.manage")
    cid = company["id"]
    e = {}
    ttype = S.clean_enum(data.get("transaction_type"), "transaction_type", e, list(TX_TYPE), required=True)
    if e:
        raise S.ValidationError(e)
    status = S.clean_enum(data.get("status") or "proposed", "status", e, ["proposed", "approved", "effective"])
    if ttype in ("opening_balance", "correction"):
        status = "effective"
    future_ok = status != "effective"
    date = S.clean_date(data.get("transaction_date"), "transaction_date", e, required=True,
                        not_after=_today() + dt.timedelta(days=366) if future_ok else _today())
    if company["incorporation_date"] and date and date < company["incorporation_date"]:
        e["transaction_date"] = "Cannot be before the date of incorporation."
    cls_id = data.get("share_class_id")
    if cls_id:
        if not D.row(con, "SELECT 1 FROM share_classes WHERE id = ? AND company_id = ?", (cls_id, cid)):
            e["share_class_id"] = "Choose a share class."
    f = {"issue_method": None, "issue_price": None, "consideration_type": None, "consideration_amount": None,
         "application_money_received_on": None, "instrument_executed_on": None, "instrument_received_on": None}
    if ttype == "allotment":
        f["issue_method"] = S.clean_enum(data.get("issue_method"), "issue_method", e, list(GR.ISSUE_METHODS), required=True)
        f["issue_price"] = S.clean_float(data.get("issue_price"), "issue_price", e, min_v=0, max_v=10 ** 9)
        f["consideration_type"] = S.clean_enum(data.get("consideration_type"), "consideration_type", e, list(CONSIDERATION))
        f["consideration_amount"] = S.clean_float(data.get("consideration_amount"), "consideration_amount", e, min_v=0, max_v=10 ** 14)
        f["application_money_received_on"] = S.clean_date(data.get("application_money_received_on"), "application_money_received_on", e, not_after=_today())
    if ttype == "transfer":
        f["consideration_type"] = S.clean_enum(data.get("consideration_type"), "consideration_type", e, list(CONSIDERATION))
        f["consideration_amount"] = S.clean_float(data.get("consideration_amount"), "consideration_amount", e, min_v=0, max_v=10 ** 14)
        f["instrument_executed_on"] = S.clean_date(data.get("instrument_executed_on"), "instrument_executed_on", e, not_after=_today())
        f["instrument_received_on"] = S.clean_date(data.get("instrument_received_on"), "instrument_received_on", e, not_after=_today())
        if f["instrument_executed_on"] and f["instrument_received_on"] and f["instrument_received_on"] < f["instrument_executed_on"]:
            e["instrument_received_on"] = "Cannot be before the date the transfer deed was signed."
    approval = S.clean_text(data.get("approval_details"), "approval_details", e, max_len=500, multiline=True)
    ref = S.clean_text(data.get("reference"), "reference", e, max_len=80)
    notes = S.clean_text(data.get("notes"), "notes", e, max_len=1000, multiline=True, required=ttype == "correction")
    if ttype == "correction" and not notes:
        e["notes"] = "Explain why the register is being corrected."
    rid = data.get("resolution_id") or None
    if rid and not D.row(con, "SELECT 1 FROM resolutions WHERE id = ? AND company_id = ?", (rid, cid)):
        e["resolution_id"] = "Choose a resolution of this company."
    parties = _parties(con, company, data, ttype, e)
    ledger = has_ledger(con, cid)
    if ttype == "opening_balance":
        if D.row(con, "SELECT 1 FROM share_transactions WHERE company_id = ? AND status != 'withdrawn'", (cid,)):
            e["transaction_type"] = "The opening shareholding has already been recorded. Use a correction instead."
    elif ttype == "correction":
        if not ledger:
            e["transaction_type"] = "There is no share register to correct yet."
    elif not ledger:
        legacy = D.row(con, "SELECT 1 FROM company_shareholders WHERE company_id = ? AND status = 'active' AND number_of_shares > 0", (cid,))
        if legacy:
            e["transaction_type"] = "Confirm the opening shareholding first, so the register starts from your current figures."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        cls_id = cls_id or default_class(con, cid)["id"]
        tx = D.new_id()
        con.execute("INSERT INTO share_transactions(id, company_id, transaction_type, transaction_date, share_class_id, status, issue_method, issue_price, "
                    "consideration_type, consideration_amount, application_money_received_on, instrument_executed_on, instrument_received_on, "
                    "approval_details, resolution_id, reference, notes, is_sample, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tx, cid, ttype, date, cls_id, "proposed" if status == "effective" else status, f["issue_method"], f["issue_price"],
                     f["consideration_type"], f["consideration_amount"], f["application_money_received_on"], f["instrument_executed_on"],
                     f["instrument_received_on"], approval, rid, ref, notes, 1 if sample else 0, user["id"] if user else None, D.now(), D.now()))
        for p in parties:
            con.execute("INSERT INTO share_transaction_parties(id, transaction_id, shareholder_id, party_role, quantity, certificate_reference) "
                        "VALUES (?,?,?,?,?,?)", (D.new_id(), tx, p["shareholder_id"], p["role"], p["quantity"], p["certificate_reference"]))
        T.history(con, cid, None, user["id"] if user else None, "shares.recorded", None, status,
                  f"{TX_TYPE[ttype]} recorded ({TX_STATUS[status]})", {"transaction": tx})
        out = {"id": tx}
        if status == "effective":
            out["event"] = _make_effective(con, kb, user, company, tx, ip, sample=sample)
    return out


def _make_effective(con, kb, user, company, tx_id, ip=None, sample=False):
    cid = company["id"]
    t = D.row(con, "SELECT * FROM share_transactions WHERE id = ?", (tx_id,))
    if t["transaction_date"] > _today().isoformat():
        raise S.ValidationError({"transaction_date": "A transaction cannot take effect before its date."})
    neg = _check_never_negative(con, cid, tx_id)
    if neg:
        name = (D.row(con, "SELECT shareholder_name FROM company_shareholders WHERE id = ?", (neg[0],)) or {}).get("shareholder_name")
        raise S.ValidationError({"parties": f"{name} would hold fewer than zero shares on {neg[1]}. Check the number of shares and the date."})
    con.execute("UPDATE share_transactions SET status = 'effective', effective_at = ?, effective_by = ?, updated_at = ? WHERE id = ?",
                (D.now(), user["id"] if user else None, D.now(), tx_id))
    recompute_cache(con, cid)
    _snapshot(con, cid, t["transaction_date"], tx_id)
    row = _tx_rows(con, cid, "AND id = ?", (tx_id,))[0]
    return CE.process(con, kb, user, company, EVENT_OF[t["transaction_type"]], "share_transaction", tx_id, t["transaction_date"],
                      f"{row['type_label']}: {row['summary']}", payload={"quantity": row["quantity"], "class": row["class"]}, ip=ip, sample=sample)


def transition(con, kb, user, company, tx_id, action, data=None, ip=None):
    AC.require(con, user, company, "governance.manage")
    t = D.row(con, "SELECT * FROM share_transactions WHERE id = ? AND company_id = ?", (tx_id if isinstance(tx_id, str) else "", company["id"]))
    if not t:
        raise ST.NotFound()
    data = data or {}
    with D.transaction(con):
        if action == "approve":
            if t["status"] != "proposed":
                raise S.ValidationError({"status": "Only a proposed transaction can be approved."})
            e = {}
            approval = S.clean_text(data.get("approval_details"), "approval_details", e, max_len=500, multiline=True)
            rid = data.get("resolution_id") or None
            if rid and not D.row(con, "SELECT 1 FROM resolutions WHERE id = ? AND company_id = ?", (rid, company["id"])):
                e["resolution_id"] = "Choose a resolution of this company."
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE share_transactions SET status = 'approved', approval_details = COALESCE(?, approval_details), "
                        "resolution_id = COALESCE(?, resolution_id), updated_at = ? WHERE id = ?", (approval, rid, D.now(), tx_id))
            T.history(con, company["id"], None, user["id"], "shares.approved", "proposed", "approved", f"{TX_TYPE[t['transaction_type']]} approved internally",
                      {"transaction": tx_id})
        elif action == "effective":
            if t["status"] not in ("proposed", "approved"):
                raise S.ValidationError({"status": "This transaction is already effective or withdrawn."})
            e = {}
            if data.get("transaction_date"):
                d = S.clean_date(data.get("transaction_date"), "transaction_date", e, not_after=_today())
                if e:
                    raise S.ValidationError(e)
                con.execute("UPDATE share_transactions SET transaction_date = ? WHERE id = ?", (d, tx_id))
            _make_effective(con, kb, user, company, tx_id, ip)
        elif action == "withdraw":
            if t["status"] not in ("proposed", "approved"):
                raise S.ValidationError({"status": "An effective transaction cannot be withdrawn. Record a correction instead."})
            con.execute("UPDATE share_transactions SET status = 'withdrawn', updated_at = ? WHERE id = ?", (D.now(), tx_id))
            T.history(con, company["id"], None, user["id"], "shares.withdrawn", t["status"], "withdrawn", f"{TX_TYPE[t['transaction_type']]} withdrawn",
                      {"transaction": tx_id})
        else:
            raise S.ValidationError({"action": "Unknown action."})
        D.audit(con, user["id"], company["id"], f"share_transaction.{action}", "share_transaction", tx_id, None, ip)
    return _tx_rows(con, company["id"], "AND id = ?", (tx_id,))[0]


def confirm_opening(con, kb, user, company, data, ip=None):
    """Starts the ledger from the shareholding already in the company profile (an authorised opening balance)."""
    AC.require(con, user, company, "governance.manage")
    cid = company["id"]
    sh = D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active' AND COALESCE(number_of_shares, 0) > 0", (cid,))
    counts = data.get("shares") if isinstance(data.get("shares"), dict) else {}
    parties = [{"shareholder_id": s["id"], "role": "holder", "quantity": counts.get(s["id"], s["number_of_shares"])} for s in sh]
    for sid, q in counts.items():
        if sid not in {s["id"] for s in sh}:
            parties.append({"shareholder_id": sid, "role": "holder", "quantity": q})
    date = data.get("transaction_date") or company["incorporation_date"]
    return record(con, kb, user, company, {"transaction_type": "opening_balance", "transaction_date": date, "parties": parties,
                                           "share_class_id": data.get("share_class_id"),
                                           "notes": data.get("notes") or "Opening shareholding confirmed from the company profile"}, ip)


def remove_sample(con, company_id):
    """Used by sample-data removal: drops ledger rows of a sample company."""
    con.execute("DELETE FROM shareholding_snapshots WHERE company_id = ?", (company_id,))
    con.execute("DELETE FROM share_transaction_parties WHERE transaction_id IN (SELECT id FROM share_transactions WHERE company_id = ?)", (company_id,))
    con.execute("DELETE FROM share_transactions WHERE company_id = ?", (company_id,))
    con.execute("DELETE FROM share_classes WHERE company_id = ?", (company_id,))
