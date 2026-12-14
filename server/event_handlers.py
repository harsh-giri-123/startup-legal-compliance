"""Corporate event subscribers. Each runs inside the processor's transaction for one (event, subscriber) row and returns a
result dict ("summary" is shown on the event page; "outcome" keys are merged into the event's outcome). Raise NotRequired
when the subscriber has nothing to do for this event, PermanentError when retrying cannot help; any other exception is a
temporary failure and is retried.

Subscribers reuse the existing engines; none of them changes a source record:
  compliance     Phase 2 applicability engine (assessment.run) + Phase 3 task reconciliation (tasks.sync), then links the tasks
                 the source record triggered
  documents      recommends the templates configured in the registry whose record slot accepts this record (docgen_context)
  notifications  in-app notification (and e-mail where enabled) through notify.create
  governance     links the approving meeting / resolution and the resolutions passed at a meeting
  history        the company's compliance history (tasks.history), as before schema v7
"""
from __future__ import annotations

from . import access as AC
from . import db as D
from . import event_registry as ER


class NotRequired(Exception):
    pass


class PermanentError(Exception):
    pass


class Context:
    def __init__(self, con, kb, event, company, definition, row):
        self.con, self.kb, self.event, self.company, self.definition, self.row = con, kb, event, company, definition, row
        self.user_id = event["created_by"]
        self.label = ER.label(event["event_type"])

    def link(self, record_type, record_id, relationship, label=None, meta=None):
        from . import corporate_events as CE
        return CE.link(self.con, self.event, record_type, record_id, relationship, label, meta, self.row["subscriber_name"])

    def source(self):
        t = ER.RECORD_TABLE[self.event["related_record_type"]]
        return D.row(self.con, f"SELECT * FROM {t} WHERE id = ? AND company_id = ?", (self.event["related_record_id"], self.company["id"]))


# ---------------------------------------------------------------- compliance
def compliance(ctx):
    from . import assessment as A
    from . import tasks as T
    ev, con, cid = ctx.event, ctx.con, ctx.company["id"]
    if ev["is_sample"]:
        raise NotRequired("Sample data: the sample loader re-checks applicability once, after all records are in place.")
    if ctx.company["company_status"] != "active":
        raise NotRequired("The company is not active.")
    if not A.latest_completed(con, cid):
        raise NotRequired("No applicability assessment yet: run the assessment and tasks will follow from the current records.")
    reason = f"{ctx.label}: {ev['summary']}"
    res = A.run(con, ctx.kb, cid, ctx.user_id, "profile_update", reason)
    stats = T.sync(con, ctx.kb, cid, ctx.user_id, reason=reason)
    outcome = {"assessment_version": res["assessment"]["assessment_version"], "reassessed": res["created"],
               "applicability_changes": len(res["changes"]), "tasks_created": stats["created"], "tasks_updated": stats["updated"],
               "tasks_closed": stats["closed"]}
    # tasks this record triggered (DIR-12 for a director change, PAS-3 / SH-4 follow-ups for share transactions, resolution filings)
    trig = {ev["related_record_id"]}
    if ev["related_record_type"] == "director_event":
        s = ctx.source()
        if s and s["director_id"]:
            trig.add(s["director_id"])
    linked = 0
    for t in D.rows(con, f"SELECT id, task_title FROM compliance_tasks WHERE company_id = ? AND trigger_event_id IN ({','.join('?' * len(trig))})",
                    (cid, *trig)):
        linked += ctx.link("compliance_task", t["id"], "triggered_task", t["task_title"])
    parts = [("Applicability re-checked" + (f" (assessment version {outcome['assessment_version']})" if res["created"] else ", nothing changed"))]
    if stats["created"] or stats["updated"] or stats["closed"]:
        parts.append(f"tasks: {stats['created']} created, {stats['updated']} updated, {stats['closed']} closed")
    return {"summary": "; ".join(parts) + ".", "outcome": outcome, "tasks_linked": linked}


# ---------------------------------------------------------------- documents
def _template_slot(con, tpl):
    t = D.row(con, "SELECT id, name, archived_at FROM document_templates WHERE id = ?", (tpl,))
    if not t or t["archived_at"]:
        return None, None
    v = D.row(con, "SELECT config_json FROM document_template_versions WHERE template_id = ? ORDER BY "
                   "CASE WHEN id = (SELECT current_version_id FROM document_templates WHERE id = ?) THEN 0 ELSE 1 END, seq DESC LIMIT 1",
              (tpl, tpl))
    recs = (D.jload(v["config_json"]) if v else {}).get("records") or []
    return t, (recs[0] if recs else None)


def documents(ctx):
    from . import docgen_context as CTX
    ev, con = ctx.event, ctx.con
    recommended, skipped = [], []
    for tpl, slot in ctx.definition["templates"]:
        t, rec = _template_slot(con, tpl)
        if not t:
            skipped.append(tpl)
            continue
        flt = (rec or {}).get("filter") if rec and rec.get("slot") == slot else None
        ids = {c["id"] for c in CTX.slot_choices(con, ctx.company, slot, flt)}
        if ev["related_record_id"] not in ids:
            skipped.append(tpl)
            continue
        ctx.link("document_template", tpl, "recommended_template", t["name"], {"slot": slot, "record_id": ev["related_record_id"]})
        recommended.append(t["name"])
    gen = D.rows(con, "SELECT id, template_id FROM generated_documents WHERE company_id = ? AND related_record_type = ? AND related_record_id = ?",
                 (ctx.company["id"], ev["related_record_type"], ev["related_record_id"]))
    for g in gen:
        ctx.link("generated_document", g["id"], "generated_document", g["template_id"])
    if not recommended and not gen:
        raise NotRequired("No template applies to this record." + (f" Checked: {', '.join(skipped)}." if skipped else ""))
    return {"summary": ("Templates available: " + ", ".join(recommended) + ". Nothing was generated automatically.") if recommended
            else f"{len(gen)} generated document(s) linked.", "templates": recommended, "generated_linked": len(gen)}


