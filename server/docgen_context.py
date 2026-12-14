"""DocumentContextService: the only way a template reaches application data.

Templates never query tables. They name fields from the catalogue below; this module fetches the records the user chose,
for the selected company only (every query carries company_id), from the existing Phase 2–4 modules (company profile,
directors, the share ledger, meetings, resolutions, director changes, compliance tasks, the document repository), and
returns a structured context plus a record of where each value came from.

Each catalogue field has a type (used for default formatting), a label, a "fix" hint (where the user corrects it) and a
fictional sample value used only for template previews. Nothing here contains legal wording.

Record slots. A template version lists the records it needs (config.records): meeting, resolution, director,
director_change, shareholder, transaction, task. Always available without choosing anything: company, directors,
shareholders, share_capital, signatory (a director chosen by the user, defaulting sensibly) and document (date, place).
"""
from __future__ import annotations

import datetime as dt

from . import db as D
from . import docgen_lang as L
from . import security as S
from . import store as ST

T = lambda label, typ="text", sample=None, fix=None: {"type": typ, "label": label, "sample": sample, **({"fix": fix} if fix else {})}

COMPANY = {"type": "object", "label": "Company", "fields": {
    "legal_name": T("Company name", sample="Example Demo Technologies Private Limited", fix="Company profile"),
    "cin": T("CIN", sample="DEMO_CIN_U00000XX0000PTC000000", fix="Company profile"),
    "company_type": T("Company type", sample="Private limited company", fix="Company profile"),
    "incorporation_date": T("Date of incorporation", "date", "2025-04-01", "Company profile"),
    "registered_office": T("Registered office", sample="Demo Address, Demo City, Demo State 000000", fix="Company profile (registered address)"),
    "registered_city": T("City of registered office", sample="Demo City", fix="Company profile"),
    "registered_state": T("State of registered office", sample="Demo State", fix="Company profile"),
    "is_incorporated": T("Company is incorporated", "bool", True),
    "authorised_capital": T("Authorised share capital", "money", 1000000, "Company profile"),
    "paid_up_capital": T("Paid-up share capital", "money", 100000, "Company profile"),
    "has_investor": T("Company has outside investment", "bool", False, "Company profile (external investment)"),
    "authorised_signatory": T("Authorised signatory (name)", sample="Demo Director A", fix="Directors"),
    "signatory_designation": T("Authorised signatory (designation)", sample="Director", fix="Directors"),
    "signatory_din": T("Authorised signatory (DIN)", sample="DEMO_DIN_001", fix="Directors"),
}}
DIRECTOR_FIELDS = {
    "full_name": T("Name", sample="Demo Director A", fix="Directors"),
    "din": T("DIN", sample="DEMO_DIN_001", fix="Directors"),
    "designation": T("Designation", sample="Director", fix="Directors"),
    "appointment_date": T("Date of appointment", "date", "2025-04-01", "Directors"),
    "cessation_date": T("Date of cessation", "date", None, "Directors"),
    "category": T("Category", sample="Promoter director", fix="Directors"),
    "status": T("Status", sample="Active"),
}
HOLDER_FIELDS = {
    "full_name": T("Name", sample="Demo Shareholder A", fix="Shareholders"),
    "holder_type": T("Type of holder", sample="Individual", fix="Shareholders"),
    "category": T("Category", sample="Founder", fix="Shareholders"),
    "shares": T("Shares held", "number", 5000),
    "percentage": T("Shareholding (% of all issued shares)", "percent", 50),
}
PARTY = {"type": "object", "label": "Party", "fields": {
    "full_name": T("Name", sample="Demo Shareholder A"), "name": T("Name", sample="Demo Shareholder A"),
    "quantity": T("Number of shares", "number", 1000), "consideration": T("Consideration", "money", 10000),
    "certificate_reference": T("Certificate reference", sample="DEMO-CERT-1"), "shareholder_id": T("Shareholder id", sample="demo")}}
MEETING_REF = {"type": "object", "label": "Meeting", "fields": {
    "title": T("Meeting title", sample="Board meeting (fictional sample)"), "date": T("Meeting date", "date", "2026-06-15"),
    "time": T("Start time", "time", "11:00"), "venue": T("Venue", sample="Registered office"),
    "type_label": T("Meeting type", sample="Board meeting")}}

