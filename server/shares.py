"""Shareholding transaction ledger and dynamic cap table (Phase 4 Part 3; share ledger v2).

The ledger is the only source of truth for who owns what:
  * Shareholder master  - company_shareholders (the Phase 2 table, reused). Identity and contact details only. Whether a
                          holder is active, has exited or holds no shares yet is *derived* from the ledger, never stored.
  * Share transactions  - share_transactions + share_transaction_parties. Every change of ownership is one transaction.
  * Cap table           - calculated from transactions that are legally effective (status effective, or reversed: a
                          reversed transaction still happened and is offset by its reversal entry). Draft, proposed,
                          approved, rejected and cancelled transactions change nothing.
  * Snapshots           - shareholding_snapshots, derived records written when a transaction takes effect (or on
                          request). Never edited; reconcile() compares them with the ledger.

Signs: holder / allottee / transferee / increase add shares; transferor / decrease remove them.
company_shareholders.number_of_shares / shareholding_percentage stay a cache recomputed from the ledger, so the Phase 2
applicability engine keeps reading the same columns, unchanged.

Services (spec Part 13) are groups of functions in this module:
  ShareholderService        add_holder, update_holder, holder_detail, holder status (derived)
  ShareTransactionService   record, update, transition (submit / approve / effective / reject / cancel / reverse), validation
  CapTableService           holdings, cap_table, register, class distribution, ownership as of a date
  OwnershipSnapshotService  _snapshot, snapshots, take_snapshot, periodic_snapshots, reconcile, compare, timeline
  CorporateEventIntegration _make_effective / _reverse -> corporate_events.process (reassessment + Phase 3 tasks)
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

TX_TYPE = {"initial_allotment": "Initial shareholding", "opening_balance": "Opening shareholding (existing records)",
           "allotment": "New share allotment", "transfer": "Share transfer", "correction": "Manual adjustment", "reversal": "Reversal",
           "buyback": "Share buyback", "cancellation": "Share cancellation"}
TX_HELP = {"initial_allotment": "The shares issued when the company was set up (subscribers to the Memorandum).",
           "opening_balance": "Starts the register from the shareholding already in your company profile.",
           "allotment": "The company issues new shares, for example to an investor. The total number of shares goes up.",
           "transfer": "An existing shareholder transfers shares to someone else. The total number of shares stays the same.",
           "correction": "Fixes a mistake in the register. Administrators only, with a reason, and it must be approved first.",
           "reversal": "Undoes an effective transaction that was recorded by mistake. The original stays in the history.",
           "buyback": "Not available yet: it needs a verified legal workflow before it can be recorded here.",
           "cancellation": "Not available yet: it needs a verified legal workflow before it can be recorded here."}
NOT_AVAILABLE = {"buyback", "cancellation"}                      # future-ready: refused until verified workflows exist
USER_TYPES = ["initial_allotment", "allotment", "transfer", "correction"]
TX_STATUS = {"draft": "Draft", "proposed": "Awaiting approval", "approved": "Approved – not yet effective", "effective": "Effective",
             "rejected": "Rejected", "withdrawn": "Cancelled", "reversed": "Reversed"}
STATUS_HELP = {"draft": "Saved, not submitted. Ownership is unchanged.",
               "proposed": "Submitted for approval. Ownership is unchanged.",
               "approved": "Approved internally (for example by the Board). Ownership changes only when it is recorded as legally effective.",
               "effective": "Legally effective: included in the cap table from its effective date.",
               "rejected": "Rejected. Kept in the history; ownership is unchanged.",
               "withdrawn": "Cancelled. Kept in the history; ownership is unchanged.",
               "reversed": "Took effect, then was reversed by a later entry. Both stay in the history."}
COUNTS = ("effective", "reversed")                               # statuses included in ledger maths
OPEN = ("draft", "proposed", "approved")
HOLDER_CATEGORIES = {"founder": "Founder", "investor": "Investor", "employee": "Employee / ESOP", "other": "Other"}
HOLDER_STATUS = {"active": "Active", "exited": "Exited", "no_shares": "No shares yet"}
SIGN = {"holder": 1, "allottee": 1, "transferee": 1, "increase": 1, "transferor": -1, "decrease": -1}
ROLES = {"opening_balance": {"holder"}, "initial_allotment": {"holder"}, "allotment": {"allottee"}, "transfer": {"transferor", "transferee"},
         "correction": {"increase", "decrease"}, "reversal": {"increase", "decrease"}}
ROLE_LABEL = {"holder": "Holder", "allottee": "Allottee", "transferor": "Transferor", "transferee": "Transferee", "increase": "Shares added",
              "decrease": "Shares removed"}
CONSIDERATION = {"cash": "Cash", "other_than_cash": "Other than cash", "none": "No consideration (e.g. bonus)"}
SHARE_EVENT_CODES = {"ALLOTMENT_PRIVATE_PLACEMENT", "ALLOTMENT_RIGHTS", "ESOP_SCHEME_OR_EXERCISE", "SHARE_TRANSFER", "AUTHORISED_CAPITAL_INCREASE"}
EVENT_OF = {"opening_balance": "opening_balance_recorded", "initial_allotment": "opening_balance_recorded", "allotment": "shares_allotted",
            "transfer": "shares_transferred", "correction": "shareholding_corrected", "reversal": "shares_reversed"}
ISSUES = ("opening_balance", "initial_allotment", "allotment")   # types that create shares
DENOMINATOR = {"all": "Percentages are of all issued shares of every class (shares held ÷ total issued shares × 100).",
               "class": "Percentages are of the issued shares of that class only."}


def _today():
    return dt.date.today()


def ref_of(n):
    return f"SH-{n:03d}" if n is not None else None


# ---------------------------------------------------------------- classes
def default_class(con, company_id, create=True):
    c = D.row(con, "SELECT * FROM share_classes WHERE company_id = ? ORDER BY is_default DESC, created_at LIMIT 1", (company_id,))
    if c or not create:
        return c
    cid = D.new_id()
    con.execute("INSERT INTO share_classes(id, company_id, class_name, class_type, face_value, is_default, class_code, currency, class_status, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cid, company_id, "Equity shares", "equity", None, 1, "EQ", "INR", "active", D.now(), D.now()))
    return D.row(con, "SELECT * FROM share_classes WHERE id = ?", (cid,))


def classes(con, company_id):
    return D.rows(con, "SELECT * FROM share_classes WHERE company_id = ? ORDER BY is_default DESC, class_name", (company_id,))


def _class_row(c, total=None):
    return {"id": c["id"], "name": c["class_name"], "code": c.get("class_code"), "type": c["class_type"], "face_value": c["face_value"],
            "currency": c.get("currency") or "INR", "voting_rights": c["voting_rights"], "dividend_rights": c["dividend_rights"],
            "liquidation_preference": c.get("liquidation_preference"), "other_terms": c["other_terms"], "default": bool(c["is_default"]),
            "status": c.get("class_status") or "active", "issued": total}


def save_class(con, user, company, data, class_id=None, ip=None):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = {"class_name": S.clean_text(data.get("class_name"), "class_name", e, required=True, max_len=80),
         "class_code": S.clean_text(data.get("class_code"), "class_code", e, max_len=12),
         "class_type": S.clean_enum(data.get("class_type") or "equity", "class_type", e, ["equity", "preference"]),
         "face_value": S.clean_float(data.get("face_value"), "face_value", e, min_v=0.0001, max_v=10 ** 9),
         "currency": S.clean_enum(data.get("currency") or "INR", "currency", e, ["INR"]),
         "voting_rights": S.clean_text(data.get("voting_rights"), "voting_rights", e, max_len=300),
         "dividend_rights": S.clean_text(data.get("dividend_rights"), "dividend_rights", e, max_len=300),
         "liquidation_preference": S.clean_text(data.get("liquidation_preference"), "liquidation_preference", e, max_len=300),
         "other_terms": S.clean_text(data.get("other_terms"), "other_terms", e, max_len=1000, multiline=True),
         "class_status": S.clean_enum(data.get("status") or "active", "status", e, ["active", "inactive"])}
    dup = D.row(con, "SELECT id FROM share_classes WHERE company_id = ? AND class_name = ?", (company["id"], f["class_name"]))
    if dup and dup["id"] != class_id:
        e["class_name"] = "A class with this name already exists."
    if class_id:
        old = D.row(con, "SELECT * FROM share_classes WHERE id = ? AND company_id = ?", (class_id if isinstance(class_id, str) else "", company["id"]))
        if not old:
            raise ST.NotFound()
        used = D.row(con, f"SELECT 1 FROM share_transactions WHERE share_class_id = ? AND status IN {COUNTS}", (class_id,))
        if used and old["face_value"] is not None and f["face_value"] != old["face_value"]:
            e["face_value"] = "Shares of this class have been issued, so the face value can't be changed here."
        if f["class_status"] == "inactive" and any(q for (_, c), q in holdings(con, company["id"]).items() if c == class_id):
            e["status"] = "Shares of this class are still held, so it can't be made inactive."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        if class_id:
            before = {k: old[k] for k in f}
            con.execute(f"UPDATE share_classes SET {', '.join(k + ' = ?' for k in f)}, updated_at = ? WHERE id = ?", (*f.values(), D.now(), class_id))
            detail = {"name": f["class_name"], "changed": {k: [before[k], v] for k, v in f.items() if before[k] != v}}
        else:
            class_id = D.new_id()
            first = not D.row(con, "SELECT 1 FROM share_classes WHERE company_id = ?", (company["id"],))
            con.execute(f"INSERT INTO share_classes(id, company_id, is_default, created_at, updated_at, {', '.join(f)}) VALUES (?,?,?,?,?,{','.join('?' * len(f))})",
                        (class_id, company["id"], 1 if first else 0, D.now(), D.now(), *f.values()))
            detail = {"name": f["class_name"], "created": True}
        D.audit(con, user["id"], company["id"], "share_class.saved", "share_class", class_id, detail, ip)
    return class_id


# ---------------------------------------------------------------- ledger maths (CapTableService)
def has_ledger(con, company_id):
    return bool(D.row(con, f"SELECT 1 FROM share_transactions WHERE company_id = ? AND status IN {COUNTS} LIMIT 1", (company_id,)))


def _effective_parties(con, company_id, as_of=None, extra_tx=None, extra_date=None):
    """Parties of every counting transaction (and optionally one more, treated as effective on extra_date), in date order."""
    sql = ("SELECT t.id AS tx, COALESCE(t.effective_date, t.transaction_date) AS date, t.created_at, t.share_class_id AS cls, "
           "p.shareholder_id AS holder, p.party_role AS role, p.quantity AS qty FROM share_transactions t "
           "JOIN share_transaction_parties p ON p.transaction_id = t.id "
           f"WHERE t.company_id = ? AND (t.status IN {COUNTS} OR t.id = ?)")
    rows = D.rows(con, sql + " ORDER BY date, t.effective_at, t.created_at", (company_id, extra_tx or ""))
    if extra_tx and extra_date:
        for r in rows:
            if r["tx"] == extra_tx:
                r["date"] = extra_date
    if as_of:
        rows = [r for r in rows if r["date"] <= as_of]
    return sorted(rows, key=lambda r: r["date"])


def holdings(con, company_id, as_of=None, extra_tx=None, extra_date=None):
    """{(shareholder_id, class_id): quantity} from effective transactions (as of a date if given)."""
    h = defaultdict(int)
    for p in _effective_parties(con, company_id, as_of, extra_tx, extra_date):
        h[(p["holder"], p["cls"])] += SIGN[p["role"]] * p["qty"]
    return {k: v for k, v in h.items() if v}


def _check_never_negative(con, company_id, tx_id=None, tx_date=None):
    """Applying all counting transactions (plus tx_id on tx_date), in date order, must never leave anyone below zero.
    Within a day increases are applied first, so a same-day allotment then transfer works."""
    bal = defaultdict(int)
    by_date = defaultdict(list)
    for p in _effective_parties(con, company_id, extra_tx=tx_id, extra_date=tx_date):
        by_date[p["date"]].append(p)
    for date in sorted(by_date):
        for p in by_date[date]:
            if SIGN[p["role"]] > 0:
                bal[(p["holder"], p["cls"])] += p["qty"]
        for p in by_date[date]:
            if SIGN[p["role"]] < 0:
                bal[(p["holder"], p["cls"])] -= p["qty"]
                if bal[(p["holder"], p["cls"])] < 0:
                    return p["holder"], date
    return None


def _pcts(values, total):
    """Percentages of total, each rounded half-up to 2 decimals from the exact share counts (16.666...% shows as 16.67%).
    Rounded figures are for display only and are never used in another calculation; the total row is always 100% of
    the exact total, so a column of rounded figures can differ from 100.00 by a few hundredths."""
    from decimal import ROUND_HALF_UP, Decimal
    if not total:
        return {k: 0.0 for k in values}
    return {k: float((Decimal(v) * 100 / Decimal(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) for k, v in values.items()}


def recompute_cache(con, company_id):
    """Writes ledger totals into company_shareholders (the columns the Phase 2 engine reads)."""
    if not has_ledger(con, company_id):
        return
    h = defaultdict(int)
    for (sid, _), q in holdings(con, company_id).items():
        h[sid] += q
    total = sum(h.values())
    for s in D.rows(con, "SELECT id, number_of_shares, shareholding_percentage FROM company_shareholders WHERE company_id = ? AND status = 'active'",
                    (company_id,)):
        q = h.get(s["id"], 0)
        pct = round(100.0 * q / total, 4) if total else 0
        if s["number_of_shares"] != q or s["shareholding_percentage"] != pct:
            con.execute("UPDATE company_shareholders SET number_of_shares = ?, shareholding_percentage = ?, updated_at = ? WHERE id = ?",
                        (q, pct, D.now(), s["id"]))


def _names(con, company_id):
    return {s["id"]: s["shareholder_name"] for s in D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (company_id,))}


def _ever_held(con, company_id):
    return {r["shareholder_id"] for r in D.rows(con, "SELECT DISTINCT p.shareholder_id FROM share_transaction_parties p JOIN share_transactions t "
                                                      f"ON t.id = p.transaction_id WHERE t.company_id = ? AND t.status IN {COUNTS}", (company_id,))}


def _holder_row(s, shares=None, ever=False):
    status = "active" if shares else ("exited" if ever else "no_shares")
    return {"id": s["id"], "name": s["shareholder_name"], "type": s["shareholder_type"], "category": s["holder_category"],
            "category_label": HOLDER_CATEGORIES.get(s["holder_category"], "Not set"), "email": s["email"], "phone": s["phone"],
            "address": s["address"], "sample": bool(s["is_sample_party"]), "status": status, "status_label": HOLDER_STATUS[status],
            "added_on": (s["created_at"] or "")[:10]}


def cap_table(con, company_id, as_of=None, extra_tx=None, extra_date=None):
    """The one place ownership is calculated. Holder rows with per-class shares and two clearly labelled percentages:
    percentage (of all issued shares, every class) and, per class, class_percentage (of that class only)."""
    holders = {s["id"]: s for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status != 'removed'", (company_id,))}
    cls = {c["id"]: c for c in classes(con, company_id)}
    h = holdings(con, company_id, as_of, extra_tx, extra_date)
    total = sum(h.values())
    per = defaultdict(int)
    per_class = defaultdict(dict)
    class_tot = defaultdict(int)
    for (sid, c), q in h.items():
        per[sid] += q
        per_class[c][sid] = q
        class_tot[c] += q
    pct = _pcts(dict(per), total)
    cpct = {c: _pcts(v, class_tot[c]) for c, v in per_class.items()}
    ever = _ever_held(con, company_id)
    rows = []
    for sid, q in sorted(per.items(), key=lambda x: (-x[1], (holders.get(x[0]) or {}).get("shareholder_name") or "")):
        s = holders.get(sid)
        if not s:
            continue
        by = [{"class_id": c, "class": cls[c]["class_name"], "shares": per_class[c][sid], "class_percentage": cpct[c][sid]}
              for c in sorted(per_class, key=lambda c: (not cls[c]["is_default"], cls[c]["class_name"])) if sid in per_class[c]]
        nom = sum(b["shares"] * cls[b["class_id"]]["face_value"] for b in by) if all(cls[b["class_id"]]["face_value"] for b in by) else None
        rows.append({**_holder_row(s, q, sid in ever), "shares": q, "percentage": pct[sid], "percentage_exact": 100.0 * q / total, "nominal": nom,
                     "by_class": {b["class"]: b["shares"] for b in by}, "classes": by})
    class_pct = _pcts(dict(class_tot), total)
    class_rows = [{**_class_row(cls[c], class_tot.get(c, 0)), "percentage_of_all": class_pct.get(c, 0.0),
                   "nominal": (class_tot.get(c, 0) * cls[c]["face_value"]) if cls[c]["face_value"] else None}
                  for c in sorted(cls, key=lambda c: (not cls[c]["is_default"], cls[c]["class_name"]))]
    nominal = None
    if h and all(cls[c]["face_value"] for (_, c) in h):
        nominal = sum(q * cls[c]["face_value"] for (_, c), q in h.items())
    cat = defaultdict(int)
    for r in rows:
        cat[r["category"] or "other"] += r["shares"]
    catp = _pcts(dict(cat), total)
    date_sql = "COALESCE(effective_date, transaction_date)"
    last = D.row(con, f"SELECT MAX({date_sql}) AS d FROM share_transactions WHERE company_id = ? AND status IN {COUNTS}"
                      + (f" AND {date_sql} <= ?" if as_of else ""), (company_id, as_of) if as_of else (company_id,))
    used = [c for c in class_rows if c["issued"]]
    return {"as_of": as_of, "rows": rows, "total_shares": total, "holders": len(rows), "nominal_value": nominal,
            "classes": class_rows, "multi_class": len(used) > 1, "last_change": last["d"] if last else None,
            "denominator": DENOMINATOR["all"], "class_denominator": DENOMINATOR["class"],
            "by_category": {k: {"label": HOLDER_CATEGORIES.get(k, k), "shares": v, "percentage": catp[k]} for k, v in cat.items()}}


def register(con, company_id, as_of=None):
    """Current (or as-of) ownership. Kept for earlier callers: same as cap_table."""
    return cap_table(con, company_id, as_of)


# ---------------------------------------------------------------- read models
def related_tasks(con, kb, user, company, codes, extra_keys=()):
    """Open compliance tasks for obligations whose decision trees read any of these event codes (from the KB, not hardcoded)."""
    keys = {oid for oid, d in kb.deps.items() if set(d.get("events") or []) & set(codes)} | set(extra_keys)
    return [r for r in T.list_tasks(con, kb, user, company) if r["key"] in keys and r["status"] in T.OPEN]


def _tx_rows(con, company_id, where="", args=()):
    names = _names(con, company_id)
    cls = {c["id"]: c for c in classes(con, company_id)}
    users = {u["id"]: u["name"] for u in D.rows(con, "SELECT u.id, u.name FROM users u JOIN share_transactions t ON u.id IN "
                                                     "(t.created_by, t.approved_by, t.effective_by, t.status_changed_by) WHERE t.company_id = ?", (company_id,))}
    txs = D.rows(con, f"SELECT * FROM share_transactions WHERE company_id = ? {where} "
                      "ORDER BY COALESCE(effective_date, transaction_date) DESC, ref_no DESC", (company_id, *args))
    parties = defaultdict(list)
    if txs:
        for p in D.rows(con, f"SELECT * FROM share_transaction_parties WHERE transaction_id IN ({','.join('?' * len(txs))}) ORDER BY rowid",
                        [t["id"] for t in txs]):
            parties[p["transaction_id"]].append({"shareholder_id": p["shareholder_id"], "name": names.get(p["shareholder_id"]), "role": p["party_role"],
                                                 "role_label": ROLE_LABEL[p["party_role"]], "quantity": p["quantity"],
                                                 "certificate_reference": p["certificate_reference"], "consideration_amount": p["consideration_amount"]})
    rev = {r["reverses_id"]: r for r in D.rows(con, "SELECT id, ref_no, reverses_id FROM share_transactions WHERE company_id = ? AND reverses_id IS NOT NULL",
                                               (company_id,))}
    refs = {r["id"]: r["ref_no"] for r in D.rows(con, "SELECT id, ref_no FROM share_transactions WHERE company_id = ?", (company_id,))} if txs else {}
    out = []
    for t in txs:
        ps = parties[t["id"]]
        qty = sum(p["quantity"] for p in ps if SIGN[p["role"]] > 0) or sum(p["quantity"] for p in ps)
        c = cls.get(t["share_class_id"]) or {}
        fv = t["face_value"] if t["face_value"] is not None else c.get("face_value")
        premium = t["premium_per_share"] if t["premium_per_share"] is not None else (
            (t["issue_price"] - fv) if t["issue_price"] is not None and fv else None)
        r = rev.get(t["id"])
        out.append({"id": t["id"], "ref": ref_of(t["ref_no"]), "ref_no": t["ref_no"], "type": t["transaction_type"],
                    "type_label": TX_TYPE[t["transaction_type"]], "date": t["transaction_date"], "effective_date": t["effective_date"],
                    "status": t["status"], "status_label": TX_STATUS[t["status"]], "status_help": STATUS_HELP[t["status"]],
                    "counts": t["status"] in COUNTS, "class": c.get("class_name"), "class_id": t["share_class_id"],
                    "face_value": fv, "currency": t["currency"] or "INR", "quantity": qty, "parties": ps,
                    "issue_method": t["issue_method"], "issue_method_label": GR.ISSUE_METHODS.get(t["issue_method"]) if t["issue_method"] else None,
                    "issue_price": t["issue_price"], "premium": premium,
                    "consideration_type": t["consideration_type"], "consideration_label": CONSIDERATION.get(t["consideration_type"]),
                    "consideration_amount": t["consideration_amount"], "application_money_received_on": t["application_money_received_on"],
                    "instrument_executed_on": t["instrument_executed_on"], "instrument_received_on": t["instrument_received_on"],
                    "approval_details": t["approval_details"], "approval_date": t["approval_date"], "approved_by": users.get(t["approved_by"]),
                    "resolution_id": t["resolution_id"], "meeting_id": t["meeting_id"], "reference": t["reference"], "notes": t["notes"],
                    "status_reason": t["status_reason"], "status_changed_by": users.get(t["status_changed_by"]), "status_changed_at": t["status_changed_at"],
                    "reverses_id": t["reverses_id"], "reverses_ref": ref_of(refs.get(t["reverses_id"])) if t["reverses_id"] else None,
                    "reversed_by_id": r["id"] if r else None, "reversed_by_ref": ref_of(r["ref_no"]) if r else None,
                    "sample": bool(t["is_sample"]), "created_by": users.get(t["created_by"]), "created_at": t["created_at"],
                    "effective_at": t["effective_at"], "effective_by": users.get(t["effective_by"]),
                    "summary": _summary(t["transaction_type"], ps, qty)})
    return out


def _summary(ttype, ps, qty):
    if ttype == "transfer":
        frm = [p["name"] for p in ps if p["role"] == "transferor"]
        to = [p["name"] for p in ps if p["role"] == "transferee"]
        return f"{qty:,} shares from {', '.join(frm)} to {', '.join(to)}"
    if ttype in ("correction", "reversal"):
        return ", ".join(f"{p['name']} {'+' if SIGN[p['role']] > 0 else '−'}{p['quantity']:,}" for p in ps)
    return f"{qty:,} shares to {', '.join(p['name'] for p in ps)}"


def transactions(con, company_id, q=None):
    """Transaction register with filters: search (reference, name, notes), type, status, shareholder_id, date_from, date_to."""
    q = q or {}
    e = {}
    where, args = [], []
    if q.get("type"):
        where.append("AND transaction_type = ?")
        args.append(S.clean_enum(q.get("type"), "type", e, list(TX_TYPE)))
    if q.get("status") == "open":                          # everything that has not taken effect yet
        where.append("AND status IN ('draft', 'proposed', 'approved')")
    elif q.get("status"):
        where.append("AND status = ?")
        args.append(S.clean_enum(q.get("status"), "status", e, list(TX_STATUS)))
    for k, op in (("date_from", ">="), ("date_to", "<=")):
        if q.get(k):
            where.append(f"AND COALESCE(effective_date, transaction_date) {op} ?")
            args.append(S.clean_date(q.get(k), k, e))
    if q.get("shareholder_id"):
        where.append("AND id IN (SELECT transaction_id FROM share_transaction_parties WHERE shareholder_id = ?)")
        args.append(str(q.get("shareholder_id"))[:64])
    search = S.clean_text(q.get("search"), "search", e, max_len=100) if q.get("search") else None
    if e:
        raise S.ValidationError(e)
    rows = _tx_rows(con, company_id, " ".join(where), args)
    if search:
        s = search.lower().replace(" ", "")
        num = s.removeprefix("sh-").removeprefix("sh").lstrip("0")
        rows = [r for r in rows if (num.isdigit() and str(r["ref_no"]) == num) or s in (r["ref"] or "").lower().replace(" ", "")
                or search.lower() in " ".join([r["summary"], r["notes"] or "", r["reference"] or "", r["type_label"]]).lower()]
    return rows


def _timeline(con, company_id):
    """Ownership after each date on which something took effect, rebuilt from the ledger (oldest first)."""
    txs = [t for t in _tx_rows(con, company_id) if t["counts"] or t["type"] == "reversal"]
    by_date = defaultdict(list)
    for t in txs:
        if t["status"] in COUNTS:
            by_date[t["effective_date"] or t["date"]].append({"id": t["id"], "ref": t["ref"], "type_label": t["type_label"], "summary": t["summary"],
                                                              "status": t["status"], "status_label": t["status_label"]})
    out = []
    for d in sorted(by_date):
        ct = cap_table(con, company_id, d)
        out.append({"date": d, "total_shares": ct["total_shares"], "multi_class": ct["multi_class"],
                    "ownership": [{"shareholder_id": r["id"], "name": r["name"], "shares": r["shares"], "percentage": r["percentage"],
                                   "classes": r["classes"]} for r in ct["rows"]],
                    "transactions": sorted(by_date[d], key=lambda x: x["ref"] or "")})
    return out


def history(con, company_id):
    return _timeline(con, company_id)


def compare(con, company_id, date_a, date_b):
    """Ownership on two dates and the transactions that took effect in between."""
    e = {}
    a = S.clean_date(date_a, "from", e, required=True)
    b = S.clean_date(date_b, "to", e, required=True)
    if a and b and a > b:
        a, b = b, a
    if e:
        raise S.ValidationError(e)
    ca, cb = cap_table(con, company_id, a), cap_table(con, company_id, b)
    ra, rb = {r["id"]: r for r in ca["rows"]}, {r["id"]: r for r in cb["rows"]}
    rows = []
    for sid in list(dict.fromkeys([*rb, *ra])):
        x, y = ra.get(sid), rb.get(sid)
        sa, sb = (x or {}).get("shares", 0), (y or {}).get("shares", 0)
        pa, pb = (x or {}).get("percentage", 0.0), (y or {}).get("percentage", 0.0)
        rows.append({"id": sid, "name": (y or x)["name"], "shares_before": sa, "shares_after": sb, "shares_change": sb - sa,
                     "percentage_before": pa, "percentage_after": pb, "percentage_change": round(pb - pa, 2)})
    between = [t for t in _tx_rows(con, company_id) if t["status"] in COUNTS and a < (t["effective_date"] or t["date"]) <= b]
    return {"from": a, "to": b, "rows": rows, "total_before": ca["total_shares"], "total_after": cb["total_shares"],
            "transactions": sorted(between, key=lambda t: (t["effective_date"] or t["date"], t["ref_no"])),
            "denominator": DENOMINATOR["all"]}


def dashboard(con, kb, user, company):
    cid = company["id"]
    ledger = has_ledger(con, cid)
    ct = cap_table(con, cid)
    ever = _ever_held(con, cid)
    held = {r["id"]: r["shares"] for r in ct["rows"]}
    contacts = [_holder_row(s, held.get(s["id"]), s["id"] in ever)
                for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active' ORDER BY shareholder_name", (cid,))]
    legacy = None
    if not ledger:
        _, _, sh, _ = A.load_company_bundle(con, cid)
        legacy = {"ownership": ST.ownership_summary(sh),
                  "rows": [{"id": s["id"], "name": s["shareholder_name"], "shares": s["number_of_shares"], "percentage": s["shareholding_percentage"],
                            "acquired": s["date_of_acquisition"]} for s in sh if s["status"] == "active"],
                  "ready": bool(sh) and all((s["number_of_shares"] or 0) > 0 for s in sh if s["status"] == "active")}
    txs = _tx_rows(con, cid)
    pending = [t for t in txs if t["status"] in OPEN]
    tasks = related_tasks(con, kb, user, company, SHARE_EVENT_CODES)
    auth, paid = company["authorised_share_capital"], company["paid_up_share_capital"]
    issued = ct["nominal_value"]
    note = None
    if ledger and issued is not None and paid is not None and abs(paid - issued) > 0.5:
        note = (f"Your company profile shows paid-up capital of ₹{paid:,.0f}, while the shares in the register have a nominal value of "
                f"₹{issued:,.0f}. If every share is fully paid, update the paid-up capital in Company Overview. We don't change it for you, "
                "because it is used to work out which rules apply.")
    started = any(t["type"] in ("initial_allotment", "opening_balance") and t["status"] not in ("rejected", "withdrawn") for t in txs)
    return {"ledger": ledger, "register": ct, "cap_table": ct, "contacts": contacts, "legacy": legacy, "started": started,
            "classes": [_class_row(c, sum(q for (_, k), q in holdings(con, cid).items() if k == c["id"])) for c in classes(con, cid)],
            "capital": {"authorised": auth, "paid_up": paid, "issued_nominal": issued,
                        "headroom": (auth - issued) if auth is not None and issued is not None else None, "note": note,
                        "explain": {"authorised": "The maximum share capital your Memorandum allows the company to issue.",
                                    "issued": "The face value of the shares actually issued, from the transactions in this register.",
                                    "paid_up": "The amount paid on the issued shares, as recorded in your company profile."}},
            "recent": [t for t in txs if t["status"] in COUNTS][:5], "pending": pending, "transactions": txs, "tasks": tasks,
            "latest_change": next(({"date": t["effective_date"] or t["date"], "ref": t["ref"], "summary": t["summary"], "type_label": t["type_label"]}
                                   for t in sorted([t for t in txs if t["status"] in COUNTS], key=lambda t: (t["effective_date"] or t["date"], t["ref_no"]),
                                                   reverse=True)), None),
            "can_manage": AC.can(con, user, company, "governance.manage"), "can_admin": AC.can(con, user, company, "shares.correct"),
            "options": options()}


def options():
    return {"types": TX_TYPE, "type_help": TX_HELP, "user_types": USER_TYPES, "not_available": sorted(NOT_AVAILABLE), "statuses": TX_STATUS,
            "status_help": STATUS_HELP, "holder_categories": HOLDER_CATEGORIES, "holder_types": ST.SH_TYPES, "holder_status": HOLDER_STATUS,
            "issue_methods": GR.ISSUE_METHODS, "issue_method_notes": GR.NOT_MODELLED, "consideration": CONSIDERATION, "roles": ROLE_LABEL}


def holder_detail(con, company, sid, user=None):
    """Shareholder profile: identity, current and historical holdings, every transaction and linked document."""
    cid = company["id"]
    s = D.row(con, "SELECT * FROM company_shareholders WHERE id = ? AND company_id = ? AND status != 'removed'", (sid if isinstance(sid, str) else "", cid))
    if not s:
        raise ST.NotFound()
    ct = cap_table(con, cid)
    me = next((r for r in ct["rows"] if r["id"] == sid), None)
    txs = [t for t in _tx_rows(con, cid) if any(p["shareholder_id"] == sid for p in t["parties"])]
    acquired = disposed = 0
    first = None
    bal, timeline = 0, []
    for p in sorted([p for p in _effective_parties(con, cid) if p["holder"] == sid], key=lambda p: p["date"]):
        q = SIGN[p["role"]] * p["qty"]
        if q > 0:
            acquired += q
            first = first or p["date"]
        else:
            disposed -= q
        bal += q
        if timeline and timeline[-1]["date"] == p["date"]:
            timeline[-1]["shares"] = bal
        else:
            timeline.append({"date": p["date"], "shares": bal})
    for point in timeline:
        tot = cap_table(con, cid, point["date"])
        point["percentage"] = next((r["percentage"] for r in tot["rows"] if r["id"] == sid), 0.0)
    from . import documents as DOC
    out = {"holder": _holder_row(s, (me or {}).get("shares"), sid in _ever_held(con, cid)),
           "shares": (me or {}).get("shares", 0), "percentage": (me or {}).get("percentage", 0.0), "classes": (me or {}).get("classes", []),
           "became_shareholder": first, "total_acquired": acquired, "total_disposed": disposed, "timeline": timeline,
           "transactions": txs, "denominator": DENOMINATOR["all"],
           "documents": DOC.for_records(con, company, [("shareholder", sid)] + [("share_transaction", t["id"]) for t in txs])}
    if user is not None:
        out["can_manage"] = AC.can(con, user, company, "governance.manage")
    return out


# ---------------------------------------------------------------- shareholders (ShareholderService)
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


def _insert_holder(con, user, company, f, ip=None, sample=False):
    if D.row(con, "SELECT 1 FROM company_shareholders WHERE company_id = ? AND status = 'active' AND lower(shareholder_name) = lower(?)",
             (company["id"], f["shareholder_name"])):
        raise S.ValidationError({"shareholder_name": "A shareholder with this name already exists. Choose them from the list instead."})
    sid = ST._insert(con, "company_shareholders", {**f, "company_id": company["id"], "status": "active", "number_of_shares": 0,
                                                   "shareholding_percentage": 0, "is_sample_party": 1 if sample else 0})
    D.audit(con, user["id"] if user else None, company["id"], "shareholder.added", "shareholder", sid, {"name": f["shareholder_name"]}, ip)
    CE.process(con, None, user, company, "shareholder_added", "shareholder", sid, _today().isoformat(),
               f"{f['shareholder_name']} added as a shareholder (no shares until a transaction takes effect)", ip=ip, sample=sample)
    return sid


def add_holder(con, user, company, data, ip=None, sample=False):
    """A new shareholder record without shares: shares come only from transactions."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = _contact_fields(data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        return _insert_holder(con, user, company, f, ip, sample)


