"""CorporateEventRegistry: the supported corporate event types and who responds to them.

One definition per event type. Adding an event type means adding a definition here (and, if a subscriber needs
event-specific behaviour, a branch in that subscriber's handler); the service and the processor do not change.

Labels of the types that existed before schema v7 are unchanged (they appear in assessment trigger reasons and history).

Fields of a definition (see docs/events/02_event_registry.md):
  label, description    shown to people
  category              directors | shareholders | share_capital | meetings | resolutions | company | auditors
  source_module         the module that owns the record and creates the event
  record_type           the source record (corporate_events.related_record_type) and the table that holds it
  confirmation          True: the event can wait in "pending confirmation" until the source module makes the change
                        effective (proposed appointment, resignation with a future date). Confirmation always goes
                        through the source module, never around it.
  legal                 True: the event carries legal effectiveness (effective / not effective). False: not applicable
                        (a meeting being held, a resolution being passed are facts, not legal effectiveness of a change).
  subscribers           which subscribers process it once published (server/event_handlers.py). Events whose source module
                        already writes its own company-history entry (meeting scheduled/cancelled, resolution steps) do not
                        use the history subscriber, so nothing is recorded twice
  templates             document templates the Documents subscriber recommends: (template id, record slot)
  notify                whether authorised users get an in-app notification
  reversal              how a published event is undone:
                          source_correction  only through the source module's correction workflow (share ledger reversal)
                          source_cancel      cancelled through the source module (meeting cancellation)
                          not_supported      not undone; a later event records the opposite change (e.g. a resignation)
  priority              low | medium | high | critical (sorting and attention lists)
  active                False: defined for the future, refused if created
"""
from __future__ import annotations

SUBSCRIBERS = {
    "compliance": "Compliance engine",
    "documents": "Document module",
    "notifications": "Notifications",
    "governance": "Meetings & resolutions",
    "history": "Company history",
}
SUBSCRIBER_DESC = {
    "compliance": "Re-checks applicability (Phase 2 engine) and reconciles compliance tasks (Phase 3). Links the tasks this event triggered.",
    "documents": "Makes the relevant document templates available for this record. Nothing is generated automatically.",
    "notifications": "Tells the people who can see this company what happened (in-app; e-mail where they turned it on).",
    "governance": "Links the meeting and resolution that approved the change, and the resolutions passed at a meeting.",
    "history": "Adds the event to the company's compliance history.",
}
ORDER = ["governance", "compliance", "documents", "notifications", "history"]   # processing order within one event

CATEGORIES = {"directors": "Directors", "shareholders": "Shareholders", "share_capital": "Share capital",
              "meetings": "Meetings", "resolutions": "Resolutions", "company": "Company", "auditors": "Auditors"}
SOURCE_MODULES = {"directors": "Directors", "share_ledger": "Share transaction ledger", "meetings": "Meetings",
                  "resolutions": "Resolutions", "company": "Company profile"}
RECORD_TABLE = {"director_event": "director_events", "share_transaction": "share_transactions", "meeting": "meetings",
                "resolution": "resolutions", "shareholder": "company_shareholders", "director": "company_directors"}

STATUSES = {
    "draft": "Draft", "pending_confirmation": "Awaiting confirmation", "confirmed": "Confirmed", "published": "Published",
    "processing": "Processing", "partially_processed": "Partially processed", "processed": "Processed", "failed": "Failed",
    "cancelled": "Cancelled", "reversed": "Reversed",
}
LEGAL = {"effective": "Legally effective", "not_effective": "Not yet effective", "pending_review": "Pending review",
         "not_applicable": "Not applicable"}
PROCESSING = {"pending": "Waiting", "processing": "In progress", "completed": "Completed", "failed": "Failed", "not_required": "Not required"}
REVERSAL = {"source_correction": "Corrected only through the source module (e.g. a share ledger reversal)",
            "source_cancel": "Cancelled through the source module",
            "not_supported": "Not reversed; a later event records the opposite change"}

ALL = ["compliance", "documents", "notifications", "governance", "history"]


def _d(label, category, source_module, record_type, subscribers, *, description="", confirmation=False, legal=False, templates=(),
       notify=False, reversal="not_supported", reversal_note=None, priority="medium", active=True, legacy=False, code=None):
    return {"label": label, "description": description, "category": category, "source_module": source_module, "record_type": record_type,
            "confirmation": confirmation, "legal": legal, "subscribers": list(subscribers), "templates": [list(t) for t in templates],
            "notify": notify, "reversal": reversal, "reversal_note": reversal_note, "priority": priority, "active": active,
            "legacy": legacy, "code": code}


