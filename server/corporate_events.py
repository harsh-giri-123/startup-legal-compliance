"""CorporateEventService: the central record of corporate events (schema v7).

Source modules (directors, share ledger, meetings, resolutions) stay the source of truth. They change their own records
and call this service in the same transaction. The service:

  1. checks the event type against the registry (server/event_registry.py) and that the source record belongs to the company
  2. is idempotent: one event per (company, dedupe key); a second identical call raises Duplicate. A call that makes a
     pending event effective confirms that event instead of creating another one
  3. records the event, its relationships, its history and the audit entry, and, when the event is published, one processing
     row per enabled subscriber (the transactional outbox). Nothing else happens in the caller's transaction
  4. after the caller commits, hands the event to the processor (server/event_processor.py), which runs each subscriber in
     its own transaction, retries temporary failures and records partial processing. The background worker picks up
     anything not finished inline (a crash, a retry that is due)

The dictionary process() returns is filled in once processing has run (after commit), so a caller that returns it shows the
outcome: reassessed, tasks_created, ... as before schema v7.

Lifecycle: pending_confirmation -> published -> processing -> processed | partially_processed | failed
           pending_confirmation -> cancelled (the source module withdrew the change)
           published/processed -> reversed (a correcting event, created by the source module's correction workflow, links to it)
Reversal and confirmation always go through the source module: the API routes those actions there (see api_events.py).
"""
from __future__ import annotations

import datetime as dt

from . import access as AC
from . import db as D
from . import event_registry as ER
from . import security as S
from . import store as ST
from . import tasks as T

# kept for modules that read the labels directly
EVENT_LABEL = {k: d["label"] for k, d in ER.EVENTS.items()}
for _k, _v in EVENT_LABEL.items():
    T.ACTION_LABEL.setdefault("corporate." + _k, _v)

OPEN = ("published", "processing")
DONE = ("processed", "partially_processed", "failed")
ACTIVE = ("pending_confirmation", "confirmed", "published", "processing", "partially_processed", "processed", "failed")


class Duplicate(S.ValidationError):
    pass


class Unsupported(S.ValidationError):
    pass


def ref_of(n):
    return f"EV-{int(n):05d}"


