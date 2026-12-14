"""Central template registry and document generator (Phase 4, Part 6).

Every template is defined here, on the server: id, name, category, company types, legal provisions with their KB source,
version, effective date, fields (with auto-fill and conditions), conditional sections, output formats, review status
and a complexity flag. The browser only renders what this registry describes.

Review status. A template is "ready" only when its current version has been approved by a qualified reviewer, recorded by
a platform administrator in template_reviews. Until then every template ships as "Under legal review"; documents it
produces carry the banner "DRAFT – NOT LEGALLY REVIEWED" on every page and a warning in the app. Generated documents are
always stored as drafts (review_status 'draft') until the company records that a professional has reviewed them.

Content. The templates contain only standard structure (headings, the facts the company recorded, and the statutory
references listed with them). Wherever the law or the Articles leave a choice, the document carries a bracketed
placeholder for the professional to complete, never an assumed answer. Required information is never silently left out:
a missing required field stops generation with a message.
"""
from __future__ import annotations

import datetime as dt

from . import access as AC
from . import db as D
from . import docx as DX
from . import evidence as EV
from . import pdf as PDF
from . import security as S
from . import store as ST

STATUS = {"draft": "Draft", "under_review": "Under legal review", "approved": "Approved", "deprecated": "Deprecated"}
BANNER = "DRAFT – NOT LEGALLY REVIEWED"
REVIEW_BANNER = "DRAFT – SUBJECT TO PROFESSIONAL REVIEW"
DOC_REVIEW = {"draft": "Draft", "professionally_reviewed": "Reviewed by a professional (as recorded by you)", "final": "Final (as recorded by you)"}

