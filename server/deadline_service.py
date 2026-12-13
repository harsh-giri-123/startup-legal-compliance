"""DeadlineCalculationService: every Phase 3 due date comes from here.

It wraps the Phase 1 engine (src/engine/deadlines.py) unchanged and adds only:
  * plain-language names for anchors (the event a period runs from);
  * a calculation explanation for each step (method, trigger date, period, rule version, source);
  * a summary state for a task with several steps.

Nothing here contains a period, date or exemption of its own. Weekends and holidays never move a due date (the
engine flags weekend dates; see docs/04_deadline_calculation_spec.md §4). Unverified rules return no date.
"""
from __future__ import annotations

import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import legal_data as L  # noqa: E402
from engine.deadlines import DeadlineEngine, first_fy_end, fy_end_for, add_months  # noqa: E402,F401

# The event each deadline period runs from, in plain language (presentation only).
ANCHOR_LABELS = {
    "incorporation_date": "the date of incorporation",
    "name_approval_date": "the date the name was approved",
    "first_fy_end": "the end of the first financial year",
    "fy_end": "the end of the financial year",
    "agm_date": "the date of the AGM",
    "meeting_date": "the date of the meeting",
    "previous_board_meeting_date": "the date of the last board meeting",
    "calendar_half_year": "the half of the calendar year",
    "half_year_end": "the end of the half year",
    "allotment_date": "the date the shares were allotted",
    "application_money_receipt_date": "the date the application money was received",
    "transfer_instrument_receipt_date": "the date the transfer form was received",
    "transfer_instrument_execution_date": "the date the transfer form was signed",
    "auditor_appointment_meeting_date": "the date of the meeting that appointed the auditor",
    "auditor_resignation_date": "the date the auditor resigned",
    "vacancy_date": "the date the auditor's post fell vacant",
    "director_change_date": "the date the director joined or left",
    "resignation_date": "the date of the resignation",
    "director_detail_change_date": "the date the director's details changed",
    "offer_dispatch_date": "the date the rights offer was sent",
    "resolution_date": "the date the resolution was passed",
    "ro_change_date": "the date the registered office changed",
    "ben1_receipt_date": "the date the BEN-1 declaration was received",
    "sbo_acquisition_or_change_date": "the date someone acquired or changed significant control",
    "kmp_vacancy_date": "the date the company secretary's post fell vacant",
    "fy_end_when_ceased_small": "the end of the financial year in which the company stopped being a small company",
    "fy_start": "the start of the financial year",
    "kyc_cycle": "the KYC cycle",
}
# Anchors a founder can type on a task (dates of things that happened). Others are derived by the server.
EVENT_ANCHORS = set(ANCHOR_LABELS) - {"incorporation_date", "first_fy_end", "fy_end", "agm_date", "calendar_half_year",
                                      "half_year_end", "fy_start", "kyc_cycle"}
METHOD = {"EVENT_OFFSET": "Counted from {anchor}", "FY_OFFSET": "Counted from {anchor}",
          "FIXED_ANNUAL": "A fixed date after {anchor}", "HALF_YEARLY": "A fixed date for {anchor}",
          "RECURRING_GAP": "Counted from {anchor}", "CONTINUOUS": "An ongoing duty with no single date",
          "PRECONDITION": "Must be done before the related event", "MANUAL_REVIEW": "Not calculated until the rule is verified"}


