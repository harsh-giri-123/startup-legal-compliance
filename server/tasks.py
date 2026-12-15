"""ComplianceTaskService, RecurrenceService and ComplianceHistoryService.

Phase 1 legal obligations -> Phase 2 applicability (latest completed assessment) -> compliance tasks.

  * A task exists only for an obligation the Phase 2 engine marked APPLICABLE. INFORMATION_REQUIRED and
    PROFESSIONAL_REVIEW_REQUIRED produce a non-authoritative *review item* (no due date). NOT_APPLICABLE and
    CONDITIONAL produce nothing.
  * Every due date comes from server/deadline_service.py (the Phase 1 deadline engine). Unverified rules give no date.
  * Generation is a reconciliation keyed on (company, obligation, period): running it again changes nothing.
  * Completed tasks are never recalculated or deleted. Every change is written to compliance_history.
See docs/phase3/03_task_and_deadline_engine.md.
"""
from __future__ import annotations

import datetime as dt
import re

from . import access as AC
from . import assessment as A
from . import db as D
from . import security as S
from .deadline_service import ANCHOR_LABELS, first_fy_end, fy_end_for, service, summarise
from .facts import fy_label
from .questionnaire import fy_start

OPEN = ("not_started", "in_progress", "waiting_for_documents", "ready_for_review")
STATUSES = OPEN + ("completed", "not_required")
STATUS_LABEL = {"not_started": "Not started", "in_progress": "In progress", "waiting_for_documents": "Waiting for documents",
                "ready_for_review": "Ready for review", "completed": "Completed", "overdue": "Overdue", "not_required": "Not required",
                "confirm": "Confirm it was done"}
MANUAL_STATUSES = OPEN   # completion goes through complete(); 'not_required' only from a change in applicability
CATEGORY_OF = {"Incorporation": "initial", "Post-Incorporation": "initial", "Annual": "annual", "Governance": "governance",
               "Event-based": "event", "Out of Scope": "event"}
CATEGORY_LABEL = {"initial": "Initial compliance", "annual": "Annual compliance", "governance": "Corporate governance",
                  "event": "Event-based compliance"}
TYPE_LABEL = {"one_time": "One-time", "recurring": "Recurring", "event": "Event-based", "ongoing": "Ongoing",
              "precondition": "Before an event", "review": "Needs review"}
PRIORITY_LABEL = {"high": "High", "medium": "Medium", "low": "Low"}

ANNUAL_CHAIN = ["OB-ANN-002", "OB-ANN-003", "OB-ANN-004", "OB-ANN-005", "OB-ANN-006", "OB-ANN-007", "OB-ANN-011"]
BEFORE_AGM = {"OB-ANN-003", "OB-ANN-004", "OB-ANN-005"}
AFTER_AGM_RULE = {"OB-ANN-006": "DL-AOC4", "OB-ANN-007": "DL-MGT7", "OB-ANN-011": "DL-ADT1"}
ONGOING_OVERRIDE = {"OB-POST-008"}   # minutes: due 30 days after *each* meeting, tracked as a standing duty

# Evidence: product configuration (not legal data). 'required' means at least one document of these categories.
EVIDENCE_CATEGORIES = [
    ("filing_acknowledgement", "MCA filing acknowledgement (challan / SRN)"), ("filed_form", "Filed form"),
    ("board_minutes", "Board or general meeting minutes"), ("board_resolution", "Board or shareholder resolution"),
    ("auditor_appointment", "Auditor appointment records"), ("share_certificate", "Share certificates"),
    ("financial_statements", "Financial statements"), ("register_extract", "Statutory register extract"),
    ("other", "Other supporting document")]
EVIDENCE_LABEL = dict(EVIDENCE_CATEGORIES)
# Phase 4 document types (repository); Phase 3 task evidence keeps the list above as its choices
EVIDENCE_LABEL.update({
    "incorporation_certificate": "Certificate of Incorporation", "moa_aoa": "Memorandum / Articles of Association",
    "pan_tan": "PAN / TAN records", "director_appointment": "Director appointment documents", "director_resignation": "Resignation letter",
    "director_consent": "Director consent (DIR-2)", "din_kyc": "DIN / KYC records", "share_allotment": "Share allotment records",
    "share_transfer": "Share transfer records", "register_of_members": "Register of members", "meeting_notice": "Meeting notice",
    "agenda": "Agenda", "attendance": "Attendance record", "audit_report": "Audit report"})
# documents attached to a task directly, or linked to it from the repository
TASK_DOCS = "(e.task_id = t.id OR e.id IN (SELECT document_id FROM document_links WHERE record_type = 'task' AND record_id = t.id))"
EVIDENCE_DEFAULTS = {
    "OB-POST-001": ["board_minutes"], "OB-ANN-001": ["board_minutes"], "OB-ANN-002": ["board_minutes"],
    "OB-POST-002": ["auditor_appointment", "filing_acknowledgement"], "OB-ANN-011": ["auditor_appointment", "filing_acknowledgement"],
    "OB-POST-004": ["share_certificate"], "OB-EVT-008": ["share_certificate"], "OB-ANN-004": ["financial_statements"],
    "OB-ANN-005": ["financial_statements", "other"], "OB-ANN-003": ["board_resolution", "other"],
}


# ---------------------------------------------------------------- history
def history(con, company_id, task_id, user_id, action, prev=None, new=None, reason=None, detail=None):
    con.execute("INSERT INTO compliance_history(id, company_id, task_id, user_id, action, previous_value, new_value, reason, detail_json, at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (D.new_id(), company_id, task_id, user_id, action, None if prev is None else str(prev),
                 None if new is None else str(new), reason, D.jdump(detail), D.now()))


# ---------------------------------------------------------------- planning context
class Ctx:
    def __init__(self, con, kb, company_id, as_of):
        self.con, self.kb, self.as_of = con, kb, as_of
        self.svc = service()
        self.c = D.row(con, "SELECT * FROM companies WHERE id = ?", (company_id,))
        self.inc = dt.date.fromisoformat(self.c["incorporation_date"]) if self.c["incorporation_date"] else None
        self.ffe = first_fy_end(self.inc) if self.inc else None
        self.assessment = A.latest_completed(con, company_id)
        self.status = {r["legal_obligation_id"]: r for r in D.rows(
            con, "SELECT * FROM company_obligations WHERE assessment_id = ?", (self.assessment["id"],))} if self.assessment else {}
        self.directors = D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status != 'removed'", (company_id,))
        self.meetings = D.rows(con, "SELECT meeting_type, meeting_date, financial_year FROM meetings WHERE company_id = ? AND status = 'held' "
                                    "AND meeting_date <= ?", (company_id, as_of.isoformat()))
        self.records = {(r["legal_obligation_id"], r["cycle_key"]): r for r in D.rows(
            con, "SELECT * FROM compliance_records WHERE company_id = ?", (company_id,))}
        self.tasks = {(t["legal_obligation_id"], t["period_key"]): t for t in D.rows(
            con, "SELECT * FROM compliance_tasks WHERE company_id = ?", (company_id,))}
        answers, _ = A.current_answers(con, company_id)
        self.answers = answers
        self.fy_start = fy_start(as_of)

    # completion date of a period, from a task or a Phase 2 record
    def done_on(self, oid, key):
        t = self.tasks.get((oid, key))
        if t and t["status"] == "completed":
            return t["completed_on"]
        r = self.records.get((oid, key))
        if r:
            return r["completed_on"]
        if oid == "OB-ANN-002":   # Phase 4: an AGM recorded as held in Meetings gives the actual AGM date (the task itself stays open)
            fl = fy_label(self.ffe) if key == "first" and self.ffe else key
            m = [x["meeting_date"] for x in self.meetings if x["meeting_type"] == "agm" and x["financial_year"] == fl]
            return min(m) if m else None
        return None

    def user_anchors(self, oid, key):
        t = self.tasks.get((oid, key))
        return D.jload(t["anchors_json"]) or {} if t else {}

    # financial years tracked: the year just closed and the current one (plus an unheld first year, if reported)
    def fy_ends(self):
        if not self.inc:
            return []
        a = self.as_of
        prev_fe = dt.date(a.year if a > dt.date(a.year, 3, 31) else a.year - 1, 3, 31)
        cur_fe = fy_end_for(a)
        fes = [fe for fe in (prev_fe, cur_fe) if fe >= self.ffe]
        first_answer = (self.answers.get("D_FIRST_AGM_HELD") or {}).get("value")
        if self.ffe < prev_fe and not self.done_on("OB-ANN-002", "first") and first_answer == "no":
            fes.insert(0, self.ffe)
        return sorted(set(fes))

    def fy_key(self, fe):
        return "first" if fe == self.ffe else fy_label(fe)