CATALOGUE_BASE = {
    "company": COMPANY,
    "directors": {"type": "list", "label": "Directors (current)", "item": {"type": "object", "fields": DIRECTOR_FIELDS}},
    "shareholders": {"type": "list", "label": "Shareholders (on the document date, from the share ledger)", "item": {"type": "object", "fields": HOLDER_FIELDS}},
    "share_capital": {"type": "object", "label": "Share capital", "fields": {
        "total_shares": T("Total issued shares", "number", 10000), "nominal_value": T("Issued capital at face value", "money", 100000),
        "classes": {"type": "list", "label": "Share classes", "item": {"type": "object", "fields": {
            "name": T("Class", sample="Equity shares"), "face_value": T("Face value per share", "money", 10), "issued": T("Shares issued", "number", 10000)}}}}},
    "signatory": {"type": "object", "label": "Signatory (a director you choose)", "fields": {
        "full_name": T("Name", sample="Demo Director A", fix="Directors"), "designation": T("Designation", sample="Director"),
        "din": T("DIN", sample="DEMO_DIN_001", fix="Directors")}},
    "template": {"type": "object", "label": "This template", "fields": {
        "id": T("Template id", sample="TPL-DEMO"), "name": T("Template name", sample="Demo template"), "version": T("Template version", sample="1.0"),
        "status": T("Template status", sample="Under review"), "references": T("Legal references", sample="s.000 – fictional reference")}},
    "document": {"type": "object", "label": "This document", "fields": {
        "date": T("Date of the document", "date", "2026-06-15"), "place": T("Place", sample="Demo City"),
        "generated_on": T("Generated on", "date", "2026-06-15")}},
}