def update_holder(con, user, company, sid, data, ip=None):
    """Identity and contact details only. Shareholding history is unaffected (transactions point at the holder record)."""
    AC.require(con, user, company, "governance.manage")
    old = D.row(con, "SELECT * FROM company_shareholders WHERE id = ? AND company_id = ? AND status != 'removed'", (sid if isinstance(sid, str) else "", company["id"]))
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
            D.audit(con, user["id"], company["id"], "shareholder.contact_updated", "shareholder", sid,
                    {"fields": sorted(changed), "changed": {k: [old[k], v] for k, v in changed.items()}}, ip)
    return holder_detail(con, company, sid, user)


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
            raise S.ValidationError({k: "Your share register is now kept as a ledger. Record an allotment, transfer or adjustment on the Shareholders page to change holdings."})


# ---------------------------------------------------------------- validation (ShareTransactionService)
def _parties(con, company, data, ttype, e):
    holders = {s["id"] for s in D.rows(con, "SELECT id FROM company_shareholders WHERE company_id = ? AND status = 'active'", (company["id"],))}
    allowed = ROLES[ttype]
    out, new = [], []
    raw = data.get("parties") if isinstance(data.get("parties"), list) else []
    for i, p in enumerate(raw[:200]):
        if not isinstance(p, dict):
            continue
        pe = {}
        sid = p.get("shareholder_id")
        nh = None
        if isinstance(p.get("new_holder"), dict) and not sid:
            nh = _contact_fields(p["new_holder"], pe)
            if nh.get("shareholder_name"):
                new.append((i, nh))
        elif sid not in holders:
            pe["shareholder_id"] = "Choose a shareholder of this company."
        role = S.clean_enum(p.get("role"), "role", pe, sorted(allowed), required=True)
        qty = S.clean_int(p.get("quantity"), "quantity", pe, min_v=1, max_v=10 ** 12)
        if qty is None and "quantity" not in pe:
            pe["quantity"] = "Enter the number of shares (a whole number above zero)."
        cert = S.clean_text(p.get("certificate_reference"), "certificate_reference", pe, max_len=60)
        cons = S.clean_float(p.get("consideration_amount"), "consideration_amount", pe, min_v=0, max_v=10 ** 14)
        for k, v in pe.items():
            e[f"parties[{i}].{k}"] = v
        out.append({"shareholder_id": sid if not nh else None, "new": nh, "role": role, "quantity": qty, "certificate_reference": cert,
                    "consideration_amount": cons})
    if not out:
        e["parties"] = "Add at least one shareholder."
    if ttype == "transfer" and not e:
        frm = [p for p in out if p["role"] == "transferor"]
        to = [p for p in out if p["role"] == "transferee"]
        if len(frm) != 1 or not to:
            e["parties"] = "A transfer has one transferor and at least one transferee."
        elif frm[0]["new"]:
            e["parties"] = "The transferor must be an existing shareholder."
        elif sum(p["quantity"] for p in to) != frm[0]["quantity"]:
            e["parties"] = "The shares received must equal the shares transferred."
        elif any(p["shareholder_id"] == frm[0]["shareholder_id"] for p in to):
            e["parties"] = "The transferor and transferee must be different."
    keys = [(p["shareholder_id"] or ("new", (p["new"] or {}).get("shareholder_name", "").lower()), p["role"]) for p in out]
    if not e and len(set(keys)) != len(keys):
        e["parties"] = "The same shareholder is listed twice."
    return out