def _spec(oid, key, ttype, steps, fy=None, label=None, trigger_event=None, trigger_event_id=None, closable=False, note=None, anchors=None):
    return {"oid": oid, "key": key, "type": ttype, "steps": steps, "fy": fy, "label": label, "trigger_event": trigger_event,
            "trigger_event_id": trigger_event_id, "closable": closable, "note": note, "anchors": anchors or {}}


def kind_of(svc, o):
    oid = o["obligation_id"]
    if oid in ANNUAL_CHAIN:
        return "agm_chain"
    if oid == "OB-ANN-001":
        return "board_meetings"
    if oid in ONGOING_OVERRIDE:
        return "ongoing"
    rules = o["deadline_rule_ids"]
    if not rules:
        return "ongoing"
    anchors = [svc.anchor_of(r) for r in rules]
    types = [svc.type_of(r) for r in rules]
    if "fy_end" in anchors:
        return "fy_annual"
    if "half_year_end" in anchors:
        return "half_yearly"
    if "fy_start" in anchors:
        return "fy_current"
    if o["category"] == "Event-based":
        return "event"
    if all(t == "CONTINUOUS" for t in types):
        return "ongoing"
    if all(t == "PRECONDITION" for t in types):
        return "precondition"
    return "one_time"


# ---------------------------------------------------------------- RecurrenceService: periods per obligation
def plan(ctx: Ctx) -> list[dict]:
    specs = []
    svc = ctx.svc
    for o in ctx.kb.obligations:
        oid = o["obligation_id"]
        st = ctx.status.get(oid)
        if not st:
            continue
        s = st["applicability_status"]
        if s in ("INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"):
            specs.append(_spec(oid, "review", "review", [], closable=True))
            continue
        if s != "APPLICABLE":
            continue
        k = kind_of(svc, o)
        if k == "agm_chain":
            specs += _agm_chain(ctx, o)
        elif k == "board_meetings":
            specs += _board_meetings(ctx, o, st)
        elif k == "fy_annual":
            for fe in ctx.fy_ends():
                key = ctx.fy_key(fe) if oid != "OB-ANN-008" else fy_label(fe)
                fl = fy_label(fe)
                anchors = {"fy_end": fe.isoformat(), "fy_label": fl, **ctx.user_anchors(oid, key)}
                steps = [svc.step(r, anchors) for r in o["deadline_rule_ids"]]
                specs.append(_spec(oid, key, "recurring", steps, fy=fl, label=f"Financial year {fl}"))
        elif k == "half_yearly":
            for he in _half_year_ends(ctx):
                fl = fy_label(he)
                key = f"{fl}-H1" if he.month == 9 else f"{fl}-H2"
                label = f"April–September {he.year}" if he.month == 9 else f"October {he.year - 1}–March {he.year}"
                steps = [svc.step(r, {"half_year_end": he.isoformat()}) for r in o["deadline_rule_ids"]]
                specs.append(_spec(oid, key, "recurring", steps, fy=fl, label=label))
        elif k == "fy_current":
            if ctx.inc:
                fl = fy_label(ctx.as_of)
                steps = [svc.step(r, {"fy_start": ctx.fy_start.isoformat()}) for r in o["deadline_rule_ids"]]
                specs.append(_spec(oid, fl, "recurring", steps, fy=fl, label=f"Financial year {fl}"))
        elif k == "event":
            specs += _events(ctx, o)
        elif k in ("ongoing", "precondition"):
            steps = [svc.step(r, {}) for r in o["deadline_rule_ids"]]
            specs.append(_spec(oid, "ongoing" if k == "ongoing" else "once", k, steps))
        else:  # one_time
            anchors = {"incorporation_date": ctx.c["incorporation_date"], **ctx.user_anchors(oid, "once")}
            steps = [svc.step(r, anchors) for r in o["deadline_rule_ids"]]
            specs.append(_spec(oid, "once", "one_time", steps, anchors=ctx.user_anchors(oid, "once")))
    return specs


def _agm_chain(ctx, o):
    svc, oid, out = ctx.svc, o["obligation_id"], []
    fes = ctx.fy_ends()
    if oid == "OB-ANN-011":   # the auditor is appointed at one AGM: the first one, or the next one not yet held
        first = [fe for fe in fes if fe == ctx.ffe]
        pending = [fe for fe in fes if not ctx.done_on("OB-ANN-002", ctx.fy_key(fe))]
        fes = first or pending[:1]
    for fe in fes:
        key, fl = ctx.fy_key(fe), fy_label(fe)
        prev_key = ctx.fy_key(dt.date(fe.year - 1, 3, 31)) if fe != ctx.ffe else None
        prev_held = ctx.done_on("OB-ANN-002", prev_key) if prev_key else None
        if fe == ctx.ffe:
            agm = svc.step("DL-AGM-FIRST", {"incorporation_date": ctx.c["incorporation_date"]})
        else:
            agm = svc.step("DL-AGM", {"fy_end": fe.isoformat(), "previous_agm_date": prev_held})
        held = ctx.done_on("OB-ANN-002", key)
        label = ("First financial year " if fe == ctx.ffe else "Financial year ") + fl
        if oid == "OB-ANN-002":
            steps = [agm]
        elif oid in BEFORE_AGM:
            own = [svc.step(r, {}) for r in o["deadline_rule_ids"]]
            agm_note = dict(agm, note="Must be completed before the AGM, so the AGM's last permissible date is the latest date.")
            agm_note["explanation"] = agm_note["note"] + " " + agm["explanation"]
            steps = own + [agm_note]
        else:
            rid = AFTER_AGM_RULE[oid]
            anchor = "auditor_appointment_meeting_date" if rid == "DL-ADT1" else "agm_date"
            base = held or agm.get("due_date")
            st = svc.step(rid, {anchor: base, "fy_label": fl},
                          note=None if held else "The AGM is not recorded as held yet, so this is counted from the last date the AGM "
                                                  "should have been held (s.137(1), s.92(4)). It moves when you record the AGM date.")
            if not held and st["engine_status"] == "COMPUTED":
                st["explanation"] = st["note"] + " " + st["explanation"]
            steps = [st]
        out.append(_spec(oid, key, "recurring", steps, fy=fl, label=label))
    return out