COMPANY_FIELDS = [
    {"key": "company_name", "label": "Company name", "type": "text", "required": True, "auto": "company.company_name"},
    {"key": "cin", "label": "CIN", "type": "text", "required": "incorporated", "auto": "company.cin",
     "help": "Corporate Identity Number from the Certificate of Incorporation."},
    {"key": "registered_office", "label": "Registered office", "type": "textarea", "required": True, "auto": "company.registered_office"},
    {"key": "document_date", "label": "Date of this document", "type": "date", "required": True, "auto": "today"},
    {"key": "place", "label": "Place", "type": "text", "required": False, "auto": "company.registered_city"},
]
SIGNATORY = [
    {"key": "signatory_name", "label": "Signed by (name)", "type": "text", "required": True, "auto": "record.default_signatory"},
    {"key": "signatory_designation", "label": "Designation", "type": "text", "required": True, "auto": "record.default_designation"},
    {"key": "signatory_din", "label": "DIN of signatory", "type": "text", "required": False, "auto": "record.default_din"},
]
YESNO = [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No / not yet"}]


def _src(section, source="SRC-001", note=None):
    return {"reference": section, "source_id": source, **({"note": note} if note else {})}


# ---------------------------------------------------------------- registry
TEMPLATES = {
    "TPL-BOARD-NOTICE": {
        "name": "Notice of Board meeting", "category": "meeting", "record": "meeting", "record_filter": {"meeting_type": ["board"]},
        "provisions": [_src("s.173(3) – notice of Board meetings"), _src("SS-1 – notice of meeting", "SRC-029")],
        "fields": [{"key": "notice_date", "label": "Date of notice", "type": "date", "required": True, "auto": "today"},
                   {"key": "vc_details", "label": "Video conference joining details", "type": "textarea",
                    "required_if": {"record.mode": ["video", "hybrid"]}, "show_if": {"record.mode": ["video", "hybrid"]}},
                   {"key": "shorter_notice", "label": "Called at shorter notice for urgent business?", "type": "select", "options": YESNO,
                    "required": False}],
        "sections": ["Video conference details (when the meeting is by video conference or hybrid)",
                     "Shorter-notice statement (when called at shorter notice)"],
        "complex": False, "marks_notice_prepared": True},
    "TPL-AGENDA": {
        "name": "Agenda", "category": "meeting", "record": "meeting",
        "provisions": [_src("SS-1 / SS-2 – agenda and notes on agenda", "SRC-029")],
        "fields": [], "sections": ["Notes on agenda items (when descriptions are recorded)"], "complex": False},
    "TPL-MINUTES": {
        "name": "Minutes of meeting", "category": "meeting", "record": "meeting", "record_filter": {"status": ["held"]},
        "provisions": [_src("s.118 – minutes of proceedings"), _src("SS-1 / SS-2 – minutes", "SRC-029")],
        "fields": [], "sections": ["Uses the latest version of the minutes prepared in the meeting"], "complex": True},
    "TPL-BOARD-RES": {
        "name": "Board resolution (certified copy)", "category": "meeting", "record": "resolution",
        "record_filter": {"resolution_type": ["board", "circular"]},
        "provisions": [_src("s.179 – powers of the Board"), _src("s.175 – resolutions by circulation")],
        "fields": [], "sections": ["Certified true copy (approved resolutions) or draft for consideration (others)",
                                   "Passed at a meeting or by circulation"], "complex": False},
    "TPL-SH-RES": {
        "name": "Shareholders' resolution (certified copy)", "category": "meeting", "record": "resolution",
        "record_filter": {"resolution_type": ["ordinary", "special"]},
        "provisions": [_src("s.114 – ordinary and special resolutions"), _src("s.102 – explanatory statement")],
        "fields": [{"key": "explanatory_statement", "label": "Explanatory statement", "type": "textarea",
                    "required_if": {"record.resolution_type": ["special"]},
                    "help": "Required for special business (s.102). Your Company Secretary normally drafts this."}],
        "sections": ["Ordinary or special resolution heading", "Explanatory statement (special business)"], "complex": True},
    "TPL-AUDITOR-APPT": {
        "name": "Board resolution – appointment of auditor", "category": "financial", "record": None,
        "provisions": [_src("s.139(6) – first auditor"), _src("s.139(1) – appointment at AGM"), _src("s.141 – eligibility"),
                       _src("Rule 4 – consent and certificate", "SRC-006")],
        "fields": [{"key": "appointment_type", "label": "Appointment", "type": "select", "required": True,
                    "options": [{"value": "first", "label": "First auditor (by the Board after incorporation)"},
                                {"value": "agm", "label": "Recommendation to shareholders for appointment at the AGM"}]},
                   {"key": "meeting_date", "label": "Board meeting date", "type": "date", "required": True},
                   {"key": "auditor_name", "label": "Auditor / firm name", "type": "text", "required": True},
                   {"key": "firm_registration_number", "label": "Firm registration number (ICAI)", "type": "text", "required": True},
                   {"key": "auditor_address", "label": "Auditor's address", "type": "textarea", "required": False},
                   {"key": "consent_received", "label": "Written consent and eligibility certificate received?", "type": "select",
                    "options": YESNO, "required": True},
                   {"key": "remuneration", "label": "Remuneration (leave blank if to be fixed later)", "type": "text", "required": False}],
        "sections": ["First auditor or AGM recommendation wording", "Consent and certificate statement or a reminder to obtain it"],
        "complex": True},
    "TPL-DIR-APPT": {
        "name": "Board resolution – appointment of director", "category": "director", "record": "director_event",
        "record_filter": {"event_type": ["appointment"]},
        "provisions": [_src("s.161(1) – additional director"), _src("s.152 – appointment and consent (DIR-2)"),
                       _src("s.164 – disqualification (DIR-8 declaration)", "SRC-005"), _src("s.184(1) – disclosure of interest (MBP-1)")],
        "fields": [{"key": "appointment_basis", "label": "Appointed as", "type": "select", "required": True,
                    "options": [{"value": "additional", "label": "Additional director (by the Board)"},
                                {"value": "general_meeting", "label": "Director, subject to shareholders' approval"}]},
                   {"key": "meeting_date", "label": "Board meeting date", "type": "date", "required": True, "auto": "record.effective_date"},
                   {"key": "consent_received", "label": "Consent to act (DIR-2) received?", "type": "select", "options": YESNO, "required": True},
                   {"key": "dir8_received", "label": "Declaration of non-disqualification (DIR-8) received?", "type": "select", "options": YESNO,
                    "required": True}],
        "sections": ["Additional director tenure wording or shareholder approval wording", "Reminders for any document not yet received"],
        "complex": True},
    "TPL-DIR-RESIGN-ACK": {
        "name": "Board resolution – noting a director's resignation", "category": "director", "record": "director_event",
        "record_filter": {"event_type": ["resignation"]},
        "provisions": [_src("s.168(1) – resignation of director")],
        "fields": [{"key": "meeting_date", "label": "Board meeting date", "type": "date", "required": True}],
        "sections": ["Reason (if recorded)"], "complex": False},
    "TPL-SHARE-CERT": {
        "name": "Share certificate", "category": "shareholder", "record": "share_transaction",
        "record_filter": {"transaction_type": ["allotment", "initial_allotment", "opening_balance", "transfer"], "status": ["effective"]},
        "provisions": [_src("s.46 – certificate of shares"), _src("Rule 5 – issue of share certificates (Form SH-1)", "SRC-007")],
        "fields": [{"key": "holder_id", "label": "Shareholder", "type": "party", "required": True},
                   {"key": "certificate_number", "label": "Certificate number", "type": "text", "required": True},
                   {"key": "folio_number", "label": "Register folio number", "type": "text", "required": True},
                   {"key": "distinctive_from", "label": "Distinctive numbers from", "type": "number", "required": True},
                   {"key": "distinctive_to", "label": "Distinctive numbers to", "type": "number", "required": True},
                   {"key": "paid_up_per_share", "label": "Amount paid up per share (₹)", "type": "number", "required": True},
                   {"key": "signatory_1", "label": "Signed by – director", "type": "text", "required": True, "auto": "record.default_signatory"},
                   {"key": "signatory_2", "label": "Signed by – second director or Company Secretary", "type": "text", "required": True}],
        "sections": ["Certificate particulars from the share register"], "complex": True,
        "warning": "The prescribed format is Form SH-1. Check this draft against the prescribed form, the stamp duty payable and "
                   "your Articles before issuing a certificate. Many private companies must now issue shares only in demat form."},
    "TPL-ALLOTMENT": {
        "name": "Board resolution – allotment of shares", "category": "shareholder", "record": "share_transaction",
        "record_filter": {"transaction_type": ["allotment"]},
        "provisions": [_src("s.62(1)(a) – rights issue"), _src("s.62(1)(b) – employee stock options"),
                       _src("s.42 / s.62(1)(c) – private placement / preferential allotment"), _src("s.39 – allotment"),
                       _src("Rule 14 – private placement", "SRC-008")],
        "fields": [{"key": "meeting_date", "label": "Board meeting date", "type": "date", "required": True},
                   {"key": "legal_basis", "label": "Provision under which the shares are allotted", "type": "text",
                    "required_if": {"record.issue_method": ["subscriber", "bonus", "other"]},
                    "show_if": {"record.issue_method": ["subscriber", "bonus", "other"]}}],
        "sections": ["Provision by issue method", "Allottee table from the share register"], "complex": True},
    "TPL-TRANSFER": {
        "name": "Board resolution – approval of share transfer", "category": "shareholder", "record": "share_transaction",
        "record_filter": {"transaction_type": ["transfer"]},
        "provisions": [_src("s.56(1) – transfer of securities (Form SH-4)"), _src("Rule 11 – instrument of transfer", "SRC-007")],
        "fields": [{"key": "meeting_date", "label": "Board meeting date", "type": "date", "required": True},
                   {"key": "stamp_duty_paid", "label": "Instrument duly stamped?", "type": "select", "options": YESNO, "required": True}],
        "sections": ["Transfer particulars from the share register", "Reminder when stamping is not confirmed"], "complex": False},
}
VERSION = {k: 1 for k in TEMPLATES}
EFFECTIVE = {k: "2026-12-14" for k in TEMPLATES}
FORMATS = ["docx", "pdf"]
COMPANY_TYPES = ["PRIVATE_LIMITED", "OPC"]
for _k, _t in TEMPLATES.items():
    _t.setdefault("company_types", COMPANY_TYPES)
    _t.setdefault("formats", FORMATS)
    if _k not in ("TPL-AGENDA", "TPL-SHARE-CERT", "TPL-MINUTES"):
        _t["fields"] = list(_t["fields"]) + SIGNATORY


# ---------------------------------------------------------------- review status
def status_of(con, tid, version=None):
    version = version or VERSION[tid]
    r = D.row(con, "SELECT * FROM template_reviews WHERE template_id = ? AND template_version = ? ORDER BY at DESC, rowid DESC LIMIT 1", (tid, version))
    return (r["review_status"] if r else "under_review"), r


def registry(con, company=None):
    out = []
    for tid, t in TEMPLATES.items():
        st, r = status_of(con, tid)
        if company and company["company_type"] not in t["company_types"]:
            continue
        out.append({"id": tid, "name": t["name"], "category": t["category"], "category_label": EV.REPO_LABEL[t["category"]],
                    "company_types": t["company_types"], "provisions": t["provisions"], "version": VERSION[tid], "effective_date": EFFECTIVE[tid],
                    "fields": [f for f in COMPANY_FIELDS] + t["fields"], "sections": t["sections"], "formats": t["formats"],
                    "record": t["record"], "record_filter": t.get("record_filter"), "status": st, "status_label": STATUS[st],
                    "ready": st == "approved", "complex": t["complex"], "warning": t.get("warning"),
                    "reviewed_by": r["reviewer_name"] if r else None, "reviewed_at": r["at"] if r else None})
    return out


def review_history(con, tid):
    return D.rows(con, "SELECT template_version, review_status, reviewer_name, notes, at FROM template_reviews WHERE template_id = ? ORDER BY at DESC, rowid DESC", (tid,))


def set_review(con, user, tid, data, ip=None):
    """Platform administrators only (route admin=True). Records who reviewed which version and the outcome."""
    if tid not in TEMPLATES:
        raise ST.NotFound()
    e = {}
    st = S.clean_enum(data.get("status"), "status", e, list(STATUS), required=True)
    name = S.clean_text(data.get("reviewer_name"), "reviewer_name", e, max_len=120, required=st == "approved")
    notes = S.clean_text(data.get("notes"), "notes", e, max_len=1000, multiline=True)
    if st == "approved" and not name:
        e["reviewer_name"] = "Record the name and qualification of the professional who approved this template."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        con.execute("INSERT INTO template_reviews(id, template_id, template_version, review_status, reviewer_name, reviewer_user_id, notes, at) "
                    "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), tid, VERSION[tid], st, name, user["id"], notes, D.now()))
        D.audit(con, user["id"], None, "template.review", "template", tid, {"status": st, "version": VERSION[tid]}, ip)
    return [x for x in registry(con) if x["id"] == tid][0]


# ---------------------------------------------------------------- records
def _company_ctx(c):
    from .meetings import registered_office
    return {"company_name": c["company_name"], "cin": c["cin"], "registered_office": registered_office(c), "registered_city": c["registered_city"],
            "incorporated": bool(c["incorporation_date"])}


def _directors(con, cid):
    return D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status = 'active' ORDER BY appointment_date, created_at", (cid,))


def load_record(con, company, rtype, rid):
    cid = company["id"]
    if not rtype:
        d = _directors(con, cid)
        return {"default_signatory": d[0]["full_name"] if d else None, "default_designation": d[0]["designation"] if d else "Director",
                "default_din": d[0]["din"] if d else None}
    table = {"meeting": "meetings", "resolution": "resolutions", "director_event": "director_events", "share_transaction": "share_transactions"}[rtype]
    r = D.row(con, f"SELECT * FROM {table} WHERE id = ? AND company_id = ?", (rid if isinstance(rid, str) else "", cid))
    if not r:
        raise S.ValidationError({"record_id": "Choose the record this document is for."})
    r = dict(r)
    dirs = _directors(con, cid)
    sig = dirs[0] if dirs else None
    if rtype == "meeting":
        r["agenda"] = D.rows(con, "SELECT * FROM meeting_agenda_items WHERE meeting_id = ? ORDER BY position", (rid,))
        r["minutes"] = D.row(con, "SELECT * FROM meeting_minutes WHERE meeting_id = ? ORDER BY version DESC LIMIT 1", (rid,))
        if r["chair_director_id"]:
            sig = D.row(con, "SELECT * FROM company_directors WHERE id = ?", (r["chair_director_id"],)) or sig
    elif rtype == "resolution":
        r["meeting"] = D.row(con, "SELECT * FROM meetings WHERE id = ?", (r["meeting_id"],)) if r["meeting_id"] else None
    elif rtype == "director_event":
        det = D.jload(r["details_json"]) or {}
        d = D.row(con, "SELECT * FROM company_directors WHERE id = ?", (r["director_id"],)) if r["director_id"] else None
        r["director"] = {"name": d["full_name"] if d else det.get("full_name") or r["proposed_name"], "din": d["din"] if d else det.get("din"),
                         "designation": r["designation"] or (d["designation"] if d else det.get("designation")) or "Director"}
        sig = next((x for x in dirs if x["id"] != r["director_id"]), sig)
    elif rtype == "share_transaction":
        from .shares import _tx_rows
        r = {**r, **_tx_rows(con, cid, "AND id = ?", (rid,))[0]}
    r["default_signatory"] = sig["full_name"] if sig else None
    r["default_designation"] = (sig["designation"] or "Director") if sig else "Director"
    r["default_din"] = sig["din"] if sig else None
    return r


def record_choices(con, company, tid):
    t = TEMPLATES[tid]
    if not t["record"]:
        return []
    cid = company["id"]
    flt = t.get("record_filter") or {}
    if t["record"] == "meeting":
        rows = D.rows(con, "SELECT * FROM meetings WHERE company_id = ? AND status != 'cancelled' ORDER BY meeting_date DESC", (cid,))
        lab = lambda r: f"{r['title']} ({r['meeting_date']})"
    elif t["record"] == "resolution":
        rows = D.rows(con, "SELECT * FROM resolutions WHERE company_id = ? AND status NOT IN ('withdrawn','rejected') ORDER BY created_at DESC", (cid,))
        lab = lambda r: f"{r['title']} ({r['status'].replace('_', ' ')})"
    elif t["record"] == "director_event":
        rows = D.rows(con, "SELECT e.*, COALESCE(d.full_name, e.proposed_name) AS nm FROM director_events e LEFT JOIN company_directors d ON d.id = e.director_id "
                           "WHERE e.company_id = ? AND e.status != 'withdrawn' ORDER BY e.created_at DESC", (cid,))
        lab = lambda r: f"{'Appointment' if r['event_type'] == 'appointment' else 'Resignation'} of {r['nm']} ({r['effective_date'] or 'date to be set'})"
    else:
        from .shares import _tx_rows
        rows = [{**t_, "transaction_type": t_["type"]} for t_ in _tx_rows(con, cid) if t_["status"] not in ("withdrawn", "rejected", "reversed")]
        lab = lambda r: f"{r['ref']} {r['type_label']} on {r['effective_date'] or r['date']}: {r['summary']}"
    out = []
    for r in rows:
        if all(r.get(k) in v for k, v in flt.items()):
            item = {"id": r["id"], "name": lab(r)}
            if t["record"] == "share_transaction":
                item["parties"] = [{"id": p["shareholder_id"], "name": p["name"], "quantity": p["quantity"]}
                                   for p in r["parties"] if p["role"] in ("allottee", "holder", "transferee")]
            out.append(item)
    return out


# ---------------------------------------------------------------- fields
def _auto(spec, c, rec):
    a = spec.get("auto")
    if not a:
        return None
    if a == "today":
        return dt.date.today().isoformat()
    src, key = a.split(".", 1)
    if src == "company":
        return c.get(key)
    return (rec or {}).get(key)


def _cond(cond, rec):
    if not cond:
        return None
    return all((rec or {}).get(k.split(".", 1)[1]) in v for k, v in cond.items())


def prefill(con, company, tid, record_id=None):
    """Field list with values auto-filled from the company profile and the chosen record."""
    if tid not in TEMPLATES:
        raise ST.NotFound()
    t = TEMPLATES[tid]
    c = _company_ctx(company)
    rec = load_record(con, company, t["record"], record_id) if (record_id or not t["record"]) else None
    fields = []
    for f in COMPANY_FIELDS + t["fields"]:
        show = _cond(f.get("show_if"), rec)
        if show is False:
            continue
        req = f.get("required")
        if req == "incorporated":
            req = c["incorporated"]
        if f.get("required_if"):
            req = bool(_cond(f["required_if"], rec))
        fields.append({**{k: v for k, v in f.items() if k not in ("auto", "show_if", "required_if")}, "required": bool(req),
                       "value": _auto(f, c, rec)})
    return {"template": [x for x in registry(con) if x["id"] == tid][0], "fields": fields,
            "records": record_choices(con, company, tid), "record_id": record_id}


def _validate(con, company, tid, values, record_id):
    pf = prefill(con, company, tid, record_id)
    e, out = {}, {}
    for f in pf["fields"]:
        raw = values.get(f["key"]) if f["key"] in values else f["value"]
        if f["type"] == "date":
            v = S.clean_date(raw, f["key"], e)
        elif f["type"] == "number":
            v = S.clean_float(raw, f["key"], e, min_v=0, max_v=10 ** 14)
        elif f["type"] == "select":
            v = S.clean_enum(raw, f["key"], e, [o["value"] for o in f["options"]])
        elif f["type"] == "party":
            v = raw if raw else None
        else:
            v = S.clean_text(raw, f["key"], e, max_len=4000 if f["type"] == "textarea" else 300, multiline=f["type"] == "textarea")
        if f["required"] and v in (None, "") and f["key"] not in e:
            e[f["key"]] = f"{f['label']} is required for this document."
        out[f["key"]] = v
    if e:
        raise S.ValidationError(e)
    return out, pf


# ---------------------------------------------------------------- content
def _money(v):
    if v is None:
        return "[amount]"
    return f"₹{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) and v != int(v) else f"₹{int(v):,}"


def _signature(v, extra_for=True):
    lines = [f"For {v['company_name']}"] if extra_for else []
    lines += [v.get("signatory_name") or "[name]", v.get("signatory_designation") or "[designation]"]
    if v.get("signatory_din"):
        lines.append(f"DIN: {v['signatory_din']}")
    lines += [f"Date: {v['document_date']}"] + ([f"Place: {v['place']}"] if v.get("place") else [])
    return ("sig", [lines])


def _when(m):
    s = m["meeting_date"]
    if m.get("start_time"):
        s += f" at {m['start_time']}" + (f" (to {m['end_time']})" if m.get("end_time") else "")
    return s


def build(tid, v, rec, c):
    """Returns (title, blocks, warnings) for template tid."""
    W = []
    if tid == "TPL-BOARD-NOTICE":
        m = rec
        blocks = [("title", "NOTICE OF MEETING OF THE BOARD OF DIRECTORS"),
                  ("p", f"Notice is hereby given that a meeting of the Board of Directors of {v['company_name']} will be held on {_when(m)} "
                        f"at {m['venue'] or '[venue]'} to transact the business set out below."),
                  ("h", "Agenda"),
                  ("numbered", [a["title"] for a in m["agenda"]] or ["[Add agenda items in the meeting before sending]"])]
        if not m["agenda"]:
            W.append("The meeting has no agenda items yet.")
        if m["mode"] in ("video", "hybrid"):
            blocks += [("h", "Participation through video conferencing"), ("p", v.get("vc_details") or "[joining details]"),
                       ("p", "[Confirm the procedure for participation through video conferencing under Rule 3 of the Companies (Meetings of "
                             "Board and its Powers) Rules, 2014 and SS-1, including any matters that may not be dealt with by video conference.]")]
        if v.get("shorter_notice") == "yes":
            blocks.append(("p", "This meeting is being called at shorter notice to transact urgent business. [Confirm that the conditions in "
                                "the proviso to s.173(3) are met.]"))
        blocks += [("space",), ("p", f"Date of notice: {v['notice_date']}"), _signature(v)]
        return "Notice of Board meeting", blocks, W
    if tid == "TPL-AGENDA":
        m = rec
        blocks = [("title", f"AGENDA – {m['title'].upper()}"), ("subtitle", f"{_when(m)} · {m['venue'] or '[venue]'}"),
                  ("numbered", [a["title"] for a in m["agenda"]] or ["[No agenda items yet]"])]
        notes = [a for a in m["agenda"] if a["description"]]
        if notes:
            blocks.append(("h", "Notes on agenda"))
            for i, a in enumerate(m["agenda"], 1):
                if a["description"]:
                    blocks += [("h", f"Item {i}: {a['title']}"), ("p", a["description"])]
        return f"Agenda – {m['title']}", blocks, W
    if tid == "TPL-MINUTES":
        mm = rec["minutes"]
        if not mm:
            raise S.ValidationError({"record_id": "Prepare the minutes in the meeting first."})
        if mm["review_status"] not in ("approved", "signed"):
            W.append("These minutes have not been approved yet.")
        content = mm["content"]
        from .meetings import DRAFT_HEADER
        if mm["review_status"] in ("approved", "signed"):
            content = content.replace(DRAFT_HEADER, "", 1).lstrip()
        return f"Minutes – {rec['title']}", [("pre", content)], W
    if tid in ("TPL-BOARD-RES", "TPL-SH-RES"):
        r = rec
        if not (r["content"] or "").strip():
            raise S.ValidationError({"record_id": "Add the text of the resolution first (open the resolution and edit it)."})
        approved = r["status"] in ("approved", "executed")
        m = r["meeting"]
        if tid == "TPL-BOARD-RES":
            how = f"by circulation on {r['approval_date'] or '[date]'}" if r["resolution_type"] == "circular" else \
                f"at its meeting held on {(m or {}).get('meeting_date') or '[date]'} at {(m or {}).get('venue') or '[venue]'}"
            head = f"CERTIFIED TRUE COPY OF THE RESOLUTION PASSED BY THE BOARD OF DIRECTORS OF {v['company_name'].upper()} {how.upper()}"
        else:
            kind = "SPECIAL RESOLUTION" if r["resolution_type"] == "special" else "ORDINARY RESOLUTION"
            mt = {"agm": "ANNUAL GENERAL MEETING", "egm": "EXTRAORDINARY GENERAL MEETING"}.get((m or {}).get("meeting_type"), "GENERAL MEETING")
            head = f"CERTIFIED TRUE COPY OF THE {kind} PASSED BY THE MEMBERS OF {v['company_name'].upper()} AT THE {mt} HELD ON " \
                   f"{((m or {}).get('meeting_date') or '[date]')}"
        if not approved:
            head = "DRAFT RESOLUTION FOR CONSIDERATION – NOT PASSED"
            W.append("This resolution has not been approved; the document is a draft for consideration, not a certified copy.")
        blocks = [("title", head), ("h", r["title"]), ("p", r["content"])]
        if tid == "TPL-SH-RES" and v.get("explanatory_statement"):
            blocks += [("h", "Explanatory statement (s.102)"), ("p", v["explanatory_statement"])]
        if approved:
            blocks.append(("p", "Certified to be a true copy."))
        blocks.append(_signature(v))
        return r["title"], blocks, W
    if tid == "TPL-AUDITOR-APPT":
        firm = f"{v['auditor_name']} (Firm Registration No. {v['firm_registration_number']})" + (f", {v['auditor_address']}" if v.get("auditor_address") else "")
        if v["appointment_type"] == "first":
            res = (f"RESOLVED THAT pursuant to section 139(6) of the Companies Act, 2013 and the rules made thereunder, {firm} be and is hereby "
                   f"appointed as the first Statutory Auditor of the Company, to hold office until the conclusion of the first Annual General Meeting"
                   + (f", at a remuneration of {v['remuneration']}." if v.get("remuneration") else ", at a remuneration to be fixed by the Board."))
        else:
            res = (f"RESOLVED THAT subject to the approval of the members at the Annual General Meeting and pursuant to section 139(1) of the "
                   f"Companies Act, 2013 and the rules made thereunder, the Board recommends the appointment of {firm} as Statutory Auditor of the "
                   f"Company to hold office from the conclusion of that Annual General Meeting until the conclusion of the sixth Annual General Meeting "
                   f"thereafter" + (f", at a remuneration of {v['remuneration']}." if v.get("remuneration") else ", at a remuneration to be fixed by the members or as they may authorise."))
        blocks = [("title", "EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS"), ("subtitle", f"Meeting held on {v['meeting_date']}"),
                  ("h", "Appointment of Statutory Auditor"), ("p", res),
                  ("p", "RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to intimate the auditor and to file the "
                        "necessary forms with the Registrar of Companies and to do all acts necessary to give effect to this resolution.")]
        if v["consent_received"] == "yes":
            blocks.insert(3, ("p", "The Board noted the written consent of the auditor and the certificate that the appointment satisfies the "
                                   "conditions in section 141 (Rule 4 of the Companies (Audit and Auditors) Rules, 2014)."))
        else:
            W.append("Obtain the auditor's written consent and eligibility certificate before the appointment.")
            blocks.insert(3, ("note", "[Obtain the auditor's written consent and eligibility certificate before passing this resolution.]"))
        blocks.append(_signature(v))
        return "Appointment of auditor", blocks, W
    if tid == "TPL-DIR-APPT":
        d = rec["director"]
        who = f"{d['name']} (DIN: {d['din'] or '[DIN]'})"
        if not d["din"]:
            W.append("The director's DIN is not recorded.")
        if v["appointment_basis"] == "additional":
            res = (f"RESOLVED THAT pursuant to section 161(1) of the Companies Act, 2013 and the Articles of Association of the Company, {who} be "
                   f"and is hereby appointed as an Additional Director of the Company with effect from {rec['effective_date'] or v['meeting_date']}, "
                   f"to hold office up to the date of the next Annual General Meeting [confirm against s.161(1) and the Articles].")
        else:
            res = (f"RESOLVED THAT subject to the approval of the members, and pursuant to section 152 of the Companies Act, 2013, the Board "
                   f"recommends the appointment of {who} as {d['designation']} of the Company.")
        blocks = [("title", "EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS"), ("subtitle", f"Meeting held on {v['meeting_date']}"),
                  ("h", f"Appointment of {d['name']} as {d['designation']}"), ("p", res)]
        for key, text, reminder in (("consent_received", "The Board noted the consent to act as director in Form DIR-2.",
                                     "[Obtain the consent in Form DIR-2 before the appointment.]"),
                                    ("dir8_received", "The Board noted the declaration in Form DIR-8 that the director is not disqualified.",
                                     "[Obtain the declaration in Form DIR-8.]")):
            if v[key] == "yes":
                blocks.append(("p", text))
            else:
                blocks.append(("note", reminder))
                W.append(reminder.strip("[]"))
        blocks += [("p", "RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to file the necessary forms with the "
                         "Registrar of Companies and to make the necessary entries in the statutory registers."), _signature(v)]
        return f"Appointment of {d['name']}", blocks, W
    if tid == "TPL-DIR-RESIGN-ACK":
        d = rec["director"]
        res = (f"RESOLVED THAT the Board takes note of the resignation of {d['name']} (DIN: {d['din'] or '[DIN]'}) from the office of Director "
               f"of the Company, tendered by letter dated {rec['submission_date'] or '[date]'}, with effect from {rec['effective_date'] or '[date]'}, "
               f"pursuant to section 168(1) of the Companies Act, 2013.")
        blocks = [("title", "EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS"), ("subtitle", f"Meeting held on {v['meeting_date']}"),
                  ("h", f"Resignation of {d['name']}"), ("p", res)]
        if rec.get("reason"):
            blocks.append(("p", f"Reason stated in the letter: {rec['reason']}"))
        blocks += [("p", "RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to file the necessary forms with the "
                         "Registrar of Companies and to make the necessary entries in the statutory registers."), _signature(v)]
        return f"Resignation of {d['name']}", blocks, W
    if tid == "TPL-SHARE-CERT":
        t = rec
        party = next((p for p in t["parties"] if p["shareholder_id"] == v["holder_id"] and p["role"] in ("allottee", "holder", "transferee")), None)
        if not party:
            raise S.ValidationError({"holder_id": "Choose a shareholder who received shares in this transaction."})
        n = int(v["distinctive_to"]) - int(v["distinctive_from"]) + 1
        if n != party["quantity"]:
            raise S.ValidationError({"distinctive_to": f"The distinctive numbers cover {n:,} shares but {party['name']} received {party['quantity']:,}."})
        if t["face_value"] is None:
            raise S.ValidationError({"record_id": "Record the face value of this share class on the Shareholders page first."})
        blocks = [("title", "SHARE CERTIFICATE"), ("subtitle", f"Certificate No. {v['certificate_number']} · Folio No. {v['folio_number']}"),
                  ("table", ["Particular", "Detail"], [
                      ["Name of shareholder", party["name"]], ["Class of shares", t["class"]], ["Number of shares", f"{party['quantity']:,}"],
                      ["Distinctive numbers", f"{int(v['distinctive_from']):,} to {int(v['distinctive_to']):,}"],
                      ["Face value per share", _money(t["face_value"])], ["Amount paid up per share", _money(v["paid_up_per_share"])],
                      ["Date of " + ("allotment" if t["type"] == "allotment" else "transfer" if t["type"] == "transfer" else "entry"), t.get("effective_date") or t["date"]]]),
                  ("p", f"This is to certify that the person named above is the registered holder of the shares described above, subject to the "
                        f"Memorandum and Articles of Association of {v['company_name']}."),
                  ("note", "[Given under the common seal, if any, of the company. Confirm the signatories required by Rule 5(3) of the Companies "
                           "(Share Capital and Debentures) Rules, 2014.]"),
                  ("sig", [[v["signatory_1"], "Director"], [v["signatory_2"], "Director / Company Secretary"]])]
        return f"Share certificate {v['certificate_number']}", blocks, W
    if tid == "TPL-ALLOTMENT":
        t = rec
        basis = {"private_placement": "sections 42 and 62(1)(c) of the Companies Act, 2013 read with Rule 14 of the Companies (Prospectus and "
                                      "Allotment of Securities) Rules, 2014",
                 "rights": "section 62(1)(a) of the Companies Act, 2013", "esop": "section 62(1)(b) of the Companies Act, 2013"}.get(t["issue_method"]) \
            or v.get("legal_basis")
        rows = [[p["name"], f"{p['quantity']:,}", t["class"], _money(t["face_value"]) if t["face_value"] else "[face value]",
                 _money(t["issue_price"]) if t["issue_price"] is not None else "[issue price]"] for p in t["parties"]]
        res = (f"RESOLVED THAT pursuant to {basis}, and the Articles of Association of the Company, {t['quantity']:,} {t['class']} be and are hereby "
               f"allotted to the persons listed below" + (f" for {CONS.get(t['consideration_type'], 'consideration')}" if t["consideration_type"] else "") + ":")
        blocks = [("title", "EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS"), ("subtitle", f"Meeting held on {v['meeting_date']}"),
                  ("h", "Allotment of shares"), ("p", res), ("table", ["Allottee", "Number of shares", "Class", "Face value", "Issue price"], rows),
                  ("p", "RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to issue share certificates or credit the "
                        "shares in dematerialised form as applicable, to make the necessary entries in the register of members and to file the "
                        "return of allotment and other forms with the Registrar of Companies.")]
        if t["status"] != "effective":
            W.append("This allotment is not yet recorded as effective in the share register.")
        if t["face_value"] is None:
            W.append("The face value of this share class is not recorded.")
        blocks.append(_signature(v))
        return "Allotment of shares", blocks, W
    if tid == "TPL-TRANSFER":
        t = rec
        frm = next(p for p in t["parties"] if p["role"] == "transferor")
        tos = [p for p in t["parties"] if p["role"] == "transferee"]
        res = (f"RESOLVED THAT pursuant to section 56 of the Companies Act, 2013 and the Articles of Association of the Company, the transfer of "
               f"{t['quantity']:,} {t['class']} from {frm['name']} to {', '.join(p['name'] + ' (' + format(p['quantity'], ',') + ')' for p in tos)}, "
               f"under the instrument of transfer in Form SH-4 dated {t['instrument_executed_on'] or '[date]'}, received by the Company on "
               f"{t['instrument_received_on'] or '[date]'}, be and is hereby approved, and the name of the transferee be entered in the register of members.")
        blocks = [("title", "EXTRACT OF THE RESOLUTION OF THE BOARD OF DIRECTORS"), ("subtitle", f"Meeting held on {v['meeting_date']}"),
                  ("h", "Approval of share transfer"), ("p", res)]
        if v["stamp_duty_paid"] != "yes":
            blocks.append(("note", "[Confirm that the instrument of transfer is duly stamped before the transfer is registered.]"))
            W.append("Stamping of the instrument of transfer is not confirmed.")
        blocks += [("p", "RESOLVED FURTHER THAT any Director of the Company be and is hereby authorised to endorse the share certificates or "
                         "effect the transfer in dematerialised form as applicable and to update the register of members."), _signature(v)]
        return "Share transfer", blocks, W
    raise ST.NotFound()


CONS = {"cash": "cash", "other_than_cash": "consideration other than cash", "none": "no consideration"}


# ---------------------------------------------------------------- generate
def generate(con, db_path, kb, user, company, tid, data, ip=None, sample=False):
    if tid not in TEMPLATES:
        raise ST.NotFound()
    if not sample:
        AC.require(con, user, company, "documents.manage")
    t = TEMPLATES[tid]
    st, _ = status_of(con, tid)
    if st == "deprecated":
        raise S.ValidationError({"template": "This template is no longer in use."})
    record_id = data.get("record_id") or None
    if t["record"] and not record_id:
        raise S.ValidationError({"record_id": "Choose the record this document is for."})
    values = data.get("values") if isinstance(data.get("values"), dict) else {}
    v, pf = _validate(con, company, tid, values, record_id)
    rec = load_record(con, company, t["record"], record_id) if t["record"] else None
    title, blocks, warnings = build(tid, v, rec, company)
    banner = BANNER if st != "approved" else REVIEW_BANNER
    header = [v["company_name"] + (f" · CIN {v['cin']}" if v.get("cin") else ""), "Registered office: " + (v["registered_office"] or "")]
    refs = "References: " + "; ".join(p["reference"] for p in t["provisions"])
    blocks = blocks + [("space",), ("note", f"{refs}. Template {tid} v{VERSION[tid]} ({STATUS[st]}). Generated on {dt.date.today().isoformat()}; "
                                           f"review before use. This platform does not file or serve documents.")]
    if t["complex"]:
        warnings.insert(0, "This document should be reviewed by a Company Secretary or lawyer before it is used.")
    if st != "approved":
        warnings.insert(0, "This template has not been approved by a legal reviewer yet. Use the document as a draft only.")
    fmts = [f for f in (data.get("formats") or FORMATS) if f in FORMATS] or FORMATS
    docx_bytes = DX.render(blocks, header_lines=header, banner=banner, title=title) if "docx" in fmts else None
    pdf_bytes = PDF.render_blocks(blocks, header=header, banner=banner) if "pdf" in fmts else None
    base = "".join(ch if ch.isalnum() or ch in " -" else " " for ch in title).strip().replace("  ", " ")[:80] or "Document"
    gid = D.new_id()
    links = [(t["record"], record_id)] if t["record"] else [("company", company["id"])]
    uid = user["id"] if user else None
    with D.transaction(con):
        con.execute("INSERT INTO generated_documents(id, company_id, template_id, template_version, template_status, inputs_json, related_record_type, "
                    "related_record_id, review_status, is_sample, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (gid, company["id"], tid, VERSION[tid], st, D.jdump({"values": v, "record_id": record_id}), t["record"], record_id, "draft",
                     1 if sample else 0, uid, D.now()))
        ids = {}
        for fmt, data_ in (("docx", docx_bytes), ("pdf", pdf_bytes)):
            if data_ is None:
                continue
            ids[fmt] = EV.store(con, db_path, uid, company, data_, fmt, f"{base} (draft).{fmt}", DOC_TYPE.get(tid, "other"),
                                f"Generated from template {t['name']} v{VERSION[tid]} – {STATUS[st]}", title=f"{title} (draft)",
                                repo_category=t["category"], source="generated", sample=sample, links=links, generated_id=gid)
        con.execute("UPDATE generated_documents SET docx_document_id = ?, pdf_document_id = ? WHERE id = ?", (ids.get("docx"), ids.get("pdf"), gid))
        if t.get("marks_notice_prepared") and record_id:
            con.execute("UPDATE meetings SET notice_status = CASE WHEN notice_status = 'sent' THEN 'sent' ELSE 'prepared' END, updated_at = ? "
                        "WHERE id = ? AND company_id = ?", (D.now(), record_id, company["id"]))
        if not sample:
            D.audit(con, uid, company["id"], "document.generated", "template", tid, {"version": VERSION[tid], "status": st}, ip)
    return {"id": gid, "documents": ids, "warnings": warnings, "template_status": st, "template_status_label": STATUS[st], "title": title}


DOC_TYPE = {"TPL-BOARD-NOTICE": "meeting_notice", "TPL-AGENDA": "agenda", "TPL-MINUTES": "board_minutes", "TPL-BOARD-RES": "board_resolution",
            "TPL-SH-RES": "board_resolution", "TPL-AUDITOR-APPT": "auditor_appointment", "TPL-DIR-APPT": "director_appointment",
            "TPL-DIR-RESIGN-ACK": "director_resignation", "TPL-SHARE-CERT": "share_certificate", "TPL-ALLOTMENT": "share_allotment",
            "TPL-TRANSFER": "share_transfer"}


def generated_list(con, company):
    rows = D.rows(con, "SELECT g.*, u.name AS author FROM generated_documents g LEFT JOIN users u ON u.id = g.created_by WHERE g.company_id = ? "
                       "ORDER BY g.created_at DESC LIMIT 200", (company["id"],))
    return [{"id": r["id"], "template": TEMPLATES.get(r["template_id"], {}).get("name", r["template_id"]), "template_id": r["template_id"],
             "version": r["template_version"], "template_status": STATUS.get(r["template_status"], r["template_status"]),
             "review_status": r["review_status"], "review_label": DOC_REVIEW[r["review_status"]], "docx": r["docx_document_id"], "pdf": r["pdf_document_id"],
             "author": r["author"], "created_at": r["created_at"], "sample": bool(r["is_sample"])} for r in rows]


def mark_generated(con, user, company, gid, data, ip=None):
    """The company records that a professional reviewed the generated document (it is their statement, not ours)."""
    AC.require(con, user, company, "documents.manage")
    g = D.row(con, "SELECT * FROM generated_documents WHERE id = ? AND company_id = ?", (gid if isinstance(gid, str) else "", company["id"]))
    if not g:
        raise ST.NotFound()
    e = {}
    st = S.clean_enum(data.get("review_status"), "review_status", e, list(DOC_REVIEW), required=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        con.execute("UPDATE generated_documents SET review_status = ? WHERE id = ?", (st, gid))
        D.audit(con, user["id"], company["id"], "document.review_recorded", "generated_document", gid, {"status": st}, ip)
    return [x for x in generated_list(con, company) if x["id"] == gid][0]