SLOTS = {
    "meeting": {"label": "Meeting", "table": "meetings", "schema": {"type": "object", "label": "Meeting", "fields": {
        **MEETING_REF["fields"], "type": T("Meeting type code", sample="board"), "end_time": T("End time", "time", "12:00"),
        "mode": T("Mode", sample="In person"), "is_virtual": T("Held by video conference or hybrid", "bool", False),
        "status": T("Status", sample="Held"), "is_held": T("Meeting has been held", "bool", True),
        "chair": T("Chairperson", sample="Demo Director A", fix="the meeting (chairperson)"),
        "financial_year": T("Financial year (AGM)", sample="2025-26"), "notice_sent_on": T("Notice sent on", "date", "2026-06-05"),
        "attendees": {"type": "list", "label": "Attendees", "item": {"type": "object", "fields": {
            "name": T("Name", sample="Demo Director A"), "designation": T("Designation", sample="Director"),
            "capacity": T("Attending as", sample="Director"), "attendance": T("Attendance", sample="Present"),
            "present": T("Present", "bool", True), "mode": T("Attended", sample="In person")}}},
        "present": {"type": "list", "label": "Attendees who were present", "item": {"type": "object", "fields": {
            "name": T("Name", sample="Demo Director A"), "designation": T("Designation", sample="Director"), "mode": T("Attended", sample="In person")}}},
        "agenda": {"type": "list", "label": "Agenda items", "item": {"type": "object", "fields": {
            "number": T("Item number", "number", 1), "title": T("Item", sample="Confirm the minutes of the previous meeting"),
            "description": T("Notes on the item", sample="Fictional note on the agenda item."), "discussion": T("Discussion", sample="Discussed."),
            "decision": T("Decision", sample="Noted."), "resolution_title": T("Resolution", sample="Approval of accounts")}}},
        "has_agenda_notes": T("Some agenda items have notes", "bool", True),
        "minutes_text": T("Minutes (latest version)", sample="Fictional minutes text.", fix="the meeting's minutes"),
        "minutes_status": T("Minutes status", sample="Approved"), "minutes_approved": T("Minutes approved", "bool", True),
        "resolutions": {"type": "list", "label": "Resolutions at the meeting", "item": {"type": "object", "fields": {
            "title": T("Title", sample="Approval of accounts"), "text": T("Text", sample="RESOLVED THAT … (fictional)"),
            "status": T("Status", sample="Approved")}}}}}},
    "resolution": {"label": "Resolution", "table": "resolutions", "schema": {"type": "object", "label": "Resolution", "fields": {
        "number": T("Resolution reference", sample="DEMO/BR/2026/01", fix="the resolution (reference)"),
        "title": T("Title", sample="Approval of accounts (fictional)"), "text": T("Resolution text", sample="RESOLVED THAT … (fictional sample).", fix="the resolution (text)"),
        "type": T("Type code", sample="board"), "type_label": T("Type", sample="Board resolution (at a meeting)"),
        "subject": T("Subject", sample="General"), "status": T("Status", sample="Approved"), "is_approved": T("Approved", "bool", True),
        "approval_date": T("Date passed", "date", "2026-06-15", "the resolution (approval date)"),
        "by_circulation": T("Passed by circulation", "bool", False), "is_special": T("Special resolution", "bool", False),
        "votes_for": T("Votes for", "number", 2), "votes_against": T("Votes against", "number", 0), "votes_abstain": T("Abstentions", "number", 0),
        "meeting": MEETING_REF}}},
    "director": {"label": "Director", "table": "company_directors", "schema": {"type": "object", "label": "Director", "fields": DIRECTOR_FIELDS}},
    "director_change": {"label": "Director appointment or resignation", "table": "director_events", "schema": {"type": "object", "label": "Director change", "fields": {
        "kind": T("Kind code", sample="appointment"), "kind_label": T("Kind", sample="Appointment"),
        "status": T("Status", sample="Approved internally"), "is_effective": T("Legally effective", "bool", False),
        "effective_date": T("Effective date", "date", "2026-06-15", "the director change (effective date)"),
        "submission_date": T("Resignation letter dated", "date", "2026-06-01", "the director change (letter date)"),
        "designation": T("Designation", sample="Additional Director"), "reason": T("Reason given", sample="Personal reasons (fictional)"),
        "director": {"type": "object", "label": "Director", "fields": {
            "full_name": T("Name", sample="Demo Director C", fix="the director change"), "din": T("DIN", sample="DEMO_DIN_003", fix="the director change (DIN)"),
            "designation": T("Designation", sample="Additional Director")}}}}},
    "shareholder": {"label": "Shareholder", "table": "company_shareholders", "schema": {"type": "object", "label": "Shareholder", "fields": {
        **HOLDER_FIELDS, "address": T("Address", sample="Demo Address (fictional)", fix="Shareholders (address)")}}},
    "transaction": {"label": "Share transaction", "table": "share_transactions", "schema": {"type": "object", "label": "Share transaction", "fields": {
        "ref": T("Ledger reference", sample="SH-001"), "type": T("Type code", sample="allotment"), "type_label": T("Type", sample="Allotment"),
        "date": T("Transaction date", "date", "2026-06-15"), "effective_date": T("Effective date", "date", "2026-06-15", "the share transaction (effective date)"),
        "status": T("Status", sample="Effective"), "is_effective": T("Legally effective", "bool", True),
        "share_class": T("Class of shares", sample="Equity shares"), "quantity": T("Number of shares", "number", 1000),
        "face_value": T("Face value per share", "money", 10, "the share class (face value)"),
        "issue_price": T("Issue price per share", "money", 100, "the share transaction (issue price)"),
        "premium": T("Premium per share", "money", 90), "consideration": T("Total consideration", "money", 100000),
        "consideration_type": T("Consideration code", sample="cash"), "consideration_label": T("Consideration", sample="Cash"),
        "issue_method": T("Issue method code", sample="private_placement"), "issue_method_label": T("Issue method", sample="Private placement / preferential issue"),
        "instrument_executed_on": T("Transfer instrument (SH-4) executed on", "date", "2026-06-01", "the share transaction"),
        "instrument_received_on": T("Transfer instrument received on", "date", "2026-06-02", "the share transaction"),
        "approval_details": T("Approval recorded", sample="Board meeting (fictional)"),
        "recipients": {"type": "list", "label": "Allottees / transferees", "item": PARTY},
        "transferor": PARTY,
        "transferees": {"type": "list", "label": "Transferees", "item": PARTY}}}},
    "task": {"label": "Compliance task", "table": "compliance_tasks", "schema": {"type": "object", "label": "Compliance task", "fields": {
        "title": T("Task", sample="Annual return (fictional)"), "period": T("Period", sample="2025-26"),
        "due_date": T("Statutory due date (from the compliance engine)", "date", "2026-11-29"), "status": T("Status", sample="In progress")}}},
}
SLOT_LABEL = {k: v["label"] for k, v in SLOTS.items()}
INPUT_TYPES = {"text": "text", "textarea": "text", "date": "date", "number": "number", "money": "money", "select": "text", "bool": "bool", "pick": "object"}