EVENTS = {
    # ---------------------------------------------------------------- directors
    "director_appointed": _d(
        "Director appointed", "directors", "directors", "director_event", ALL, code="DIRECTOR_APPOINTMENT_EFFECTIVE",
        description="A director's appointment. Waits for confirmation while proposed; processed once the appointment is effective.",
        confirmation=True, legal=True, templates=[("TPL-DIR-APPT", "director_change")], notify=True, priority="high",
        reversal_note="An effective appointment is not undone. Record the director's cessation (resignation) instead."),
    "director_resigned": _d(
        "Director resigned", "directors", "directors", "director_event", ALL, code="DIRECTOR_RESIGNATION_EFFECTIVE",
        description="A director leaving the board. A resignation received with a future date waits for confirmation.",
        confirmation=True, legal=True, templates=[("TPL-DIR-RESIGN-ACK", "director_change")], notify=True, priority="high",
        reversal_note="An effective resignation is not undone. Appoint the person again if they return."),
    "director_filing_recorded": _d(
        "Director filing recorded", "directors", "directors", "director_event", ["history"], code="DIRECTOR_FILING_REPORTED",
        description="The company reported that it filed the change with the MCA (not verified with the MCA)."),
    # kept so that events recorded before schema v7 still display; new proposals use director_appointed (pending)
    "director_appointment_proposed": _d("Director appointment proposed", "directors", "directors", "director_event", [],
                                        active=False, legacy=True),
    "director_appointment_approved": _d("Director appointment approved", "directors", "directors", "director_event", [],
                                        active=False, legacy=True),
    # ---------------------------------------------------------------- shareholders and share capital
    "shareholder_added": _d(
        "New shareholder added", "shareholders", "share_ledger", "shareholder", ["history"], code="SHAREHOLDER_ADDED",
        description="A person or entity added to the shareholder master. Holding nothing until a transaction takes effect."),
    "opening_balance_recorded": _d(
        "Opening shareholding recorded", "share_capital", "share_ledger", "share_transaction",
        ["compliance", "documents", "notifications", "history"], code="INITIAL_SHARE_ALLOTMENT_EFFECTIVE", legal=True,
        description="The shareholding the ledger starts from (subscribers to the memorandum or existing records).",
        templates=[("TPL-SHARE-CERT", "transaction")], notify=True, reversal="source_correction"),
    "shares_allotted": _d(
        "Shares allotted", "share_capital", "share_ledger", "share_transaction", ALL, code="SHARE_ALLOTMENT_EFFECTIVE", legal=True,
        description="New shares allotted. Created only when the ledger transaction is legally effective.",
        templates=[("TPL-ALLOTMENT", "transaction"), ("TPL-SHARE-CERT", "transaction")], notify=True, priority="high",
        reversal="source_correction"),
    "shares_transferred": _d(
        "Shares transferred", "share_capital", "share_ledger", "share_transaction", ALL, code="SHARE_TRANSFER_EFFECTIVE", legal=True,
        description="Shares moving from one holder to another. Created only when the transfer is legally effective.",
        templates=[("TPL-TRANSFER", "transaction"), ("TPL-SHARE-CERT", "transaction")], notify=True, priority="high",
        reversal="source_correction"),
    "shareholding_corrected": _d(
        "Shareholding corrected", "share_capital", "share_ledger", "share_transaction",
        ["compliance", "notifications", "history"], code="SHAREHOLDING_CORRECTED", legal=True, notify=True,
        reversal="source_correction"),
    "shares_reversed": _d(
        "Share transaction reversed", "share_capital", "share_ledger", "share_transaction",
        ["compliance", "notifications", "history"], code="SHARE_TRANSACTION_REVERSED", legal=True, notify=True, priority="high",
        description="A reversal entry in the ledger. The original transaction's event is marked reversed and linked to this one."),
    # ---------------------------------------------------------------- meetings
    "meeting_scheduled": _d(
        "Meeting scheduled", "meetings", "meetings", "meeting", ["documents"], code="MEETING_SCHEDULED",
        description="A board or general meeting was scheduled. No compliance task comes from scheduling alone.",
        templates=[("TPL-BOARD-NOTICE", "meeting"), ("TPL-AGENDA", "meeting")], reversal="source_cancel", priority="low"),
    "meeting_held": _d(
        "Meeting held", "meetings", "meetings", "meeting", ALL, code="MEETING_COMPLETED",
        description="The meeting was held. Resolutions passed at it are linked; minutes become available to prepare.",
        templates=[("TPL-MINUTES", "meeting")], notify=True),
    "meeting_cancelled": _d(
        "Meeting cancelled", "meetings", "meetings", "meeting", ["notifications"], code="MEETING_CANCELLED",
        description="A scheduled meeting was cancelled. The scheduling event is marked cancelled and linked.", notify=True,
        priority="low"),
    "minutes_finalised": _d(
        "Minutes approved", "meetings", "meetings", "meeting", ["history"], code="MINUTES_APPROVED"),
    # ---------------------------------------------------------------- resolutions
    "resolution_proposed": _d(
        "Resolution proposed", "resolutions", "resolutions", "resolution", [], code="RESOLUTION_PROPOSED", priority="low",
        description="A draft resolution was submitted for approval."),
    "resolution_approved": _d(
        "Resolution approved", "resolutions", "resolutions", "resolution", ALL, code="RESOLUTION_APPROVED",
        description="A resolution was passed. Approval is not execution, and not proof of any filing.",
        templates=[("TPL-BOARD-RES", "resolution"), ("TPL-SH-RES", "resolution")], notify=True),
    "resolution_rejected": _d(
        "Resolution rejected", "resolutions", "resolutions", "resolution", ["notifications"], code="RESOLUTION_REJECTED",
        notify=True, priority="low"),
    "resolution_withdrawn": _d(
        "Resolution withdrawn", "resolutions", "resolutions", "resolution", [], code="RESOLUTION_WITHDRAWN", priority="low"),
    "resolution_executed": _d(
        "Resolution executed", "resolutions", "resolutions", "resolution", [], code="RESOLUTION_EXECUTED",
        description="The company recorded that the approved resolution has been carried out."),
    # ---------------------------------------------------------------- defined for later (refused while inactive)
    "auditor_appointed": _d("Auditor appointment", "auditors", "company", "company", ALL, code="AUDITOR_APPOINTMENT", active=False),
    "auditor_resigned": _d("Auditor resignation", "auditors", "company", "company", ALL, code="AUDITOR_RESIGNATION", active=False),
    "registered_office_changed": _d("Registered office change", "company", "company", "company", ALL, code="REGISTERED_OFFICE_CHANGE",
                                    active=False),
    "company_name_changed": _d("Company name change", "company", "company", "company", ALL, code="COMPANY_NAME_CHANGE", active=False),
    "financial_year_changed": _d("Financial year change", "company", "company", "company", ALL, code="FINANCIAL_YEAR_CHANGE", active=False),
    "director_removed": _d("Director removal", "directors", "directors", "director_event", ALL, code="DIRECTOR_REMOVAL_EFFECTIVE",
                           confirmation=True, legal=True, active=False),
    "director_kyc_changed": _d("Director KYC status change", "directors", "directors", "director", ["history"],
                               code="DIRECTOR_KYC_STATUS_CHANGE", active=False),
    "shares_bought_back": _d("Share buyback", "share_capital", "share_ledger", "share_transaction", ALL, code="SHARE_BUYBACK_EFFECTIVE",
                             legal=True, reversal="source_correction", active=False),
    "shares_cancelled": _d("Share cancellation", "share_capital", "share_ledger", "share_transaction", ALL,
                           code="SHARE_CANCELLATION_EFFECTIVE", legal=True, reversal="source_correction", active=False),
}