def _board_meetings(ctx, o, st):
    svc, oid = ctx.svc, o["obligation_id"]
    if not ctx.inc:
        return []
    if st["raw_outcome"] == "APPLIES_MODIFIED":   # small company / start-up: one meeting in each calendar half (s.173(5))
        out = []
        a = ctx.as_of
        cur_start = dt.date(a.year, 1 if a.month <= 6 else 7, 1)
        prev_start = dt.date(a.year - 1, 7, 1) if a.month <= 6 else dt.date(a.year, 1, 1)
        prev_end = cur_start - dt.timedelta(days=1)
        halves = []
        if prev_end >= ctx.fy_start and ctx.inc <= prev_start:
            halves.append(prev_start)
        halves.append(cur_start)
        for hs in halves:
            key = f"{hs.year}-H{1 if hs.month == 1 else 2}"
            label = f"January–June {hs.year}" if hs.month == 1 else f"July–December {hs.year}"
            steps = [svc.step("DL-BM-SMALL", {"calendar_half_year": hs.isoformat()})]
            out.append(_spec(oid, key, "recurring", steps, fy=fy_label(hs), label=label))
        return out
    # every other company: next meeting within 120 days of the previous one (s.173(1))
    # questionnaire answers record *that* a meeting happened, not when, so they never count as a meeting date
    dates = [t["completed_on"] for (k, _), t in ctx.tasks.items() if k in ("OB-ANN-001", "OB-POST-001") and t["status"] == "completed"
             and t["completed_on"] and t["completion_source"] != "questionnaire"]
    dates += [r["completed_on"] for (k, _), r in ctx.records.items() if k in ("OB-ANN-001", "OB-POST-001") and r["source"] != "questionnaire"]
    dates += [m["meeting_date"] for m in ctx.meetings if m["meeting_type"] == "board"]   # Phase 4: board meetings recorded as held
    last = max(dates) if dates else None
    if last:
        key = f"after-{last}"
        steps = [svc.step("DL-BM-GAP", {"previous_board_meeting_date": last})]
    else:
        key = "next"
        steps = [svc.step("DL-BM-GAP", ctx.user_anchors(oid, "next"))]
    return [_spec(oid, key, "recurring", steps, fy=fy_label(ctx.as_of), label="Next board meeting", closable=True)]


def _half_year_ends(ctx):
    if not ctx.inc:
        return []
    a = ctx.as_of
    ends = []
    for y in (a.year - 1, a.year, a.year + 1):
        ends += [dt.date(y, 3, 31), dt.date(y, 9, 30)]
    ends.sort()
    past = [e for e in ends if e < a]
    cur = [e for e in ends if e >= a][0]
    chosen = ([past[-1]] if past else []) + [cur]
    return [e for e in chosen if e > ctx.inc]


def _events(ctx, o):
    svc, oid = ctx.svc, o["obligation_id"]
    out = []
    window_start = dt.date(ctx.fy_start.year - 1, 4, 1)   # records from the last closed financial year onwards
    if oid in ("OB-EVT-001", "OB-EVT-002") and ctx.inc:
        for d in ctx.directors:
            ap = d["appointment_date"]
            ce = d["cessation_date"]
            if oid == "OB-EVT-001" and d["status"] == "active" and ap and ap > ctx.c["incorporation_date"] and ap >= window_start.isoformat():
                anchors = {"director_change_date": ap}
                out.append(_spec(oid, f"dir-{d['id']}-appointed", "event", [svc.step(r, anchors) for r in o["deadline_rule_ids"]],
                                 fy=fy_label(dt.date.fromisoformat(ap)), label=f"{d['full_name']} appointed",
                                 trigger_event="DIRECTOR_APPOINTED", trigger_event_id=d["id"], closable=True, anchors=anchors))
            if oid == "OB-EVT-002" and d["status"] == "resigned" and ce and ce >= window_start.isoformat():
                anchors = {"director_change_date": ce, "resignation_date": ce}
                out.append(_spec(oid, f"dir-{d['id']}-resigned", "event", [svc.step(r, anchors) for r in o["deadline_rule_ids"]],
                                 fy=fy_label(dt.date.fromisoformat(ce)), label=f"{d['full_name']} stepped down",
                                 trigger_event="DIRECTOR_RESIGNED", trigger_event_id=d["id"], closable=True, anchors=anchors))
        if out:
            return out
    # Phase 4: one task per recorded allotment / transfer / resolution, with dates taken from the record
    from .governance_rules import record_task_specs
    evs = ctx.kb.deps[oid]["events"]
    for r in record_task_specs(ctx.con, ctx.c["id"], evs, window_start, ctx.as_of):
        anchors = {**ctx.user_anchors(oid, r["key"]), **r["anchors"]}
        out.append(_spec(oid, r["key"], "event", [svc.step(rid, anchors) for rid in o["deadline_rule_ids"]],
                         fy=fy_label(dt.date.fromisoformat(r["date"])), label=r["label"],
                         trigger_event=",".join(sorted(set(r["codes"]) & set(evs))), trigger_event_id=r["id"], closable=True, anchors=anchors))
    if out:
        return out
    fl = fy_label(ctx.as_of)
    key = f"evt-{fl}"
    anchors = ctx.user_anchors(oid, key)
    events = sorted(set(ctx.kb.deps[oid]["events"]) & set((D.jload(ctx.assessment["facts_json"]) or {}).get("events", [])))
    out.append(_spec(oid, key, "event", [svc.step(r, anchors) for r in o["deadline_rule_ids"]], fy=fl,
                     label="Reported this financial year", trigger_event=",".join(events) or None, closable=True, anchors=anchors))
    return out


# ---------------------------------------------------------------- priority and display status
def priority_of(t, today):
    if t["authority"] != "authoritative" or t["hold_reason"]:
        return "medium"
    if t["statutory_due_date"]:
        n = (dt.date.fromisoformat(t["statutory_due_date"]) - today).days
        return "high" if n <= 30 else "medium" if n <= 90 else "low"
    if t["deadline_state"] in ("needs_event_date", "review_required"):
        return "medium"
    return "low"


def tracking_start(today):
    """Start of the last closed financial year: earlier periods are not generated, and older one-time dates are shown as
    'Confirm it was done' (an established company signing up has usually done them) instead of overdue."""
    return dt.date(fy_start(today).year - 1, 4, 1)


def display_status(t, today):
    if t["status"] in OPEN and t["authority"] == "authoritative" and t["statutory_due_date"] and t["statutory_due_date"] < today.isoformat():
        return "confirm" if t["statutory_due_date"] < tracking_start(today).isoformat() else "overdue"
    return t["status"]


def _record_for(ctx, oid, key):
    r = ctx.records.get((oid, key))
    if r:
        return r
    if key == "once":   # older "mark done" keys used the due date as the cycle
        for (k, cyc), rr in ctx.records.items():
            if k == oid and len(cyc) == 10 and cyc[4] == "-":
                return rr
    return None


def _default_assignee(con, c):
    return c["created_by"] if AC.has_company_access(con, c["created_by"], c) else None