def catalogue(slots=(), inputs=()):
    """The schema a template version can use: the base fields, its record slots and its own inputs."""
    fields = dict(CATALOGUE_BASE)
    for s in slots:
        if s in SLOTS:
            fields[s] = SLOTS[s]["schema"]
    inp = {}
    for i in inputs or ():
        if i.get("type") == "pick":
            inp[i["key"]] = {"type": "object", "label": i.get("label") or i["key"], "fields": dict(PARTY["fields"])}
        else:
            inp[i["key"]] = T(i.get("label") or i["key"], INPUT_TYPES.get(i.get("type"), "text"), _input_sample(i))
    fields["inputs"] = {"type": "object", "label": "Information entered for this document", "fields": inp}
    return {"type": "object", "fields": fields}


def full_catalogue():
    return catalogue(list(SLOTS), [])


def field_list(cat=None, prefix="", out=None):
    """Flat list of available fields (for the template editor): path, label, type."""
    cat = cat or full_catalogue()
    out = [] if out is None else out
    for k, s in (cat.get("fields") or {}).items():
        path = f"{prefix}{k}"
        if s.get("type") == "object":
            field_list(s, path + ".", out)
        elif s.get("type") == "list":
            out.append({"path": path, "label": s.get("label"), "type": "list"})
            field_list(s.get("item") or {}, path + "[].", out)
        else:
            out.append({"path": path, "label": s.get("label"), "type": s.get("type")})
    return out


def schema_at(cat, path):
    """'meeting.attendees[].name' → schema."""
    s = cat
    for part in path.replace("[]", "").split("."):
        if s.get("type") == "list":
            s = s.get("item") or {}
        s = (s.get("fields") or {}).get(part)
        if s is None:
            return None
    return s


def values_at(ctx, path):
    """All values at a path ('directors[].din' gives one per director). Missing parents give [None]."""
    vals = [ctx]
    for part in path.split("."):
        lst = part.endswith("[]")
        key = part[:-2] if lst else part
        nxt = []
        for v in vals:
            x = v.get(key) if isinstance(v, dict) else None
            if lst:
                nxt += x if isinstance(x, list) else []
            else:
                nxt.append(x)
        vals = nxt
    return vals


# ---------------------------------------------------------------- sample (fictional) context
def _input_sample(i):
    return {"date": "2026-06-15", "number": 1, "money": 1000, "bool": True}.get(i.get("type"), (i.get("options") or [{}])[0].get("value") if i.get("type") == "select"
                                                                                  else f"[Sample {i.get('label') or i['key']}]")


def sample_context(cat):
    def build(s, depth=0):
        t = s.get("type")
        if t == "object":
            return {k: build(v, depth + 1) for k, v in (s.get("fields") or {}).items()}
        if t == "list":
            items = [build(s.get("item") or {}, depth + 1) for _ in range(2)]
            for n, it in enumerate(items):
                for k, v in list(it.items()):
                    if isinstance(v, str) and v.endswith(" A"):
                        it[k] = v[:-2] + (" A", " B")[n]
            return items
        return s.get("sample")
    ctx = build(cat)
    ctx["document"].update(date="2026-06-15", generated_on="2026-06-15")
    return ctx


# ---------------------------------------------------------------- loaders (company-scoped)
def _company(c, signatory):
    from .meetings import registered_office
    return {"legal_name": c["company_name"], "cin": c["cin"], "company_type": {"PRIVATE_LIMITED": "Private limited company", "OPC": "One person company"}.get(c["company_type"]),
            "incorporation_date": c["incorporation_date"], "registered_office": registered_office(c), "registered_city": c["registered_city"],
            "registered_state": c["registered_state"], "is_incorporated": bool(c["incorporation_date"]),
            "authorised_capital": c["authorised_share_capital"], "paid_up_capital": c["paid_up_share_capital"],
            "has_investor": c["external_investment"] == "yes",
            "authorised_signatory": (signatory or {}).get("full_name"), "signatory_designation": (signatory or {}).get("designation"),
            "signatory_din": (signatory or {}).get("din")}


