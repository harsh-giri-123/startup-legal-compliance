# Phase 4 – Corporate event service

> **Superseded by schema v7.** Corporate events now go through the central engine described in
> [docs/events/README.md](../events/README.md). Events are still recorded in the caller's transaction. The follow-up work
> (reassessment and tasks, documents, notifications, history) now runs per subscriber after the commit, with retries.
> The description below is the Phase 4 design, kept for reference. The rules on tasks for individual records still apply.

`server/corporate_events.py` → `process(con, kb, user, company, event_type, record_type, record_id, event_date, summary, payload, dedupe_key, documents, ip, sample)`

Every module calls this one function after it changes a register. It runs inside the caller's transaction (`D.transaction` is re-entrant), so a failure at any step rolls back the record change too.

1. **Dedupe.** The key `event_type:record_type:record_id` must be new. Otherwise `Duplicate` is raised.
2. **Record** the row in `corporate_events`.
3. **Reassess** (only for event types in `REASSESS`, and only once the company has a completed assessment): `assessment.run(..., "profile_update", "<label>: <summary>")`, then `tasks.sync`. The Phase 1 decision trees, thresholds and deadline rules are **not changed**. Corporate records feed them the same facts and event codes the questionnaire already produces (`governance_rules._records`).
4. **Link** any documents to the event.
5. **History and audit.** A `compliance_history` row (`corporate.<type>`) and an `audit_log` row.

| Event | Raised when | Reassesses |
|---|---|---|
| `director_appointed` / `director_resigned` | the event becomes effective | yes |
| `director_appointment_proposed` / `_approved` / `director_filing_recorded` | workflow steps | no |
| `opening_balance_recorded`, `shares_allotted`, `shares_transferred`, `shareholding_corrected` | the transaction becomes effective | yes |
| `meeting_held` | the meeting is marked held | yes |
| `resolution_approved` | a resolution is approved | yes |
| `minutes_finalised` | minutes are approved | no |
| `auditor_appointed` | reserved: nothing raises it yet (auditor appointments are recorded as a resolution) | – |

## Tasks for individual records

Each effective allotment or transfer, and each approved resolution whose subject maps to an event code, gets its own Phase 3 event task:
- `trigger_event_id` is the record id;
- `period_key` is `alt-…`, `trf-…` or `res-…`;
- the deadline is anchored on the record's date by the verified KB deadline rule.

Examples:
- a private-placement allotment gives the return-of-allotment task;
- a special resolution to change the name gives MGT-14 and INC-24 tasks (OB-EVT-011 and OB-EVT-012).

Where the KB records an exemption (for example s.179(3) board resolutions in private companies), no task is created. No task is ever marked complete automatically.

## Reversals

`shares_reversed` ("Share transaction reversed") is emitted when an administrator reverses an effective share transaction. Like the other share events, it triggers re-assessment. The original event and its tasks are kept.
