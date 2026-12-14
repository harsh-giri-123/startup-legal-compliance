"""Directors management (Phase 4, Part 2) on the existing company_directors table.

Appointments and resignations go through director_events: proposed -> approved internally -> effective -> filed.
Only an *effective* event changes the register, and it does so through the central corporate event service, which
reassesses applicability and reconciles the Phase 3 tasks (DIR-12 etc.). Directors are never deleted: a resigned
director keeps the record and its history. 'Verified' DIN status needs a supporting document.
"""
from __future__ import annotations

import datetime as dt

from . import access as AC
from . import corporate_events as CE
from . import db as D
from . import governance_rules as GR
from . import security as S
from . import store as ST
from . import tasks as T

KYC_OBLIGATION = "OB-ANN-008"   # annual DIN KYC (DIR-3 KYC) in the Phase 1 knowledge base
EVENT_STATUS = {"proposed": "Proposed", "approved": "Approved internally", "effective": "Legally effective",
                "filed": "Filed / reported", "withdrawn": "Withdrawn"}
EVENT_TYPE = {"appointment": "Appointment", "resignation": "Resignation"}
KYC_STATUS = {"verified": "Done (evidence on file)", "pending_verification": "Pending verification", "kyc_required": "KYC required",
              "review_required": "Review required"}


def _today():
    return dt.date.today()