def _available(con, company_id, sid, cls, date, self_id=None):
    """Shares a holder can still transfer on a date: effective balance minus shares already committed to pending transfers."""
    bal = holdings(con, company_id, as_of=date).get((sid, cls), 0)
    pending = D.row(con, "SELECT COALESCE(SUM(p.quantity), 0) AS q FROM share_transactions t JOIN share_transaction_parties p ON p.transaction_id = t.id "
                         "WHERE t.company_id = ? AND t.status IN ('proposed','approved') AND t.transaction_type IN ('transfer','correction') "
                         "AND p.party_role IN ('transferor','decrease') AND p.shareholder_id = ? AND t.share_class_id = ? AND t.id != ?",
                    (company_id, sid, cls, self_id or ""))["q"]
    return bal, bal - pending


def _capital_check(con, company, cls_id, extra_shares):
    """Issued nominal capital after adding extra_shares of a class, against authorised capital (where both are known)."""
    auth = company["authorised_share_capital"]
    cl = {c["id"]: c for c in classes(con, company["id"])}
    h = holdings(con, company["id"])
    if auth is None or not cl.get(cls_id, {}).get("face_value") or any(not cl[c]["face_value"] for (_, c) in h):
        return None
    after = sum(q * cl[c]["face_value"] for (_, c), q in h.items()) + extra_shares * cl[cls_id]["face_value"]
    if after > auth + 0.005:
        return (f"Issuing these shares would take issued capital to ₹{after:,.0f}, above the authorised capital of ₹{auth:,.0f} in your company profile. "
                "The authorised capital must be increased first (that is a separate legal process), or the profile updated if it is out of date.")
    return None