def _director(d):
    return {"id": d["id"], "full_name": d["full_name"], "din": d["din"], "designation": d["designation"] or "Director",
            "appointment_date": d["appointment_date"], "cessation_date": d["cessation_date"],
            "category": (d.get("director_category") or "").replace("_", " ").capitalize() or None,
            "status": {"active": "Active", "resigned": "Resigned", "removed": "Removed"}.get(d["status"], d["status"])}


def directors(con, cid):
    return [_director(d) for d in D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status = 'active' "
                                              "ORDER BY appointment_date, created_at", (cid,))]


def _holders(con, cid, as_of):
    from . import shares as SH
    ct = SH.cap_table(con, cid, as_of)
    types = {"individual": "Individual", "company": "Company", "llp": "LLP", "fund": "Fund", "trust": "Trust", "other": "Other"}
    return [{"id": r["id"], "full_name": r["name"], "holder_type": types.get(r["type"], r["type"]), "category": r["category_label"] if r["category"] else None,
             "shares": r["shares"], "percentage": r["percentage"], "address": r["address"]} for r in ct["rows"]], ct


def _row(con, table, cid, rid):
    if not isinstance(rid, str) or len(rid) > 64:
        return None
    return D.row(con, f"SELECT * FROM {table} WHERE id = ? AND company_id = ?", (rid, cid))