class ConfigError(Exception):
    pass


def get(event_type):
    return EVENTS.get(event_type)


def label(event_type):
    d = EVENTS.get(event_type)
    return d["label"] if d else event_type.replace("_", " ").capitalize()


def check():
    """Self-check (run by the tests and at start): every definition is complete and consistent."""
    for k, d in EVENTS.items():
        if d["category"] not in CATEGORIES:
            raise ConfigError(f"{k}: unknown category {d['category']}")
        if d["source_module"] not in SOURCE_MODULES:
            raise ConfigError(f"{k}: unknown source module {d['source_module']}")
        if d["active"] and d["record_type"] not in RECORD_TABLE:
            raise ConfigError(f"{k}: active event with unknown record type {d['record_type']}")
        unknown = set(d["subscribers"]) - set(SUBSCRIBERS)
        if unknown:
            raise ConfigError(f"{k}: unknown subscribers {sorted(unknown)}")
        if d["templates"] and "documents" not in d["subscribers"]:
            raise ConfigError(f"{k}: templates configured without the documents subscriber")
        if d["notify"] and "notifications" not in d["subscribers"]:
            raise ConfigError(f"{k}: notify without the notifications subscriber")
        if d["reversal"] not in REVERSAL:
            raise ConfigError(f"{k}: unknown reversal behaviour {d['reversal']}")
        if d["priority"] not in ("low", "medium", "high", "critical"):
            raise ConfigError(f"{k}: unknown priority")
    return True