# ---------------------------------------------------------------- notifications
def notifications(ctx):
    from . import notify as N
    ev, con = ctx.event, ctx.con
    if ev["is_sample"]:
        raise NotRequired("Sample data: nobody is notified.")
    if not ctx.definition["notify"]:
        raise NotRequired("This event type does not notify anyone.")
    people = [m for m in AC.company_members(con, ctx.company, "events.read") if m["id"] != ctx.user_id]
    sent = 0
    for m in people:
        if N.create(con, m["id"], ctx.company["id"], None, "corporate_event", f"{ctx.label}: {ctx.company['company_name']}",
                    f"{ev['summary']}" + (f" (effective {ev['effective_date']})" if ev["effective_date"] else ""),
                    f"ce:{ev['id']}"):
            sent += 1
    if not people:
        raise NotRequired("Nobody else has access to this company.")
    return {"summary": f"{sent} of {len(people)} people notified (the others turned these notifications off or were already told).",
            "notified": sent}


def alert_failure(con, ev, failed_rows):
    """An event that will not finish on its own: tell the people who can retry it (once per event)."""
    from . import notify as N
    company = D.row(con, "SELECT * FROM companies WHERE id = ?", (ev["company_id"],))
    names = ", ".join(ER.SUBSCRIBERS.get(r["subscriber_name"], r["subscriber_name"]) for r in failed_rows) or "processing"
    from . import corporate_events as CE
    for m in AC.company_members(con, company, "events.process"):
        N.create(con, m["id"], company["id"], None, "corporate_event", f"Event needs attention: {CE.ref_of(ev['ref_no'])}",
                 f"{ER.label(ev['event_type'])} ({company['company_name']}): {names} failed. Open the event to see why and retry.",
                 f"cefail:{ev['id']}")


# ---------------------------------------------------------------- governance
def governance(ctx):
    ev, con, cid = ctx.event, ctx.con, ctx.company["id"]
    rt, s = ev["related_record_type"], ctx.source()
    if not s:
        raise PermanentError("The source record no longer exists.")
    n = 0

    def resolution(rid):
        nonlocal n
        r = D.row(con, "SELECT id, title, meeting_id FROM resolutions WHERE id = ? AND company_id = ?", (rid, cid)) if rid else None
        if r:
            n += ctx.link("resolution", r["id"], "approved_by", r["title"])
            if r["meeting_id"]:
                n += ctx.link("meeting", r["meeting_id"], "approved_at")
    if rt == "director_event":
        n += ctx.link("director", s["director_id"], "director")
        resolution(s["resolution_id"])
    elif rt == "share_transaction":
        resolution(s["resolution_id"])
        if s["meeting_id"]:
            n += ctx.link("meeting", s["meeting_id"], "approved_at")
        for p in D.rows(con, "SELECT DISTINCT shareholder_id FROM share_transaction_parties WHERE transaction_id = ?", (s["id"],)):
            n += ctx.link("shareholder", p["shareholder_id"], "shareholder")
    elif rt == "meeting":
        for r in D.rows(con, "SELECT id, title FROM resolutions WHERE meeting_id = ? AND company_id = ? AND status IN ('approved','executed')", (s["id"], cid)):
            n += ctx.link("resolution", r["id"], "passed_at_meeting", r["title"])
    elif rt == "resolution":
        if s["meeting_id"]:
            n += ctx.link("meeting", s["meeting_id"], "meeting")
            if ev["event_type"] == "resolution_approved":   # a resolution is passed after its meeting is held: add it to that event
                from . import corporate_events as CE
                held = CE.event_for(con, cid, "meeting", s["meeting_id"], "meeting_held")
                if held:
                    CE.link(con, held, "resolution", s["id"], "passed_at_meeting", s["title"], subscriber="governance")
    if not n and not D.row(con, "SELECT 1 FROM corporate_event_relationships WHERE event_id = ? AND created_by_subscriber = 'governance'", (ev["id"],)):
        raise NotRequired("No meeting or resolution is linked to this record.")
    return {"summary": f"{n} governance record(s) linked.", "linked": n}


# ---------------------------------------------------------------- history
def history(ctx):
    from . import tasks as T
    ev, con = ctx.event, ctx.con
    out = {}
    for r in D.rows(con, "SELECT result_json FROM corporate_event_processing WHERE event_id = ? AND processing_status = 'completed'", (ev["id"],)):
        out.update((D.jload(r["result_json"]) or {}).get("outcome") or {})
    T.history(con, ev["company_id"], None, ctx.user_id, "corporate." + ev["event_type"], None, ev["event_date"], ev["summary"],
              {"event_id": ev["id"], "record_type": ev["related_record_type"], "outcome": out})
    return {"summary": "Added to the company's compliance history."}


HANDLERS = {"compliance": compliance, "documents": documents, "notifications": notifications, "governance": governance, "history": history}