def _validate(con, company, data, ttype, status, self_id=None):
    """Checks a transaction and returns (fields, parties, warnings). Used when recording and when editing."""
    cid = company["id"]
    e, warnings = {}, []
    future_ok = status != "effective"
    date = S.clean_date(data.get("transaction_date"), "transaction_date", e, required=True,
                        not_after=_today() + dt.timedelta(days=366) if future_ok else _today())
    eff = S.clean_date(data.get("effective_date"), "effective_date", e, not_after=None if future_ok else _today()) if data.get("effective_date") else None
    if status == "effective":
        eff = eff or date
    inc = company["incorporation_date"]
    for k, v in (("transaction_date", date), ("effective_date", eff)):
        if inc and v and v < inc:
            e[k] = "Cannot be before the date of incorporation."
    if date and eff and eff < date:
        e["effective_date"] = "Cannot be before the transaction date."
    cls_id = data.get("share_class_id")
    cls = None
    if cls_id:
        cls = D.row(con, "SELECT * FROM share_classes WHERE id = ? AND company_id = ?", (cls_id if isinstance(cls_id, str) else "", cid))
        if not cls:
            e["share_class_id"] = "Choose a share class of this company."
        elif (cls.get("class_status") or "active") != "active":
            e["share_class_id"] = "This share class is inactive."
    else:
        cls = default_class(con, cid, create=False)
    face = cls["face_value"] if cls else None
    f = {"issue_method": None, "issue_price": None, "premium_per_share": None, "consideration_type": None, "consideration_amount": None,
         "application_money_received_on": None, "instrument_executed_on": None, "instrument_received_on": None, "face_value": face}
    if ttype == "allotment":
        f["issue_method"] = S.clean_enum(data.get("issue_method"), "issue_method", e, list(GR.ISSUE_METHODS), required=True)
        if f["issue_method"] in GR.NOT_MODELLED:
            warnings.append(GR.NOT_MODELLED[f["issue_method"]])
    if ttype in ("allotment", "initial_allotment"):
        price = S.clean_float(data.get("issue_price"), "issue_price", e, min_v=0, max_v=10 ** 9)
        prem = S.clean_float(data.get("premium_per_share"), "premium_per_share", e, min_v=0, max_v=10 ** 9)
        if price is None and prem is not None and face:
            price = face + prem
        if price is not None and face:
            if price + 0.0001 < face:
                e["issue_price"] = "Issue price is below the face value of the share. Shares can't be issued at a discount here; check the figures."
            calc = round(price - face, 4)
            if prem is not None and abs(prem - calc) > 0.005:
                e["premium_per_share"] = f"Premium should be issue price minus face value (₹{calc:,.2f})."
            prem = calc
        f["issue_price"], f["premium_per_share"] = price, prem
        f["application_money_received_on"] = S.clean_date(data.get("application_money_received_on"), "application_money_received_on", e, not_after=_today())
    if ttype in ("allotment", "initial_allotment", "transfer"):
        f["consideration_type"] = S.clean_enum(data.get("consideration_type"), "consideration_type", e, list(CONSIDERATION))
        f["consideration_amount"] = S.clean_float(data.get("consideration_amount"), "consideration_amount", e, min_v=0, max_v=10 ** 14)
    if ttype == "transfer":
        f["instrument_executed_on"] = S.clean_date(data.get("instrument_executed_on"), "instrument_executed_on", e, not_after=_today())
        f["instrument_received_on"] = S.clean_date(data.get("instrument_received_on"), "instrument_received_on", e, not_after=_today())
        if f["instrument_executed_on"] and f["instrument_received_on"] and f["instrument_received_on"] < f["instrument_executed_on"]:
            e["instrument_received_on"] = "Cannot be before the date the transfer deed was signed."
    f["approval_details"] = S.clean_text(data.get("approval_details"), "approval_details", e, max_len=500, multiline=True)
    f["reference"] = S.clean_text(data.get("reference"), "reference", e, max_len=80)
    f["notes"] = S.clean_text(data.get("notes"), "notes", e, max_len=1000, multiline=True)
    if ttype == "correction" and not f["notes"] and "notes" not in e:
        e["notes"] = "Explain why the register is being adjusted."
    rid, mid = data.get("resolution_id") or None, data.get("meeting_id") or None
    if rid:
        r = D.row(con, "SELECT id, meeting_id FROM resolutions WHERE id = ? AND company_id = ?", (rid if isinstance(rid, str) else "", cid))
        if not r:
            e["resolution_id"] = "Choose a resolution of this company."
        elif not mid:
            mid = r["meeting_id"]
    if mid and not D.row(con, "SELECT 1 FROM meetings WHERE id = ? AND company_id = ?", (mid if isinstance(mid, str) else "", cid)):
        e["meeting_id"] = "Choose a meeting of this company."
    f["resolution_id"], f["meeting_id"] = rid, mid
    parties = _parties(con, company, data, ttype, e)
    ledger = has_ledger(con, cid)
    others = "AND id != ?" if self_id else ""
    oargs = (self_id,) if self_id else ()
    if ttype in ("opening_balance", "initial_allotment"):
        if D.row(con, f"SELECT 1 FROM share_transactions WHERE company_id = ? AND status NOT IN ('rejected','withdrawn') {others}", (cid, *oargs)):
            e["transaction_type"] = "The starting shareholding has already been recorded. Record an allotment or transfer instead."
        elif ttype == "initial_allotment" and D.row(con, "SELECT 1 FROM company_shareholders WHERE company_id = ? AND status = 'active' AND number_of_shares > 0", (cid,)):
            e["transaction_type"] = "Your company profile already lists shareholdings. Confirm them as the opening shareholding instead, so nothing is counted twice."
    elif ttype == "correction":
        if not ledger:
            e["transaction_type"] = "There is no share register to adjust yet."
    elif not ledger:
        legacy = D.row(con, "SELECT 1 FROM company_shareholders WHERE company_id = ? AND status = 'active' AND number_of_shares > 0", (cid,))
        if legacy:
            e["transaction_type"] = "Confirm the opening shareholding first, so the register starts from your current figures."
        elif ttype == "transfer":
            e["transaction_type"] = "Record the initial shareholding first: there are no shares to transfer yet."
    if not e and cls and ttype in ("transfer", "correction"):
        on = eff or date
        for p in parties:
            if SIGN[p["role"]] < 0 and p["shareholder_id"]:
                bal, avail = _available(con, cid, p["shareholder_id"], cls["id"], on, self_id)
                if p["quantity"] > avail:
                    nm = _names(con, cid).get(p["shareholder_id"])
                    held = f" ({bal - avail:,} of them are already in other pending transactions)" if bal != avail else ""
                    e["parties"] = f"{nm} holds {bal:,} {cls['class_name'].lower()} on {on}{held}, so {p['quantity']:,} can't be transferred or removed."
    if not e and ttype in ISSUES and cls:
        msg = _capital_check(con, company, cls["id"], sum(p["quantity"] for p in parties))
        if msg:
            warnings.append(msg)
    return {"date": date, "effective_date": eff, "class": cls, **f}, parties, warnings, e