def _hist(con, ev, action, prev, new, user_id=None, comments=None, meta=None, subscriber=None):
    con.execute("INSERT INTO corporate_event_history(id, event_id, company_id, action, previous_status, new_status, subscriber_name, "
                "performed_by, comments, metadata_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (D.new_id(), ev["id"], ev["company_id"], action, prev, new, subscriber, user_id, comments, D.jdump(meta), D.now()))


def link(con, ev, record_type, record_id, relationship, label=None, meta=None, subscriber=None):
    """Relationship from an event to a record (idempotent)."""
    if not record_id:
        return 0
    return con.execute("INSERT INTO corporate_event_relationships(id, event_id, company_id, related_record_type, related_record_id, "
                       "relationship_type, label, metadata_json, created_by_subscriber, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(event_id, related_record_type, related_record_id, relationship_type) DO NOTHING",
                       (D.new_id(), ev["id"], ev["company_id"], record_type, record_id, relationship, label, D.jdump(meta), subscriber,
                        D.now())).rowcount


def _source_ok(con, company_id, record_type, record_id):
    table = ER.RECORD_TABLE.get(record_type)
    if not table or not isinstance(record_id, str):
        return False
    return bool(con.execute(f"SELECT 1 FROM {table} WHERE id = ? AND company_id = ?", (record_id, company_id)).fetchone())


def _enqueue(con, ev):
    """The outbox rows: one per enabled subscriber. Written in the event's transaction."""
    ts = D.now()
    subs = ER.enabled_subscribers(con, ev["event_type"])
    for s in subs:
        con.execute("INSERT INTO corporate_event_processing(id, event_id, company_id, subscriber_name, processing_status, created_at, "
                    "updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(event_id, subscriber_name) DO NOTHING",
                    (D.new_id(), ev["id"], ev["company_id"], s, "pending", ts, ts))
    if not subs:   # nothing listens: done
        con.execute("UPDATE corporate_events SET status = 'processed', processed_at = ?, updated_at = ? WHERE id = ?", (ts, ts, ev["id"]))
        _hist(con, ev, "processed", "published", "processed", comments="No subscriber is enabled for this event type.")
    return subs


def _dispatch_after_commit(con, kb, eid, out):
    def run():
        from . import event_processor as P
        from .kb import get_kb
        P.process_event(con, kb or get_kb(), eid)
        ev = D.row(con, "SELECT status, outcome_json FROM corporate_events WHERE id = ?", (eid,))
        if ev:
            out.update(D.jload(ev["outcome_json"]) or {})
            out["status"] = ev["status"]
    D.after_commit(con, run)


def _publish(con, kb, ev, user_id, out, dispatch=True):
    _enqueue(con, ev)
    if dispatch:
        _dispatch_after_commit(con, kb, ev["id"], out)


def process(con, kb, user, company, event_type, record_type, record_id, event_date, summary, payload=None, dedupe_key=None,
            documents=(), ip=None, sample=False, stage="effective", description=None, links=(), correction_of=None, dispatch=True):
    """Records one corporate event from a source module (inside the module's transaction; re-entrant).

    stage "effective": the change has legal effect now; the event is published and processed after commit.
    stage "pending":   the change is recorded but not yet effective (proposed appointment, resignation with a future date);
                       the event waits in pending_confirmation and is published when the source module calls again with
                       stage "effective" and the same record (or dedupe key).
    links: extra relationships [(record_type, record_id, relationship, label)]. correction_of: the event this one reverses.
    Returns a dict that is filled with the processing outcome once the caller's transaction has committed."""
    d = ER.get(event_type)
    if not d:
        raise ValueError(event_type)
    if not d["active"]:
        raise Unsupported({"event_type": f"{d['label']} events are not supported yet."})
    if stage not in ("effective", "pending") or (stage == "pending" and not d["confirmation"]):
        raise ValueError(f"{event_type}: stage {stage}")
    if record_type != d["record_type"] or not _source_ok(con, company["id"], record_type, record_id):
        raise S.ValidationError({"record": "The record this event refers to does not belong to this company."})
    uid = user["id"] if user else None
    key = dedupe_key or f"{event_type}:{record_type}:{record_id}"
    out = {"event_type": event_type, "label": d["label"]}
    with D.transaction(con):
        cur = D.row(con, "SELECT * FROM corporate_events WHERE company_id = ? AND dedupe_key = ?", (company["id"], key))
        if cur:
            if cur["status"] == "pending_confirmation" and stage == "effective":
                return _confirm(con, kb, user, cur, event_date, summary, payload, ip, out, dispatch, sample)
            raise Duplicate({"event": "This has already been recorded."})
        eid, ts = D.new_id(), D.now()
        ref_no = con.execute("SELECT COALESCE(MAX(ref_no), 0) + 1 FROM corporate_events WHERE company_id = ?", (company["id"],)).fetchone()[0]
        pending = stage == "pending"
        status = "pending_confirmation" if pending else "published"
        legal = ("not_effective" if pending else "effective") if d["legal"] else "not_applicable"
        con.execute("INSERT INTO corporate_events(id, company_id, ref_no, event_type, event_category, source_module, event_date, effective_date, "
                    "status, legal_effectiveness_status, priority, related_record_type, related_record_id, summary, description, payload_json, "
                    "outcome_json, dedupe_key, correction_of_id, is_sample, created_by, confirmed_by, confirmed_at, published_at, created_at, "
                    "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, company["id"], ref_no, event_type, d["category"], d["source_module"], event_date,
                     None if pending or not d["legal"] else event_date, status, legal, d["priority"], record_type, record_id, summary,
                     description, D.jdump(payload), D.jdump({}), key, correction_of, 1 if sample else 0, uid,
                     None if pending else uid, None if pending else ts, None if pending else ts, ts, ts))
        ev = D.row(con, "SELECT * FROM corporate_events WHERE id = ?", (eid,))
        _hist(con, ev, "created", None, status, uid, summary, {"stage": stage, "source_module": d["source_module"]})
        link(con, ev, record_type, record_id, "source", "Source record")
        for lk in links:
            link(con, ev, *lk)
        for doc in documents:
            con.execute("INSERT OR IGNORE INTO document_links(id, company_id, document_id, record_type, record_id, created_by, created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (D.new_id(), company["id"], doc, "corporate_event", eid, uid, ts))
            link(con, ev, "document", doc, "supporting_document", "Supporting document")
        if correction_of:
            _mark_reversed(con, ev, correction_of, uid)
        out.update({"id": eid, "ref": ref_of(ref_no), "status": status})
        if pending:
            if not sample:
                D.audit(con, uid, company["id"], "corporate_event.pending", record_type, record_id, {"event": eid, "type": event_type}, ip)
            return out
        if not sample:
            D.audit(con, uid, company["id"], "corporate." + event_type, record_type, record_id, {"event": eid, "ref": ref_of(ref_no)}, ip)
        _publish(con, kb, ev, uid, out, dispatch)
    return out


def _confirm(con, kb, user, ev, event_date, summary, payload, ip, out, dispatch, sample=False):
    """The source module made a pending change effective: the waiting event is confirmed and published (no second event).
    A sample event confirmed by a person (not by the sample loader) is that person's action: it is processed in full."""
    d = ER.get(ev["event_type"])
    uid = user["id"] if user else None
    ts = D.now()
    con.execute("UPDATE corporate_events SET status = 'published', legal_effectiveness_status = ?, event_date = ?, effective_date = ?, "
                "summary = ?, payload_json = COALESCE(?, payload_json), confirmed_by = ?, confirmed_at = ?, published_at = ?, is_sample = ?, "
                "updated_at = ? WHERE id = ?", ("effective" if d["legal"] else "not_applicable", event_date, event_date if d["legal"] else None,
                                                summary, D.jdump(payload), uid, ts, ts, 1 if ev["is_sample"] and sample else 0, ts, ev["id"]))
    _hist(con, ev, "confirmed", ev["status"], "published", uid, summary, {"effective_date": event_date})
    if not sample:
        D.audit(con, uid, ev["company_id"], "corporate." + ev["event_type"], ev["related_record_type"], ev["related_record_id"],
                {"event": ev["id"], "ref": ref_of(ev["ref_no"]), "confirmed": True}, ip)
    ev = D.row(con, "SELECT * FROM corporate_events WHERE id = ?", (ev["id"],))
    out.update({"id": ev["id"], "ref": ref_of(ev["ref_no"]), "status": "published"})
    _publish(con, kb, ev, uid, out, dispatch)
    return out


def _mark_reversed(con, ev, original_id, uid):
    orig = D.row(con, "SELECT * FROM corporate_events WHERE id = ? AND company_id = ?", (original_id, ev["company_id"]))
    if not orig:
        raise S.ValidationError({"correction_of": "The event being corrected does not belong to this company."})
    if orig["status"] in ("reversed", "cancelled", "pending_confirmation"):
        raise S.ValidationError({"correction_of": f"{ref_of(orig['ref_no'])} is {ER.STATUSES[orig['status']].lower()} and cannot be reversed."})
    con.execute("UPDATE corporate_events SET status = 'reversed', updated_at = ? WHERE id = ?", (D.now(), orig["id"]))
    _hist(con, orig, "reversed", orig["status"], "reversed", uid, f"Reversed by {ref_of(ev['ref_no'])}", {"by_event": ev["id"]})
    link(con, ev, "corporate_event", orig["id"], "corrects", ref_of(orig["ref_no"]))
    link(con, orig, "corporate_event", ev["id"], "corrected_by", ref_of(ev["ref_no"]))


def event_for(con, company_id, record_type, record_id, event_type=None, statuses=None):
    """The latest event about a source record (optionally of one type / in some statuses)."""
    sql, args = "SELECT * FROM corporate_events WHERE company_id = ? AND related_record_type = ? AND related_record_id = ?", [company_id, record_type, record_id]
    if event_type:
        sql += " AND event_type = ?"
        args.append(event_type)
    if statuses:
        sql += f" AND status IN ({','.join('?' * len(statuses))})"
        args += list(statuses)
    return D.row(con, sql + " ORDER BY created_at DESC, ref_no DESC LIMIT 1", args)


def cancel_for_record(con, user, company, record_type, record_id, reason, event_type=None, ip=None):
    """The source module withdrew or cancelled the record: its waiting (or scheduled) event is cancelled. Inside the module's
    transaction. Returns the cancelled event id, or None when there was nothing to cancel."""
    ev = event_for(con, company["id"], record_type, record_id, event_type,
                   ("pending_confirmation", "confirmed") if event_type is None else ACTIVE)
    if not ev:
        return None
    uid = user["id"] if user else None
    with D.transaction(con):
        con.execute("UPDATE corporate_events SET status = 'cancelled', legal_effectiveness_status = CASE WHEN legal_effectiveness_status = "
                    "'not_effective' THEN 'not_effective' ELSE legal_effectiveness_status END, updated_at = ? WHERE id = ?", (D.now(), ev["id"]))
        _hist(con, ev, "cancelled", ev["status"], "cancelled", uid, reason or "Cancelled in the source module")
        if not ev["is_sample"]:
            D.audit(con, uid, company["id"], "corporate_event.cancelled", record_type, record_id, {"event": ev["id"], "reason": reason}, ip)
    return ev["id"]


def annotate_record(con, user, company, record_type, record_id, action, comments, links=()):
    """A step in the source workflow that is not an event of its own (e.g. a proposed appointment approved internally):
    recorded on the record's waiting event, with links to the approving meeting / resolution."""
    ev = event_for(con, company["id"], record_type, record_id, statuses=ACTIVE)
    if not ev:
        return None
    with D.transaction(con):
        _hist(con, ev, action, ev["status"], ev["status"], user["id"] if user else None, comments)
        for lk in links:
            link(con, ev, *lk)
        con.execute("UPDATE corporate_events SET updated_at = ? WHERE id = ?", (D.now(), ev["id"]))
    return ev["id"]


# ---------------------------------------------------------------- reading
def _users(con, ids):
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    return {r["id"]: r["name"] for r in D.rows(con, f"SELECT id, name FROM users WHERE id IN ({','.join('?' * len(ids))})", ids)}


def _row(r, names):
    d = ER.get(r["event_type"]) or {}
    return {"id": r["id"], "ref": ref_of(r["ref_no"]), "type": r["event_type"], "label": ER.label(r["event_type"]),
            "category": r["event_category"], "category_label": ER.CATEGORIES.get(r["event_category"], r["event_category"]),
            "source_module": r["source_module"], "source_module_label": ER.SOURCE_MODULES.get(r["source_module"], r["source_module"]),
            "date": r["event_date"], "effective_date": r["effective_date"], "status": r["status"],
            "status_label": ER.STATUSES.get(r["status"], r["status"]), "legal": r["legal_effectiveness_status"],
            "legal_label": ER.LEGAL.get(r["legal_effectiveness_status"]), "priority": r["priority"], "summary": r["summary"],
            "outcome": D.jload(r["outcome_json"]) or {}, "by": names.get(r["created_by"]) or "System", "record_type": r["related_record_type"],
            "record_id": r["related_record_id"], "sample": bool(r["is_sample"]), "at": r["created_at"], "updated_at": r["updated_at"],
            "correction_of": r["correction_of_id"], "legacy": bool(d.get("legacy"))}


def listing(con, company, record_type=None, record_id=None, limit=200):
    """Events of one company (optionally about one record), newest first. Keys used before schema v7 are kept."""
    where, args = "company_id = ?", [company["id"]]
    if record_type:
        where += " AND related_record_type = ? AND related_record_id = ?"
        args += [record_type, record_id]
    rows = D.rows(con, f"SELECT * FROM corporate_events WHERE {where} ORDER BY event_date DESC, created_at DESC, ref_no DESC LIMIT ?",
                  (*args, limit))
    names = _users(con, [r["created_by"] for r in rows])
    return [_row(r, names) for r in rows]


def _filters(q):
    where, args = [], []
    for key, col in (("category", "event_category"), ("status", "status"), ("type", "event_type"), ("source", "source_module"),
                     ("legal", "legal_effectiveness_status"), ("priority", "priority")):
        v = (q or {}).get(key)
        if v:
            where.append(f"{col} = ?")
            args.append(v)
    if (q or {}).get("from"):
        where.append("event_date >= ?")
        args.append(q["from"])
    if (q or {}).get("to"):
        where.append("event_date <= ?")
        args.append(q["to"])
    if (q or {}).get("attention"):
        where.append("status IN ('failed','partially_processed','pending_confirmation')")
    text = ((q or {}).get("q") or "").strip()
    if text:
        m = text.upper().replace("EV-", "")
        where.append("(summary LIKE ? OR event_type LIKE ? OR CAST(ref_no AS TEXT) = ?)")
        args += [f"%{text}%", f"%{text.lower().replace(' ', '_')}%", m.lstrip("0") or "0"]
    return where, args


def dashboard(con, user, company, q=None):
    """Corporate Events dashboard: counts, what needs attention, filtered list (paged), processing health."""
    AC.require(con, user, company, "events.read")
    cid = company["id"]
    counts = {r["status"]: r["n"] for r in D.rows(con, "SELECT status, COUNT(*) n FROM corporate_events WHERE company_id = ? GROUP BY status", (cid,))}
    where, args = _filters(q)
    sql_where = " AND ".join(["company_id = ?"] + where)
    try:
        page = max(1, int((q or {}).get("page") or 1))
    except ValueError:
        page = 1
    size = 50
    total = con.execute(f"SELECT COUNT(*) FROM corporate_events WHERE {sql_where}", (cid, *args)).fetchone()[0]
    rows = D.rows(con, f"SELECT * FROM corporate_events WHERE {sql_where} ORDER BY event_date DESC, created_at DESC, ref_no DESC "
                       f"LIMIT ? OFFSET ?", (cid, *args, size, (page - 1) * size))
    attention = D.rows(con, "SELECT * FROM corporate_events WHERE company_id = ? AND status IN ('failed','partially_processed','pending_confirmation') "
                            "ORDER BY CASE status WHEN 'failed' THEN 0 WHEN 'partially_processed' THEN 1 ELSE 2 END, event_date LIMIT 20", (cid,))
    names = _users(con, [r["created_by"] for r in rows + attention])
    month_ago = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    proc = {r["processing_status"]: r["n"] for r in D.rows(con, "SELECT processing_status, COUNT(*) n FROM corporate_event_processing "
                                                                 "WHERE company_id = ? GROUP BY processing_status", (cid,))}
    today = dt.date.today().isoformat()   # scheduled meetings (pending changes are listed under "awaiting confirmation")
    upcoming = [{"kind": "meeting", "id": m["id"], "title": m["title"], "date": m["meeting_date"], "href": f"#meeting/{m['id']}",
                 "status_label": "Scheduled"} for m in D.rows(
        con, "SELECT id, title, meeting_date FROM meetings WHERE company_id = ? AND status = 'scheduled' AND meeting_date >= ? "
             "ORDER BY meeting_date LIMIT 10", (cid, today))]
    return {
        "upcoming": upcoming,
        "counts": {"total": sum(counts.values()), "pending_confirmation": counts.get("pending_confirmation", 0),
                   "processing": sum(counts.get(s, 0) for s in ("published", "processing")), "processed": counts.get("processed", 0),
                   "partially_processed": counts.get("partially_processed", 0), "failed": counts.get("failed", 0),
                   "cancelled": counts.get("cancelled", 0), "reversed": counts.get("reversed", 0),
                   "last_30_days": con.execute("SELECT COUNT(*) FROM corporate_events WHERE company_id = ? AND event_date >= ?",
                                               (cid, month_ago)).fetchone()[0]},
        "processing": proc,
        "attention": [_row(r, names) for r in attention],
        "events": [_row(r, names) for r in rows], "total": total, "page": page, "page_size": size,
        "filters": {"categories": ER.CATEGORIES, "statuses": ER.STATUSES, "legal": ER.LEGAL, "sources": ER.SOURCE_MODULES,
                    "types": {k: d["label"] for k, d in ER.EVENTS.items() if d["active"] or d["legacy"]}},
        "can_process": AC.can(con, user, company, "events.process"),
        "can_manage": AC.can(con, user, company, "governance.manage"),
    }


REL_LABEL = {"source": "Source record", "reverses": "Reverses", "director": "Director", "approved_by": "Approved by resolution", "approved_at": "Approved at meeting",
             "meeting": "Meeting", "passed_at_meeting": "Resolution passed at this meeting", "triggered_task": "Compliance task",
             "recommended_template": "Recommended template", "generated_document": "Generated document",
             "supporting_document": "Supporting document", "corrects": "Corrects", "corrected_by": "Corrected by",
             "cancels": "Cancels", "cancelled_by": "Cancelled by", "shareholder": "Shareholder"}


def _rel_view(con, cid, r):
    """A relationship with a display name and a link into the app (only records of the same company)."""
    t, rid = r["related_record_type"], r["related_record_id"]
    name, href = r["label"], None
    if t == "director":
        x = D.row(con, "SELECT full_name FROM company_directors WHERE id = ? AND company_id = ?", (rid, cid))
        name, href = (x or {}).get("full_name") or name, f"#director/{rid}"
    elif t == "director_event":
        x = D.row(con, "SELECT e.event_type, e.director_id, COALESCE(d.full_name, e.proposed_name) nm FROM director_events e LEFT JOIN "
                       "company_directors d ON d.id = e.director_id WHERE e.id = ? AND e.company_id = ?", (rid, cid))
        if x:
            name = f"{'Appointment' if x['event_type'] == 'appointment' else 'Resignation'} of {x['nm']}"
            href = f"#director/{x['director_id']}" if x["director_id"] else "#directors"
    elif t == "share_transaction":
        from . import shares as SH
        x = D.row(con, "SELECT ref_no, transaction_type FROM share_transactions WHERE id = ? AND company_id = ?", (rid, cid))
        if x:
            name, href = f"{SH.ref_of(x['ref_no'])} {SH.TX_TYPE.get(x['transaction_type'], '')}", f"#share-tx/{rid}"
    elif t == "shareholder":
        x = D.row(con, "SELECT shareholder_name FROM company_shareholders WHERE id = ? AND company_id = ?", (rid, cid))
        name, href = (x or {}).get("shareholder_name") or name, f"#shareholder/{rid}"
    elif t == "meeting":
        x = D.row(con, "SELECT title, meeting_date FROM meetings WHERE id = ? AND company_id = ?", (rid, cid))
        name, href = (f"{x['title']} ({x['meeting_date']})" if x else name), f"#meeting/{rid}"
    elif t == "resolution":
        x = D.row(con, "SELECT title FROM resolutions WHERE id = ? AND company_id = ?", (rid, cid))
        name, href = (x or {}).get("title") or name, f"#resolution/{rid}"
    elif t == "compliance_task":
        x = D.row(con, "SELECT task_title, period_label, status FROM compliance_tasks WHERE id = ? AND company_id = ?", (rid, cid))
        if x:
            name = x["task_title"] + (f" – {x['period_label']}" if x["period_label"] else "") + f" ({x['status'].replace('_', ' ')})"
        href = f"#task/{rid}"
    elif t == "document_template":
        x = D.row(con, "SELECT name FROM document_templates WHERE id = ?", (rid,))
        name = (x or {}).get("name") or rid
        href = f"#generate/{rid}"
    elif t == "generated_document":
        href = f"#gendoc/{rid}"
    elif t == "document":
        x = D.row(con, "SELECT file_name FROM evidence WHERE id = ? AND company_id = ?", (rid, cid))
        name = (x or {}).get("file_name") or name
    elif t == "corporate_event":
        x = D.row(con, "SELECT ref_no, event_type FROM corporate_events WHERE id = ? AND company_id = ?", (rid, cid))
        if x:
            name, href = f"{ref_of(x['ref_no'])} {ER.label(x['event_type'])}", f"#event/{rid}"
    return {"type": t, "id": rid, "relationship": r["relationship_type"], "relationship_label": REL_LABEL.get(r["relationship_type"], r["relationship_type"]),
            "name": name or rid, "href": href, "by": r["created_by_subscriber"], "at": r["created_at"],
            "record_id": (D.jload(r["metadata_json"]) or {}).get("record_id")}


def _get(con, company, eid):
    ev = D.row(con, "SELECT * FROM corporate_events WHERE id = ? AND company_id = ?", (eid if isinstance(eid, str) else "", company["id"]))
    if not ev:
        raise ST.NotFound()
    return ev


def detail(con, user, company, eid):
    """One event: definition, lifecycle, subscriber processing, relationships, immutable history, available actions."""
    AC.require(con, user, company, "events.read")
    ev = _get(con, company, eid)
    names = _users(con, [ev["created_by"], ev["confirmed_by"]])
    hist = D.rows(con, "SELECT * FROM corporate_event_history WHERE event_id = ? ORDER BY created_at, rowid", (ev["id"],))
    hnames = _users(con, [h["performed_by"] for h in hist])
    proc = D.rows(con, "SELECT * FROM corporate_event_processing WHERE event_id = ?", (ev["id"],))
    proc.sort(key=lambda p: ER.ORDER.index(p["subscriber_name"]) if p["subscriber_name"] in ER.ORDER else 99)
    rels = D.rows(con, "SELECT * FROM corporate_event_relationships WHERE event_id = ? ORDER BY created_at", (ev["id"],))
    d = ER.get(ev["event_type"]) or {}
    can_manage = AC.can(con, user, company, "governance.manage")
    actions = source_actions(con, company, ev) if can_manage else []
    tech = AC.can(con, user, company, "events.process")
    return {
        "event": {**_row(ev, names), "description": ev["description"], "payload": D.jload(ev["payload_json"]) or {},
                  "confirmed_by": names.get(ev["confirmed_by"]), "confirmed_at": ev["confirmed_at"], "published_at": ev["published_at"],
                  "processed_at": ev["processed_at"], **({"dedupe_key": ev["dedupe_key"]} if tech else {})},
        "definition": ER.public(ev["event_type"])[0] if d else None,
        "processing": [{"subscriber": p["subscriber_name"], "subscriber_label": ER.SUBSCRIBERS.get(p["subscriber_name"], p["subscriber_name"]),
                        "status": p["processing_status"], "status_label": ER.PROCESSING.get(p["processing_status"]),
                        "completed_at": p["completed_at"], "summary": (D.jload(p["result_json"]) or {}).get("summary") or
                        (D.jload(p["result_json"]) or {}).get("reason"),
                        **({"attempts": p["attempt_count"], "max_attempts": p["max_attempts"], "last_attempt_at": p["last_attempt_at"],
                            "error_kind": p["error_kind"], "error": p["error_message"], "retry_after": p["retry_after"],
                            "result": D.jload(p["result_json"]) or {}} if tech else {})} for p in proc],
        "relationships": [_rel_view(con, company["id"], r) for r in rels],
        "history": [{"action": h["action"], "from": h["previous_status"], "to": h["new_status"], "subscriber": h["subscriber_name"],
                     "by": hnames.get(h["performed_by"]) or ("System" if not h["subscriber_name"] else ER.SUBSCRIBERS.get(h["subscriber_name"])),
                     "comments": h["comments"] if tech or h["action"] not in ("subscriber_failed", "retry_requested") else None,
                     "meta": (D.jload(h["metadata_json"]) or {}) if tech else {}, "at": h["created_at"]} for h in hist],
        "actions": actions,
        "can_process": AC.can(con, user, company, "events.process"),
        "can_retry": AC.can(con, user, company, "events.process") and any(p["processing_status"] == "failed" for p in proc),
    }


def source_actions(con, company, ev):
    """What can be done to this event, always through its source module (the event is never edited directly)."""
    out = []
    rt, rid = ev["related_record_type"], ev["related_record_id"]
    if rt == "director_event":
        de = D.row(con, "SELECT status FROM director_events WHERE id = ? AND company_id = ?", (rid, company["id"]))
        if de and ev["status"] == "pending_confirmation" and de["status"] in ("proposed", "approved"):
            out.append({"action": "confirm", "label": "Record as legally effective", "needs_date": True,
                        "note": "Done in the Directors module: the board changes and the event is processed."})
            out.append({"action": "cancel", "label": "Withdraw the change", "needs_reason": True,
                        "note": "Withdraws the proposed change in the Directors module. Nothing on the board changes."})
    elif rt == "share_transaction" and ev["event_type"] in ("shares_allotted", "shares_transferred", "opening_balance_recorded",
                                                            "shareholding_corrected") and ev["status"] in DONE + OPEN:
        tx = D.row(con, "SELECT status FROM share_transactions WHERE id = ? AND company_id = ?", (rid, company["id"]))
        if tx and tx["status"] == "effective":
            out.append({"action": "reverse", "label": "Reverse through the share ledger", "needs_reason": True, "permission": "shares.correct",
                        "note": "Adds a reversal entry to the ledger (the original is kept). A new event records the reversal and links to this one."})
    elif rt == "meeting" and ev["event_type"] == "meeting_scheduled" and ev["status"] in DONE + OPEN:
        m = D.row(con, "SELECT status FROM meetings WHERE id = ? AND company_id = ?", (rid, company["id"]))
        if m and m["status"] == "scheduled":
            out.append({"action": "cancel", "label": "Cancel the meeting", "needs_reason": True,
                        "note": "Cancels the meeting in the Meetings module."})
    return out


def timeline_for(con, company, record_type, record_id):
    """Events about one source record, for the record's own page."""
    return listing(con, company, record_type, record_id)


def act_via_source(con, kb, user, company, eid, action, data, ip=None):
    """confirm | cancel | reverse requested from the event page: performed by the source module's own workflow (its
    validation and permissions apply); the event then changes as a consequence, never directly."""
    ev = _get(con, company, eid)
    AC.require(con, user, company, "governance.manage")
    if action not in {a["action"] for a in source_actions(con, company, ev)}:
        raise S.ValidationError({"action": "This can't be done to this event now."})
    data = data if isinstance(data, dict) else {}
    rt, rid = ev["related_record_type"], ev["related_record_id"]
    if rt == "director_event":
        from . import directors as DIR
        if action == "confirm":
            DIR.advance(con, kb, user, company, rid, "effective", {"effective_date": data.get("effective_date")}, ip)
        else:
            DIR.advance(con, kb, user, company, rid, "withdraw", {"reason": data.get("reason")}, ip)
    elif rt == "share_transaction":
        from . import shares as SH
        SH.transition(con, kb, user, company, rid, "reverse", {"reason": data.get("reason"), "effective_date": data.get("effective_date")}, ip)
    elif rt == "meeting":
        from . import meetings as MT
        MT.set_status(con, kb, user, company, rid, "cancel", {"reason": data.get("reason")}, ip)
    return detail(con, user, company, eid)


def platform_overview(con, limit=100):
    """Platform administration: processing health across all companies (no record contents beyond the event summary)."""
    counts = {r["status"]: r["n"] for r in D.rows(con, "SELECT status, COUNT(*) n FROM corporate_events GROUP BY status")}
    proc = {r["processing_status"]: r["n"] for r in D.rows(con, "SELECT processing_status, COUNT(*) n FROM corporate_event_processing GROUP BY processing_status")}
    failed = D.rows(con, "SELECT p.subscriber_name, p.attempt_count, p.error_kind, p.error_message, p.retry_after, p.updated_at, e.id event_id, "
                         "e.ref_no, e.event_type, e.status, c.company_name, o.name org_name FROM corporate_event_processing p "
                         "JOIN corporate_events e ON e.id = p.event_id JOIN companies c ON c.id = e.company_id "
                         "LEFT JOIN organisations o ON o.id = c.organisation_id WHERE p.processing_status = 'failed' "
                         "ORDER BY p.updated_at DESC LIMIT ?", (limit,))
    stuck = con.execute("SELECT COUNT(*) FROM corporate_event_processing WHERE processing_status = 'processing' AND locked_until < ?",
                        (D.now(),)).fetchone()[0]
    subs = D.rows(con, "SELECT * FROM corporate_event_subscribers ORDER BY event_type, subscriber_name")
    return {"events": counts, "processing": proc, "stuck": stuck,
            "failed": [{"event_id": f["event_id"], "ref": ref_of(f["ref_no"]), "type": ER.label(f["event_type"]), "status": f["status"],
                        "company": f["company_name"], "organisation": f["org_name"], "subscriber": ER.SUBSCRIBERS.get(f["subscriber_name"]),
                        "attempts": f["attempt_count"], "kind": f["error_kind"], "error": f["error_message"], "retry_after": f["retry_after"],
                        "at": f["updated_at"]} for f in failed],
            "subscribers": [{"id": s["id"], "subscriber": s["subscriber_name"], "subscriber_label": ER.SUBSCRIBERS.get(s["subscriber_name"]),
                             "event_type": s["event_type"], "event_label": ER.label(s["event_type"]), "enabled": bool(s["is_enabled"]),
                             "configured": s["subscriber_name"] in (ER.get(s["event_type"]) or {}).get("subscribers", [])} for s in subs],
            "registry": ER.public(), "subscriber_descriptions": {k: {"label": v, "description": ER.SUBSCRIBER_DESC[k]} for k, v in ER.SUBSCRIBERS.items()}}


def set_subscriber(con, user, sub_id, enabled, ip=None):
    """Platform super admin: switch one subscriber off (or on again) for one event type. Applies to events published later."""
    s = D.row(con, "SELECT * FROM corporate_event_subscribers WHERE id = ?", (sub_id if isinstance(sub_id, str) else "",))
    if not s:
        raise ST.NotFound()
    if enabled not in (True, False):
        raise S.ValidationError({"enabled": "Say true or false."})
    with D.transaction(con):
        con.execute("UPDATE corporate_event_subscribers SET is_enabled = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                    (1 if enabled else 0, user["id"], D.now(), s["id"]))
        D.audit(con, user["id"], None, "corporate_event.subscriber", "corporate_event_subscriber", s["id"],
                {"subscriber": s["subscriber_name"], "event_type": s["event_type"], "enabled": enabled}, ip)
    return {"id": s["id"], "enabled": enabled}
