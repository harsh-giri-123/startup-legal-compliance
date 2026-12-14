"""Data access with access control and server-side validation. Every company read/write goes through company_for()."""
from __future__ import annotations

import datetime as dt

from . import assessment as A
from . import db as D
from . import security as S
from .kb import report_category
from .questionnaire import BY_ID as QUESTIONS, context as q_context, present as q_present, validate as q_validate, visible as q_visible


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


SESSION_DAYS = 14
LOCK_AFTER, LOCK_MINUTES = 8, 15

STATES = ["Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
          "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
          "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab",
          "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"]
INDUSTRIES = ["Software & Technology", "Fintech", "Healthcare & Life sciences", "E-commerce & Retail", "Education",
              "Manufacturing", "Agriculture & Food", "Media & Entertainment", "Logistics & Mobility", "Energy & Climate",
              "Professional services", "Other"]
DESIGNATIONS = ["Director", "Managing Director", "Whole-time Director", "Additional Director", "Nominee Director", "Independent Director"]
SH_TYPES = ["individual", "company", "llp", "fund", "trust", "other"]
YNU = ["yes", "no", "unknown"]
COMPANY_TYPES = [{"value": "PRIVATE_LIMITED", "label": "Private Limited Company", "available": True, "note": ""},
                 {"value": "OPC", "label": "One Person Company", "available": False,
                  "note": "Not available yet. Our legal database doesn't cover One Person Company rules fully, so we won't apply Private Limited rules to it."}]


def today():
    return dt.date.today()


# ---------------------------------------------------------------- accounts
def register(con, email, password, name, ip=None):
    e = {}
    email = S.clean_text(email, "email", e, required=True, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address.")
    name = S.clean_text(name, "name", e, required=True, max_len=100)
    if not isinstance(password, str) or len(password) < 10 or len(password) > 200:
        e["password"] = "Use at least 10 characters."
    if e:
        raise S.ValidationError(e)
    email = email.lower()
    with D.transaction(con):
        if D.row(con, "SELECT 1 FROM users WHERE email = ?", (email,)):
            raise S.ValidationError({"email": "An account with this email already exists. Sign in instead."})
        uid, oid, ts = D.new_id(), D.new_id(), D.now()
        con.execute("INSERT INTO users(id, email, name, password_hash, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                    (uid, email, name, S.hash_password(password), ts, ts))
        con.execute("INSERT INTO organisations(id, name, created_at) VALUES (?,?,?)", (oid, f"{name}'s workspace", ts))
        con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES (?,?,?,?,?)", (oid, uid, "owner", "administrator", ts))
        D.audit(con, uid, None, "user.register", "user", uid, None, ip, oid)
    return D.row(con, "SELECT * FROM users WHERE id = ?", (uid,))


def authenticate(con, email, password, ip=None):
    email = (email or "").strip().lower()[:254]
    u = D.row(con, "SELECT * FROM users WHERE email = ?", (email,))
    if not u:
        S.verify_password(password or "", S.DUMMY_HASH)
        raise Forbidden("Email or password is incorrect.")
    if u["locked_until"] and u["locked_until"] > D.now():
        raise Forbidden("Too many failed attempts. Try again in a few minutes.")
    if not S.verify_password(password or "", u["password_hash"]):
        # committed before raising: the failure count must survive the error response
        with D.transaction(con):
            n = D.row(con, "SELECT failed_logins FROM users WHERE id = ?", (u["id"],))["failed_logins"] + 1
            lock = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=LOCK_MINUTES)).replace(microsecond=0).isoformat() if n >= LOCK_AFTER else None
            con.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?", (0 if lock else n, lock, u["id"]))
            D.audit(con, u["id"], None, "user.login_failed", "user", u["id"], {"locked": bool(lock)}, ip)
        raise Forbidden("Email or password is incorrect.")
    with D.transaction(con):
        con.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = ? WHERE id = ?", (D.now(), u["id"]))
        D.audit(con, u["id"], None, "user.login", "user", u["id"], None, ip)
    return u


def create_session(con, user_id, ua, ip):
    token, csrf = S.new_token(), S.new_token()
    ts = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    with D.transaction(con):
        con.execute("DELETE FROM sessions WHERE expires_at < ?", (ts.isoformat(),))
        con.execute("INSERT INTO sessions(id, user_id, csrf_token, created_at, expires_at, last_seen_at, user_agent, ip) VALUES (?,?,?,?,?,?,?,?)",
                    (S.token_id(token), user_id, csrf, ts.isoformat(), (ts + dt.timedelta(days=SESSION_DAYS)).isoformat(),
                     ts.isoformat(), (ua or "")[:200], ip))
    return token, csrf


