"""Company decisions, meeting sources and the Resolutions overview (docs/phase4/11_decisions_resolutions.md).

A decision is not a resolution. Recording a decision as "agreed" never makes it formally approved: formal approval exists
only on a resolution, through the existing resolution workflow (server/meetings.py), which also raises the corporate events
that let the compliance engine create filing tasks where its rules say they apply.

Meeting sources describe where a decision came from (a manually recorded meeting, notes, an uploaded transcript and, later,
Google Meet, Microsoft Teams or Zoom). Transcripts and recordings are documents in the repository; only references are kept.
Nothing here processes transcripts: the processing status exists so extraction can be added without restructuring.
"""
from __future__ import annotations

import json

from . import access as AC
from . import corporate_events as CE
from . import db as D
from . import meetings as MT
from . import resolution_templates as RT
from . import security as S
from . import store as ST

STATUS = {"identified": "Identified", "under_discussion": "Under discussion", "agreed": "Agreed", "requires_approval": "Needs formal approval",
          "converted": "Turned into a resolution", "completed": "Completed", "not_proceeding": "Not proceeding"}
STATUS_HELP = {"identified": "Noted as something to decide.", "under_discussion": "Still being discussed.",
               "agreed": "The people involved agreed. This is not a formal approval.",
               "requires_approval": "Needs a formal resolution before it can be acted on.",
               "converted": "A resolution has been drafted from this decision. Its approval is tracked on the resolution.",
               "completed": "Done. Nothing more to record.", "not_proceeding": "Dropped. The record is kept."}
SETTABLE = [k for k in STATUS if k != "converted"]          # "converted" is set only by converting
SOURCE_TYPES = {"manual": "Recorded manually", "meeting_notes": "Meeting notes", "uploaded_transcript": "Uploaded transcript",
                "google_meet": "Google Meet", "microsoft_teams": "Microsoft Teams", "zoom": "Zoom"}
SOURCE_AVAILABLE = {"manual", "meeting_notes", "uploaded_transcript"}   # provider integrations are not built yet
PROCESSING = {"not_processed": "Not processed", "queued": "Queued", "processing": "Processing", "ready_for_review": "Ready for review",
              "reviewed": "Reviewed", "failed": "Failed"}
MAX_PARTICIPANTS = 50


def _get(con, company, did):
    d = D.row(con, "SELECT * FROM company_decisions WHERE id = ? AND company_id = ?", (did if isinstance(did, str) else "", company["id"]))
    if not d:
        raise ST.NotFound()
    return d


def _names(con, ids):
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    return {u["id"]: u["name"] or u["email"] for u in D.rows(con, f"SELECT id, name, email FROM users WHERE id IN ({','.join('?' * len(ids))})", ids)}


def _row(con, d, meetings=None, users=None, resolutions=None):
    meetings = meetings if meetings is not None else {m["id"]: m for m in D.rows(con, "SELECT id, title, meeting_date FROM meetings WHERE id = ?", (d["meeting_id"],))}
    users = users if users is not None else _names(con, [d["created_by"], d["updated_by"]])
    m = meetings.get(d["meeting_id"])
    tpl = RT.BY_ID.get(d["template_id"] or "")
    res = resolutions if resolutions is not None else [MT._rrow(r) for r in D.rows(con, "SELECT * FROM resolutions WHERE decision_id = ? ORDER BY created_at", (d["id"],))]
    return {"id": d["id"], "ref": f"DEC-{d['ref_no']:03d}", "title": d["title"], "description": d["description"], "category": d["category"],
            "category_label": RT.CATEGORY_LABEL.get(d["category"], d["category"]), "template_id": d["template_id"], "template_name": tpl["name"] if tpl else None,
            "meeting_id": d["meeting_id"], "meeting": {"id": m["id"], "title": m["title"], "date": m["meeting_date"]} if m else None,
            "agenda_item_id": d["agenda_item_id"], "source_id": d["source_id"], "source_excerpt": d["source_excerpt"], "source_locator": d["source_locator"],
            "origin": d["origin"], "date_discussed": d["date_discussed"], "status": d["status"], "status_label": STATUS[d["status"]],
            "status_help": STATUS_HELP[d["status"]], "participants": json.loads(d["participants_json"] or "[]"),
            "resolutions": [{"id": r["id"], "title": r["title"], "stage": r["stage"], "stage_label": r["stage_label"], "type_label": r["type_label"]} for r in res],
            "sample": bool(d["is_sample"]), "created_by": users.get(d["created_by"]), "created_at": d["created_at"],
            "updated_by": users.get(d["updated_by"]), "updated_at": d["updated_at"]}