def _duplicate_of(con, cid, ttype, fields, parties, self_id=None):
    """An open or effective transaction with the same type, date, class and parties (likely the same thing entered twice)."""
    sig = sorted((p["shareholder_id"] or "", p["role"], p["quantity"]) for p in parties)
    for t in D.rows(con, "SELECT id, ref_no, share_class_id FROM share_transactions WHERE company_id = ? AND transaction_type = ? AND transaction_date = ? "
                         "AND status NOT IN ('rejected','withdrawn') AND id != ?", (cid, ttype, fields["date"], self_id or "")):
        if fields["class"] and t["share_class_id"] != fields["class"]["id"]:
            continue
        other = sorted((p["shareholder_id"], p["party_role"], p["quantity"]) for p in
                       D.rows(con, "SELECT shareholder_id, party_role, quantity FROM share_transaction_parties WHERE transaction_id = ?", (t["id"],)))
        if other == sig:
            return ref_of(t["ref_no"])
    return None


def _require_role(con, user, company, ttype):
    AC.require(con, user, company, "governance.manage")
    if ttype in ("correction", "reversal") and not AC.can(con, user, company, "shares.correct"):
        raise AC.Denied()


def record(con, kb, user, company, data, ip=None, sample=False):
    """Records a share transaction (ShareTransactionService.create). Initial and opening shareholdings take effect at once;
    anything else starts as a draft or is submitted for approval, unless the user records one that has already taken
    effect. A manual adjustment must be approved before it can take effect."""
    cid = company["id"]
    e = {}
    ttype = S.clean_enum(data.get("transaction_type"), "transaction_type", e, list(TX_TYPE), required=True)
    if e:
        raise S.ValidationError(e)
    if ttype in NOT_AVAILABLE or ttype == "reversal":
        raise S.ValidationError({"transaction_type": TX_HELP[ttype] if ttype in NOT_AVAILABLE else "Reverse the original transaction instead."})
    if not sample:
        _require_role(con, user, company, ttype)
    status = S.clean_enum(data.get("status") or "proposed", "status", e, ["draft", "proposed", "approved", "effective"])
    if ttype in ("opening_balance", "initial_allotment"):
        status = "effective"
    if ttype == "correction" and status in ("approved", "effective"):
        status = "proposed"
    req = S.clean_text(data.get("request_id"), "request_id", e, max_len=64) if data.get("request_id") else None
    if req:
        prev = D.row(con, "SELECT id, ref_no FROM share_transactions WHERE company_id = ? AND request_id = ?", (cid, req))
        if prev:                                       # the same form submitted twice: one transaction
            return {"id": prev["id"], "ref": ref_of(prev["ref_no"]), "repeated_request": True, "warnings": []}
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):                           # BEGIN IMMEDIATE: checks and the insert see the same ledger
        f, parties, warnings, e = _validate(con, company, data, ttype, status)
        if not e and not data.get("allow_duplicate"):
            dup = _duplicate_of(con, cid, ttype, f, parties)
            if dup:
                e["duplicate"] = f"This looks the same as {dup} (same type, date and shareholders). Open {dup} instead, or confirm that this is a separate transaction."
        if e:
            raise S.ValidationError(e)
        cls_id = (f["class"] or default_class(con, cid))["id"]
        if ttype in ("initial_allotment", "opening_balance") and data.get("face_value") not in (None, ""):
            fv = S.clean_float(data.get("face_value"), "face_value", e, min_v=0.0001, max_v=10 ** 9)
            if e:
                raise S.ValidationError(e)
            if D.row(con, "SELECT face_value FROM share_classes WHERE id = ?", (cls_id,))["face_value"] is None:   # set once, before any issue
                con.execute("UPDATE share_classes SET face_value = ?, updated_at = ? WHERE id = ?", (fv, D.now(), cls_id))
        if f["face_value"] is None:
            f["face_value"] = D.row(con, "SELECT face_value FROM share_classes WHERE id = ?", (cls_id,))["face_value"]
        for p in parties:
            if p["new"]:
                p["shareholder_id"] = _insert_holder(con, user, company, p["new"], ip, sample)
        tx = D.new_id()
        ref_no = D.row(con, "SELECT COALESCE(MAX(ref_no), 0) + 1 AS n FROM share_transactions WHERE company_id = ?", (cid,))["n"]
        now = D.now()
        con.execute("INSERT INTO share_transactions(id, company_id, ref_no, transaction_type, transaction_date, effective_date, share_class_id, status, "
                    "issue_method, face_value, issue_price, premium_per_share, currency, consideration_type, consideration_amount, "
                    "application_money_received_on, instrument_executed_on, instrument_received_on, approval_details, resolution_id, meeting_id, "
                    "reference, notes, request_id, is_sample, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tx, cid, ref_no, ttype, f["date"], f["effective_date"], cls_id, "proposed" if status == "effective" else status,
                     f["issue_method"], f["face_value"], f["issue_price"], f["premium_per_share"], "INR", f["consideration_type"], f["consideration_amount"],
                     f["application_money_received_on"], f["instrument_executed_on"], f["instrument_received_on"], f["approval_details"],
                     f["resolution_id"], f["meeting_id"], f["reference"], f["notes"], req, 1 if sample else 0, user["id"] if user else None, now, now))
        _insert_parties(con, tx, parties)
        if status == "approved":
            con.execute("UPDATE share_transactions SET approval_date = COALESCE(approval_date, ?), approved_by = ? WHERE id = ?",
                        (_today().isoformat(), user["id"] if user else None, tx))
        label = f"{ref_of(ref_no)} {TX_TYPE[ttype]} recorded ({TX_STATUS[status]})"
        T.history(con, cid, None, user["id"] if user else None, "shares.recorded", None, status, label, {"transaction": tx})
        if not sample:
            D.audit(con, user["id"], cid, "share_transaction.recorded", "share_transaction", tx,
                    {"ref": ref_of(ref_no), "type": ttype, "status": status, "date": f["date"],
                     "parties": [[p["shareholder_id"], p["role"], p["quantity"]] for p in parties]}, ip)
        out = {"id": tx, "ref": ref_of(ref_no), "warnings": warnings}
        if status == "effective":
            out["event"] = _make_effective(con, kb, user, company, tx, f["effective_date"], ip, sample=sample)
    return out