def load_slot(con, company, slot, rid, as_of=None):
    """One record of the selected company, shaped for templates. None when it does not exist in this company."""
    from . import governance_rules as GR
    from . import meetings as MT
    cid = company["id"]
    if slot == "meeting":
        m = _row(con, "meetings", cid, rid)
        if not m:
            return None
        chair = D.row(con, "SELECT full_name FROM company_directors WHERE id = ? AND company_id = ?", (m["chair_director_id"], cid)) if m["chair_director_id"] else None
        att = D.rows(con, "SELECT * FROM meeting_attendees WHERE meeting_id = ? ORDER BY participant_type, name", (rid,))
        cap = {"director": "Director", "member": "Member", "invitee": "Invitee"}
        attendees = [{"name": a["name"], "designation": a["designation"] or cap[a["participant_type"]], "capacity": cap[a["participant_type"]],
                      "attendance": MT.ATTENDANCE[a["attendance_status"]], "present": a["attendance_status"] == "present",
                      "mode": {"physical": "In person", "video": "By video conference"}.get(a["attendance_mode"])} for a in att]
        res = {r["id"]: r for r in D.rows(con, "SELECT * FROM resolutions WHERE meeting_id = ? AND company_id = ?", (rid, cid))}
        agenda = [{"number": i, "title": a["title"], "description": a["description"], "discussion": a["discussion"], "decision": a["decision"],
                   "resolution_title": (res.get(a["resolution_id"]) or {}).get("title")}
                  for i, a in enumerate(D.rows(con, "SELECT * FROM meeting_agenda_items WHERE meeting_id = ? ORDER BY position", (rid,)), 1)]
        mins = D.row(con, "SELECT * FROM meeting_minutes WHERE meeting_id = ? ORDER BY version DESC LIMIT 1", (rid,))
        content = mins["content"] if mins else None
        if mins and mins["review_status"] in ("approved", "signed") and content:
            content = content.replace(MT.DRAFT_HEADER, "", 1).lstrip()
        return {"id": rid, "title": m["title"], "type": m["meeting_type"], "type_label": GR.MEETING_TYPES[m["meeting_type"]], "date": m["meeting_date"],
                "time": m["start_time"], "end_time": m["end_time"], "venue": m["venue"], "mode": MT.MODES[m["mode"]],
                "is_virtual": m["mode"] in ("video", "hybrid"), "status": MT.MEETING_STATUS[m["status"]], "is_held": m["status"] == "held",
                "chair": chair["full_name"] if chair else None, "financial_year": m["financial_year"], "notice_sent_on": m["notice_sent_on"],
                "attendees": attendees, "present": [a for a in attendees if a["present"]], "agenda": agenda,
                "has_agenda_notes": any(a["description"] for a in agenda),
                "minutes_text": content, "minutes_status": MT.MINUTES_STATUS[mins["review_status"]] if mins else None,
                "minutes_approved": bool(mins and mins["review_status"] in ("approved", "signed")),
                "resolutions": [{"title": r["title"], "text": r["content"], "status": MT.RES_STATUS[r["status"]]} for r in res.values()],
                "_chair_id": m["chair_director_id"], "_raw": m}
    if slot == "resolution":
        r = _row(con, "resolutions", cid, rid)
        if not r:
            return None
        m = _row(con, "meetings", cid, r["meeting_id"]) if r["meeting_id"] else None
        subj = GR.RESOLUTION_SUBJECTS.get(r["subject"], {})
        return {"id": rid, "number": r["reference"], "title": r["title"], "text": r["content"], "type": r["resolution_type"],
                "type_label": GR.RESOLUTION_TYPES[r["resolution_type"]], "subject": subj.get("label") if isinstance(subj, dict) else None,
                "status": MT.RES_STATUS[r["status"]], "is_approved": r["status"] in ("approved", "executed"), "approval_date": r["approval_date"],
                "by_circulation": r["resolution_type"] == "circular", "is_special": r["resolution_type"] == "special",
                "votes_for": r["votes_for"], "votes_against": r["votes_against"], "votes_abstain": r["votes_abstain"],
                "meeting": {"title": m["title"], "date": m["meeting_date"], "time": m["start_time"], "venue": m["venue"],
                            "type_label": GR.MEETING_TYPES[m["meeting_type"]]} if m else None,
                "_chair_id": m["chair_director_id"] if m else None, "_raw": r}
    if slot == "director":
        d = _row(con, "company_directors", cid, rid)
        return {**_director(d), "_raw": d} if d else None
    if slot == "director_change":
        e = _row(con, "director_events", cid, rid)
        if not e:
            return None
        from .directors import EVENT_STATUS, EVENT_TYPE
        det = D.jload(e["details_json"]) or {}
        d = _row(con, "company_directors", cid, e["director_id"]) if e["director_id"] else None
        return {"id": rid, "kind": e["event_type"], "kind_label": EVENT_TYPE[e["event_type"]], "status": EVENT_STATUS.get(e["status"], e["status"]),
                "is_effective": e["status"] in ("effective", "filed"), "effective_date": e["effective_date"], "submission_date": e["submission_date"],
                "designation": e["designation"] or (d["designation"] if d else det.get("designation")) or "Director", "reason": e["reason"],
                "director": {"full_name": d["full_name"] if d else det.get("full_name") or e["proposed_name"], "din": d["din"] if d else det.get("din"),
                             "designation": e["designation"] or (d["designation"] if d else det.get("designation")) or "Director"},
                "_director_id": e["director_id"], "_raw": e}
    if slot == "shareholder":
        s = _row(con, "company_shareholders", cid, rid)
        if not s:
            return None
        hs, _ = _holders(con, cid, as_of)
        h = next((x for x in hs if x["id"] == rid), None)
        types = {"individual": "Individual", "company": "Company", "llp": "LLP", "fund": "Fund", "trust": "Trust", "other": "Other"}
        return {"id": rid, "full_name": s["shareholder_name"], "holder_type": types.get(s["shareholder_type"]), "category": s["holder_category"],
                "shares": h["shares"] if h else 0, "percentage": h["percentage"] if h else 0, "address": s["address"], "_raw": s}
    if slot == "transaction":
        from . import shares as SH
        if not _row(con, "share_transactions", cid, rid):
            return None
        t = SH._tx_rows(con, cid, "AND id = ?", (rid,))[0]
        party = lambda p: {"shareholder_id": p["shareholder_id"], "full_name": p["name"], "name": p["name"], "quantity": p["quantity"],
                           "consideration": p["consideration_amount"], "certificate_reference": p["certificate_reference"]}
        rec = [party(p) for p in t["parties"] if p["role"] in ("allottee", "holder", "transferee")]
        frm = next((party(p) for p in t["parties"] if p["role"] == "transferor"), None)
        return {"id": rid, "ref": t["ref"], "type": t["type"], "type_label": t["type_label"], "date": t["date"], "effective_date": t["effective_date"],
                "status": t["status_label"], "is_effective": t["status"] == "effective", "share_class": t["class"], "quantity": t["quantity"],
                "face_value": t["face_value"], "issue_price": t["issue_price"], "premium": t["premium"], "consideration": t["consideration_amount"],
                "consideration_type": t["consideration_type"], "consideration_label": t["consideration_label"],
                "issue_method": t["issue_method"], "issue_method_label": t["issue_method_label"],
                "instrument_executed_on": t["instrument_executed_on"], "instrument_received_on": t["instrument_received_on"],
                "approval_details": t["approval_details"], "recipients": rec, "transferor": frm,
                "transferees": [party(p) for p in t["parties"] if p["role"] == "transferee"], "_raw": {**t, "transaction_type": t["type"], "status": t["status"]}}
    if slot == "task":
        from .tasks import STATUS_LABEL
        k = _row(con, "compliance_tasks", cid, rid)
        if not k:
            return None
        return {"id": rid, "title": k["task_title"], "period": k["period_label"], "due_date": k["statutory_due_date"],
                "status": STATUS_LABEL.get(k["status"], k["status"]), "_raw": k}
    raise ST.NotFound()