def _fields(con, company, data, e, partial=False):
    f = {}

    def has(k):
        return not partial or k in data
    if has("title"):
        f["title"] = S.clean_text(data.get("title"), "title", e, required=True, max_len=200)
    if has("description"):
        f["description"] = S.clean_text(data.get("description"), "description", e, max_len=5000, multiline=True)
    if has("category"):
        f["category"] = S.clean_enum(data.get("category") or "general", "category", e, list(RT.CATEGORY_LABEL))
    if has("template_id"):
        t = data.get("template_id") or None
        if t and t not in RT.BY_ID:
            e["template_id"] = "Unknown template."
        f["template_id"] = t
    if has("meeting_id"):
        mid = data.get("meeting_id") or None
        if mid and not D.row(con, "SELECT 1 FROM meetings WHERE id = ? AND company_id = ?", (mid, company["id"])):
            e["meeting_id"] = "Choose a meeting of this company."
        f["meeting_id"] = mid
    if has("agenda_item_id"):
        aid = data.get("agenda_item_id") or None
        if aid and not D.row(con, "SELECT 1 FROM meeting_agenda_items a JOIN meetings m ON m.id = a.meeting_id WHERE a.id = ? AND m.company_id = ?", (aid, company["id"])):
            e["agenda_item_id"] = "Choose an agenda item of this company's meetings."
        f["agenda_item_id"] = aid
    if has("source_id"):
        sid = data.get("source_id") or None
        if sid and not D.row(con, "SELECT 1 FROM meeting_sources WHERE id = ? AND company_id = ?", (sid, company["id"])):
            e["source_id"] = "Choose a meeting source of this company."
        f["source_id"] = sid
    if has("source_excerpt"):
        f["source_excerpt"] = S.clean_text(data.get("source_excerpt"), "source_excerpt", e, max_len=4000, multiline=True)
    if has("source_locator"):
        f["source_locator"] = S.clean_text(data.get("source_locator"), "source_locator", e, max_len=120)
    if has("date_discussed"):
        f["date_discussed"] = S.clean_date(data.get("date_discussed"), "date_discussed", e, not_after=MT._today()) if data.get("date_discussed") else None
    if has("status"):
        f["status"] = S.clean_enum(data.get("status") or "agreed", "status", e, SETTABLE)
    if has("participants"):
        p = data.get("participants") or []
        if not isinstance(p, list) or len(p) > MAX_PARTICIPANTS:
            e["participants"] = f"Up to {MAX_PARTICIPANTS} participants."
            p = []
        names = [S.clean_text(x, "participants", e, max_len=150) for x in p if isinstance(x, str) and x.strip()]
        f["participants_json"] = json.dumps([n for n in names if n])
    return f


def listing(con, company):
    rows = D.rows(con, "SELECT * FROM company_decisions WHERE company_id = ? ORDER BY COALESCE(date_discussed, substr(created_at, 1, 10)) DESC, ref_no DESC", (company["id"],))
    meetings = {m["id"]: m for m in D.rows(con, "SELECT id, title, meeting_date FROM meetings WHERE company_id = ?", (company["id"],))}
    users = _names(con, [x for r in rows for x in (r["created_by"], r["updated_by"])])
    res = {}
    for r in D.rows(con, "SELECT * FROM resolutions WHERE company_id = ? AND decision_id IS NOT NULL ORDER BY created_at", (company["id"],)):
        res.setdefault(r["decision_id"], []).append(MT._rrow(r))
    return [_row(con, d, meetings, users, res.get(d["id"], [])) for d in rows]


def detail(con, user, company, did):
    d = _get(con, company, did)
    from . import documents as DOC
    docs = D.rows(con, "SELECT document_id FROM decision_documents WHERE decision_id = ?", (d["id"],))
    ids = [x["document_id"] for x in docs]
    alld = []
    if ids:          # current versions of the linked documents, through the repository's own row format
        rows = D.rows(con, DOC.BASE + f" AND e.superseded_at IS NULL AND e.id IN ({','.join('?' * len(ids))}) ORDER BY e.uploaded_at DESC", (company["id"], *ids))
        names = DOC._record_names(con, company["id"])
        links = DOC._links(con, company["id"], [r["id"] for r in rows], names)
        alld = [DOC._row(r, links, names) for r in rows]
    src = D.row(con, "SELECT * FROM meeting_sources WHERE id = ?", (d["source_id"],)) if d["source_id"] else None
    return {"decision": _row(con, d), "documents": alld, "source": _source_row(src) if src else None,
            "statuses": {k: STATUS[k] for k in SETTABLE}, "status_help": STATUS_HELP,
            "history": [{"action": a["action"], "by": n, "at": a["at"], "detail": json.loads(a["detail_json"] or "null")} for a, n in
                        ((a, _names(con, [a["user_id"]]).get(a["user_id"])) for a in
                         D.rows(con, "SELECT * FROM audit_log WHERE entity = 'decision' AND entity_id = ? ORDER BY at", (d["id"],)))],
            "can_manage": AC.can(con, user, company, "governance.manage")}