def _insert_parties(con, tx, parties):
    for p in parties:
        con.execute("INSERT INTO share_transaction_parties(id, transaction_id, shareholder_id, party_role, quantity, certificate_reference, "
                    "consideration_amount) VALUES (?,?,?,?,?,?,?)",
                    (D.new_id(), tx, p["shareholder_id"], p["role"], p["quantity"], p["certificate_reference"], p.get("consideration_amount")))


def _get_tx(con, company, tx_id):
    t = D.row(con, "SELECT * FROM share_transactions WHERE id = ? AND company_id = ?", (tx_id if isinstance(tx_id, str) else "", company["id"]))
    if not t:
        raise ST.NotFound()
    return t


def _as_data(con, t):
    """A stored transaction as the dict record() accepts (for editing)."""
    keys = ("transaction_date", "effective_date", "share_class_id", "issue_method", "issue_price", "premium_per_share", "consideration_type",
            "consideration_amount", "application_money_received_on", "instrument_executed_on", "instrument_received_on", "approval_details",
            "resolution_id", "meeting_id", "reference", "notes")
    d = {k: t[k] for k in keys}
    d["parties"] = [{"shareholder_id": p["shareholder_id"], "role": p["party_role"], "quantity": p["quantity"],
                     "certificate_reference": p["certificate_reference"], "consideration_amount": p["consideration_amount"]}
                    for p in D.rows(con, "SELECT * FROM share_transaction_parties WHERE transaction_id = ? ORDER BY rowid", (t["id"],))]
    return d


def update(con, kb, user, company, tx_id, data, ip=None):
    """Edits a draft or a transaction awaiting approval. Once approved, effective, rejected or cancelled it can't be edited:
    cancel it and record a new one, or reverse it."""
    t = _get_tx(con, company, tx_id)
    _require_role(con, user, company, t["transaction_type"])
    with D.transaction(con):
        t = _get_tx(con, company, tx_id)                       # re-read under the write lock
        if t["status"] not in ("draft", "proposed"):
            raise S.ValidationError({"status": f"A transaction that is {TX_STATUS[t['status']].lower()} can't be edited."})
        before = _as_data(con, t)
        merged = {**before, **{k: v for k, v in (data or {}).items() if k in before}}
        f, parties, warnings, e = _validate(con, company, merged, t["transaction_type"], t["status"], self_id=t["id"])
        if any(p["new"] for p in parties):
            e["parties"] = "Add the new shareholder first, then choose them here."
        if not e and not data.get("allow_duplicate"):
            dup = _duplicate_of(con, company["id"], t["transaction_type"], f, parties, self_id=t["id"])
            if dup:
                e["duplicate"] = f"This would make it the same as {dup}."
        if e:
            raise S.ValidationError(e)
        cls_id = (f["class"] or default_class(con, company["id"]))["id"]
        con.execute("UPDATE share_transactions SET transaction_date = ?, effective_date = ?, share_class_id = ?, issue_method = ?, face_value = ?, "
                    "issue_price = ?, premium_per_share = ?, consideration_type = ?, consideration_amount = ?, application_money_received_on = ?, "
                    "instrument_executed_on = ?, instrument_received_on = ?, approval_details = ?, resolution_id = ?, meeting_id = ?, reference = ?, "
                    "notes = ?, updated_at = ? WHERE id = ?",
                    (f["date"], f["effective_date"], cls_id, f["issue_method"], f["face_value"], f["issue_price"], f["premium_per_share"],
                     f["consideration_type"], f["consideration_amount"], f["application_money_received_on"], f["instrument_executed_on"],
                     f["instrument_received_on"], f["approval_details"], f["resolution_id"], f["meeting_id"], f["reference"], f["notes"], D.now(), t["id"]))
        con.execute("DELETE FROM share_transaction_parties WHERE transaction_id = ?", (t["id"],))
        _insert_parties(con, t["id"], parties)
        after = _as_data(con, _get_tx(con, company, t["id"]))
        changed = {k: [before[k], after[k]] for k in before if before[k] != after[k]}
        D.audit(con, user["id"], company["id"], "share_transaction.edited", "share_transaction", t["id"], {"ref": ref_of(t["ref_no"]), "changed": changed}, ip)
    return {**tx_detail(con, kb, user, company, t["id"]), "warnings": warnings}


