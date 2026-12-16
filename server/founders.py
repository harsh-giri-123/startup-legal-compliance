"""Founder Ownership Setup (Shareholders, Stage 1): a proposed split of ownership between the founders.

A plan is planning data, kept apart from the share ledger:
  * founder_ownership_plans / founder_ownership_allocations hold names, roles and intended percentages.
  * Nothing here writes share_transactions, snapshots or company_shareholders while a plan is a draft or proposed,
    so the cap table, the Phase 2 shareholder cache and the applicability engine are untouched.
  * convert() is the only bridge. After the user has given the allotment date, the face value and the number of shares
    and has confirmed the result, it records ONE initial allotment through shares.record() (ShareTransactionService),
    which applies the ledger's own checks and lifecycle. It reuses existing shareholder records (linked, or by name)
    and adds only the missing ones. The plan is kept, marked converted and linked to the transaction.

Percentages are held as integer hundredths of a percent (0..10000) in calculations, so totals are exact.
"""
from __future__ import annotations

import datetime as dt
import json

from . import access as AC
from . import db as D
from . import security as S
from . import shares as SH
from . import store as ST

MAX_FOUNDERS = 8          # one fixed, colour-blind-checked colour per founder in every chart
FULL = 10000              # 100.00 % in hundredths
TEMPLATES = [
    {"key": "solo", "label": "Solo founder", "split": [100], "description": "One founder owns the whole company."},
    {"key": "two", "label": "Two co-founders", "split": [50, 50], "description": "An equal split between two founders."},
    {"key": "three", "label": "Three co-founders", "split": [40, 30, 30], "description": "A lead founder with two equal partners."},
    {"key": "four", "label": "Four co-founders", "split": [40, 30, 20, 10], "description": "A stepped split across four founders."},
    {"key": "custom", "label": "Custom", "split": [], "description": "Set each founder's share yourself."},
]
TEMPLATE_NOTE = "These templates are illustrative starting points, not legal or financial advice."
ROLES = {"ceo": "CEO", "cto": "CTO", "coo": "COO", "cofounder": "Co-founder", "other": "Other"}
FOUNDER_TYPES = {"individual": "Individual", "corporate": "Company or other entity"}
STATUS = {"draft": "Draft", "proposed": "Proposed", "confirmed": "Confirmed", "converted": "Converted to shareholding"}
STATUS_HELP = {"draft": "Not finished yet. Nothing about your shareholding has changed.",
               "proposed": "Saved as your proposed founder ownership. It is a plan, not issued shares.",
               "confirmed": "Agreed by the founders. It is still a plan, not issued shares.",
               "converted": "Recorded as the company's initial shareholding. This proposal is kept as a record."}
PLAN_LABEL = "Proposed Founder Ownership"
DISCLAIMER = "This is a plan for how ownership will be divided. It is not issued shares and is not a register of members."
PHONE_RE = r"^[0-9+()\- ]{6,20}$"


def _hund(p):
    """A percentage (float) as integer hundredths."""
    return int(round(float(p or 0) * 100))


def _pct(h):
    return round(h / 100, 2)


# ---------------------------------------------------------------- reading
def _current(con, cid):
    return D.row(con, "SELECT * FROM founder_ownership_plans WHERE company_id = ? ORDER BY version_no DESC LIMIT 1", (cid,))


def _founders(con, plan_id):
    return D.rows(con, "SELECT * FROM founder_ownership_allocations WHERE plan_id = ? ORDER BY position", (plan_id,))


def _plan_out(con, p):
    fs = _founders(con, p["id"])
    total = sum(_hund(f["ownership_percentage"]) for f in fs)
    conv = D.jload(p["conversion_json"]) if p["conversion_json"] else None
    tx = None
    if p["converted_transaction_id"]:
        t = D.row(con, "SELECT ref_no, status FROM share_transactions WHERE id = ?", (p["converted_transaction_id"],))
        if t:
            tx = {"id": p["converted_transaction_id"], "ref": SH.ref_of(t["ref_no"]), "status": t["status"], "status_label": SH.TX_STATUS[t["status"]]}
    return {"id": p["id"], "version": p["version_no"], "status": p["status"], "status_label": STATUS[p["status"]], "status_help": STATUS_HELP[p["status"]],
            "label": PLAN_LABEL, "template": p["template_key"], "step": p["current_step"], "created_at": p["created_at"], "updated_at": p["updated_at"],
            "converted_at": p["converted_at"], "conversion": conv, "transaction": tx,
            "founders": [{"id": f["id"], "position": i, "full_name": f["full_name"], "founder_type": f["founder_type"],
                          "founder_type_label": FOUNDER_TYPES[f["founder_type"]], "email": f["email"], "phone": f["phone"],
                          "founder_role": f["founder_role"], "role_label": ROLES.get(f["founder_role"] or "", ""),
                          "ownership_percentage": _pct(_hund(f["ownership_percentage"])), "shareholder_id": f["shareholder_id"]}
                         for i, f in enumerate(fs)],
            "total_percentage": _pct(total), "unallocated_percentage": _pct(FULL - total), "complete": total == FULL and all(_hund(f["ownership_percentage"]) > 0 for f in fs)}