class DeadlineService:
    def __init__(self, rules=None, amendments=None):
        self.rules_list = list(rules if rules is not None else L.DEADLINE_RULES)
        self.engine = DeadlineEngine(self.rules_list, amendments if amendments is not None else L.AMENDMENTS)
        self.by_id = {}
        for r in self.rules_list:
            self.by_id.setdefault(r["deadline_rule_id"], []).append(r)

    def anchor_of(self, rule_id):
        return self.by_id[rule_id][0]["anchor"]

    def type_of(self, rule_id):
        return self.by_id[rule_id][-1]["type"]

    def step(self, rule_id, anchors: dict, note=None) -> dict:
        """One calculation, with its explanation. anchors: {name: 'YYYY-MM-DD'} plus optional fy_label/previous_agm_date."""
        r = self.engine.compute(rule_id, {k: v for k, v in anchors.items() if v is not None})
        anchor = r.get("anchor") or self.anchor_of(rule_id)
        label = ANCHOR_LABELS.get(anchor, anchor.replace("_", " "))
        out = {"rule_id": rule_id, "version": r.get("version"), "type": r.get("type") or self.type_of(rule_id),
               "anchor": anchor, "anchor_label": label, "trigger_date": r.get("trigger_date"),
               "due_date": r.get("due_date"), "engine_status": r["status"], "basis": r.get("basis"),
               "display_text": r.get("display_text") or self.by_id[rule_id][-1]["display_text"],
               "verification_status": r.get("verification_status") or self.by_id[rule_id][-1]["verification_status"],
               "warning": r.get("warning"), "capped_by": r.get("capped_by"),
               "relaxations": r.get("relaxations") or [], "note": note,
               "user_enterable": anchor in EVENT_ANCHORS}
        out["explanation"] = self.explain(out)
        return out

    @staticmethod
    def explain(s) -> str:
        st = s["engine_status"]
        if st == "COMPUTED" and s["due_date"]:
            m = METHOD.get(s["type"], "Calculated").format(anchor=s["anchor_label"])
            txt = f"{m} ({s['trigger_date']}): {s['display_text']}. Due {s['due_date']}."
            if s.get("capped_by"):
                txt += f" Capped by the {s['capped_by']} limit."
            if s.get("warning"):
                txt += " It falls on a weekend; the law gives no automatic extension, so the date is not moved."
            return txt + f" Rule {s['rule_id']} version {s['version']} ({s['basis']}, {s['verification_status']})."
        if st == "COMPUTED":
            return f"{s['display_text']}. There is no single calendar date. Rule {s['rule_id']} ({s['basis']})."
        if st == "NEEDS_INPUT":
            return f"Needs {s['anchor_label']} before a date can be calculated: {s['display_text']}."
        if st == "REVIEW_REQUIRED":
            return (f"Not calculated: the deadline rule ({s['rule_id']}) is not yet verified, so no authoritative date is "
                    f"shown. A professional should confirm it. Rule text: {s['display_text']}.")
        if st == "NO_VERSION":
            return f"No version of rule {s['rule_id']} was in force on {s.get('trigger_date') or 'that date'}. A professional should confirm."
        if st == "NO_FIXED_DATE":
            return f"{s['display_text']}. {METHOD.get(s['type'], '')}."
        return f"Not calculated ({st})."


def summarise(steps) -> dict:
    """Task-level deadline: the earliest computed date among the task's steps."""
    computed = [s for s in steps if s["engine_status"] == "COMPUTED" and s["due_date"]]
    if computed:
        first = min(computed, key=lambda s: s["due_date"])
        return {"state": "computed", "due": first["due_date"], "rule_id": first["rule_id"], "version": first["version"]}
    if any(s["engine_status"] in ("REVIEW_REQUIRED", "NO_VERSION") for s in steps):
        r = next(s for s in steps if s["engine_status"] in ("REVIEW_REQUIRED", "NO_VERSION"))
        return {"state": "review_required", "due": None, "rule_id": r["rule_id"], "version": r["version"]}
    if any(s["engine_status"] == "NEEDS_INPUT" and s["user_enterable"] for s in steps):
        r = next(s for s in steps if s["engine_status"] == "NEEDS_INPUT" and s["user_enterable"])
        return {"state": "needs_event_date", "due": None, "rule_id": r["rule_id"], "version": None}
    r = steps[0] if steps else None
    return {"state": "no_fixed_date", "due": None, "rule_id": r["rule_id"] if r else None, "version": r["version"] if r else None}


_SERVICE = None


def service() -> DeadlineService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = DeadlineService()
    return _SERVICE


def fy_label_of_end(fe: dt.date) -> str:
    return f"{fe.year - 1}-{fe.year % 100:02d}"