def _details(data, e, require_name=True):
    out = {"full_name": S.clean_text(data.get("full_name"), "full_name", e, required=require_name, max_len=120),
           "din": S.clean_text(data.get("din"), "din", e, max_len=8, pattern=S.DIN_RE, pattern_msg="A DIN has 8 digits."),
           "email": S.clean_text(data.get("email"), "email", e, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address."),
           "phone": S.clean_text(data.get("phone"), "phone", e, max_len=20, pattern=r"^[0-9+()\- ]{6,20}$", pattern_msg="Enter a valid phone number."),
           "designation": S.clean_enum(data.get("designation") or "Director", "designation", e, ST.DESIGNATIONS),
           "director_category": S.clean_enum(data.get("director_category"), "director_category", e, list(GR.DIRECTOR_CATEGORIES)),
           "executive_status": S.clean_enum(data.get("executive_status"), "executive_status", e, list(GR.EXECUTIVE)),
           "nominee_of": S.clean_text(data.get("nominee_of"), "nominee_of", e, max_len=150),
           "din_status": S.clean_enum(data.get("din_status"), "din_status", e, list(GR.DIN_STATUS)),
           "kyc_status": S.clean_enum(data.get("kyc_status"), "kyc_status", e, list(KYC_STATUS)),
           "kyc_updated_on": S.clean_date(data.get("kyc_updated_on"), "kyc_updated_on", e, not_after=_today())}
    n = S.clean_bool(data.get("is_nominee"), "is_nominee", e)
    out["is_nominee"] = None if n is None else int(n)
    r = S.clean_bool(data.get("is_resident_director"), "is_resident_director", e)
    out["is_resident_director"] = None if r is None else int(r)
    return out


def _director(con, company, did):
    d = D.row(con, "SELECT * FROM company_directors WHERE id = ? AND company_id = ? AND status != 'removed'", (did if isinstance(did, str) else "", company["id"]))
    if not d:
        raise ST.NotFound()
    return d


def _event(con, company, eid):
    ev = D.row(con, "SELECT * FROM director_events WHERE id = ? AND company_id = ?", (eid if isinstance(eid, str) else "", company["id"]))
    if not ev:
        raise ST.NotFound()
    return ev


def _resolution(con, company, rid, e):
    if not rid:
        return None
    if not D.row(con, "SELECT 1 FROM resolutions WHERE id = ? AND company_id = ?", (rid, company["id"])):
        e["resolution_id"] = "Choose a resolution of this company."
        return None
    return rid


def _has_doc(con, company, did, categories):
    return bool(D.row(con, "SELECT 1 FROM evidence e JOIN document_links l ON l.document_id = e.id WHERE e.company_id = ? AND l.record_type = 'director' "
                           f"AND l.record_id = ? AND e.deleted_at IS NULL AND e.superseded_at IS NULL AND e.document_category IN ({','.join('?' * len(categories))})",
                  (company["id"], did, *categories)))


def _check_verified(con, company, did, f, e):
    if f.get("din_status") == "verified" and not (did and _has_doc(con, company, did, ["din_kyc"])):
        e["din_status"] = "Upload the DIN allotment letter or the KYC acknowledgement to this director (type: DIN / KYC records) first."
    if f.get("kyc_status") == "verified" and not (did and _has_doc(con, company, did, ["din_kyc"])):
        e["kyc_status"] = "Upload the KYC acknowledgement to this director (type: DIN / KYC records) first."


# ---------------------------------------------------------------- read models
def _row(d):
    return {"id": d["id"], "name": d["full_name"], "din": d["din"], "designation": d["designation"] or "Director",
            "appointment_date": d["appointment_date"], "cessation_date": d["cessation_date"], "status": d["status"],
            "status_label": {"active": "Active", "resigned": "Resigned"}.get(d["status"], d["status"]),
            "din_status": d["din_status"], "din_status_label": GR.DIN_STATUS.get(d["din_status"], "Not recorded"),
            "kyc_status": d["kyc_status"], "kyc_status_label": KYC_STATUS.get(d["kyc_status"], "Not recorded"),
            "kyc_updated_on": d["kyc_updated_on"], "email": d["email"], "phone": d["phone"],
            "category": d["director_category"], "category_label": GR.DIRECTOR_CATEGORIES.get(d["director_category"]),
            "executive_status": d["executive_status"], "executive_label": GR.EXECUTIVE.get(d["executive_status"]),
            "is_nominee": d["is_nominee"], "nominee_of": d["nominee_of"], "is_resident_director": d["is_resident_director"]}


def _attention(d, pending):
    out = []
    if d["status"] == "active":
        if not d["din"]:
            out.append("DIN not recorded")
        if d["din_status"] in ("kyc_required", "review_required"):
            out.append(GR.DIN_STATUS[d["din_status"]])
        if d["is_resident_director"] is None:
            out.append("Residency not recorded")
    if pending:
        out.append(f"{len(pending)} pending {'change' if len(pending) == 1 else 'changes'}")
    return out


def _event_row(ev, names):
    det = D.jload(ev["details_json"]) or {}
    return {"id": ev["id"], "type": ev["event_type"], "type_label": EVENT_TYPE[ev["event_type"]], "status": ev["status"],
            "status_label": EVENT_STATUS[ev["status"]], "director_id": ev["director_id"],
            "name": names.get(ev["director_id"]) or ev["proposed_name"] or det.get("full_name"),
            "effective_date": ev["effective_date"], "submission_date": ev["submission_date"], "designation": ev["designation"],
            "reason": ev["reason"], "resolution_id": ev["resolution_id"], "filing_reference": ev["filing_reference"],
            "sample": bool(ev["is_sample"]), "created_at": ev["created_at"], "details": det}


def dashboard(con, kb, user, company):
    dirs = D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status != 'removed' ORDER BY status, appointment_date, created_at", (company["id"],))
    names = {d["id"]: d["full_name"] for d in dirs}
    events = [_event_row(e, names) for e in D.rows(con, "SELECT * FROM director_events WHERE company_id = ? ORDER BY created_at DESC", (company["id"],))]
    pending = [e for e in events if e["status"] in ("proposed", "approved")]
    rows = []
    for d in dirs:
        r = _row(d)
        r["attention"] = _attention(d, [e for e in pending if e["director_id"] == d["id"]])
        rows.append(r)
    today = _today()
    from .shares import related_tasks
    dir_tasks = related_tasks(con, kb, user, company, {"DIRECTOR_APPOINTED", "DIRECTOR_RESIGNED"}, extra_keys=(KYC_OBLIGATION,))
    kyc = [r for r in dir_tasks if r["key"] == KYC_OBLIGATION]
    active = [r for r in rows if r["status"] == "active"]
    return {"counts": {"total": len(rows), "active": len(active), "resigned": len(rows) - len(active),
                       "attention": sum(1 for r in rows if r["attention"]) + sum(1 for e in pending if not e["director_id"])},
            "directors": rows, "pending": pending, "kyc_tasks": kyc, "tasks": dir_tasks,
            "min_directors": _threshold(kb, "TH-MIN-DIR", today),
            "can_manage": AC.can(con, user, company, "governance.manage"),
            "options": options()}


def _threshold(kb, tid, on):
    for t in kb.thresholds:
        if t["threshold_id"] == tid and t["valid_from"] <= on.isoformat() and (not t.get("valid_to") or on.isoformat() <= t["valid_to"]) \
                and t["verification_status"] != "Needs-Verification":
            return t["value"]
    return None


def options():
    return {"designations": ST.DESIGNATIONS, "categories": [{"value": k, "label": v} for k, v in GR.DIRECTOR_CATEGORIES.items()],
            "executive": [{"value": k, "label": v} for k, v in GR.EXECUTIVE.items()],
            "din_status": [{"value": k, "label": v} for k, v in GR.DIN_STATUS.items()],
            "kyc_status": [{"value": k, "label": v} for k, v in KYC_STATUS.items()],
            "event_status": EVENT_STATUS}


def profile(con, kb, user, company, did):
    d = _director(con, company, did)
    names = {d["id"]: d["full_name"]}
    events = [_event_row(e, names) for e in D.rows(con, "SELECT * FROM director_events WHERE company_id = ? AND director_id = ? ORDER BY created_at",
                                                    (company["id"], did))]
    ev_ids = [e["id"] for e in events]
    from . import documents as DOC
    docs = DOC.for_records(con, company, [("director", did)] + [("director_event", x) for x in ev_ids])
    allrows = T.list_tasks(con, kb, user, company)
    trows = {r["id"]: r for r in D.rows(con, "SELECT id, trigger_event_id, assigned_director_id, legal_obligation_id FROM compliance_tasks WHERE company_id = ?",
                                       (company["id"],))}
    tasks = [r for r in allrows if trows[r["id"]]["trigger_event_id"] == did or trows[r["id"]]["assigned_director_id"] == did
             or (r["key"] == KYC_OBLIGATION and r["status"] in T.OPEN and d["status"] == "active")]
    history = [{"date": e["effective_date"] or e["submission_date"] or e["created_at"][:10], "what": f"{e['type_label']} – {e['status_label']}",
                "detail": e["designation"] or e["reason"] or "", "sample": e["sample"]} for e in events]
    if not any(e["type"] == "appointment" and e["status"] in ("effective", "filed") for e in events) and d["appointment_date"]:
        history.insert(0, {"date": d["appointment_date"], "what": "Appointment – recorded in the company profile", "detail": d["designation"] or "",
                           "sample": False})
    r = _row(d)
    r["attention"] = _attention(d, [e for e in events if e["status"] in ("proposed", "approved")])
    return {"director": r, "events": events, "documents": docs, "tasks": tasks,
            "corporate_events": CE.listing(con, company, "director", did), "history": sorted(history, key=lambda x: x["date"] or ""),
            "can_manage": AC.can(con, user, company, "governance.manage"), "options": options()}


# ---------------------------------------------------------------- actions
def add(con, kb, user, company, data, ip=None):
    """mode 'existing': record someone who is already a director (effective appointment).
       mode 'proposed': record a proposed appointment only; no director record until it becomes effective."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    mode = S.clean_enum(data.get("mode") or "existing", "mode", e, ["existing", "proposed"])
    f = _details(data, e)
    date = S.clean_date(data.get("appointment_date"), "appointment_date", e, required=True,
                        not_after=_today() if mode == "existing" else _today() + dt.timedelta(days=366))
    if f["din_status"] == "verified" or f["kyc_status"] == "verified":
        e["din_status"] = "Add the director first, then upload the DIN / KYC record to mark it verified."
    if company["incorporation_date"] and date and date < company["incorporation_date"]:
        e["appointment_date"] = "Cannot be before the date of incorporation."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        if mode == "proposed":
            evid = D.new_id()
            con.execute("INSERT INTO director_events(id, company_id, director_id, event_type, status, proposed_name, details_json, effective_date, "
                        "designation, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (evid, company["id"], None, "appointment", "proposed", f["full_name"], D.jdump(f), date, f["designation"],
                         user["id"], D.now(), D.now()))
            pend = CE.process(con, kb, user, company, "director_appointed", "director_event", evid, date,
                              f"{f['full_name']} proposed as {f['designation']}", ip=ip, stage="pending",
                              description="Proposed appointment: the board does not change until it is recorded as legally effective.")
            return {"event_id": evid, "pending_event": pend}
        did = _insert_director(con, company, f, date)
        evid = _insert_event(con, company, user, did, "appointment", "effective", effective_date=date, designation=f["designation"])
        out = CE.process(con, kb, user, company, "director_appointed", "director_event", evid, date,
                         f"{f['full_name']} appointed as {f['designation']}", ip=ip)
    return {"director_id": did, "event_id": evid, "event": out}


def _insert_director(con, company, f, date):
    did = D.new_id()
    cols = {**f, "id": did, "company_id": company["id"], "appointment_date": date, "status": "active", "created_at": D.now(), "updated_at": D.now()}
    con.execute(f"INSERT INTO company_directors({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
    return did


def _insert_event(con, company, user, did, etype, status, **kw):
    evid = D.new_id()
    cols = {"id": evid, "company_id": company["id"], "director_id": did, "event_type": etype, "status": status,
            "created_by": user["id"] if user else None, "created_at": D.now(), "updated_at": D.now(), **kw}
    con.execute(f"INSERT INTO director_events({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
    return evid


def update(con, kb, user, company, did, data, ip=None):
    """Edit details (contact, DIN, KYC, designation, category). Appointment history is changed only through events."""
    AC.require(con, user, company, "governance.manage")
    d = _director(con, company, did)
    e = {}
    f = _details({**{k: d[k] for k in ("full_name", "designation")}, **data}, e)
    f = {k: v for k, v in f.items() if k in data or k in ("full_name", "designation")}
    _check_verified(con, company, did, f, e)
    if e:
        raise S.ValidationError(e)
    changed = {k: v for k, v in f.items() if d.get(k) != v}
    if not changed:
        return profile(con, kb, user, company, did)
    with D.transaction(con):
        con.execute(f"UPDATE company_directors SET {', '.join(k + ' = ?' for k in changed)}, updated_at = ? WHERE id = ?",
                    (*changed.values(), D.now(), did))
        T.history(con, company["id"], None, user["id"], "director.updated", None, None, f"{f['full_name']}: " + ", ".join(sorted(changed)),
                  {"director_id": did, "fields": sorted(changed)})
        D.audit(con, user["id"], company["id"], "director.updated", "director", did, {"fields": sorted(changed)}, ip)
        if {"is_resident_director", "designation"} & set(changed):
            ST.reassess(con, kb, company, user["id"], f"Director details updated: {f['full_name']}", ip)
    return profile(con, kb, user, company, did)


def resign(con, kb, user, company, did, data, ip=None):
    """Records a resignation. If the effective date has arrived and the user confirms, it takes effect now; otherwise it
    is recorded as received (approved) and made effective later."""
    AC.require(con, user, company, "governance.manage")
    d = _director(con, company, did)
    if d["status"] != "active":
        raise S.ValidationError({"status": "This director has already left the board."})
    e = {}
    sub = S.clean_date(data.get("submission_date"), "submission_date", e, required=True, not_after=_today())
    eff = S.clean_date(data.get("effective_date"), "effective_date", e, required=True, not_after=_today() + dt.timedelta(days=366))
    reason = S.clean_text(data.get("reason"), "reason", e, max_len=500, multiline=True)
    rid = _resolution(con, company, data.get("resolution_id"), e)
    if sub and eff and eff < sub:
        e["effective_date"] = "Cannot be before the date the resignation was received."
    if eff and d["appointment_date"] and eff < d["appointment_date"]:
        e["effective_date"] = "Cannot be before the appointment date."
    if D.row(con, "SELECT 1 FROM director_events WHERE director_id = ? AND event_type = 'resignation' AND status IN ('proposed','approved')", (did,)):
        e["status"] = "A resignation is already recorded and waiting to take effect."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        evid = _insert_event(con, company, user, did, "resignation", "approved", submission_date=sub, effective_date=eff, reason=reason,
                             resolution_id=rid)
        T.history(con, company["id"], None, user["id"], "director.resignation_received", None, eff, f"{d['full_name']}: resignation received {sub}",
                  {"director_event": evid})
        out = pend = None
        if eff <= _today().isoformat() and data.get("confirm") in (True, "true", "yes", 1):
            out = _make_effective(con, kb, user, company, _event(con, company, evid), ip)
        else:   # waits for its effective date: a pending event, confirmed when the resignation is recorded as effective
            pend = CE.process(con, kb, user, company, "director_resigned", "director_event", evid, eff,
                              f"{d['full_name']}: resignation received {sub}, effective {eff}", ip=ip, stage="pending",
                              links=[("director", did, "director", d["full_name"])] + ([("resolution", rid, "approved_by", None)] if rid else []),
                              description=reason)
    return {"event_id": evid, "event": out, "pending_event": pend}


def _make_effective(con, kb, user, company, ev, ip=None, date=None):
    if ev["event_type"] == "appointment":
        f = D.jload(ev["details_json"]) or {}
        date = date or ev["effective_date"]
        did = ev["director_id"] or _insert_director(con, company, {k: f.get(k) for k in (
            "full_name", "din", "email", "phone", "designation", "director_category", "executive_status", "nominee_of", "din_status",
            "kyc_status", "kyc_updated_on", "is_nominee", "is_resident_director")}, date)
        con.execute("UPDATE director_events SET status = 'effective', director_id = ?, effective_date = ?, updated_at = ? WHERE id = ?",
                    (did, date, D.now(), ev["id"]))
        name = f.get("full_name") or ev["proposed_name"]
        return CE.process(con, kb, user, company, "director_appointed", "director_event", ev["id"], date,
                          f"{name} appointed as {ev['designation'] or 'Director'}", ip=ip)
    d = D.row(con, "SELECT * FROM company_directors WHERE id = ?", (ev["director_id"],))
    date = date or ev["effective_date"]
    con.execute("UPDATE company_directors SET status = 'resigned', cessation_date = ?, updated_at = ? WHERE id = ?", (date, D.now(), d["id"]))
    con.execute("UPDATE director_events SET status = 'effective', effective_date = ?, updated_at = ? WHERE id = ?", (date, D.now(), ev["id"]))
    return CE.process(con, kb, user, company, "director_resigned", "director_event", ev["id"], date, f"{d['full_name']} resigned", ip=ip)


def advance(con, kb, user, company, event_id, action, data, ip=None):
    """approve | effective | file | withdraw on a director event."""
    AC.require(con, user, company, "governance.manage")
    ev = _event(con, company, event_id)
    e = {}
    with D.transaction(con):
        if action == "approve":
            if ev["status"] != "proposed":
                raise S.ValidationError({"status": "Only a proposed change can be approved."})
            rid = _resolution(con, company, data.get("resolution_id"), e)
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE director_events SET status = 'approved', resolution_id = COALESCE(?, resolution_id), updated_at = ? WHERE id = ?",
                        (rid, D.now(), ev["id"]))
            name = ev["proposed_name"] or (D.row(con, "SELECT full_name FROM company_directors WHERE id = ?", (ev["director_id"],)) or {}).get("full_name")
            res = D.row(con, "SELECT id, title, meeting_id FROM resolutions WHERE id = ?", (rid,)) if rid else None
            CE.annotate_record(con, user, company, "director_event", ev["id"], "approved_internally",
                               f"{EVENT_TYPE[ev['event_type']]} of {name} approved internally" + (f" ({res['title']})" if res else ""),
                               links=([("resolution", res["id"], "approved_by", res["title"])] if res else [])
                               + ([("meeting", res["meeting_id"], "approved_at", None)] if res and res["meeting_id"] else []))
        elif action == "effective":
            if ev["status"] not in ("proposed", "approved"):
                raise S.ValidationError({"status": "This change is already effective or withdrawn."})
            date = S.clean_date(data.get("effective_date") or ev["effective_date"], "effective_date", e, required=True, not_after=_today())
            if company["incorporation_date"] and date and date < company["incorporation_date"]:
                e["effective_date"] = "Cannot be before the date of incorporation."
            if e:
                raise S.ValidationError(e)
            if ev["event_type"] == "resignation":
                d = D.row(con, "SELECT status FROM company_directors WHERE id = ?", (ev["director_id"],))
                if d["status"] != "active":
                    raise S.ValidationError({"status": "This director has already left the board."})
            _make_effective(con, kb, user, company, ev, ip, date)
        elif action == "file":
            if ev["status"] != "effective":
                raise S.ValidationError({"status": "Record the change as effective first."})
            ref = S.clean_text(data.get("filing_reference"), "filing_reference", e, max_len=60)
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE director_events SET status = 'filed', filing_reference = ?, updated_at = ? WHERE id = ?", (ref, D.now(), ev["id"]))
            CE.process(con, kb, user, company, "director_filing_recorded", "director_event", ev["id"], _today().isoformat(),
                       "Filing reported by the company" + (f" (reference {ref})" if ref else "") + " – not verified with the MCA", ip=ip)
        elif action == "withdraw":
            if ev["status"] not in ("proposed", "approved"):
                raise S.ValidationError({"status": "Only a change that is not yet effective can be withdrawn."})
            con.execute("UPDATE director_events SET status = 'withdrawn', updated_at = ? WHERE id = ?", (D.now(), ev["id"]))
            why = S.clean_text(data.get("reason"), "reason", {}, max_len=300) or "Withdrawn"
            T.history(con, company["id"], None, user["id"], "director.change_withdrawn", ev["status"], "withdrawn", why, {"director_event": ev["id"]})
            CE.cancel_for_record(con, user, company, "director_event", ev["id"], f"Withdrawn in the Directors module: {why}", ip=ip)
        else:
            raise S.ValidationError({"action": "Unknown action."})
        D.audit(con, user["id"], company["id"], f"director_event.{action}", "director_event", ev["id"], None, ip)
    return _event_row(D.row(con, "SELECT * FROM director_events WHERE id = ?", (ev["id"],)), {})