def _prefill(con, cid):
    """Founders suggested from the shareholders already in the company profile (linked, so no record is duplicated)."""
    out = []
    for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active' ORDER BY created_at, shareholder_name", (cid,))[:MAX_FOUNDERS]:
        out.append({"full_name": s["shareholder_name"], "founder_type": "individual" if s["shareholder_type"] == "individual" else "corporate",
                    "email": s.get("email"), "phone": s.get("phone"), "founder_role": None, "shareholder_id": s["id"],
                    "ownership_percentage": _pct(_hund(s["shareholding_percentage"])) if s["shareholding_percentage"] is not None else 0})
    return out


def _ledger_started(con, cid):
    return bool(D.row(con, "SELECT 1 FROM share_transactions WHERE company_id = ? AND status NOT IN ('rejected','withdrawn')", (cid,)))


def _legacy_counts(con, cid):
    return bool(D.row(con, "SELECT 1 FROM company_shareholders WHERE company_id = ? AND status = 'active' AND COALESCE(number_of_shares, 0) > 0", (cid,)))


def conversion_status(con, user, company, plan):
    """Whether "Convert to Shareholding" can be offered now, and in plain words why not."""
    cid, reasons = company["id"], []
    if not plan or plan["status"] not in ("proposed", "confirmed"):
        reasons.append("Save your proposed founder ownership first." if not plan or plan["status"] == "draft" else
                       "This proposal has already been converted.")
    if not company["incorporation_date"]:
        reasons.append("Your company isn't incorporated yet. Once it is, add the date of incorporation in Company Overview.")
    if _ledger_started(con, cid) and not (plan and plan["status"] == "converted"):
        reasons.append("A starting shareholding has already been recorded for this company, so this proposal can't be converted.")
    elif _legacy_counts(con, cid):
        reasons.append("Your company profile already lists share counts. Use \"I already have shareholding records\" to confirm them instead.")
    if not AC.can(con, user, company, "governance.manage"):
        reasons.append("Your role doesn't allow recording shareholdings. Ask an administrator.")
    return {"available": not reasons, "reasons": reasons}


def get(con, user, company):
    cid = company["id"]
    p = _current(con, cid)
    cls = SH.default_class(con, cid, create=False)
    return {"plan": _plan_out(con, p) if p else None, "prefill": None if p else _prefill(con, cid),
            "templates": TEMPLATES, "template_note": TEMPLATE_NOTE, "roles": ROLES, "founder_types": FOUNDER_TYPES, "max_founders": MAX_FOUNDERS,
            "disclaimer": DISCLAIMER, "label": PLAN_LABEL,
            "company": {"name": company["company_name"], "incorporated": bool(company["incorporation_date"]),
                        "incorporation_date": company["incorporation_date"], "authorised_capital": company["authorised_share_capital"],
                        "paid_up_capital": company["paid_up_share_capital"], "face_value": cls["face_value"] if cls else None},
            "ledger_started": _ledger_started(con, cid),
            "conversion": conversion_status(con, user, company, p),
            "can_manage": AC.can(con, user, company, "governance.manage")}