def create(con, user, company, data, ip=None, sample=False):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = _fields(con, company, data, e)
    if e:
        raise S.ValidationError(e)
    now = D.now()
    with D.transaction(con):
        n = D.row(con, "SELECT COALESCE(MAX(ref_no), 0) + 1 AS n FROM company_decisions WHERE company_id = ?", (company["id"],))["n"]
        did = D.new_id()
        cols = {"id": did, "company_id": company["id"], "ref_no": n, **f, "origin": "manual", "is_sample": 1 if sample else 0,
                "created_by": user["id"], "created_at": now, "updated_by": user["id"], "updated_at": now}
        con.execute(f"INSERT INTO company_decisions({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
        D.audit(con, user["id"], company["id"], "decision.created", "decision", did, {"status": f["status"]}, ip)
    return did


def update(con, user, company, did, data, ip=None):
    AC.require(con, user, company, "governance.manage")
    d = _get(con, company, did)
    e = {}
    f = _fields(con, company, data, e, partial=True)
    if "status" in f and d["status"] == "converted" and f["status"] not in ("completed", "not_proceeding", "converted"):
        e["status"] = "This decision has become a resolution. Track its approval on the resolution, or mark the decision completed."
    if e:
        raise S.ValidationError(e)
    changed = {k: v for k, v in f.items() if d[k] != v}
    if changed:
        with D.transaction(con):
            con.execute(f"UPDATE company_decisions SET {', '.join(k + ' = ?' for k in changed)}, updated_by = ?, updated_at = ? WHERE id = ?",
                        (*changed.values(), user["id"], D.now(), did))
            D.audit(con, user["id"], company["id"], "decision.updated", "decision", did,
                    {"fields": sorted(changed), **({"status": [d["status"], changed["status"]]} if "status" in changed else {})}, ip)
    return detail(con, user, company, did)


def convert(con, kb, user, company, did, data, ip=None):
    """Drafts a resolution from a decision through the existing resolution service. The decision is marked converted;
    the resolution starts as a draft and is approved, if at all, through its own workflow."""
    AC.require(con, user, company, "governance.manage")
    d = _get(con, company, did)
    if d["status"] == "not_proceeding":
        raise S.ValidationError({"status": "This decision is marked as not proceeding."})
    body = dict(data)
    if not body.get("title"):
        body["title"] = d["title"]
    if not body.get("subject"):
        tpl = RT.BY_ID.get(body.get("template_id") or d["template_id"] or "")
        body["subject"] = tpl["subject"] if tpl else "general"
    body.setdefault("meeting_id", d["meeting_id"])
    body["decision_id"] = d["id"]
    with D.transaction(con):
        rid = MT.create_resolution(con, kb, user, company, body, ip)
        if d["status"] != "converted":
            con.execute("UPDATE company_decisions SET status = 'converted', updated_by = ?, updated_at = ? WHERE id = ?", (user["id"], D.now(), did))
        D.audit(con, user["id"], company["id"], "decision.converted", "decision", did, {"resolution": rid}, ip)
    return rid


def attach_document(con, user, company, did, document_id, ip=None):
    AC.require(con, user, company, "governance.manage")
    _get(con, company, did)
    if not D.row(con, "SELECT 1 FROM evidence WHERE id = ? AND company_id = ?", (document_id if isinstance(document_id, str) else "", company["id"])):
        raise S.ValidationError({"document_id": "Choose a document of this company."})
    with D.transaction(con):
        con.execute("INSERT OR IGNORE INTO decision_documents(decision_id, document_id, created_by, created_at) VALUES (?,?,?,?)",
                    (did, document_id, user["id"], D.now()))
        D.audit(con, user["id"], company["id"], "decision.document_linked", "decision", did, {"document": document_id}, ip)
    return detail(con, user, company, did)


# ---------------------------------------------------------------- meeting sources
def _source_row(s):
    return {"id": s["id"], "type": s["source_type"], "type_label": SOURCE_TYPES[s["source_type"]], "meeting_id": s["meeting_id"],
            "title": s["title"], "meeting_date": s["meeting_date"], "external_reference": s["external_reference"],
            "participants": json.loads(s["participants_json"] or "[]"), "transcript_document_id": s["transcript_document_id"],
            "recording_document_id": s["recording_document_id"], "processing_status": s["processing_status"],
            "processing_label": PROCESSING[s["processing_status"]], "created_at": s["created_at"]}


def sources(con, user, company, meeting_id=None):
    AC.require(con, user, company, "governance.manage")   # meeting content can be sensitive: governance managers only
    sql, args = "SELECT * FROM meeting_sources WHERE company_id = ?", [company["id"]]
    if meeting_id:
        sql += " AND meeting_id = ?"
        args.append(meeting_id)
    return [_source_row(s) for s in D.rows(con, sql + " ORDER BY created_at DESC", args)]


def add_source(con, user, company, data, ip=None):
    """Registers where meeting content came from. Provider integrations and transcript processing are not available yet:
    a source is stored as 'not processed' and nothing is extracted from it."""
    AC.require(con, user, company, "governance.manage")
    e = {}
    t = S.clean_enum(data.get("source_type"), "source_type", e, list(SOURCE_TYPES), required=True)
    if t and t not in SOURCE_AVAILABLE:
        e["source_type"] = f"{SOURCE_TYPES[t]} is not connected yet."
    mid = data.get("meeting_id") or None
    if mid and not D.row(con, "SELECT 1 FROM meetings WHERE id = ? AND company_id = ?", (mid, company["id"])):
        e["meeting_id"] = "Choose a meeting of this company."
    docs = {}
    for k in ("transcript_document_id", "recording_document_id"):
        v = data.get(k) or None
        if v and not D.row(con, "SELECT 1 FROM evidence WHERE id = ? AND company_id = ?", (v, company["id"])):
            e[k] = "Choose a document of this company."
        docs[k] = v
    if t == "uploaded_transcript" and not docs["transcript_document_id"]:
        e["transcript_document_id"] = "Upload the transcript to the document repository first."
    title = S.clean_text(data.get("title"), "title", e, max_len=200)
    date = S.clean_date(data.get("meeting_date"), "meeting_date", e) if data.get("meeting_date") else None
    ext = S.clean_text(data.get("external_reference"), "external_reference", e, max_len=200)
    parts = data.get("participants") if isinstance(data.get("participants"), list) else []
    parts = [p.strip()[:150] for p in parts if isinstance(p, str) and p.strip()][:MAX_PARTICIPANTS]
    if e:
        raise S.ValidationError(e)
    now = D.now()
    with D.transaction(con):
        sid = D.new_id()
        con.execute("INSERT INTO meeting_sources(id, company_id, meeting_id, source_type, external_reference, title, meeting_date, participants_json, "
                    "transcript_document_id, recording_document_id, processing_status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sid, company["id"], mid, t, ext, title, date, json.dumps(parts), docs["transcript_document_id"], docs["recording_document_id"],
                     "not_processed", user["id"], now, now))
        D.audit(con, user["id"], company["id"], "meeting_source.added", "meeting_source", sid, {"type": t}, ip)
    return _source_row(D.row(con, "SELECT * FROM meeting_sources WHERE id = ?", (sid,)))