# ---------------------------------------------------------------- ComplianceTaskService: reconciliation
def sync(con, kb, company_id, user_id=None, as_of=None, reason=None):
    """Bring tasks in line with the latest assessment and the deadline rules. Caller holds the transaction. Idempotent."""
    as_of = as_of or dt.date.today()
    ctx = Ctx(con, kb, company_id, as_of)
    if not ctx.assessment:
        return {"created": 0, "updated": 0, "closed": 0}
    specs = plan(ctx)
    desired = {(s["oid"], s["key"]): s for s in specs}
    ts = D.now()
    stats = {"created": 0, "updated": 0, "closed": 0, "completed": 0, "reopened": 0, "new_ids": [], "legal_changes": []}
    assignee = _default_assignee(con, ctx.c)
    for (oid, key), s in desired.items():
        o = kb.by_id[oid]
        st = ctx.status[oid]
        summ = summarise(s["steps"]) if s["steps"] else {"state": "not_applicable", "due": None, "rule_id": None, "version": None}
        if s["type"] in ("ongoing", "precondition"):   # standing duties: no single date even if a rule counts from each meeting
            summ = {**summ, "state": "no_fixed_date", "due": None}
            for x in s["steps"]:
                x["user_enterable"] = False
        authority = ("information_required" if st["applicability_status"] == "INFORMATION_REQUIRED" else "professional_review") \
            if s["type"] == "review" else "authoritative"
        dj = D.jdump({"steps": s["steps"], "summary": summ, "has_unverified_step": any(
            x["engine_status"] in ("REVIEW_REQUIRED", "NO_VERSION") for x in s["steps"])})
        row = ctx.tasks.get((oid, key))
        if row is None:
            rec = _record_for(ctx, oid, key) if authority == "authoritative" else None
            ev = EVIDENCE_DEFAULTS.get(oid)
            if ev is None and o["mca_forms"] and s["type"] in ("one_time", "recurring", "event") and summ["state"] == "computed":
                ev = ["filing_acknowledgement", "filed_form"]
            tid = D.new_id()
            t = {"id": tid, "company_id": company_id, "legal_obligation_id": oid, "applicability_assessment_id": ctx.assessment["id"],
                 "applicability_status": st["applicability_status"], "period_key": key, "task_title": kb.title(oid),
                 "task_category": CATEGORY_OF[o["category"]], "task_type": s["type"], "authority": authority,
                 "financial_year": s["fy"], "period_label": s["label"], "statutory_due_date": summ["due"],
                 "deadline_state": summ["state"], "deadline_rule_id": summ["rule_id"], "deadline_rule_version": summ["version"],
                 "deadline_json": dj, "anchors_json": D.jdump(s["anchors"]) if s["anchors"] else None,
                 "trigger_event": s["trigger_event"], "trigger_event_id": s["trigger_event_id"],
                 "trigger_date": next((x["trigger_date"] for x in s["steps"] if x.get("user_enterable") and x.get("trigger_date")), None),
                 "kb_version": kb.version, "status": "completed" if rec else "not_started", "hold_reason": None,
                 "assigned_user_id": assignee,
                 "evidence_policy": "required" if ev and authority == "authoritative" else "optional",
                 "evidence_categories": D.jdump(ev) if ev else None,
                 "completed_on": rec["completed_on"] if rec else None, "completed_at": ts if rec else None,
                 "completion_source": rec["source"] if rec else None, "is_simulated": 1 if rec and rec["source"] == "sample" else 0,
                 "generated_at": ts, "created_at": ts, "updated_at": ts}
            t["priority"] = priority_of(t, as_of)
            con.execute(f"INSERT INTO compliance_tasks({', '.join(t)}) VALUES ({','.join('?' * len(t))})", tuple(t.values()))
            history(con, company_id, tid, user_id, "task.generated", None, key,
                    reason or "Generated from the applicability assessment",
                    {"assessment_version": ctx.assessment["assessment_version"], "authority": authority, "obligation": oid})
            if summ["due"]:
                history(con, company_id, tid, None, "deadline.assigned", None, summ["due"],
                        f"Rule {summ['rule_id']} version {summ['version']}", {"rule_id": summ["rule_id"], "version": summ["version"]})
            if t["assigned_user_id"]:
                history(con, company_id, tid, None, "task.assigned", None, t["assigned_user_id"], "Default: the company administrator")
            if rec:
                history(con, company_id, tid, None, "task.completed", None, rec["completed_on"],
                        {"questionnaire": "Reported as done in the questionnaire", "sample": "Simulated completion (sample data)",
                         "user": "Marked done earlier"}.get(rec["source"], "Recorded earlier"))
            stats["created"] += 1
            stats["new_ids"].append(tid)
            ctx.tasks[(oid, key)] = t
            continue
        # existing task
        upd = {}
        if row["status"] in OPEN:
            if (row["statutory_due_date"], row["deadline_state"]) != (summ["due"], summ["state"]) or row["deadline_rule_version"] != summ["version"]:
                legal = row["kb_version"] != kb.version
                why = "Legal rule update (knowledge base " + kb.version + ")" if legal else (reason or "Recalculated from updated company information")
                history(con, company_id, row["id"], user_id, "deadline.changed", row["statutory_due_date"] or row["deadline_state"],
                        summ["due"] or summ["state"], why, {"rule_id": summ["rule_id"], "version": summ["version"], "kb_version": kb.version})
                if legal:
                    stats["legal_changes"].append(row["id"])
                upd.update(statutory_due_date=summ["due"], deadline_state=summ["state"], deadline_rule_id=summ["rule_id"],
                           deadline_rule_version=summ["version"])
            if row["deadline_json"] != dj:
                upd["deadline_json"] = dj
            if row["hold_reason"]:
                upd["hold_reason"] = None
                history(con, company_id, row["id"], user_id, "applicability.changed", row["hold_reason"], st["applicability_status"],
                        "The requirement applies again with the information now available")
            rec = _record_for(ctx, oid, key) if authority == "authoritative" else None
            if rec and rec["source"] in ("questionnaire", "sample"):
                upd.update(status="completed", completed_on=rec["completed_on"], completed_at=ts, completion_source=rec["source"],
                           is_simulated=1 if rec["source"] == "sample" else 0)
                history(con, company_id, row["id"], user_id, "task.completed", row["status"], rec["completed_on"],
                        "Reported as done in the questionnaire" if rec["source"] == "questionnaire" else "Simulated completion (sample data)")
                stats["completed"] += 1
        elif row["status"] == "not_required":
            upd.update(status="not_started", status_reason=None)
            history(con, company_id, row["id"], user_id, "task.reopened", "not_required", "not_started",
                    reason or "The requirement applies again", {"applicability": st["applicability_status"]})
            stats["reopened"] += 1
            if row["deadline_state"] != summ["state"] or row["statutory_due_date"] != summ["due"]:
                upd.update(statutory_due_date=summ["due"], deadline_state=summ["state"], deadline_rule_id=summ["rule_id"],
                           deadline_rule_version=summ["version"], deadline_json=dj)
        elif row["status"] == "completed" and row["completion_source"] == "questionnaire" and not _record_for(ctx, oid, key):
            upd.update(status="not_started", completed_on=None, completed_at=None, completion_source=None)
            history(con, company_id, row["id"], user_id, "task.reopened", "completed", "not_started",
                    "The questionnaire answer that recorded this as done was changed")
            stats["reopened"] += 1
        if row["applicability_assessment_id"] != ctx.assessment["id"]:
            upd.update(applicability_assessment_id=ctx.assessment["id"], applicability_status=st["applicability_status"])
        if row["authority"] != authority:
            upd["authority"] = authority
        merged = {**row, **upd}
        if merged["status"] in OPEN:
            p = priority_of(merged, as_of)
            if p != row["priority"]:
                upd["priority"] = p
        if row["kb_version"] != kb.version and row["status"] in OPEN:
            upd["kb_version"] = kb.version
        if upd:
            upd["updated_at"] = ts
            con.execute(f"UPDATE compliance_tasks SET {', '.join(k + ' = ?' for k in upd)} WHERE id = ?", (*upd.values(), row["id"]))
            stats["updated"] += 1
    # open tasks the plan no longer produces
    for (oid, key), row in ctx.tasks.items():
        if (oid, key) in desired or row.get("status") not in OPEN:
            continue
        st = ctx.status.get(oid)
        s_now = st["applicability_status"] if st else "NOT_APPLICABLE"
        if row["task_type"] == "review":
            _close(con, company_id, row, user_id, "Resolved: " + {"APPLICABLE": "the requirement now applies (see its task).",
                   "NOT_APPLICABLE": "it does not apply to your company.", "CONDITIONAL": "it applies only if a specific event happens."
                   }.get(s_now, "the assessment changed."), s_now)
            stats["closed"] += 1
        elif s_now in ("INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"):
            hold = "information_required" if s_now == "INFORMATION_REQUIRED" else "professional_review"
            if row["hold_reason"] != hold:
                con.execute("UPDATE compliance_tasks SET hold_reason = ?, priority = 'medium', updated_at = ? WHERE id = ?", (hold, ts, row["id"]))
                history(con, company_id, row["id"], user_id, "applicability.changed", "APPLICABLE", s_now,
                        "On hold: " + (st["applicability_reason"] if st else "the assessment changed"))
                stats["updated"] += 1
        elif s_now in ("NOT_APPLICABLE", "CONDITIONAL"):
            if row["trigger_event_id"] and _director_event_still_true(ctx, row):
                continue   # the event happened; the filing stays due even after the event window moves on
            _close(con, company_id, row, user_id, ("No longer required: " + (st["applicability_reason"] if st else "")).strip(), s_now)
            stats["closed"] += 1
        elif row["trigger_event_id"]:
            if not _director_event_still_true(ctx, row):
                _close(con, company_id, row, user_id, "No longer required: the director record that triggered it changed.", s_now)
                stats["closed"] += 1
        elif oid == "OB-ANN-001" and (row["period_key"] == "next" or row["period_key"].startswith("after-")):
            _close(con, company_id, row, user_id, "Replaced by the next board meeting period (a later meeting was recorded).", s_now)
            stats["closed"] += 1
        # other periods (older financial years, half years) stay open: they are still due even if outside the window
    con.execute("INSERT INTO company_task_state(company_id, last_synced_on, last_kb_version, updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT(company_id) DO UPDATE SET last_synced_on = excluded.last_synced_on, last_kb_version = excluded.last_kb_version, "
                "updated_at = excluded.updated_at", (company_id, as_of.isoformat(), kb.version, ts))
    from . import notify as N
    N.after_sync(con, kb, ctx.c, stats, user_id)
    return stats