def session_user(con, token):
    if not token:
        return None, None
    s = D.row(con, "SELECT * FROM sessions WHERE id = ?", (S.token_id(token),))
    if not s or s["expires_at"] < D.now():
        return None, None
    u = D.row(con, "SELECT id, email, name, role, created_at FROM users WHERE id = ?", (s["user_id"],))
    return u, s


def end_session(con, token):
    with D.transaction(con):
        con.execute("DELETE FROM sessions WHERE id = ?", (S.token_id(token),))


def org_of(con, user_id):
    r = D.row(con, "SELECT organisation_id FROM organisation_members WHERE user_id = ? ORDER BY created_at LIMIT 1", (user_id,))
    return r["organisation_id"]


# ---------------------------------------------------------------- access control
def company_for(con, user, company_id):
    """The only way to load a company for a user. Unknown, foreign or archived companies all give 404."""
    if not isinstance(company_id, str) or len(company_id) > 64:
        raise NotFound()
    c = D.row(con, "SELECT c.* FROM companies c JOIN organisation_members m ON m.organisation_id = c.organisation_id "
                   "WHERE c.id = ? AND m.user_id = ? AND c.company_status = 'active'", (company_id, user["id"]))
    if not c:
        raise NotFound()
    return c


def editable(con, user, company_id):
    """company_for() plus the 'company.edit' permission (administrators and compliance managers)."""
    from . import access as AC
    c = company_for(con, user, company_id)
    AC.require(con, user, c, "company.edit")
    return c


def list_companies(con, user):
    cs = D.rows(con, "SELECT c.* FROM companies c JOIN organisation_members m ON m.organisation_id = c.organisation_id "
                     "WHERE m.user_id = ? AND c.company_status = 'active' ORDER BY c.is_sample, c.created_at", (user["id"],))
    for c in cs:
        a = A.latest_completed(con, c["id"])
        c["assessment"] = {"version": a["assessment_version"], "completed_at": a["completed_at"],
                           "summary": D.jload(a["summary_json"])} if a else None
    return cs


# ---------------------------------------------------------------- validation
def _company_fields(data, e, partial=False):
    out = {}

    def has(k):
        return (not partial) or k in data
    if has("company_name"):
        out["company_name"] = S.clean_text(data.get("company_name"), "company_name", e, required=True, max_len=150)
    if has("company_type"):
        t = S.clean_enum(data.get("company_type"), "company_type", e, ["PRIVATE_LIMITED", "OPC"], required=True)
        if t == "OPC":
            e["company_type"] = COMPANY_TYPES[1]["note"]
        out["company_type"] = t
    if has("cin"):
        out["cin"] = S.clean_text((data.get("cin") or "").upper() or None, "cin", e, max_len=21, pattern=S.CIN_RE,
                                  pattern_msg="A CIN has 21 characters, e.g. U62011KA2026PTC123456.")
    if has("incorporation_date"):
        out["incorporation_date"] = S.clean_date(data.get("incorporation_date"), "incorporation_date", e, not_after=today(), not_before="1956-01-01")
    for k, n in (("registered_address", 300), ("registered_city", 80), ("nature_of_business", 300)):
        if has(k):
            out[k] = S.clean_text(data.get(k), k, e, max_len=n, multiline=(k == "registered_address"))
    if has("registered_state"):
        out["registered_state"] = S.clean_enum(data.get("registered_state"), "registered_state", e, STATES)
    if has("industry"):
        out["industry"] = S.clean_enum(data.get("industry"), "industry", e, INDUSTRIES)
    if has("pin_code"):
        out["pin_code"] = S.clean_text(data.get("pin_code"), "pin_code", e, max_len=6, pattern=S.PIN_RE, pattern_msg="A PIN code has 6 digits.")
    for k in ("paid_up_share_capital", "authorised_share_capital"):
        if has(k):
            out[k] = S.clean_int(data.get(k), k, e)
    if has("employee_count"):
        out["employee_count"] = S.clean_int(data.get("employee_count"), "employee_count", e, max_v=10_000_000)
    for k in ("external_investment", "shares_issued_after_incorporation", "has_borrowings", "has_employees"):
        if has(k):
            out[k] = S.clean_enum(data.get(k), k, e, YNU)
    a, p = out.get("authorised_share_capital"), out.get("paid_up_share_capital")
    if a is not None and p is not None and p > a:
        e["paid_up_share_capital"] = "Paid-up capital cannot be more than authorised capital."
    return out


