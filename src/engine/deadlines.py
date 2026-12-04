"""
Deadline calculation engine.

The calculation (Deadline_Rules) is stored apart from the displayed text. A rule is chosen by
VERSION IN FORCE ON THE TRIGGER DATE (the law applicable when the event happened), not on today's date.

Counting conventions (see docs/04_deadline_calculation_spec.md):
  * "within N days of/from X": day X is excluded (General Clauses Act s.9) → due = X + N days.
  * "within N months": calendar months (GCA s.3(35)); if the target month is shorter, clamp to its last day.
  * No automatic roll-forward for holidays: MCA21 accepts filings every day, and applying GCA s.10 to
    e-filings is an unsettled point. The engine flags weekend/holiday due dates instead of moving them.
  * Relaxation circulars (e.g. GC 05/2026) never change the statutory due date; they are returned
    separately as `relaxations`.
"""
from __future__ import annotations
import calendar
import datetime as dt


def _d(v):
    return v if isinstance(v, dt.date) or v is None else dt.date.fromisoformat(v)


def add_days(d, n):
    return d + dt.timedelta(days=n)


def add_months(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def fy_end_for(d):
    """Indian financial year ends 31 March (s.2(41))."""
    return dt.date(d.year if d.month <= 3 else d.year + 1, 3, 31)


def first_fy_end(incorporation_date):
    """s.2(41) proviso: incorporated on/after 1 January → first FY ends 31 March of the FOLLOWING year."""
    inc = _d(incorporation_date)
    if inc.month <= 3:            # 1 Jan – 31 Mar
        return dt.date(inc.year + 1, 3, 31)
    return dt.date(inc.year + 1, 3, 31)  # 1 Apr – 31 Dec → 31 March next year


class DeadlineEngine:
    def __init__(self, rules, amendments=()):
        self.rules = {}
        for r in rules:
            self.rules.setdefault(r["deadline_rule_id"], []).append(r)
        self.amendments = list(amendments)

    def version(self, rule_id, trigger):
        for r in self.rules[rule_id]:
            start = _d(r["valid_from"])
            end = _d(r["valid_to"]) if r["valid_to"] else dt.date.max
            if start <= trigger <= end:
                return r
        return None

    def compute(self, rule_id, anchors: dict):
        """anchors: {'incorporation_date': '2026-06-15', 'agm_date': ..., ...}"""
        candidates = self.rules.get(rule_id)
        if not candidates:
            return {"rule_id": rule_id, "status": "ERROR", "message": "unknown rule"}
        anchor_name = candidates[0]["anchor"]
        trigger = _d(anchors.get(anchor_name)) if anchors.get(anchor_name) else None

        # special anchors derived from other facts
        if anchor_name == "first_fy_end" and trigger is None and anchors.get("incorporation_date"):
            trigger = first_fy_end(anchors["incorporation_date"])
        if anchor_name == "fy_end" and trigger is None and anchors.get("fy_end"):
            trigger = _d(anchors["fy_end"])

        if trigger is None and candidates[0]["type"] not in ("CONTINUOUS", "PRECONDITION"):
            return {"rule_id": rule_id, "status": "NEEDS_INPUT", "message": f"anchor '{anchor_name}' not supplied"}

        r = self.version(rule_id, trigger) if trigger else candidates[-1]
        if r is None:
            return {"rule_id": rule_id, "status": "NO_VERSION", "message": f"no version in force on {trigger}"}
        out = {"rule_id": rule_id, "version": r["version"], "type": r["type"], "anchor": anchor_name,
               "trigger_date": trigger.isoformat() if trigger else None, "basis": r["statutory_basis"],
               "display_text": r["display_text"], "verification_status": r["verification_status"]}

        t = r["type"]
        if t == "MANUAL_REVIEW" or r["verification_status"] == "Needs-Verification":
            out.update(status="REVIEW_REQUIRED", due_date=None,
                       message="Calculation not released until the rule is verified: " + r.get("note", ""))
            return out
        if t in ("CONTINUOUS", "PRECONDITION"):
            out.update(status="NO_FIXED_DATE", due_date=None)
            return out
        if t in ("EVENT_OFFSET", "FY_OFFSET"):
            off = r["offset"]
            due = add_days(trigger, off["days"]) if "days" in off else add_months(trigger, off["months"])
            if rule_id == "DL-AGM" and anchors.get("previous_agm_date"):
                cap = add_months(_d(anchors["previous_agm_date"]), r["secondary_cap"]["months"])
                if cap < due:
                    out["capped_by"] = "15 months from previous AGM"
                    due = cap
        elif t == "FIXED_ANNUAL":
            fy = trigger if trigger.month == 3 and trigger.day == 31 else fy_end_for(trigger)
            due = dt.date(fy.year, r["offset"]["month"], r["offset"]["day"])
        elif t == "RECURRING_GAP":
            due = add_days(trigger, r["offset"]["days"]) if r.get("offset") else None
        elif t == "HALF_YEARLY":
            if rule_id == "DL-MSME1":
                due = dt.date(trigger.year, 10, 31) if trigger.month == 9 else dt.date(trigger.year, 4, 30)
            else:
                half_end = dt.date(trigger.year, 6, 30) if trigger.month <= 6 else dt.date(trigger.year, 12, 31)
                due = half_end
        else:
            out.update(status="UNSUPPORTED", due_date=None)
            return out

        out.update(status="COMPUTED", due_date=due.isoformat() if due else None)
        if due and due.weekday() >= 5:
            out["warning"] = "Due date falls on a weekend – no automatic extension is applied (see spec §4)."
        out["relaxations"] = [
            {"amendment_id": a["amendment_id"], "title": a["title"], "instrument": a["instrument"]}
            for a in self.amendments
            if rule_id in a.get("affects", []) and a.get("temporary")
            and (not a.get("applies_to_fy") or (anchors.get("fy_label") == a["applies_to_fy"]))
        ]
        return out