def seed(con):
    """Insert missing (subscriber, event type) pairs; keep an administrator's is_enabled choice. Caller holds the transaction."""
    from . import db as D
    check()
    for et, d in EVENTS.items():
        for s in d["subscribers"]:
            con.execute("INSERT INTO corporate_event_subscribers(id, subscriber_name, event_type, is_enabled, configuration_json, created_at, "
                        "updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(subscriber_name, event_type) DO NOTHING",
                        (D.new_id(), s, et, 1, None, D.now(), D.now()))


def enabled_subscribers(con, event_type):
    """Subscribers for this event type in processing order, minus those an administrator switched off."""
    d = EVENTS[event_type]
    off = {r["subscriber_name"] for r in con.execute(
        "SELECT subscriber_name FROM corporate_event_subscribers WHERE event_type = ? AND is_enabled = 0", (event_type,))}
    return [s for s in ORDER if s in d["subscribers"] and s not in off]


def public(event_type=None):
    """Definitions as the API returns them."""
    items = EVENTS.items() if event_type is None else [(event_type, EVENTS[event_type])]
    return [{"event_type": k, "code": d["code"] or k.upper(), "label": d["label"], "description": d["description"],
             "category": d["category"], "category_label": CATEGORIES[d["category"]], "source_module": d["source_module"],
             "source_module_label": SOURCE_MODULES[d["source_module"]], "record_type": d["record_type"],
             "requires_confirmation": d["confirmation"], "requires_legal_effectiveness": d["legal"],
             "subscribers": [{"name": s, "label": SUBSCRIBERS[s]} for s in ORDER if s in d["subscribers"]],
             "templates": [t[0] for t in d["templates"]], "notifies": d["notify"], "reversal": d["reversal"],
             "reversal_label": REVERSAL[d["reversal"]], "reversal_note": d["reversal_note"], "priority": d["priority"],
             "active": d["active"], "legacy": d["legacy"]} for k, d in items]


def markdown():
    """docs/events/02_event_registry.md (generated; see that file for the command)."""
    yes = lambda b: "yes" if b else "–"
    out = ["# Corporate event registry", "",
           "Generated from `server/event_registry.py`, the single definition. Do not edit by hand. Regenerate with:", "",
           "```", "python3 -c \"import sys;sys.path.insert(0,'.');from server import event_registry as ER;print(ER.markdown())\" "
           "> docs/events/02_event_registry.md", "```", "",
           "Subscribers run in this order: " + ", ".join(f"{SUBSCRIBERS[s]} (`{s}`)" for s in ORDER) + ".", ""]
    for s in ORDER:
        out.append(f"- **{SUBSCRIBERS[s]}** (`{s}`): {SUBSCRIBER_DESC[s]}")
    out += ["", "## Active event types", "",
            "| Event type | Code | Category | Source module / record | Confirmation | Legal effect | Subscribers | Templates | Reversal |",
            "|---|---|---|---|---|---|---|---|---|"]
    for k, d in EVENTS.items():
        if not d["active"]:
            continue
        out.append(f"| `{k}` – {d['label']} | {d['code'] or ''} | {CATEGORIES[d['category']]} | {SOURCE_MODULES[d['source_module']]} / "
                   f"`{d['record_type']}` | {yes(d['confirmation'])} | {yes(d['legal'])} | "
                   f"{', '.join(s for s in ORDER if s in d['subscribers']) or 'none'} | {', '.join(t[0] for t in d['templates']) or '–'} | "
                   f"{d['reversal']}{(': ' + d['reversal_note']) if d['reversal_note'] else ''} |")
    out += ["", "## Inactive (defined for later; creating one is refused)", "", "| Event type | Label | Note |", "|---|---|---|"]
    for k, d in EVENTS.items():
        if not d["active"]:
            out.append(f"| `{k}` | {d['label']} | {'legacy: rows recorded before schema v7 still display' if d['legacy'] else 'not yet raised by any module'} |")
    return "\n".join(out) + "\n"