# ---------------------------------------------------------------- overview
def overview(con, kb, user, company):
    cid = company["id"]
    ms = {m["id"]: m["title"] for m in D.rows(con, "SELECT id, title FROM meetings WHERE company_id = ?", (cid,))}
    res = [MT._rrow(r, ms) for r in D.rows(con, "SELECT * FROM resolutions WHERE company_id = ? ORDER BY updated_at DESC", (cid,))]
    decs = listing(con, company)
    stage = lambda *s: sum(1 for r in res if r["stage"] in s)
    events = [e for e in CE.listing(con, company, limit=60) if e["type"].startswith("resolution_")][:8]
    audit = D.rows(con, "SELECT action, entity_id, user_id, at FROM audit_log WHERE company_id = ? AND entity = 'decision' ORDER BY at DESC LIMIT 8", (cid,))
    names = _names(con, [a["user_id"] for a in audit])
    titles = {d["id"]: (d["ref"], d["title"]) for d in decs}
    activity = [{"at": e["at"], "text": e["summary"] or e["label"], "by": e["by"], "link": f"#resolution/{e['record_id']}" if e["record_id"] else None}
                for e in events]
    label = {"decision.created": "recorded", "decision.updated": "updated", "decision.converted": "turned into a resolution", "decision.document_linked": "document added"}
    activity += [{"at": a["at"], "text": f"{titles[a['entity_id']][0]} {titles[a['entity_id']][1]}: {label.get(a['action'], a['action'])}", "by": names.get(a["user_id"]),
                  "link": f"#decision/{a['entity_id']}"} for a in audit if a["entity_id"] in titles]
    activity.sort(key=lambda x: x["at"] or "", reverse=True)
    return {"counts": {"total": len(res), "drafts": stage("draft", "review"), "awaiting_approval": stage("awaiting_approval"),
                       "approved": stage("approved", "executed"), "decisions": len(decs),
                       "decisions_open": sum(1 for d in decs if d["status"] in ("identified", "under_discussion", "agreed", "requires_approval"))},
            "resolutions": res, "decisions": decs, "recent_decisions": decs[:5], "activity": activity[:10],
            "empty": not res and not decs, "can_manage": AC.can(con, user, company, "governance.manage"),
            "stages": MT.RES_STAGE, "decision_statuses": STATUS}