def _director_fields(data, e, inc=None):
    out = {"full_name": S.clean_text(data.get("full_name"), "full_name", e, required=True, max_len=120),
           "din": S.clean_text(data.get("din"), "din", e, max_len=8, pattern=S.DIN_RE, pattern_msg="A DIN has 8 digits."),
           "designation": S.clean_enum(data.get("designation") or "Director", "designation", e, DESIGNATIONS),
           "appointment_date": S.clean_date(data.get("appointment_date"), "appointment_date", e, not_after=today() + dt.timedelta(days=366)),
           "email": S.clean_text(data.get("email"), "email", e, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address."),
           "status": S.clean_enum(data.get("status") or "active", "status", e, ["active", "resigned"]),
           "cessation_date": S.clean_date(data.get("cessation_date"), "cessation_date", e, not_after=today() + dt.timedelta(days=366))}
    r = S.clean_bool(data.get("is_resident_director"), "is_resident_director", e)
    out["is_resident_director"] = None if r is None else int(r)
    if out["status"] == "resigned" and not out["cessation_date"]:
        e["cessation_date"] = "Add the date the director stepped down."
    if out["status"] == "active":
        out["cessation_date"] = None
    if out["cessation_date"] and out["appointment_date"] and out["cessation_date"] < out["appointment_date"]:
        e["cessation_date"] = "Cannot be before the appointment date."
    return out


def _shareholder_fields(data, e):
    return {"shareholder_name": S.clean_text(data.get("shareholder_name"), "shareholder_name", e, required=True, max_len=150),
            "shareholder_type": S.clean_enum(data.get("shareholder_type") or "individual", "shareholder_type", e, SH_TYPES),
            "number_of_shares": S.clean_int(data.get("number_of_shares"), "number_of_shares", e, max_v=10 ** 12),
            "shareholding_percentage": S.clean_float(data.get("shareholding_percentage"), "shareholding_percentage", e),
            "date_of_acquisition": S.clean_date(data.get("date_of_acquisition"), "date_of_acquisition", e, not_after=today())}


FIN_INT = ["turnover", "other_income", "paid_up_capital", "outstanding_borrowings", "bank_borrowings", "max_bank_borrowings",
           "deposits", "employee_count"]
FIN_SIGNED = ["reserves_and_surplus", "net_worth", "net_profit"]


def _financial_fields(data, e):
    fy = S.check_fy(data.get("financial_year"), "financial_year", e)
    if fy:
        from .facts import fy_label
        if fy > fy_label(today()):
            e["financial_year"] = "Future financial years can't be recorded yet."
    out = {"financial_year": fy,
           "data_status": S.clean_enum(data.get("data_status"), "data_status", e, ["no_revenue", "actual", "estimate", "unavailable"], required=True)}
    for k in FIN_INT:
        out[k] = S.clean_int(data.get(k), k, e, max_v=10 ** 14)
    for k in FIN_SIGNED:
        out[k] = S.clean_int(data.get(k), k, e, min_v=-(10 ** 14), max_v=10 ** 14)
    if out["data_status"] == "no_revenue":
        for k in ("turnover",):
            if out[k] not in (None, 0):
                e[k] = "You chose 'No revenue yet', so turnover should be 0."
        out["turnover"] = 0
    return out


def _check_ownership(con, company_id, exclude_id=None, adding=None):
    sh = D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active'", (company_id,))
    total = sum(s["shareholding_percentage"] or 0 for s in sh if s["id"] != exclude_id) + (adding or 0)
    if total > 100.01:
        raise S.ValidationError({"shareholding_percentage": f"Ownership would add up to {total:.2f}%. It cannot exceed 100%."})


# ---------------------------------------------------------------- reassessment hook
def reassess(con, kb, company, user_id, reason, ip=None):
    """Called inside the write transaction after any change. Runs only once a first assessment exists."""
    if not A.latest_completed(con, company["id"]):
        return None
    res = A.run(con, kb, company["id"], user_id, "profile_update", reason)
    D.audit(con, user_id, company["id"], "assessment.reassessed" if res["created"] else "assessment.no_change", "assessment",
            res["assessment"]["id"], {"reason": reason, "changes": len(res["changes"])}, ip)
    from . import tasks as T
    T.sync(con, kb, company["id"], user_id, reason=reason)
    return {"created": res["created"], "version": res["assessment"]["assessment_version"], "changes": res["changes"]}


# ---------------------------------------------------------------- companies
def create_company(con, kb, user, data, ip=None):
    e = {}
    fields = _company_fields(data, e)
    dirs, shs, fins = [], [], []
    for i, d in enumerate((data.get("directors") or [])[:50]):
        de = {}
        dirs.append(_director_fields(d if isinstance(d, dict) else {}, de))
        for k, v in de.items():
            e[f"directors[{i}].{k}"] = v
    for i, s in enumerate((data.get("shareholders") or [])[:200]):
        se = {}
        shs.append(_shareholder_fields(s if isinstance(s, dict) else {}, se))
        for k, v in se.items():
            e[f"shareholders[{i}].{k}"] = v
    if sum(s["shareholding_percentage"] or 0 for s in shs) > 100.01:
        e["shareholders"] = "Ownership adds up to more than 100%."
    seen = set()
    for i, f in enumerate((data.get("financials") or [])[:20]):
        fe = {}
        ff = _financial_fields(f if isinstance(f, dict) else {}, fe)
        if ff["financial_year"] in seen:
            fe["financial_year"] = "This financial year is entered twice."
        seen.add(ff["financial_year"])
        fins.append(ff)
        for k, v in fe.items():
            e[f"financials[{i}].{k}"] = v
    if e:
        raise S.ValidationError(e)
    org = org_of(con, user["id"])
    cid, ts = D.new_id(), D.now()
    with D.transaction(con):
        cols = list(fields)
        con.execute(f"INSERT INTO companies(id, organisation_id, created_by, created_at, updated_at, {', '.join(cols)}) "
                    f"VALUES (?,?,?,?,?,{','.join('?' * len(cols))})", (cid, org, user["id"], ts, ts, *[fields[k] for k in cols]))
        for d in dirs:
            _insert(con, "company_directors", {**d, "company_id": cid})
        for s in shs:
            _insert(con, "company_shareholders", {**s, "company_id": cid})
        for f in fins:
            _insert(con, "company_financial_profiles", {**f, "company_id": cid}, ts_cols=("last_updated",))
        A.ensure_draft(con, cid, user["id"])
        D.audit(con, user["id"], cid, "company.create", "company", cid, {"name": fields["company_name"]}, ip, org)
    return get_profile(con, user, cid)


def _insert(con, table, data, ts_cols=("created_at", "updated_at")):
    rid, ts = D.new_id(), D.now()
    row = {"id": rid, **data, **{c: ts for c in ts_cols}}
    con.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    return rid


def ownership_summary(sh):
    act = [s for s in sh if s["status"] == "active"]
    known_pct = all(s["shareholding_percentage"] is not None for s in act)
    total_shares = sum(s["number_of_shares"] or 0 for s in act)
    rows = []
    for s in act:
        pct = s["shareholding_percentage"]
        basis = "entered"
        if pct is None and total_shares and all(x["number_of_shares"] is not None for x in act):
            pct, basis = round(100 * s["number_of_shares"] / total_shares, 2), "from shares recorded"
        rows.append({"id": s["id"], "name": s["shareholder_name"], "type": s["shareholder_type"], "percentage": pct, "basis": basis})
    total = round(sum(r["percentage"] or 0 for r in rows), 2)
    return {"rows": rows, "total": total, "complete": known_pct and bool(act) and abs(total - 100) <= 0.01,
            "message": None if not act else ("Ownership adds up to 100%." if abs(total - 100) <= 0.01 else
                                             f"Ownership recorded so far adds up to {total:g}%. You can complete it later.")}


def get_profile(con, user, company_id):
    c = company_for(con, user, company_id)
    _, dirs, sh, fin = A.load_company_bundle(con, company_id)
    a = A.latest_completed(con, company_id)
    return {"company": c, "directors": [d for d in dirs if d["status"] != "removed"],
            "shareholders": [s for s in sh if s["status"] == "active"], "financials": fin,
            "ownership": ownership_summary(sh),
            "assessment": {"version": a["assessment_version"], "completed_at": a["completed_at"]} if a else None}


def update_company(con, kb, user, company_id, data, ip=None):
    c = editable(con, user, company_id)
    e = {}
    fields = _company_fields(data, e, partial=True)
    if "authorised_share_capital" not in fields and fields.get("paid_up_share_capital") is not None and c["authorised_share_capital"] is not None \
            and fields["paid_up_share_capital"] > c["authorised_share_capital"]:
        e["paid_up_share_capital"] = "Paid-up capital cannot be more than authorised capital."
    if e:
        raise S.ValidationError(e)
    changed = [k for k, v in fields.items() if c[k] != v]
    if not changed:
        return {"profile": get_profile(con, user, company_id), "reassessment": None}
    with D.transaction(con):
        con.execute(f"UPDATE companies SET {', '.join(k + ' = ?' for k in changed)}, updated_at = ? WHERE id = ?",
                    (*[fields[k] for k in changed], D.now(), company_id))
        D.audit(con, user["id"], company_id, "company.update", "company", company_id,
                {k: {"from": c[k], "to": fields[k]} for k in changed}, ip)
        ra = reassess(con, kb, c, user["id"], "Company profile updated: " + ", ".join(k.replace("_", " ") for k in changed), ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def _child(con, table, company_id, rid):
    r = D.row(con, f"SELECT * FROM {table} WHERE id = ? AND company_id = ?", (rid, company_id))
    if not r:
        raise NotFound()
    return r


def save_director(con, kb, user, company_id, data, did=None, ip=None):
    c = editable(con, user, company_id)
    e = {}
    f = _director_fields(data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        if did:
            old = _child(con, "company_directors", company_id, did)
            if old["status"] == "removed":
                raise NotFound()
            con.execute(f"UPDATE company_directors SET {', '.join(k + ' = ?' for k in f)}, updated_at = ? WHERE id = ?",
                        (*f.values(), D.now(), did))
            what = "resigned" if f["status"] == "resigned" and old["status"] != "resigned" else "updated"
        else:
            did = _insert(con, "company_directors", {**f, "company_id": company_id})
            what = "added"
        D.audit(con, user["id"], company_id, f"director.{what}", "director", did, {"name": f["full_name"]}, ip)
        ra = reassess(con, kb, c, user["id"], f"Director {what}: {f['full_name']}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def remove_director(con, kb, user, company_id, did, ip=None):
    c = editable(con, user, company_id)
    with D.transaction(con):
        old = _child(con, "company_directors", company_id, did)
        con.execute("UPDATE company_directors SET status = 'removed', updated_at = ? WHERE id = ?", (D.now(), did))
        D.audit(con, user["id"], company_id, "director.removed_from_profile", "director", did, {"name": old["full_name"]}, ip)
        ra = reassess(con, kb, c, user["id"], f"Director removed from profile: {old['full_name']}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def save_shareholder(con, kb, user, company_id, data, sid=None, ip=None):
    c = editable(con, user, company_id)
    e = {}
    f = _shareholder_fields(data, e)
    if e:
        raise S.ValidationError(e)
    from . import shares as SH
    ledger = SH.has_ledger(con, company_id)
    if ledger:   # Phase 4: holdings come from the share ledger; the profile can still edit the name, type and date
        SH.guard_profile_edit(con, company_id, data, sid)
    with D.transaction(con):
        if sid:
            old = _child(con, "company_shareholders", company_id, sid)
            if ledger:
                f["number_of_shares"], f["shareholding_percentage"] = old["number_of_shares"], old["shareholding_percentage"]
        elif ledger:
            f["number_of_shares"], f["shareholding_percentage"] = 0, 0
        _check_ownership(con, company_id, exclude_id=sid, adding=f["shareholding_percentage"])
        if sid:
            con.execute(f"UPDATE company_shareholders SET {', '.join(k + ' = ?' for k in f)}, updated_at = ? WHERE id = ?",
                        (*f.values(), D.now(), sid))
        else:
            sid = _insert(con, "company_shareholders", {**f, "company_id": company_id})
        D.audit(con, user["id"], company_id, "shareholder.saved", "shareholder", sid, {"name": f["shareholder_name"]}, ip)
        ra = reassess(con, kb, c, user["id"], f"Shareholding updated: {f['shareholder_name']}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def remove_shareholder(con, kb, user, company_id, sid, ip=None):
    c = editable(con, user, company_id)
    with D.transaction(con):
        old = _child(con, "company_shareholders", company_id, sid)
        from . import shares as SH
        if SH.has_ledger(con, company_id) and (old["number_of_shares"] or 0) > 0:
            raise S.ValidationError({"shareholder": "This shareholder still holds shares in the share register. Record a transfer first."})
        if D.row(con, "SELECT 1 FROM share_transaction_parties WHERE shareholder_id = ? LIMIT 1", (sid,)):
            raise S.ValidationError({"shareholder": "This shareholder appears in the share ledger, so the record is kept for ownership "
                                                    "history. It is shown as an exited shareholder."})
        con.execute("UPDATE company_shareholders SET status = 'removed', updated_at = ? WHERE id = ?", (D.now(), sid))
        D.audit(con, user["id"], company_id, "shareholder.removed", "shareholder", sid, {"name": old["shareholder_name"]}, ip)
        ra = reassess(con, kb, c, user["id"], f"Shareholder removed: {old['shareholder_name']}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def save_financial(con, kb, user, company_id, data, ip=None):
    c = editable(con, user, company_id)
    e = {}
    f = _financial_fields(data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        old = D.row(con, "SELECT * FROM company_financial_profiles WHERE company_id = ? AND financial_year = ?", (company_id, f["financial_year"]))
        if old:
            con.execute(f"UPDATE company_financial_profiles SET {', '.join(k + ' = ?' for k in f)}, last_updated = ? WHERE id = ?",
                        (*f.values(), D.now(), old["id"]))
        else:
            _insert(con, "company_financial_profiles", {**f, "company_id": company_id}, ts_cols=("last_updated",))
        D.audit(con, user["id"], company_id, "financials.saved", "financials", f["financial_year"], None, ip)
        ra = reassess(con, kb, c, user["id"], f"Financial information updated for FY {f['financial_year']}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


def delete_financial(con, kb, user, company_id, fy, ip=None):
    c = editable(con, user, company_id)
    with D.transaction(con):
        r = D.row(con, "SELECT * FROM company_financial_profiles WHERE company_id = ? AND financial_year = ?", (company_id, fy))
        if not r:
            raise NotFound()
        con.execute("DELETE FROM company_financial_profiles WHERE id = ?", (r["id"],))
        D.audit(con, user["id"], company_id, "financials.deleted", "financials", fy, None, ip)
        ra = reassess(con, kb, c, user["id"], f"Financial information removed for FY {fy}", ip)
    return {"profile": get_profile(con, user, company_id), "reassessment": ra}


# ---------------------------------------------------------------- questionnaire
def questionnaire(con, user, company_id):
    c = company_for(con, user, company_id)
    answers, src = A.current_answers(con, company_id)
    _, _, sh, _ = A.load_company_bundle(con, company_id)
    ctx = q_context(c, answers, A.ownership_complete(sh), today())
    vis = q_visible(ctx)
    qs = [q_present(q, ctx, answers.get(q["id"])) for q in vis]
    done = sum(1 for q in qs if q["state"])
    return {"questions": qs, "answered": done, "total": len(qs), "percent": round(100 * done / len(qs)) if qs else 100,
            "assessment_completed": bool(A.latest_completed(con, company_id)),
            "last_updated": max([q["answered_at"] for q in qs if q["answered_at"]], default=None)}


COMPLIANCE_Q = {qid: q["feeds"]["compliance"] for qid, q in QUESTIONS.items() if "compliance" in q["feeds"]}


def save_answers(con, kb, user, company_id, answers: dict, ip=None):
    c = editable(con, user, company_id)
    if not isinstance(answers, dict) or len(answers) > 60:
        raise S.ValidationError({"answers": "Send an object of answers."})
    e, clean = {}, {}
    for qid, v in answers.items():
        q = QUESTIONS.get(qid)
        if not q:
            e[qid] = "Unknown question."
            continue
        try:
            clean[qid] = q_validate(q, v)
        except ValueError as ex:
            e[qid] = str(ex)
    if e:
        raise S.ValidationError(e)
    ts = D.now()
    with D.transaction(con):
        d = A.ensure_draft(con, company_id, user["id"])
        prev = A.responses(con, d["id"])
        changed = []
        for qid, (val, state) in clean.items():
            if prev.get(qid) and prev[qid]["value"] == val:
                continue
            changed.append(qid)
            con.execute("INSERT INTO applicability_responses(id, assessment_id, question_id, response_value, response_state, response_metadata, answered_at) "
                        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(assessment_id, question_id) DO UPDATE SET response_value = excluded.response_value, "
                        "response_state = excluded.response_state, response_metadata = excluded.response_metadata, answered_at = excluded.answered_at",
                        (D.new_id(), d["id"], qid, D.jdump(val), state, D.jdump({"previous": prev.get(qid, {}).get("value")}), ts))
            for oid, cycle in COMPLIANCE_Q.get(qid, []):
                if val == "yes":
                    con.execute("INSERT INTO compliance_records(id, company_id, legal_obligation_id, cycle_key, completed_on, source, notes, created_by, created_at, updated_at) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(company_id, legal_obligation_id, cycle_key) DO NOTHING",
                                (D.new_id(), company_id, oid, cycle, today().isoformat(), "questionnaire",
                                 "Marked done in the questionnaire; the actual date was not provided.", user["id"], ts, ts))
                else:
                    con.execute("DELETE FROM compliance_records WHERE company_id = ? AND legal_obligation_id = ? AND cycle_key = ? AND source = 'questionnaire'",
                                (company_id, oid, cycle))
        con.execute("UPDATE applicability_assessments SET last_updated = ? WHERE id = ?", (ts, d["id"]))
        if changed:
            D.audit(con, user["id"], company_id, "questionnaire.answers", "assessment", d["id"], {"questions": changed}, ip)
        ra = reassess(con, kb, c, user["id"], "Questionnaire answers updated", ip) if changed else None
    return {"questionnaire": questionnaire(con, user, company_id), "reassessment": ra}


def complete_assessment(con, kb, user, company_id, ip=None):
    editable(con, user, company_id)
    with D.transaction(con):
        if not A.draft(con, company_id):
            A.ensure_draft(con, company_id, user["id"])
        first = not A.latest_completed(con, company_id)
        res = A.run(con, kb, company_id, user["id"], "questionnaire", "Questionnaire completed" if first else "Assessment updated", force=first)
        D.audit(con, user["id"], company_id, "assessment.completed", "assessment", res["assessment"]["id"], {"created": res["created"]}, ip)
        from . import tasks as T
        T.sync(con, kb, company_id, user["id"], reason="Questionnaire completed" if first else "Assessment updated")
    return res


def refresh_assessment(con, kb, user, company_id, ip=None):
    """Re-runs the engine for today's date (legal limits and financial years move with time). Idempotent."""
    company_for(con, user, company_id)
    if not A.latest_completed(con, company_id):
        return {"created": False, "assessment": None, "changes": []}
    with D.transaction(con):
        res = A.run(con, kb, company_id, user["id"], "refresh", "Periodic re-check (assessment date moved on)")
        from . import tasks as T
        T.sync(con, kb, company_id, user["id"], reason="Periodic re-check")
    return res


# ---------------------------------------------------------------- assessment read models
def assessment_view(con, kb, user, company_id, version=None, admin=False):
    c = D.row(con, "SELECT * FROM companies WHERE id = ?", (company_id,)) if admin else company_for(con, user, company_id)
    if not c:
        raise NotFound()
    if version is None:
        a = A.latest_completed(con, company_id)
    else:
        a = D.row(con, "SELECT * FROM applicability_assessments WHERE company_id = ? AND assessment_version = ? AND assessment_status = 'completed'",
                  (company_id, int(version)))
    if not a:
        raise NotFound()
    obs = D.rows(con, "SELECT * FROM company_obligations WHERE assessment_id = ? ORDER BY legal_obligation_id", (a["id"],))
    recs = D.rows(con, "SELECT legal_obligation_id, cycle_key, completed_on, source FROM compliance_records WHERE company_id = ?", (company_id,))
    items = []
    for r in obs:
        o = kb.by_id[r["legal_obligation_id"]]
        fc = kb.founder_copy(o["obligation_id"])
        items.append({"obligation_id": o["obligation_id"] if admin else None, "key": o["obligation_id"],
                      "title": fc["title"], "why": fc["why"], "next": fc["next"], "status": r["applicability_status"],
                      "status_label": A.STATUS_LABEL[r["applicability_status"]], "reason": r["applicability_reason"],
                      "category": report_category(o),
                      "missing_information": D.jload(r["missing_information"]), "legal_review_status": r["legal_review_status"],
                      "raw_outcome": r["raw_outcome"], "variant": r["variant"],
                      "completed": [x for x in recs if x["legal_obligation_id"] == o["obligation_id"]]})
    return {"company": {"id": c["id"], "name": c["company_name"], "is_sample": bool(c["is_sample"])},
            "assessment": {"id": a["id"], "version": a["assessment_version"], "completed_at": a["completed_at"], "as_of": a["as_of_date"],
                           "trigger": a["trigger"], "trigger_reason": a["trigger_reason"], "kb_version": a["kb_version"],
                           "summary": D.jload(a["summary_json"]), "assumptions": D.jload(a["assumptions_json"]),
                           "changed_inputs": D.jload(a["changed_inputs_json"]) if admin else None},
            "items": items}


def history(con, kb, user, company_id):
    company_for(con, user, company_id)
    vs = D.rows(con, "SELECT id, assessment_version, completed_at, trigger, trigger_reason, summary_json, as_of_date FROM applicability_assessments "
                     "WHERE company_id = ? AND assessment_status = 'completed' ORDER BY assessment_version DESC", (company_id,))
    hs = D.rows(con, "SELECT h.*, a.assessment_version FROM applicability_history h JOIN applicability_assessments a ON a.id = h.assessment_id "
                     "WHERE h.company_id = ? ORDER BY a.assessment_version DESC, h.legal_obligation_id", (company_id,))
    return {"versions": [{"version": v["assessment_version"], "completed_at": v["completed_at"], "trigger": v["trigger"],
                          "reason": v["trigger_reason"], "as_of": v["as_of_date"], "counts": (D.jload(v["summary_json"]) or {}).get("counts")} for v in vs],
            "changes": [{"version": h["assessment_version"], "title": kb.title(h["legal_obligation_id"]), "key": h["legal_obligation_id"],
                         "from": h["previous_status"], "to": h["new_status"], "reason": h["change_reason"],
                         "note": h["compliance_note"], "at": h["changed_at"]} for h in hs if h["previous_status"] is not None]}


# ---------------------------------------------------------------- compliance records
def compliance(con, user, company_id):
    company_for(con, user, company_id)
    return D.rows(con, "SELECT legal_obligation_id AS obligation_id, cycle_key, completed_on, source FROM compliance_records WHERE company_id = ?", (company_id,))


def set_compliance(con, kb, user, company_id, data, ip=None):
    editable(con, user, company_id)
    e = {}
    oid = S.clean_text(data.get("obligation_id"), "obligation_id", e, required=True, max_len=20)
    cycle = S.clean_text(data.get("cycle_key"), "cycle_key", e, required=True, max_len=20, pattern=r"[A-Za-z0-9-]+")
    on = S.clean_date(data.get("completed_on"), "completed_on", e, required=True, not_after=today())
    if oid and oid not in kb.by_id:
        e["obligation_id"] = "Unknown obligation."
    if e:
        raise S.ValidationError(e)
    ts = D.now()
    with D.transaction(con):
        con.execute("INSERT INTO compliance_records(id, company_id, legal_obligation_id, cycle_key, completed_on, source, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(company_id, legal_obligation_id, cycle_key) DO UPDATE SET completed_on = excluded.completed_on, "
                    "source = 'user', updated_at = excluded.updated_at", (D.new_id(), company_id, oid, cycle, on, "user", user["id"], ts, ts))
        D.audit(con, user["id"], company_id, "compliance.completed", "obligation", oid, {"cycle": cycle, "on": on}, ip)
        if A.latest_completed(con, company_id):
            from . import tasks as T
            T.sync(con, kb, company_id, user["id"], reason="Completion recorded")
    return compliance(con, user, company_id)


def clear_compliance(con, user, company_id, oid, cycle, ip=None):
    editable(con, user, company_id)
    with D.transaction(con):
        con.execute("DELETE FROM compliance_records WHERE company_id = ? AND legal_obligation_id = ? AND cycle_key = ?", (company_id, oid, cycle))
        D.audit(con, user["id"], company_id, "compliance.undone", "obligation", oid, {"cycle": cycle}, ip)
    return compliance(con, user, company_id)