def _director_event_still_true(ctx, row):
    d = next((x for x in ctx.directors if x["id"] == row["trigger_event_id"]), None)
    if not d:
        return False
    if row["period_key"].endswith("-appointed"):
        return d["status"] == "active" and d["appointment_date"] == (D.jload(row["anchors_json"]) or {}).get("director_change_date")
    return d["status"] == "resigned" and d["cessation_date"] == (D.jload(row["anchors_json"]) or {}).get("resignation_date")


def _close(con, company_id, row, user_id, reason, applicability):
    con.execute("UPDATE compliance_tasks SET status = 'not_required', status_reason = ?, applicability_status = ?, updated_at = ? WHERE id = ?",
                (reason, applicability, D.now(), row["id"]))
    history(con, company_id, row["id"], user_id, "applicability.changed", row["status"], "not_required", reason, {"applicability": applicability})


# ---------------------------------------------------------------- read models
def _task(con, company_id, task_id):
    if not isinstance(task_id, str) or len(task_id) > 64:
        raise _nf()
    t = D.row(con, "SELECT * FROM compliance_tasks WHERE id = ? AND company_id = ?", (task_id, company_id))
    if not t:
        raise _nf()
    return t


def _nf():
    from .store import NotFound
    return NotFound()


def _names(con, company):
    users = {u["id"]: u["name"] for u in D.rows(con, "SELECT u.id, u.name FROM users u JOIN organisation_members m ON m.user_id = u.id "
                                                     "WHERE m.organisation_id = ?", (company["organisation_id"],))}
    dirs = {d["id"]: d["full_name"] for d in D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (company["id"],))}
    return users, dirs


def summary_row(t, today, users, dirs, ev_counts=None):
    ds = display_status(t, today)
    return {"id": t["id"], "key": t["legal_obligation_id"], "title": t["task_title"], "category": t["task_category"],
            "category_label": CATEGORY_LABEL[t["task_category"]], "type": t["task_type"], "type_label": TYPE_LABEL[t["task_type"]],
            "authority": t["authority"], "period_label": t["period_label"], "financial_year": t["financial_year"],
            "due_date": t["statutory_due_date"], "deadline_state": t["deadline_state"], "status": t["status"], "display_status": ds,
            "status_label": STATUS_LABEL[ds], "priority": t["priority"], "priority_label": PRIORITY_LABEL[t["priority"]],
            "hold_reason": t["hold_reason"], "status_reason": t["status_reason"],
            "assignee": users.get(t["assigned_user_id"]) or dirs.get(t["assigned_director_id"]),
            "assigned_user_id": t["assigned_user_id"], "assigned_director_id": t["assigned_director_id"],
            "completed_on": t["completed_on"], "completion_source": t["completion_source"], "is_simulated": bool(t["is_simulated"]),
            "verification_status": t["verification_status"], "evidence_count": (ev_counts or {}).get(t["id"], 0),
            "evidence_policy": t["evidence_policy"]}


def due_soon_days(con, user):
    r = D.row(con, "SELECT due_soon_days FROM notification_preferences WHERE user_id = ?", (user["id"],))
    return r["due_soon_days"] if r else 30


def list_tasks(con, kb, user, company, filters=None, today=None):
    today = today or dt.date.today()
    f = filters or {}
    rows = D.rows(con, "SELECT * FROM compliance_tasks WHERE company_id = ? ORDER BY statutory_due_date IS NULL, statutory_due_date, task_title",
                  (company["id"],))
    users, dirs = _names(con, company)
    ev = {r["tid"]: r["n"] for r in D.rows(con, "SELECT t.id AS tid, COUNT(*) AS n FROM compliance_tasks t JOIN evidence e ON " + TASK_DOCS +
                                               " WHERE t.company_id = ? AND e.deleted_at IS NULL AND e.superseded_at IS NULL GROUP BY t.id", (company["id"],))}
    out = [summary_row(t, today, users, dirs, ev) for t in rows]

    def keep(r):
        if f.get("category") and r["category"] != f["category"]:
            return False
        if f.get("priority") and r["priority"] != f["priority"]:
            return False
        if f.get("financial_year") and r["financial_year"] != f["financial_year"]:
            return False
        if f.get("status"):
            st = f["status"]
            if st == "open" and r["status"] not in OPEN:
                return False
            if st not in ("open",) and r["display_status"] != st and r["status"] != st:
                return False
        if f.get("assigned") == "me" and r["assigned_user_id"] != user["id"]:
            return False
        if f.get("assignee"):                       # 'none', 'user:<id>' or 'director:<id>'
            kind, _, aid = f["assignee"].partition(":")
            if kind == "none" and (r["assigned_user_id"] or r["assigned_director_id"]):
                return False
            if kind == "user" and r["assigned_user_id"] != aid:
                return False
            if kind == "director" and r["assigned_director_id"] != aid:
                return False
            if kind not in ("none", "user", "director"):
                return False
        return True
    return [r for r in out if keep(r)]


