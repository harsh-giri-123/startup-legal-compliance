"""Phase 4 governance rules and mappings (server side only; the browser never decides any of this).

1. QUORUM_RULES / NOTICE_RULES – statutory meeting rules with their source, version and review status. They are not
   in the Phase 1 knowledge base, so they live here, each traceable to the Companies Act, 2013 (KB source SRC-001).
   Research status: Verified-Statute (read from the Act). Legal review by a Company Secretary: Pending.
   A company's Articles may require a higher quorum: until the company confirms what its Articles say, quorum is
   reported as "Manual review required" (with the statutory minimum shown as information).

2. Record -> event-code mappings. Effective corporate records (allotments, transfers, approved resolutions) produce the
   same event codes the Phase 2 questionnaire produces, so the unchanged Phase 1 decision trees decide applicability.
   This is product configuration (which kind of record is which event), not a legal rule.
"""
from __future__ import annotations

import datetime as dt
import math

from . import db as D

SOURCE = "SRC-001"   # Companies Act, 2013 (as amended)

QUORUM_RULES = {
    "board": {"id": "GR-QUORUM-BOARD", "version": 1, "section": "174(1)",
              "text": "Quorum for a Board meeting is one-third of the total strength of the Board or two directors, whichever "
                      "is higher. Directors participating by video conferencing are counted.",
              "research_status": "Verified-Statute", "legal_review_status": "Pending", "source_id": SOURCE,
              "notes": ["Total strength excludes vacant positions (s.174(1) explanation).",
                        "If interested directors exceed two-thirds of the total strength, the remaining directors (at least two) "
                        "form the quorum (s.174(3)). Private companies have an exemption allowing an interested director to "
                        "participate after disclosure. Agenda items marked as involving interested directors need manual review."]},
    "member": {"id": "GR-QUORUM-MEMBERS-PVT", "version": 1, "section": "103(1)(b)",
               "text": "For a private company, two members personally present are the quorum for a general meeting, unless the "
                       "Articles provide for a larger number.",
               "research_status": "Verified-Statute", "legal_review_status": "Pending", "source_id": SOURCE,
               "notes": ["Proxies are not counted as members personally present.",
                         "Attendance by video conference at general meetings depends on MCA circulars in force on the meeting "
                         "date; it is not evaluated automatically."]},
}

NOTICE_RULES = {
    "board": {"id": "GR-NOTICE-BOARD", "version": 1, "section": "173(3)", "days": 7, "clear_days": False,
              "text": "A Board meeting is called by giving not less than seven days' notice in writing to every director "
                      "(shorter notice is possible for urgent business, with the conditions in s.173(3)).",
              "research_status": "Verified-Statute", "legal_review_status": "Pending", "source_id": SOURCE},
    "agm": {"id": "GR-NOTICE-GM", "version": 1, "section": "101(1)", "days": 21, "clear_days": True,
            "text": "A general meeting is called by giving not less than 21 clear days' notice (shorter notice needs the consent "
                    "set out in s.101(1)).",
            "research_status": "Verified-Statute", "legal_review_status": "Pending", "source_id": SOURCE},
}
NOTICE_RULES["egm"] = NOTICE_RULES["agm"]

MEETING_TYPES = {"board": "Board meeting", "agm": "Annual general meeting", "egm": "Extraordinary general meeting"}

# ---------------------------------------------------------------- resolution subjects
# events: event codes the Phase 1 decision trees already use. types: which resolution types make sense.
RESOLUTION_SUBJECTS = {
    "general": {"label": "General business (no filing expected)", "events": [], "types": ["board", "circular", "ordinary"]},
    "bank_account": {"label": "Open or operate a bank account", "events": [], "types": ["board", "circular"]},
    "director_appointment": {"label": "Appoint a director", "events": [], "types": ["board", "circular", "ordinary"],
                             "note": "The appointment itself is recorded under Directors; that is what creates the DIR-12 task."},
    "share_allotment": {"label": "Allot shares", "events": [], "types": ["board", "circular", "special"],
                        "note": "The allotment itself is recorded under Shareholders; that is what creates the PAS-3 / share "
                                "certificate tasks."},
    "share_transfer": {"label": "Approve a share transfer", "events": [], "types": ["board", "circular"]},
    "auditor_appointment": {"label": "Appoint an auditor", "events": [], "types": ["board", "ordinary"],
                            "anchor": "auditor_appointment_meeting_date"},
    "auditor_casual_vacancy": {"label": "Fill a casual vacancy in the auditor's office", "events": ["AUDITOR_VACANCY_OTHER"],
                               "types": ["board", "ordinary"], "anchor": "auditor_appointment_meeting_date"},
    "increase_authorised_capital": {"label": "Increase authorised share capital", "events": ["AUTHORISED_CAPITAL_INCREASE"],
                                    "types": ["ordinary", "special"]},
    "alter_articles": {"label": "Alter the Articles of Association", "events": ["AOA_ALTERATION", "SPECIAL_RESOLUTION"], "types": ["special"]},
    "change_name": {"label": "Change the company's name", "events": ["NAME_CHANGE", "SPECIAL_RESOLUTION"], "types": ["special"]},
    "board_179_3": {"label": "A Board power listed in s.179(3) (for example borrowing, investing, approving accounts)",
                    "events": ["BOARD_RESOLUTION_179_3"], "types": ["board"]},
    "related_party": {"label": "Contract with a related party", "events": ["RELATED_PARTY_CONTRACT"], "types": ["board", "ordinary"]},
    "other_special": {"label": "Other special resolution", "events": ["SPECIAL_RESOLUTION"], "types": ["special"]},
}
RESOLUTION_TYPES = {"board": "Board resolution (at a meeting)", "circular": "Board resolution by circulation",
                    "ordinary": "Ordinary resolution (shareholders)", "special": "Special resolution (shareholders)"}

