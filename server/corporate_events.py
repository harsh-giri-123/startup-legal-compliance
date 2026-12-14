"""Central corporate event service (Phase 4, Part 7).

Every important corporate action (director appointed or resigned, shares allotted or transferred, opening balance recorded,
meeting held, resolution approved, minutes finalised) is processed here, the same way, inside the caller's transaction:

  validate (caller) -> record the event (unique dedupe key) -> the caller has already updated its register
  -> applicability reassessment (Phase 2 engine, unchanged) -> Phase 3 task reconciliation -> link documents
  -> company history and audit log

If any step fails the whole transaction rolls back, so the register, the event, the assessment and the tasks never disagree.
"""
from __future__ import annotations

from . import assessment as A
from . import db as D
from . import security as S
from . import tasks as T

EVENT_LABEL = {
    "director_appointed": "Director appointed", "director_resigned": "Director resigned",
    "director_appointment_proposed": "Director appointment proposed", "director_appointment_approved": "Director appointment approved",
    "director_filing_recorded": "Director filing recorded",
    "opening_balance_recorded": "Opening shareholding recorded", "shares_allotted": "Shares allotted", "shares_transferred": "Shares transferred",
    "shareholding_corrected": "Shareholding corrected", "shares_reversed": "Share transaction reversed",
    "meeting_held": "Meeting held", "resolution_approved": "Resolution approved", "minutes_finalised": "Minutes approved",
    "auditor_appointed": "Auditor appointed",
}
# events that change facts the applicability engine reads (or dates the task engine reads)
REASSESS = {"director_appointed", "director_resigned", "opening_balance_recorded", "shares_allotted", "shares_transferred",
            "shareholding_corrected", "shares_reversed", "resolution_approved", "meeting_held", "auditor_appointed"}

for k, v in EVENT_LABEL.items():
    T.ACTION_LABEL.setdefault("corporate." + k, v)


class Duplicate(S.ValidationError):
    pass


def process(con, kb, user, company, event_type, record_type, record_id, event_date, summary, payload=None, dedupe_key=None,
            documents=(), ip=None, sample=False):
    """Records and processes one corporate event. Must be called inside D.transaction (re-entrant)."""
    if event_type not in EVENT_LABEL:
        raise ValueError(event_type)
    uid = user["id"] if user else None
    key = dedupe_key or f"{event_type}:{record_type}:{record_id}"
    with D.transaction(con):
        if D.row(con, "SELECT 1 FROM corporate_events WHERE company_id = ? AND dedupe_key = ?", (company["id"], key)):
            raise Duplicate({"event": "This has already been recorded."})
        eid = D.new_id()
        con.execute("INSERT INTO corporate_events(id, company_id, event_type, event_date, related_record_type, related_record_id, summary, "
                    "payload_json, dedupe_key, is_sample, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, company["id"], event_type, event_date, record_type, record_id, summary, D.jdump(payload), key,
                     1 if sample else 0, uid, D.now()))
        outcome = {}
        # sample data: the loader reassesses once, at its own as-of date, after all records are in place
        if event_type in REASSESS and not sample and A.latest_completed(con, company["id"]):
            res = A.run(con, kb, company["id"], uid, "profile_update", f"{EVENT_LABEL[event_type]}: {summary}")
            stats = T.sync(con, kb, company["id"], uid, reason=f"{EVENT_LABEL[event_type]}: {summary}")
            outcome = {"assessment_version": res["assessment"]["assessment_version"], "reassessed": res["created"],
                       "applicability_changes": len(res["changes"]),
                       "tasks_created": stats["created"], "tasks_updated": stats["updated"], "tasks_closed": stats["closed"]}
        for doc in documents:
            con.execute("INSERT OR IGNORE INTO document_links(id, company_id, document_id, record_type, record_id, created_by, created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (D.new_id(), company["id"], doc, "corporate_event", eid, uid, D.now()))
        con.execute("UPDATE corporate_events SET outcome_json = ? WHERE id = ?", (D.jdump(outcome), eid))
        T.history(con, company["id"], None, uid, "corporate." + event_type, None, event_date, summary,
                  {"event_id": eid, "record_type": record_type, "outcome": outcome})
        if not sample:
            D.audit(con, uid, company["id"], "corporate." + event_type, record_type, record_id, {"event": eid, **outcome}, ip)
    return {"id": eid, "event_type": event_type, "label": EVENT_LABEL[event_type], **outcome}


def listing(con, company, record_type=None, record_id=None, limit=200):
    where, args = "e.company_id = ?", [company["id"]]
    if record_type:
        where += " AND e.related_record_type = ? AND e.related_record_id = ?"
        args += [record_type, record_id]
    rows = D.rows(con, f"SELECT e.*, u.name AS user_name FROM corporate_events e LEFT JOIN users u ON u.id = e.created_by WHERE {where} "
                       f"ORDER BY e.event_date DESC, e.created_at DESC LIMIT ?", (*args, limit))
    return [{"id": r["id"], "type": r["event_type"], "label": EVENT_LABEL.get(r["event_type"], r["event_type"]), "date": r["event_date"],
             "summary": r["summary"], "outcome": D.jload(r["outcome_json"]) or {}, "by": r["user_name"] or "System",
             "record_type": r["related_record_type"], "record_id": r["related_record_id"], "sample": bool(r["is_sample"]),
             "at": r["created_at"]} for r in rows]