def dashboard(con, kb, user, company, today=None, filters=None):
    today = today or dt.date.today()
    window = due_soon_days(con, user)
    rows = list_tasks(con, kb, user, company, filters, today=today)
    limit = (today + dt.timedelta(days=window)).isoformat()
    t_iso = today.isoformat()
    open_ = [r for r in rows if r["status"] in OPEN]
    auth = [r for r in open_ if r["authority"] == "authoritative"]
    overdue = [r for r in auth if r["display_status"] == "overdue"]
    due_soon = [r for r in auth if r["due_date"] and t_iso <= r["due_date"] <= limit]
    confirm = [r for r in auth if r["display_status"] == "confirm"]
    needs_input = [r for r in open_ if r["authority"] != "authoritative" or r["hold_reason"]
                   or (r["deadline_state"] == "needs_event_date" and r["type"] in ("event", "recurring"))]
    action = {r["id"]: r for r in overdue + due_soon + confirm + needs_input}
    completed = [r for r in rows if r["status"] == "completed"]
    fy_end = fy_end_for(today).isoformat()
    relevant = [r for r in rows if r["authority"] == "authoritative" and r["status"] != "not_required"
                and (r["status"] == "completed" or not r["due_date"] or r["due_date"] <= fy_end)]
    done_rel = [r for r in relevant if r["status"] == "completed"]
    rank = {"overdue": 0, "confirm": 3}
    attention = sorted(action.values(), key=lambda r: (rank.get(r["display_status"], 1 if r["due_date"] else 2),
                                                       r["due_date"] or "9999", {"high": 0, "medium": 1, "low": 2}[r["priority"]]))
    upcoming = sorted([r for r in auth if r["due_date"] and r["due_date"] >= t_iso], key=lambda r: r["due_date"])
    return {"counts": {"action_required": len(action), "due_soon": len(due_soon), "overdue": len(overdue), "completed": len(completed)},
            "due_soon_days": window,
            "progress": {"completed": len(done_rel), "relevant": len(relevant),
                         "percent": round(100 * len(done_rel) / len(relevant)) if relevant else 0,
                         "method": "Completed tasks ÷ applicable tasks for this company that are due by the end of the current "
                                   "financial year (or have no fixed date). Review items, tasks no longer required and later "
                                   "periods are not counted."},
            "attention": attention[:5], "upcoming": upcoming[:5],
            "recently_completed": sorted(completed, key=lambda r: r["completed_on"] or "", reverse=True)[:5],
            "overdue": overdue[:5], "total": len(rows)}


def instructions(kb, o, t):
    """'What you need to do' – built only from the obligation's recorded forms, documents and founder guidance."""
    fc = kb.founder_copy(o["obligation_id"])
    steps = []
    if o["required_documents"]:
        steps.append("Collect the information and documents listed below.")
    if fc["next"]:
        steps.append(fc["next"])
    if o["mca_forms"] and t["task_type"] not in ("ongoing", "precondition"):
        steps.append(f"Prepare and file {', '.join(o['mca_forms'])} on the MCA portal, yourself or through your CA/CS. "
                     "This platform does not file anything with the government.")
        steps.append("Upload the filing acknowledgement (challan / SRN) here as proof.")
    elif t["task_type"] in ("ongoing",):
        steps.append("Keep this in place all the time. Note here how and where it is maintained.")
    if t["task_type"] != "review":
        steps.append("Mark the task as completed when it is done.")
    return steps


def task_detail(con, kb, user, company, task_id, today=None):
    today = today or dt.date.today()
    t = _task(con, company["id"], task_id)
    o = kb.by_id[t["legal_obligation_id"]]
    users, dirs = _names(con, company)
    fc = kb.founder_copy(o["obligation_id"])
    st = D.row(con, "SELECT * FROM company_obligations WHERE assessment_id = ? AND legal_obligation_id = ?",
               (t["applicability_assessment_id"], t["legal_obligation_id"])) if t["applicability_assessment_id"] else None
    ev = D.rows(con, "SELECT e.*, u.name AS uploader FROM compliance_tasks t JOIN evidence e ON " + TASK_DOCS +
                     " LEFT JOIN users u ON u.id = e.uploaded_by WHERE t.id = ? ORDER BY e.uploaded_at DESC", (t["id"],))
    notes = D.rows(con, "SELECT n.id, n.note, n.created_at, u.name AS author FROM task_notes n LEFT JOIN users u ON u.id = n.user_id "
                        "WHERE n.task_id = ? ORDER BY n.created_at DESC", (t["id"],))
    hist = task_history(con, company, t["id"])
    dj = D.jload(t["deadline_json"]) or {}
    steps = dj.get("steps", [])
    cats = D.jload(t["evidence_categories"]) or []
    active_ev = [e for e in ev if not e["deleted_at"] and not e["superseded_at"]]
    missing = [] if t["evidence_policy"] != "required" or any(e["document_category"] in cats for e in active_ev) else \
        [EVIDENCE_LABEL[c] for c in cats]
    pen = [kb.penalties[p] for p in o["penalty_ids"] if p in kb.penalties]
    role = AC.role_for(con, user, company)
    return {"task": summary_row(t, today, users, dirs, {t["id"]: len(active_ev)}),
            "description": fc["why"], "obligation_name": o["obligation_name"], "plain_summary": o["plain_summary"],
            "responsible_person": o["responsible_person"], "required_documents": o["required_documents"],
            "instructions": instructions(kb, o, t), "consequence": o["consequence"],
            "deadline": {"state": t["deadline_state"], "due_date": t["statutory_due_date"], "has_unverified_step": dj.get("has_unverified_step"),
                         "steps": [{k: s.get(k) for k in ("rule_id", "version", "anchor", "anchor_label", "trigger_date", "due_date",
                                                           "engine_status", "basis", "display_text", "verification_status",
                                                           "explanation", "warning", "relaxations", "user_enterable", "note")} for s in steps],
                         "enterable_anchors": sorted({s["anchor"] for s in steps if s.get("user_enterable")}),
                         "anchors": D.jload(t["anchors_json"]) or {}},
            "legal": {"act": o["act"], "sections": o["sections"],
                      "rules": [f"{kb.rules[r]['rules_name']}, rule {kb.rules[r]['rule_no']} ({kb.rules[r]['title']})" if r in kb.rules else r
                                for r in o["rules"]],
                      "forms": o["mca_forms"],
                      "deadline_text": o["deadline"], "applicability": o["applicability"], "trigger_condition": o["trigger_condition"],
                      "threshold": o["threshold"], "legal_review_status": o["legal_review_status"], "research_status": o["research_status"],
                      "sources": [{"title": kb.sources[s]["title"], "url": kb.sources[s]["url"]} for s in o["source_ids"] if s in kb.sources],
                      "penalties": [{"section": p["section_ref"], "summary": p["text"], "quantum_status": p["quantum_status"]} for p in pen],
                      "applicability_status": t["applicability_status"],
                      "applicability_reason": st["applicability_reason"] if st else None,
                      "missing_information": D.jload(st["missing_information"]) if st else None,
                      "good_practice": o["good_practice_notes"]},
            "evidence": [{"id": e["id"], "file_name": e["file_name"], "file_type": e["file_type"], "file_size": e["file_size"],
                          "category": e["document_category"], "category_label": EVIDENCE_LABEL.get(e["document_category"], e["document_category"]),
                          "description": e["description"], "uploaded_at": e["uploaded_at"], "uploader": e["uploader"],
                          "verification_status": e["verification_status"], "is_sample": bool(e["is_sample"]),
                          "deleted_at": e["deleted_at"], "replaces_id": e["replaces_id"], "superseded_at": e["superseded_at"],
                          "version": e["version_no"], "title": e["title"]} for e in ev],
            "evidence_requirement": {"policy": t["evidence_policy"], "categories": [{"value": c, "label": EVIDENCE_LABEL[c]} for c in cats],
                                     "missing": missing},
            "notes": notes, "history": hist, "filing_reference": t["filing_reference"],
            "completion": {"completed_on": t["completed_on"], "source": t["completion_source"], "simulated": bool(t["is_simulated"]),
                           "verification_status": t["verification_status"], "verified_at": t["verified_at"],
                           "verified_by": users.get(t["verified_by"])},
            "permissions": {"role": role, "can_update": AC.can_update_task(con, user, company, t),
                            "can_manage": AC.can(con, user, company, "task.manage"), "can_note": AC.can(con, user, company, "task.note"),
                            "can_verify": AC.can(con, user, company, "evidence.verify"),
                            "can_upload": AC.can_upload_evidence(con, user, company, t),
                            "can_assign": AC.can(con, user, company, "compliance.assign")},
            "assignees": assignees(con, company)}