def slot_choices(con, company, slot, flt=None):
    """Records of the selected company the user can choose for a slot (labels only, never other companies)."""
    cid = company["id"]
    flt = flt or {}
    if slot == "meeting":
        rows = D.rows(con, "SELECT * FROM meetings WHERE company_id = ? AND status != 'cancelled' ORDER BY meeting_date DESC", (cid,))
        lab = lambda r: f"{r['title']} ({r['meeting_date']}, {r['status']})"
    elif slot == "resolution":
        rows = D.rows(con, "SELECT * FROM resolutions WHERE company_id = ? AND status NOT IN ('withdrawn','rejected') ORDER BY created_at DESC", (cid,))
        lab = lambda r: f"{r['title']} ({r['status'].replace('_', ' ')})"
    elif slot == "director":
        rows = D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? ORDER BY status, full_name", (cid,))
        lab = lambda r: f"{r['full_name']}" + (f" (DIN {r['din']})" if r["din"] else "") + ("" if r["status"] == "active" else f" – {r['status']}")
    elif slot == "director_change":
        rows = D.rows(con, "SELECT e.*, COALESCE(d.full_name, e.proposed_name) AS nm FROM director_events e LEFT JOIN company_directors d ON d.id = e.director_id "
                           "WHERE e.company_id = ? AND e.status != 'withdrawn' ORDER BY e.created_at DESC", (cid,))
        lab = lambda r: f"{'Appointment' if r['event_type'] == 'appointment' else 'Resignation'} of {r['nm']} ({r['effective_date'] or 'date to be set'})"
    elif slot == "shareholder":
        rows = D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status != 'removed' ORDER BY shareholder_name", (cid,))
        lab = lambda r: r["shareholder_name"]
    elif slot == "transaction":
        from . import shares as SH
        rows = [{**t, "transaction_type": t["type"]} for t in SH._tx_rows(con, cid) if t["status"] not in ("withdrawn", "rejected", "reversed")]
        lab = lambda r: f"{r['ref']} {r['type_label']} on {r['effective_date'] or r['date']}: {r['summary']} ({r['status_label']})"
    elif slot == "task":
        rows = D.rows(con, "SELECT * FROM compliance_tasks WHERE company_id = ? ORDER BY statutory_due_date", (cid,))
        lab = lambda r: r["task_title"] + (f" – {r['period_label']}" if r["period_label"] else "")
    else:
        raise ST.NotFound()
    return [{"id": r["id"], "name": lab(r)} for r in rows if all(r.get(k) in v for k, v in flt.items())]