def _make_effective(con, kb, user, company, tx_id, effective_date=None, ip=None, sample=False):
    """Marks a transaction legally effective (inside the caller's transaction): re-validates balances against the whole
    ledger, checks authorised capital, refreshes the Phase 2 cache, writes a snapshot and processes the corporate event."""
    cid = company["id"]
    t = D.row(con, "SELECT * FROM share_transactions WHERE id = ?", (tx_id,))
    eff = effective_date or t["effective_date"] or t["transaction_date"]
    if eff > _today().isoformat():
        raise S.ValidationError({"effective_date": "A transaction can't take effect on a future date. Record it as effective on or after that date."})
    if eff < t["transaction_date"]:
        raise S.ValidationError({"effective_date": "Cannot be before the transaction date."})
    neg = _check_never_negative(con, cid, tx_id, eff)
    if neg:
        name = _names(con, cid).get(neg[0])
        raise S.ValidationError({"parties": f"{name} would hold fewer than zero shares on {neg[1]}. Check the number of shares and the dates."})
    if t["transaction_type"] in ISSUES:
        qty = D.row(con, "SELECT COALESCE(SUM(quantity), 0) AS q FROM share_transaction_parties WHERE transaction_id = ?", (tx_id,))["q"]
        msg = _capital_check(con, company, t["share_class_id"], qty)
        if msg:
            raise S.ValidationError({"authorised_capital": msg})
    now = D.now()
    con.execute("UPDATE share_transactions SET status = 'effective', effective_date = ?, effective_at = ?, effective_by = ?, updated_at = ? WHERE id = ?",
                (eff, now, user["id"] if user else None, now, tx_id))
    recompute_cache(con, cid)
    _snapshot(con, cid, eff, tx_id, "initial" if t["transaction_type"] in ("opening_balance", "initial_allotment") else "transaction",
              user["id"] if user else None)
    row = _tx_rows(con, cid, "AND id = ?", (tx_id,))[0]
    corrects = None
    if t["transaction_type"] == "reversal" and t["reverses_id"]:   # the reversal event corrects the original's event
        orig = CE.event_for(con, cid, "share_transaction", t["reverses_id"], statuses=CE.ACTIVE)
        corrects = orig["id"] if orig and orig["status"] != "pending_confirmation" else None
    return CE.process(con, kb, user, company, EVENT_OF[t["transaction_type"]], "share_transaction", tx_id, eff,
                      f"{row['ref']} {row['type_label']}: {row['summary']}",
                      payload={"ref": row["ref"], "quantity": row["quantity"], "class": row["class"]}, ip=ip, sample=sample,
                      correction_of=corrects,
                      links=[("share_transaction", t["reverses_id"], "reverses", None)] if t["reverses_id"] else ())


FLOW = {"submit": ({"draft"}, "proposed"), "approve": ({"proposed"}, "approved"), "effective": ({"proposed", "approved"}, "effective"),
        "reject": ({"draft", "proposed", "approved"}, "rejected"), "cancel": ({"draft", "proposed", "approved"}, "withdrawn"),
        "withdraw": ({"draft", "proposed", "approved"}, "withdrawn"), "reverse": ({"effective"}, "reversed")}


def transition(con, kb, user, company, tx_id, action, data=None, ip=None):
    """Lifecycle (ShareTransactionService): submit, approve, effective, reject, cancel (withdraw), reverse."""
    t = _get_tx(con, company, tx_id)
    if action not in FLOW:
        raise S.ValidationError({"action": "Unknown action."})
    _require_role(con, user, company, "reversal" if action == "reverse" else t["transaction_type"])
    data = data or {}
    out_event = None
    with D.transaction(con):
        t = _get_tx(con, company, tx_id)                       # re-read under the write lock (concurrent requests)
        allowed, new = FLOW[action]
        if t["status"] not in allowed:
            raise S.ValidationError({"status": f"This transaction is {TX_STATUS[t['status']].lower()}, so it can't be {_verb(action)}."})
        e = {}
        now = D.now()
        if action == "submit":
            con.execute("UPDATE share_transactions SET status = 'proposed', updated_at = ? WHERE id = ?", (now, tx_id))
        elif action == "approve":
            ad = S.clean_date(data.get("approval_date") or _today().isoformat(), "approval_date", e, not_after=_today())
            approval = S.clean_text(data.get("approval_details"), "approval_details", e, max_len=500, multiline=True)
            rid, mid = data.get("resolution_id") or None, data.get("meeting_id") or None
            if rid:
                r = D.row(con, "SELECT meeting_id FROM resolutions WHERE id = ? AND company_id = ?", (rid if isinstance(rid, str) else "", company["id"]))
                if not r:
                    e["resolution_id"] = "Choose a resolution of this company."
                else:
                    mid = mid or r["meeting_id"]
            if mid and not D.row(con, "SELECT 1 FROM meetings WHERE id = ? AND company_id = ?", (mid if isinstance(mid, str) else "", company["id"])):
                e["meeting_id"] = "Choose a meeting of this company."
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE share_transactions SET status = 'approved', approval_date = ?, approved_by = ?, approval_details = COALESCE(?, approval_details), "
                        "resolution_id = COALESCE(?, resolution_id), meeting_id = COALESCE(?, meeting_id), updated_at = ? WHERE id = ?",
                        (ad, user["id"], approval, rid, mid, now, tx_id))
        elif action == "effective":
            if t["transaction_type"] == "correction" and t["status"] != "approved":
                raise S.ValidationError({"status": "A manual adjustment must be approved before it takes effect."})
            eff = S.clean_date(data.get("effective_date") or data.get("transaction_date"), "effective_date", e, not_after=_today()) \
                if (data.get("effective_date") or data.get("transaction_date")) else None
            if e:
                raise S.ValidationError(e)
            out_event = _make_effective(con, kb, user, company, tx_id, eff, ip)
        elif action in ("reject", "cancel", "withdraw"):
            reason = S.clean_text(data.get("reason"), "reason", e, max_len=500, multiline=True, required=action == "reject")
            if action == "reject" and not reason and "reason" not in e:
                e["reason"] = "Say why it is being rejected."
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE share_transactions SET status = ?, status_reason = ?, status_changed_by = ?, status_changed_at = ?, updated_at = ? WHERE id = ?",
                        (new, reason, user["id"], now, now, tx_id))
        elif action == "reverse":
            out_event = _reverse(con, kb, user, company, t, data, ip)
        T.history(con, company["id"], None, user["id"], f"shares.{action}", t["status"], new,
                  f"{ref_of(t['ref_no'])} {TX_TYPE[t['transaction_type']]}: {TX_STATUS[new].lower()}", {"transaction": tx_id})
        D.audit(con, user["id"], company["id"], f"share_transaction.{action}", "share_transaction", tx_id,
                {"ref": ref_of(t["ref_no"]), "from": t["status"], "to": new, **({"reason": data.get("reason")} if data.get("reason") else {})}, ip)
    row = _tx_rows(con, company["id"], "AND id = ?", (tx_id,))[0]
    if out_event:
        row["event"] = out_event
    return row


def _verb(action):
    return {"submit": "submitted", "approve": "approved", "effective": "made effective", "reject": "rejected", "cancel": "cancelled",
            "withdraw": "cancelled", "reverse": "reversed"}[action]


def _reverse(con, kb, user, company, t, data, ip):
    """Controlled reversal: the original stays (status reversed) and a new effective 'reversal' entry with the opposite
    quantities is added, dated when the reversal takes effect (by default the original's effective date, i.e. the
    original should never have counted). The balance check runs over the whole ledger, so a reversal that would leave
    anyone below zero (for example shares since transferred on) is refused."""
    e = {}
    reason = S.clean_text(data.get("reason"), "reason", e, max_len=500, multiline=True)
    if not reason and "reason" not in e:
        e["reason"] = "Explain why this transaction is being reversed."
    eff = S.clean_date(data.get("effective_date") or t["effective_date"], "effective_date", e, not_after=_today())
    if eff and eff < t["effective_date"]:
        e["effective_date"] = "A reversal can't take effect before the original transaction."
    if e:
        raise S.ValidationError(e)
    cid = company["id"]
    rev = D.new_id()
    ref_no = D.row(con, "SELECT COALESCE(MAX(ref_no), 0) + 1 AS n FROM share_transactions WHERE company_id = ?", (cid,))["n"]
    now = D.now()
    con.execute("INSERT INTO share_transactions(id, company_id, ref_no, transaction_type, transaction_date, effective_date, share_class_id, status, "
                "face_value, currency, notes, reverses_id, is_sample, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rev, cid, ref_no, "reversal", eff, eff, t["share_class_id"], "proposed", t["face_value"], t["currency"] or "INR",
                 f"Reverses {ref_of(t['ref_no'])}: {reason}", t["id"], t["is_sample"], user["id"], now, now))
    for p in D.rows(con, "SELECT * FROM share_transaction_parties WHERE transaction_id = ?", (t["id"],)):
        con.execute("INSERT INTO share_transaction_parties(id, transaction_id, shareholder_id, party_role, quantity) VALUES (?,?,?,?,?)",
                    (D.new_id(), rev, p["shareholder_id"], "decrease" if SIGN[p["party_role"]] > 0 else "increase", p["quantity"]))
    con.execute("UPDATE share_transactions SET status = 'reversed', status_reason = ?, status_changed_by = ?, status_changed_at = ?, updated_at = ? WHERE id = ?",
                (reason, user["id"], now, now, t["id"]))
    D.audit(con, user["id"], cid, "share_transaction.recorded", "share_transaction", rev, {"ref": ref_of(ref_no), "type": "reversal", "reverses": ref_of(t["ref_no"])}, ip)
    return _make_effective(con, kb, user, company, rev, eff, ip)


def confirm_opening(con, kb, user, company, data, ip=None):
    """Starts the ledger from the shareholding already in the company profile (an opening-balance transaction), instead of
    creating a second initial allotment. Share counts can be adjusted in the same step."""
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
                                           "share_class_id": data.get("share_class_id"), "request_id": data.get("request_id"),
                                           "notes": data.get("notes") or "Opening shareholding confirmed from the company profile"}, ip)