# ---------------------------------------------------------------- shares
ISSUE_METHODS = {"subscriber": "Subscribers to the Memorandum (at incorporation)", "private_placement": "Private placement / preferential issue",
                 "rights": "Rights issue to existing shareholders", "esop": "Employee stock options (ESOP)", "bonus": "Bonus issue",
                 "other": "Other"}
ISSUE_METHOD_EVENTS = {"private_placement": ["ALLOTMENT_PRIVATE_PLACEMENT"], "rights": ["ALLOTMENT_RIGHTS"],
                       "esop": ["ESOP_SCHEME_OR_EXERCISE"], "subscriber": [], "bonus": [], "other": []}
NOT_MODELLED = {"bonus": "Bonus issues are not covered by the legal rules in this system yet. Ask your Company Secretary which "
                         "filings apply.",
                "other": "This kind of allotment is not covered by the legal rules in this system. Ask your Company Secretary which "
                         "filings apply."}

# ---------------------------------------------------------------- directors
DIN_STATUS = {"verified": "Verified", "pending_verification": "Pending verification", "kyc_required": "KYC required",
              "review_required": "Review required"}
DIRECTOR_CATEGORIES = {"promoter": "Promoter / founder", "professional": "Professional", "independent": "Independent",
                       "nominee": "Nominee", "other": "Other"}
EXECUTIVE = {"executive": "Executive", "non_executive": "Non-executive"}


# ---------------------------------------------------------------- records -> events / task specs
def _fy_start(d: dt.date) -> dt.date:
    return dt.date(d.year if d.month >= 4 else d.year - 1, 4, 1)


def _records(con, company_id):
    """Effective allotments and transfers, and approved/executed resolutions, with the event codes and dates they carry."""
    out = []
    # the legal date of an allotment or transfer is the date it took effect (share ledger v2: effective_date)
    for t in D.rows(con, "SELECT *, COALESCE(effective_date, transaction_date) AS legal_date FROM share_transactions WHERE company_id = ? "
                         "AND status = 'effective' AND transaction_type IN ('allotment','transfer') ORDER BY legal_date", (company_id,)):
        t["transaction_date"] = t["legal_date"]
        if t["transaction_type"] == "allotment":
            codes = ISSUE_METHOD_EVENTS.get(t["issue_method"] or "other", [])
            res = D.row(con, "SELECT approval_date FROM resolutions WHERE id = ?", (t["resolution_id"],)) if t["resolution_id"] else None
            anchors = {"allotment_date": t["transaction_date"]}
            if t["application_money_received_on"]:
                anchors["application_money_receipt_date"] = t["application_money_received_on"]
            if res and res["approval_date"]:
                anchors["resolution_date"] = res["approval_date"]
            out.append({"kind": "allotment", "id": t["id"], "date": t["transaction_date"], "codes": codes, "anchors": anchors,
                        "key": f"alt-{t['id'][:12]}", "label": f"Allotment on {t['transaction_date']}"})
        else:
            anchors = {}
            if t["instrument_executed_on"]:
                anchors["transfer_instrument_execution_date"] = t["instrument_executed_on"]
            if t["instrument_received_on"]:
                anchors["transfer_instrument_receipt_date"] = t["instrument_received_on"]
            out.append({"kind": "transfer", "id": t["id"], "date": t["transaction_date"], "codes": ["SHARE_TRANSFER"], "anchors": anchors,
                        "key": f"trf-{t['id'][:12]}", "label": f"Share transfer on {t['transaction_date']}"})
    for r in D.rows(con, "SELECT r.*, m.meeting_date FROM resolutions r LEFT JOIN meetings m ON m.id = r.meeting_id "
                         "WHERE r.company_id = ? AND r.status IN ('approved','executed') AND r.approval_date IS NOT NULL", (company_id,)):
        subj = RESOLUTION_SUBJECTS.get(r["subject"], {})
        codes = list(subj.get("events", []))
        if r["resolution_type"] == "special" and "SPECIAL_RESOLUTION" not in codes:
            codes.append("SPECIAL_RESOLUTION")
        anchors = {"resolution_date": r["approval_date"]}
        if subj.get("anchor"):
            anchors[subj["anchor"]] = r["meeting_date"] or r["approval_date"]
        out.append({"kind": "resolution", "id": r["id"], "date": r["approval_date"], "codes": codes, "anchors": anchors,
                    "key": f"res-{r['id'][:12]}", "label": f"{r['title'][:60]} ({r['approval_date']})"})
    return out