# ---------------------------------------------------------------- saving (draft / proposed)
def _clean_founders(con, cid, raw, e):
    holders = {r["id"] for r in D.rows(con, "SELECT id FROM company_shareholders WHERE company_id = ? AND status = 'active'", (cid,))}
    if not isinstance(raw, list) or not raw:
        e["founders"] = "Add at least one founder."
        return []
    if len(raw) > MAX_FOUNDERS:
        e["founders"] = f"Add up to {MAX_FOUNDERS} founders here. Other shareholders can be added later in the share register."
        return []
    out, names, links = [], set(), set()
    for i, f in enumerate(raw):
        if not isinstance(f, dict):
            e[f"founders[{i}]"] = "Invalid founder."
            continue
        fe = {}
        name = S.clean_text(f.get("full_name"), "full_name", fe, required=True, max_len=150)
        ftype = S.clean_enum(f.get("founder_type") or "individual", "founder_type", fe, list(FOUNDER_TYPES))
        email = S.clean_text(f.get("email"), "email", fe, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address.")
        phone = S.clean_text(f.get("phone"), "phone", fe, max_len=20, pattern=PHONE_RE, pattern_msg="Enter a valid phone number.")
        role = S.clean_enum(f.get("founder_role") or None, "founder_role", fe, list(ROLES))
        pct = S.clean_float(f.get("ownership_percentage") if f.get("ownership_percentage") not in (None, "") else 0, "ownership_percentage", fe, min_v=0, max_v=100)
        if pct is not None and abs(pct * 100 - round(pct * 100)) > 1e-6:
            fe["ownership_percentage"] = "Use at most two decimal places."
        sid = f.get("shareholder_id") or None
        if sid is not None and sid not in holders:
            fe["shareholder_id"] = "Choose a shareholder of this company."
        if name:
            if name.lower() in names:
                fe["full_name"] = "Two founders have the same name. Make each name distinct."
            names.add(name.lower())
        if sid:
            if sid in links:
                fe["shareholder_id"] = "Two founders are linked to the same shareholder record."
            links.add(sid)
        for k, v in fe.items():
            e[f"founders[{i}].{k}"] = v
        out.append({"id": f.get("id") if isinstance(f.get("id"), str) else None, "full_name": name, "founder_type": ftype or "individual",
                    "email": email, "phone": phone, "founder_role": role, "h": _hund(pct or 0), "shareholder_id": sid})
    return out


def _signature(rows):
    return [(r["full_name"], r["founder_type"], r["email"], r["phone"], r["founder_role"], r["h"], r["shareholder_id"]) for r in rows]


def save(con, user, company, data, ip=None):
    """Creates or updates the company's current proposed-ownership plan.
    status 'draft' keeps work in progress (allocations may be below 100%); 'proposed' needs exactly 100%, each founder > 0.
    Allocations above 100% are always refused. A converted plan is a record and can't be changed."""
    AC.require(con, user, company, "governance.manage")
    cid = company["id"]
    data = data if isinstance(data, dict) else {}
    e = {}
    want = S.clean_enum(data.get("status") or "draft", "status", e, ["draft", "proposed"])
    tpl = S.clean_enum(data.get("template") or None, "template", e, [t["key"] for t in TEMPLATES])
    step = S.clean_int(data.get("step") or 1, "step", e, min_v=1, max_v=4)
    rows = _clean_founders(con, cid, data.get("founders"), e)
    total = sum(r["h"] for r in rows)
    if not e and total > FULL:
        e["total"] = f"The founders' shares add up to {_pct(total):g}%. Reduce them so the total is no more than 100%."
    if not e and want == "proposed":
        if total < FULL:
            e["total"] = f"{_pct(FULL - total):g}% of the company isn't allocated yet. Allocate it before saving the proposal."
        elif any(r["h"] <= 0 for r in rows):
            e["founders"] = "Every founder needs some ownership. Give them a share, or remove them."
    if e:
        raise S.ValidationError(e)
    now = D.now()
    with D.transaction(con):
        p = _current(con, cid)                       # re-read under the write lock
        if p and p["status"] == "converted":
            raise S.ValidationError({"status": "This proposal has been converted into shareholding and is kept as a record. "
                                               "Change holdings by recording share transactions."})
        if not p:
            pid = D.new_id()
            con.execute("INSERT INTO founder_ownership_plans(id, company_id, version_no, status, template_key, current_step, created_by, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (pid, cid, 1, want, tpl, step or 1, user["id"], now, now))
            before, status, created = None, want, True
        else:
            pid, created = p["id"], False
            old = _founders(con, pid)
            before = _signature([{**o, "h": _hund(o["ownership_percentage"])} for o in old])
            unchanged = before == _signature(rows)
            # opening a saved proposal and stepping through it without changes keeps it proposed
            status = want if want == "proposed" or p["status"] == "draft" or not unchanged else p["status"]
            con.execute("UPDATE founder_ownership_plans SET status = ?, template_key = ?, current_step = ?, updated_at = ? WHERE id = ?",
                        (status, tpl if tpl is not None else p["template_key"], step or p["current_step"], now if not unchanged or status != p["status"] else p["updated_at"], pid))
        keep = {o["id"]: o for o in _founders(con, pid)}
        con.execute("DELETE FROM founder_ownership_allocations WHERE plan_id = ?", (pid,))
        for i, r in enumerate(rows):
            fid = r["id"] if r["id"] in keep else D.new_id()
            con.execute("INSERT INTO founder_ownership_allocations(id, plan_id, company_id, position, full_name, founder_type, email, phone, founder_role, "
                        "ownership_percentage, shareholder_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (fid, pid, cid, i, r["full_name"], r["founder_type"], r["email"], r["phone"], r["founder_role"], _pct(r["h"]), r["shareholder_id"],
                         keep[fid]["created_at"] if fid in keep else now, now))
        if created or before != _signature(rows) or (p and status != p["status"]):
            D.audit(con, user["id"], cid, "founder_ownership.saved", "founder_ownership_plan", pid,
                    {"status": status, "founders": [[r["full_name"], _pct(r["h"])] for r in rows], "total": _pct(total)}, ip)
    return get(con, user, company)


# ---------------------------------------------------------------- conversion into the share ledger
def _split(total_shares, alloc):
    """Shares per founder from percentages: floor, then the largest remainders get the leftover shares (ties: list order)."""
    base = [total_shares * h // FULL for h in alloc]
    rem = sorted(range(len(alloc)), key=lambda i: (-(total_shares * alloc[i] % FULL), i))
    for i in rem[:total_shares - sum(base)]:
        base[i] += 1
    return base


def _conversion_inputs(con, user, company, data, need_confirm):
    cid = company["id"]
    p = _current(con, cid)
    st = conversion_status(con, user, company, p)
    if not st["available"]:
        raise S.ValidationError({"conversion": " ".join(st["reasons"])})
    data = data if isinstance(data, dict) else {}
    e = {}
    date = S.clean_date(data.get("allotment_date"), "allotment_date", e, required=True, not_after=dt.date.today())
    if date and date < company["incorporation_date"]:
        e["allotment_date"] = "Can't be before the date of incorporation."
    face = S.clean_float(data.get("face_value"), "face_value", e, min_v=0.01, max_v=10 ** 6)
    if face is None and "face_value" not in e:
        e["face_value"] = "Enter the face value of one share, for example ₹10."
    total = S.clean_int(data.get("total_shares"), "total_shares", e, required=True, min_v=1, max_v=10 ** 12)
    cls = SH.default_class(con, cid, create=False)
    if face and cls and cls["face_value"] and abs(cls["face_value"] - face) > 1e-9:
        e["face_value"] = f"Your share class already has a face value of ₹{cls['face_value']:g}. Use the same value."
    fs = _founders(con, p["id"])
    alloc = [_hund(f["ownership_percentage"]) for f in fs]
    if e:
        raise S.ValidationError(e)
    suggested = _split(total, alloc)
    chosen = list(suggested)
    over = data.get("shares") if isinstance(data.get("shares"), dict) else {}
    for i, f in enumerate(fs):
        if f["id"] in over:
            q = S.clean_int(over[f["id"]], f"shares.{f['id']}", e, required=True, min_v=1, max_v=10 ** 12)
            if q is not None:
                chosen[i] = q
    if not e and sum(chosen) != total:
        e["shares"] = f"The founders' shares add up to {sum(chosen):,}, not the {total:,} shares you are issuing. Adjust them so they match."
    if not e and any(q < 1 for q in chosen):
        e["total_shares"] = "That is too few shares to give every founder at least one. Increase the number of shares."
    if need_confirm and data.get("confirm") is not True:
        e["confirm"] = "Confirm that these shares were issued to the founders on this date."
    rows = []
    for i, f in enumerate(fs):
        res = round(chosen[i] * 100 / total, 2) if total else 0
        rows.append({"id": f["id"], "full_name": f["full_name"], "role_label": ROLES.get(f["founder_role"] or "", ""), "position": i,
                     "proposed_percentage": _pct(alloc[i]), "suggested_shares": suggested[i], "shares": chosen[i], "resulting_percentage": res,
                     "nominal_value": round(chosen[i] * face, 2) if face else None, "differs": abs(res - _pct(alloc[i])) >= 0.005})
    warnings = []
    if any(r["differs"] for r in rows):
        warnings.append("With this number of shares, some percentages can't match the proposal exactly. The ledger will use the share counts shown.")
    auth, nominal = company["authorised_share_capital"], round(total * face, 2) if face else None
    capital_error = None
    if auth is not None and nominal is not None and nominal > auth + 0.005:
        capital_error = (f"Issuing {total:,} shares of ₹{face:g} is ₹{nominal:,.0f} of capital, above the authorised capital of ₹{auth:,.0f} in your company profile. "
                         "Use fewer shares or a lower face value, or update the profile if it is out of date.")
    if auth is None:
        warnings.append("Your company profile has no authorised capital, so we can't check these shares against it.")
    return p, fs, {"allotment_date": date, "face_value": face, "total_shares": total, "nominal_capital": nominal, "rows": rows,
                   "warnings": warnings, "capital_error": capital_error, "errors": e}


def preview(con, user, company, data):
    """The share allocation a conversion would record, for review. Changes nothing."""
    AC.require(con, user, company, "governance.manage")
    _, _, out = _conversion_inputs(con, user, company, data, need_confirm=False)
    e = out.pop("errors")
    out["shares_error"] = e.pop("shares", None)       # shown beside the table, so the user can keep correcting the counts
    if e:
        raise S.ValidationError(e)
    return out


def convert(con, kb, user, company, data, ip=None):
    """Records the proposal as the company's initial allotment through the share ledger, after explicit confirmation.
    Existing shareholder records are reused (linked, else matched by name); only missing founders get a new record."""
    AC.require(con, user, company, "governance.manage")
    cid = company["id"]
    with D.transaction(con):                         # holders, the allotment and the plan update commit together
        p, fs, out = _conversion_inputs(con, user, company, data, need_confirm=True)
        e = out["errors"]
        if out["capital_error"]:
            e["authorised_capital"] = out["capital_error"]
        if e:
            raise S.ValidationError(e)
        active = D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ? AND status = 'active'", (cid,))
        by_id, by_name = {a["id"] for a in active}, {a["shareholder_name"].lower(): a["id"] for a in active}
        parties, linked = [], []
        for f, r in zip(fs, out["rows"]):
            sid = f["shareholder_id"] if f["shareholder_id"] in by_id else by_name.get(f["full_name"].lower())
            linked.append(sid)
            who = {"shareholder_id": sid} if sid else {"new_holder": {"shareholder_name": f["full_name"],
                                                                       "shareholder_type": "individual" if f["founder_type"] == "individual" else "company",
                                                                       "email": f["email"], "phone": f["phone"], "holder_category": "founder"}}
            parties.append({**who, "role": "holder", "quantity": r["shares"]})
        rec = SH.record(con, kb, user, company, {
            "transaction_type": "initial_allotment", "transaction_date": out["allotment_date"], "face_value": out["face_value"],
            "issue_price": out["face_value"], "parties": parties, "request_id": f"founders-{p['id']}",
            "notes": f"Initial shareholding converted from {PLAN_LABEL} (version {p['version_no']})"}, ip)
        tx_parties = D.rows(con, "SELECT shareholder_id FROM share_transaction_parties WHERE transaction_id = ? ORDER BY rowid", (rec["id"],))
        holders = [tp["shareholder_id"] for tp in tx_parties]
        for f, sid in zip(fs, holders):
            if not f["shareholder_id"]:                 # remember which record each founder became; percentages are left as proposed
                con.execute("UPDATE founder_ownership_allocations SET shareholder_id = ? WHERE id = ?", (sid, f["id"]))
        conv = {"allotment_date": out["allotment_date"], "face_value": out["face_value"], "total_shares": out["total_shares"],
                "nominal_capital": out["nominal_capital"],
                "founders": [{"allocation_id": f["id"], "shareholder_id": sid, "shares": r["shares"], "reused_record": bool(was)}
                             for f, r, sid, was in zip(fs, out["rows"], holders, linked)]}
        now = D.now()
        con.execute("UPDATE founder_ownership_plans SET status = 'converted', converted_transaction_id = ?, converted_at = ?, converted_by = ?, "
                    "conversion_json = ?, updated_at = ? WHERE id = ?", (rec["id"], now, user["id"], json.dumps(conv), now, p["id"]))
        D.audit(con, user["id"], cid, "founder_ownership.converted", "founder_ownership_plan", p["id"],
                {"transaction": rec["ref"], "total_shares": out["total_shares"], "face_value": out["face_value"]}, ip)
    return {"transaction": {"id": rec["id"], "ref": rec["ref"]}, "warnings": rec.get("warnings", []) + out["warnings"], "event": rec.get("event")}