def tx_detail(con, kb, user, company, tx_id):
    """One transaction with its approvals, linked meeting and resolution, documents, tasks, events and audit trail."""
    cid = company["id"]
    t = _get_tx(con, company, tx_id)
    row = _tx_rows(con, cid, "AND id = ?", (t["id"],))[0]
    from . import documents as DOC
    from . import meetings as MT
    res = D.row(con, "SELECT id, title, status, resolution_type, approval_date FROM resolutions WHERE id = ?", (t["resolution_id"],)) if t["resolution_id"] else None
    mt = D.row(con, "SELECT id, title, meeting_date, status, meeting_type FROM meetings WHERE id = ?", (t["meeting_id"],)) if t["meeting_id"] else None
    users = {u["id"]: u["name"] for u in D.rows(con, "SELECT u.id, u.name FROM users u JOIN audit_log a ON a.user_id = u.id WHERE a.entity_id = ?", (t["id"],))}
    trail = [{"at": a["at"], "action": a["action"].split(".", 1)[-1], "by": users.get(a["user_id"]), "detail": D.jload(a["detail_json"])}
             for a in D.rows(con, "SELECT * FROM audit_log WHERE company_id = ? AND entity IN ('share_transaction') AND entity_id = ? ORDER BY at, rowid",
                             (cid, t["id"]))]
    preview = None
    if t["status"] in OPEN:
        preview = preview_effect(con, cid, t["id"])
    can = AC.can(con, user, company, "governance.manage")
    admin = AC.can(con, user, company, "shares.correct")
    corr = t["transaction_type"] == "correction"
    actions = []
    if can and (admin or not corr):
        actions = {"draft": ["edit", "submit", "cancel"], "proposed": ["edit", "approve", "reject", "cancel"] + ([] if corr else ["effective"]),
                   "approved": ["effective", "reject", "cancel"], "effective": ["reverse"] if admin and t["transaction_type"] != "reversal" else []}.get(t["status"], [])
    return {"transaction": row, "resolution": res, "meeting": mt, "audit": trail, "preview": preview,
            "documents": DOC.for_records(con, company, [("share_transaction", t["id"])]),
            "tasks": MT.record_tasks(con, kb, user, company, t["id"]),
            "events": CE.listing(con, company, "share_transaction", t["id"]),
            "actions": actions, "can_manage": can, "can_admin": admin, "options": options()}


def preview_effect(con, company_id, tx_id):
    """The cap table now and as it would be if this pending transaction took effect (nothing is written)."""
    t = D.row(con, "SELECT * FROM share_transactions WHERE id = ? AND company_id = ?", (tx_id, company_id))
    before = cap_table(con, company_id)
    after = cap_table(con, company_id, extra_tx=tx_id, extra_date=t["effective_date"] or t["transaction_date"])
    neg = _check_never_negative(con, company_id, tx_id, t["effective_date"] or t["transaction_date"])
    rows = {}
    for r in before["rows"]:
        rows[r["id"]] = {"id": r["id"], "name": r["name"], "shares_before": r["shares"], "percentage_before": r["percentage"],
                         "shares_after": 0, "percentage_after": 0.0}
    for r in after["rows"]:
        rows.setdefault(r["id"], {"id": r["id"], "name": r["name"], "shares_before": 0, "percentage_before": 0.0})
        rows[r["id"]].update(shares_after=r["shares"], percentage_after=r["percentage"])
    for r in rows.values():
        r["shares_change"] = r["shares_after"] - r["shares_before"]
        r["percentage_change"] = round(r["percentage_after"] - r["percentage_before"], 2)
    return {"rows": list(rows.values()), "total_before": before["total_shares"], "total_after": after["total_shares"],
            "problem": f"{_names(con, company_id).get(neg[0])} would hold fewer than zero shares on {neg[1]}." if neg else None}


# ---------------------------------------------------------------- snapshots (OwnershipSnapshotService)
def _snapshot(con, company_id, date, tx_id, stype="transaction", by=None):
    ct = cap_table(con, company_id, date)
    own = [{"shareholder_id": r["id"], "name": r["name"], "class_id": c["class_id"], "class": c["class"], "shares": c["shares"],
            "class_percentage": c["class_percentage"], "percentage": r["percentage"]} for r in ct["rows"] for c in r["classes"]]
    sid = D.new_id()
    con.execute("INSERT INTO shareholding_snapshots(id, company_id, effective_date, transaction_id, total_shares, ownership_json, created_at, snapshot_type, "
                "class_totals_json, requested_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (sid, company_id, date, tx_id, ct["total_shares"], D.jdump(own), D.now(), stype,
                 D.jdump({c["id"]: c["issued"] for c in ct["classes"] if c["issued"]}), by))
    return sid


def snapshots(con, company_id):
    refs = {r["id"]: ref_of(r["ref_no"]) for r in D.rows(con, "SELECT id, ref_no FROM share_transactions WHERE company_id = ?", (company_id,))}
    return [{"id": s["id"], "date": s["effective_date"], "type": s["snapshot_type"] or "transaction", "transaction_ref": refs.get(s["transaction_id"]),
             "total_shares": s["total_shares"], "ownership": D.jload(s["ownership_json"]), "created_at": s["created_at"]}
            for s in D.rows(con, "SELECT * FROM shareholding_snapshots WHERE company_id = ? ORDER BY effective_date, created_at", (company_id,))]


def take_snapshot(con, user, company, data, ip=None):
    """A manually requested snapshot of ownership on a date (a derived record; it never changes ownership)."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    d = S.clean_date(data.get("as_of") or _today().isoformat(), "as_of", e, not_after=_today())
    if e:
        raise S.ValidationError(e)
    if not has_ledger(con, company["id"]):
        raise S.ValidationError({"as_of": "There is no share register yet."})
    with D.transaction(con):
        sid = _snapshot(con, company["id"], d, None, "manual", user["id"])
        D.audit(con, user["id"], company["id"], "share_snapshot.created", "shareholding_snapshot", sid, {"as_of": d}, ip)
    return sid


def periodic_snapshots(con, today=None):
    """Background job: one 'periodic' snapshot per company with a ledger at the end of each month (idempotent)."""
    today = today or _today()
    month_end = (today.replace(day=1) - dt.timedelta(days=1)).isoformat()
    made = 0
    for c in D.rows(con, f"SELECT DISTINCT company_id FROM share_transactions WHERE status IN {COUNTS} AND COALESCE(effective_date, transaction_date) <= ?",
                    (month_end,)):
        if D.row(con, "SELECT 1 FROM shareholding_snapshots WHERE company_id = ? AND snapshot_type = 'periodic' AND effective_date = ?", (c["company_id"], month_end)):
            continue
        with D.transaction(con):
            _snapshot(con, c["company_id"], month_end, None, "periodic")
        made += 1
    return made


def reconcile(con, company_id):
    """Compares every stored snapshot with ownership rebuilt from the ledger for the same date. A difference is not an
    error in itself: it means something was recorded later with an earlier effective date (for example a reversal).
    The transactions that explain it are listed."""
    names = _names(con, company_id)
    cls = {c["id"]: c["class_name"] for c in classes(con, company_id)}
    txs = {t["id"]: t for t in _tx_rows(con, company_id)}
    out = []
    for s in D.rows(con, "SELECT * FROM shareholding_snapshots WHERE company_id = ? ORDER BY effective_date, created_at", (company_id,)):
        stored = defaultdict(int)
        for o in D.jload(s["ownership_json"]) or []:
            k = (o["shareholder_id"], o.get("class_id"))
            stored[k] += o["shares"]
        ledger = holdings(con, company_id, s["effective_date"])
        if any(k[1] is None for k in stored):                   # older snapshots stored one row per holder without a class id
            agg = defaultdict(int)
            for (sid, _), q in ledger.items():
                agg[(sid, None)] += q
            ledger = dict(agg)
        diffs = [{"shareholder": names.get(k[0]), "class": cls.get(k[1]), "snapshot": stored.get(k, 0), "ledger": ledger.get(k, 0)}
                 for k in sorted(set(stored) | set(ledger), key=str) if stored.get(k, 0) != ledger.get(k, 0)]
        who = {k[0] for k in stored if stored.get(k, 0) != ledger.get(k, 0)} | {k[0] for k in ledger if stored.get(k, 0) != ledger.get(k, 0)}
        # an original that was reversed nets to zero with its reversal, so only the reversal is listed
        explained = [{"ref": t["ref"], "summary": t["summary"], "status_label": t["status_label"]} for t in txs.values()
                     if t["status"] == "effective" and t["id"] != s["transaction_id"] and (t["effective_date"] or t["date"]) <= s["effective_date"]
                     and (t["effective_at"] or "") >= s["created_at"] and any(p.get("shareholder_id") in who for p in t["parties"])]
        out.append({"id": s["id"], "date": s["effective_date"], "type": s["snapshot_type"] or "transaction", "matches": not diffs, "differences": diffs,
                    "explained_by": explained if diffs else []})
    return {"snapshots": out, "all_match": all(x["matches"] for x in out),
            "note": "Snapshots are kept as they were written. The ledger is the source of truth; differences show later entries dated earlier."}


def remove_sample(con, company_id):
    """Used by sample-data removal: drops ledger rows of a sample company."""
    con.execute("DELETE FROM shareholding_snapshots WHERE company_id = ?", (company_id,))
    con.execute("DELETE FROM share_transaction_parties WHERE transaction_id IN (SELECT id FROM share_transactions WHERE company_id = ?)", (company_id,))
    con.execute("UPDATE share_transactions SET reverses_id = NULL WHERE company_id = ?", (company_id,))
    con.execute("DELETE FROM share_transactions WHERE company_id = ?", (company_id,))
    con.execute("DELETE FROM share_classes WHERE company_id = ?", (company_id,))


def dashboard_contacts(con, company_id):
    """Every shareholder record of the company (with or without shares), for reports."""
    return [{"id": s["id"], "name": s["shareholder_name"]} for s in
            D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ? AND status = 'active' ORDER BY shareholder_name", (company_id,))]