def record_events(con, company_id, as_of: dt.date):
    """Event codes for the applicability engine: records dated in the current financial year (as the questionnaire asks)."""
    fs = _fy_start(as_of).isoformat()
    return [{"code": c, "date": r["date"], "source": f"records:{r['kind']} {r['date']}"}
            for r in _records(con, company_id) if fs <= r["date"] <= as_of.isoformat() for c in r["codes"]]


def record_task_specs(con, company_id, obligation_events, window_start: dt.date, as_of: dt.date):
    """Per-record task specs for an event obligation: one task per recorded allotment / transfer / resolution whose event
    codes the obligation's decision tree uses. Dates come from the record."""
    out = []
    for r in _records(con, company_id):
        if window_start.isoformat() <= r["date"] <= as_of.isoformat() and set(r["codes"]) & set(obligation_events):
            out.append(r)
    return out


# ---------------------------------------------------------------- quorum and notice
def quorum(meeting, attendees, active_directors, gov, agenda):
    """Returns {"status": met|not_met|manual_review|not_recorded, "required", "present", "rule", "reasons"}."""
    mtype = "board" if meeting["meeting_type"] == "board" else "member"
    rule = QUORUM_RULES[mtype]
    reasons, info = [], {"rule": {k: rule[k] for k in ("id", "version", "section", "text", "research_status", "legal_review_status")}}
    if mtype == "board":
        strength = len(active_directors)
        statutory = max(2, math.ceil(strength / 3)) if strength else 2
        present = [a for a in attendees if a["participant_type"] == "director" and a["attendance_status"] == "present"]
        art = (gov or {}).get("articles_board_quorum")
        art_min = (gov or {}).get("articles_board_quorum_min")
        if any(a.get("interested_directors") for a in agenda):
            reasons.append("An agenda item involves interested directors, which changes how the quorum is counted (s.174(3)).")
    else:
        statutory = 2
        present = [a for a in attendees if a["participant_type"] == "member" and a["attendance_status"] == "present"]
        art = (gov or {}).get("articles_member_quorum")
        art_min = (gov or {}).get("articles_member_quorum_min")
        if meeting["mode"] != "physical" or any(a["attendance_mode"] == "video" for a in present):
            reasons.append("Members attending by video conference: whether they count depends on MCA circulars in force on the "
                           "meeting date.")
        present = [a for a in present if a["attendance_mode"] != "video"]
    required = statutory
    if art == "higher" and art_min:
        required = max(statutory, art_min)
    elif art != "statutory":
        reasons.append("Confirm in Settings → Governance whether your Articles of Association set a higher quorum.")
    info.update(statutory_minimum=statutory, required=required, present=len(present))
    if not any(a["attendance_status"] != "not_recorded" for a in attendees):
        return {**info, "status": "not_recorded", "reasons": ["Record attendance to check the quorum."]}
    if reasons:
        return {**info, "status": "manual_review", "reasons": reasons}
    return {**info, "status": "met" if len(present) >= required else "not_met", "reasons": []}


def notice_check(meeting):
    """Information only: was the notice sent at least the statutory number of days before? Never blocks anything."""
    rule = NOTICE_RULES[meeting["meeting_type"]]
    base = {"rule": {k: rule[k] for k in ("id", "version", "section", "text", "days", "research_status", "legal_review_status")}}
    if meeting["notice_status"] != "sent" or not meeting["notice_sent_on"]:
        return {**base, "status": "not_sent"}
    gap = (dt.date.fromisoformat(meeting["meeting_date"]) - dt.date.fromisoformat(meeting["notice_sent_on"])).days
    if rule["clear_days"]:
        gap -= 1   # clear days exclude the day of sending and the day of the meeting
    return {**base, "status": "ok" if gap >= rule["days"] else "short", "days_given": gap}