# ---------------------------------------------------------------- build
def build(con, company, cfg, record_ids, inputs, doc_date=None, place=None, signatory_id=None):
    """Builds the context for one generation. Returns (context, sources, problems).
    sources: [(path, source_type, record_id)] for the audit trail; problems: {field: message} for records that are missing."""
    cid = company["id"]
    problems, sources = {}, [("company", "company", cid)]
    doc_date = doc_date or dt.date.today().isoformat()
    ctx = {}
    for spec in cfg.get("records") or []:
        slot = spec["slot"]
        rid = (record_ids or {}).get(slot)
        if not rid:
            if spec.get("required", True):
                problems[f"record.{slot}"] = f"Choose the {SLOT_LABEL[slot].lower()} this document is for."
            ctx[slot] = None
            continue
        rec = load_slot(con, company, slot, rid, doc_date)
        if rec is None:
            problems[f"record.{slot}"] = f"The selected {SLOT_LABEL[slot].lower()} was not found in this company."
            ctx[slot] = None
            continue
        raw = rec.pop("_raw", {})
        bad = [k for k, v in (spec.get("filter") or {}).items() if raw.get(k) not in v]
        if bad:
            problems[f"record.{slot}"] = f"This template cannot be used with the selected {SLOT_LABEL[slot].lower()}."
        ctx[slot] = rec
        sources.append((slot, slot, rid))
    dirs = directors(con, cid)
    excluded = (ctx.get("director_change") or {}).get("_director_id")
    sig = None
    if signatory_id:
        sig = next((d for d in dirs if d["id"] == signatory_id), None)
        if not sig:
            problems["signatory_id"] = "Choose a current director of this company as signatory."
    if not sig:
        chair = (ctx.get("meeting") or ctx.get("resolution") or {}).get("_chair_id")
        sig = next((d for d in dirs if d["id"] == chair), None) or next((d for d in dirs if d["id"] != excluded), None)
    if sig:
        sources.append(("signatory", "director", sig["id"]))
    holders, ct = _holders(con, cid, doc_date)
    for s in ("meeting", "resolution", "director_change"):
        if ctx.get(s):
            for k in [k for k in ctx[s] if k.startswith("_")]:
                ctx[s].pop(k)
    ctx.update({
        "company": _company(company, sig),
        "directors": [{k: v for k, v in d.items() if k != "id"} for d in dirs],
        "shareholders": [{k: v for k, v in h.items() if k not in ("id", "address")} for h in holders],
        "share_capital": {"total_shares": ct["total_shares"], "nominal_value": ct["nominal_value"],
                          "classes": [{"name": c["class_name"] if "class_name" in c else c.get("name"), "face_value": c.get("face_value"),
                                       "issued": c.get("issued")} for c in ct["classes"]]},
        "signatory": {"full_name": sig["full_name"], "designation": sig["designation"], "din": sig["din"]} if sig else None,
        "document": {"date": doc_date, "place": place if place is not None else company["registered_city"], "generated_on": doc_date},
        "inputs": inputs or {},
    })
    for v in ctx.values():
        if isinstance(v, dict):
            v.pop("id", None)
    return ctx, sources, problems


def input_values(cfg, ctx_partial, raw, problems):
    """Validates the document-specific inputs declared by the template. They are used for this document only and are never
    written back to company records."""
    out = {}
    for i in cfg.get("inputs") or []:
        k, typ = i["key"], i.get("type", "text")
        v = raw.get(k) if isinstance(raw, dict) else None
        if v in (None, "") and i.get("default"):
            d = i["default"]
            v = dt.date.today().isoformat() if d == "today" else (values_at(ctx_partial, d)[0] if "." in d else d)
        e = {}
        if typ == "date":
            v = S.clean_date(v, k, e)
        elif typ in ("number", "money"):
            dv = L.to_decimal(v) if v not in (None, "") else None
            if v not in (None, "") and (dv is None or dv < 0 or dv > 10 ** 14):
                e[k] = "Enter a number (0 or more)."
            v = (int(dv) if dv is not None and dv == dv.to_integral_value() and typ == "number" else (str(dv) if dv is not None else None))
        elif typ == "select":
            v = S.clean_enum(v, k, e, [o["value"] for o in i.get("options") or []])
        elif typ == "bool":
            v = None if v in (None, "") else v in (True, "yes", "true", "1", 1)
        elif typ == "pick":
            opts = values_at(ctx_partial, i["options_from"] + "[]") if i.get("options_from") else []
            key = i.get("option_value", "shareholder_id")
            v = next((o for o in opts if isinstance(o, dict) and v and str(o.get(key)) == str(v)), None) if v else None
            if raw.get(k) and v is None:
                e[k] = f"Choose one of the listed options for “{i.get('label') or k}”."
        else:
            v = S.clean_text(v, k, e, max_len=4000 if typ == "textarea" else 300, multiline=typ == "textarea")
        problems.update({f"inputs.{kk}": m for kk, m in e.items()})
        out[k] = v
    return out


def pick_options(cfg, ctx):
    """Options for 'pick' inputs (e.g. which allottee a certificate is for), from the loaded records."""
    out = {}
    for i in cfg.get("inputs") or []:
        if i.get("type") == "pick" and i.get("options_from"):
            key = i.get("option_value", "shareholder_id")
            out[i["key"]] = [{"value": o.get(key), "label": f"{o.get('name') or o.get('full_name')}" + (f" ({o['quantity']:,} shares)" if o.get("quantity") else "")}
                             for o in values_at(ctx, i["options_from"] + "[]") if isinstance(o, dict)]
    return out