def assignees(con, company):
    us = [{"kind": "user", "id": m["id"], "name": m["name"], "role": m["role_label"]} for m in AC.company_members(con, company)
          if {"compliance.update", "compliance.update_assigned"} & AC.company_perms(con, m["id"], company)]
    ds = [{"kind": "director", "id": d["id"], "name": d["full_name"], "role": "Director (no account)"} for d in
          D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ? AND status = 'active'", (company["id"],))]
    return us + ds


ACTION_LABEL = {"task.generated": "Task created", "deadline.assigned": "Deadline set", "deadline.changed": "Deadline changed",
                "task.assigned": "Assigned", "task.status": "Status changed", "task.completed": "Completed", "task.reopened": "Reopened",
                "evidence.uploaded": "Document uploaded", "evidence.deleted": "Document deleted", "evidence.replaced": "Document replaced",
                "evidence.verified": "Document reviewed", "note.added": "Note added", "applicability.changed": "Applicability changed",
                "trigger_date.set": "Event date recorded", "evidence_policy.changed": "Evidence rule changed",
                "task.verified": "Professionally verified"}


APPLICABILITY_LABEL = {"APPLICABLE": "Applicable", "NOT_APPLICABLE": "Not applicable", "CONDITIONAL": "Conditional",
                       "INFORMATION_REQUIRED": "Information required", "PROFESSIONAL_REVIEW_REQUIRED": "Professional review required"}
DEADLINE_STATE_LABEL = {"computed": "Date set", "no_fixed_date": "No fixed date", "needs_event_date": "Waiting for an event date",
                        "review_required": "Date to be confirmed", "not_applicable": "Not applicable"}
EVIDENCE_POLICY_LABEL = {"required": "Evidence required", "optional": "Evidence optional"}


def _plain(v):
    """History values and reasons as founders read them: labels instead of internal codes. The stored history is unchanged."""
    if not isinstance(v, str):
        return v
    for m in (STATUS_LABEL, APPLICABILITY_LABEL, DEADLINE_STATE_LABEL, EVIDENCE_POLICY_LABEL):
        if v in m:
            return m[v]
    v = re.sub(r"\bRule [A-Z][A-Z0-9-]* version (\d+)", r"Worked out from the legal rule (version \1)", v)
    v = re.sub(r" \(knowledge base [0-9a-f]+\)", "", v)
    return v


def _hist_rows(con, company, where, args):
    users, dirs = _names(con, company)
    rows = D.rows(con, f"SELECT h.*, u.name AS user_name, t.task_title, t.period_label FROM compliance_history h LEFT JOIN users u ON u.id = h.user_id "
                       f"LEFT JOIN compliance_tasks t ON t.id = h.task_id WHERE {where} ORDER BY h.at DESC, h.rowid DESC", args)
    out = []
    for h in rows:
        prev, new = h["previous_value"], h["new_value"]
        if h["action"] == "task.assigned":
            prev, new = users.get(prev) or dirs.get(prev) or prev, users.get(new) or dirs.get(new) or new
        elif h["action"] == "task.generated":
            prev, new = None, None            # the stored value is the internal period key
        else:
            prev, new = _plain(prev), _plain(new)
        out.append({"id": h["id"], "at": h["at"], "action": h["action"], "action_label": ACTION_LABEL.get(h["action"], h["action"]),
                    "user": h["user_name"] or ("System" if not h["user_id"] else "A former member"), "previous": prev, "new": new,
                    "reason": _plain(h["reason"]), "task_id": h["task_id"], "task_title": h["task_title"], "period_label": h["period_label"]})
    return out


def task_history(con, company, task_id):
    return _hist_rows(con, company, "h.task_id = ?", (task_id,))


def company_history(con, company, limit=300, action=None):
    where, args = "h.company_id = ?", [company["id"]]
    if action:
        where += " AND h.action LIKE ?"
        args.append(action + "%")
    return _hist_rows(con, company, where, tuple(args))[:limit]


# ---------------------------------------------------------------- task actions
def _write(con, t, upd):
    upd["updated_at"] = D.now()
    con.execute(f"UPDATE compliance_tasks SET {', '.join(k + ' = ?' for k in upd)} WHERE id = ?", (*upd.values(), t["id"]))


def set_status(con, kb, user, company, task_id, status, reason=None, ip=None):
    e = {}
    status = S.clean_enum(status, "status", e, list(MANUAL_STATUSES), required=True)
    reason = S.clean_text(reason, "reason", e, max_len=500, multiline=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require_task_update(con, user, company, t)
        if t["status"] == "completed":
            raise S.ValidationError({"status": "This task is completed. Reopen it first (and say why)."})
        if t["status"] == "not_required":
            raise S.ValidationError({"status": "This task is no longer required because the company's situation changed."})
        if t["status"] == status:
            return task_detail(con, kb, user, company, task_id)
        _write(con, t, {"status": status})
        history(con, company["id"], t["id"], user["id"], "task.status", t["status"], status, reason)
        D.audit(con, user["id"], company["id"], "task.status", "task", t["id"], {"from": t["status"], "to": status}, ip)
        from . import notify as N
        N.task_event(con, company, t, user, "task_status", f"Status changed to {STATUS_LABEL[status]}")
    return task_detail(con, kb, user, company, task_id)


def complete(con, kb, user, company, task_id, data, ip=None):
    e = {}
    on = S.clean_date(data.get("completed_on"), "completed_on", e, required=True, not_after=dt.date.today())
    ref = S.clean_text(data.get("filing_reference"), "filing_reference", e, max_len=60)
    note = S.clean_text(data.get("note"), "note", e, max_len=1000, multiline=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require_task_update(con, user, company, t)
        if t["authority"] != "authoritative":
            raise S.ValidationError({"status": "This is a review item. It closes by itself once the information is provided or a "
                                               "professional has confirmed the position in your answers."})
        if t["status"] in ("completed", "not_required"):
            raise S.ValidationError({"status": "This task is already closed."})
        cats = D.jload(t["evidence_categories"]) or []
        if t["evidence_policy"] == "required":
            have = {r["document_category"] for r in D.rows(con, "SELECT e.document_category FROM compliance_tasks t JOIN evidence e ON " + TASK_DOCS +
                                                               " WHERE t.id = ? AND e.deleted_at IS NULL AND e.superseded_at IS NULL", (t["id"],))}
            if not have & set(cats):
                raise S.ValidationError({"evidence": "Upload one of these before completing: " + "; ".join(EVIDENCE_LABEL[c] for c in cats) + "."})
        _write(con, t, {"status": "completed", "completed_on": on, "completed_at": D.now(), "completed_by": user["id"],
                        "completion_source": "user", "verification_status": "self_reported", "filing_reference": ref, "is_simulated": 0})
        history(con, company["id"], t["id"], user["id"], "task.completed", t["status"], on,
                "Reported as completed by the user (not verified by the platform)", {"filing_reference": ref})
        if note:
            con.execute("INSERT INTO task_notes(id, company_id, task_id, user_id, note, created_at) VALUES (?,?,?,?,?,?)",
                        (D.new_id(), company["id"], t["id"], user["id"], note, D.now()))
        ts = D.now()
        con.execute("INSERT INTO compliance_records(id, company_id, legal_obligation_id, cycle_key, completed_on, source, notes, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(company_id, legal_obligation_id, cycle_key) DO UPDATE SET completed_on = excluded.completed_on, "
                    "source = 'user', updated_at = excluded.updated_at",
                    (D.new_id(), company["id"], t["legal_obligation_id"], t["period_key"][:20], on, "user", "Completed task", user["id"], ts, ts))
        D.audit(con, user["id"], company["id"], "task.completed", "task", t["id"], {"on": on}, ip)
        from . import notify as N
        N.task_event(con, company, t, user, "task_completed", f"Completed on {on}")
        sync(con, kb, company["id"], user["id"], reason=f"Recalculated after '{t['task_title']}' was completed")
    return task_detail(con, kb, user, company, task_id)


def reopen(con, kb, user, company, task_id, reason, ip=None):
    e = {}
    reason = S.clean_text(reason, "reason", e, required=True, max_len=500, multiline=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require_task_update(con, user, company, t)
        if t["status"] != "completed":
            raise S.ValidationError({"status": "Only completed tasks can be reopened."})
        _write(con, t, {"status": "in_progress", "completed_on": None, "completed_at": None, "completed_by": None, "completion_source": None,
                        "verification_status": "self_reported", "verified_by": None, "verified_at": None, "is_simulated": 0})
        history(con, company["id"], t["id"], user["id"], "task.reopened", "completed", "in_progress", reason,
                {"was_completed_on": t["completed_on"], "source": t["completion_source"], "filing_reference": t["filing_reference"]})
        con.execute("DELETE FROM compliance_records WHERE company_id = ? AND legal_obligation_id = ? AND cycle_key = ?",
                    (company["id"], t["legal_obligation_id"], t["period_key"][:20]))
        D.audit(con, user["id"], company["id"], "task.reopened", "task", t["id"], {"reason": reason}, ip)
        sync(con, kb, company["id"], user["id"], reason=f"Recalculated after '{t['task_title']}' was reopened")
    return task_detail(con, kb, user, company, task_id)


def assign(con, kb, user, company, task_id, data, ip=None):
    kind, aid = data.get("kind"), data.get("id")
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require(con, user, company, "compliance.assign")
        new_u = new_d = None
        if kind == "user":
            if not isinstance(aid, str) or not any(m["id"] == aid for m in assignees(con, company) if m["kind"] == "user"):
                raise S.ValidationError({"assignee": "Choose someone who has access to this company and can work on tasks."})
            new_u = aid
        elif kind == "director":
            if not D.row(con, "SELECT 1 FROM company_directors WHERE id = ? AND company_id = ? AND status = 'active'", (aid, company["id"])):
                raise S.ValidationError({"assignee": "Choose a current director of this company."})
            new_d = aid
        elif kind not in (None, "", "none"):
            raise S.ValidationError({"assignee": "Unknown assignee."})
        prev = t["assigned_user_id"] or t["assigned_director_id"]
        if prev == (new_u or new_d):
            return task_detail(con, kb, user, company, task_id)
        _write(con, t, {"assigned_user_id": new_u, "assigned_director_id": new_d})
        history(con, company["id"], t["id"], user["id"], "task.assigned", prev, new_u or new_d, data.get("reason"))
        D.audit(con, user["id"], company["id"], "task.assigned", "task", t["id"], {"to": new_u or new_d}, ip)
        if new_u and new_u != user["id"]:
            from . import notify as N
            N.assigned(con, company, t, user, new_u)
    return task_detail(con, kb, user, company, task_id)


def add_note(con, kb, user, company, task_id, text, ip=None):
    e = {}
    text = S.clean_text(text, "note", e, required=True, max_len=2000, multiline=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require(con, user, company, "task.note")
        nid = D.new_id()
        con.execute("INSERT INTO task_notes(id, company_id, task_id, user_id, note, created_at) VALUES (?,?,?,?,?,?)",
                    (nid, company["id"], t["id"], user["id"], text, D.now()))
        history(con, company["id"], t["id"], user["id"], "note.added", None, None, text[:200])
    return task_detail(con, kb, user, company, task_id)


def set_event_date(con, kb, user, company, task_id, anchor, date, ip=None):
    e = {}
    date = S.clean_date(date, "date", e, not_after=dt.date.today() + dt.timedelta(days=366))
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require_task_update(con, user, company, t)
        if t["status"] not in OPEN:
            raise S.ValidationError({"date": "Reopen the task before changing its dates."})
        steps = (D.jload(t["deadline_json"]) or {}).get("steps", [])
        allowed = {s["anchor"] for s in steps if s.get("user_enterable")}
        if anchor not in allowed:
            raise S.ValidationError({"anchor": "This date does not apply to this task."})
        a = D.jload(t["anchors_json"]) or {}
        prev = a.get(anchor)
        if date:
            a[anchor] = date
        else:
            a.pop(anchor, None)
        _write(con, t, {"anchors_json": D.jdump(a) if a else None, "trigger_date": date or t["trigger_date"]})
        history(con, company["id"], t["id"], user["id"], "trigger_date.set", prev, date, ANCHOR_LABELS.get(anchor, anchor))
        sync(con, kb, company["id"], user["id"], reason=f"Recalculated from {ANCHOR_LABELS.get(anchor, anchor)}")
    return task_detail(con, kb, user, company, task_id)


def set_evidence_policy(con, kb, user, company, task_id, policy, ip=None):
    e = {}
    policy = S.clean_enum(policy, "policy", e, ["required", "optional"], required=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require(con, user, company, "task.manage")
        if policy == "required" and not D.jload(t["evidence_categories"]):
            _write(con, t, {"evidence_categories": D.jdump(["other"])})
        if t["evidence_policy"] != policy:
            _write(con, t, {"evidence_policy": policy})
            history(con, company["id"], t["id"], user["id"], "evidence_policy.changed", t["evidence_policy"], policy)
    return task_detail(con, kb, user, company, task_id)


def verify(con, kb, user, company, task_id, ip=None):
    with D.transaction(con):
        t = _task(con, company["id"], task_id)
        AC.require(con, user, company, "evidence.verify")
        if t["status"] != "completed":
            raise S.ValidationError({"status": "Only completed tasks can be verified."})
        _write(con, t, {"verification_status": "professionally_verified", "verified_by": user["id"], "verified_at": D.now()})
        history(con, company["id"], t["id"], user["id"], "task.verified", "self_reported", "professionally_verified",
                "Recorded as professionally verified by a workspace member")
        D.audit(con, user["id"], company["id"], "task.verified", "task", t["id"], None, ip)
    return task_detail(con, kb, user, company, task_id)
