# Corporate events engine (schema v8)

The central record of corporate events. When a source module (Directors, Share ledger, Meetings, Resolutions) makes a
change, it records one corporate event. The engine then coordinates the follow-up work in the other modules: compliance
reassessment and tasks, document templates, notifications and company history. It also keeps the full history of
that work.

It is a modular monolith with database-backed processing. It uses the same SQLite database and the same Python server, plus
one background worker thread. There is no message broker.

| | |
|---|---|
| Code | `server/event_registry.py`, `corporate_events.py`, `event_processor.py`, `event_handlers.py`, `api_events.py`, `worker.py` (`run_events`) |
| Schema | `db/events_schema.sql`; `corporate_events` in `db/phase4_schema.sql`; upgrade in `db.py` `_upgrade_events` |
| UI | `site/events.js`: Governance → Corporate Events (`#events`, `#event/<id>`), Administration → Corporate event processing (`#admin-events`) |
| Tests | `tests/events/` (`test_events.py`, `test_migration.py`, `test_events_api.py`), `tests/browser/run_events_test.sh` |
| Registry reference | [02_event_registry.md](02_event_registry.md) (generated from the code) |

## 1. Rules the design follows

1. **Source modules are the source of truth.** The engine never writes a director, shareholder, share transaction,
   meeting or resolution. Confirming, cancelling and reversing an event are done by calling the source module's own
   workflow, with that module's validation and permissions. The event changes as a consequence.
2. **The engine coordinates; it does not replace.** Applicability and deadlines stay in the Phase 2/3 engines
   (`assessment.run`, `tasks.sync`). Documents stay in the template engine: the engine recommends templates and never
   generates a document. Notifications stay in `notify.create`, so recipients' preferences and e-mail delivery apply.
3. **Legal effectiveness is explicit.** A proposed or future change is an event in `pending_confirmation` with legal status
   `not_effective`. It is not processed, and no compliance task is created for it, until the source module records the
   change as effective.
4. **Every event is traceable:** company, source module and record, who recorded and confirmed it, when, which
   subscribers processed it and with what result, and an append-only timeline.

## 2. Data model

| Table | Purpose |
|---|---|
| `corporate_events` | One row per event. `ref_no` per company (shown as EV-00001), type, category, source module, source record (`related_record_type/_id`), `event_date`, `effective_date`, `status`, `legal_effectiveness_status`, priority, summary, description, payload, `outcome_json` (merged subscriber outcomes), `dedupe_key` (idempotency; unique per company), `correction_of_id`, sample flag, created/confirmed by and at, published/processed at. |
| `corporate_event_processing` | The outbox. One row per (event, subscriber): status, attempts and max attempts, last attempt, error kind and message, `retry_after`, claim (`locked_by`, `locked_until`), result. Unique per (event, subscriber). |
| `corporate_event_history` | Append-only timeline: created, confirmed, processing started, each subscriber's result, retries, status changes, cancellation, reversal. Triggers refuse UPDATE always, and refuse DELETE unless the company or event itself is being deleted (removing sample data). |
| `corporate_event_subscribers` | Which subscriber listens to which event type, and whether it is enabled. Seeded from the registry at every start: new pairs are added, and an administrator's on/off choice is kept. |
| `corporate_event_relationships` | Records an event concerns or produced: source record, director, shareholder, approving meeting and resolution, resolutions passed at a meeting, triggered compliance tasks, recommended templates, generated documents, and the event it corrects (`corrects` / `corrected_by`, `cancels`). Unique per (event, record, relationship). |

Also changed in v8:
- `notifications` gains the type `corporate_event`.
- `notification_preferences` gains `corporate_events` (default on).
- The permissions `events.read` (every role with access) and `events.process` (tenant owner/admin; tenant-configurable) are added.

## 3. Lifecycle

```
pending_confirmation ──(source module makes it effective)──▶ published ─▶ processing ─▶ processed
        │                                                                         ├─▶ partially_processed  (some subscribers failed, no retry left)
        └──(source module withdraws it)──▶ cancelled                              └─▶ failed               (all failed)
published / processing / processed ──(a correcting event from the source module)──▶ reversed
```

- An event that needs no confirmation is published when it is created, for example an effective allotment or a meeting held.
- A pending event that the source module later makes effective is **confirmed in place**. It keeps the same id and
  reference, with no second event, and its effective date is set at that point.
- `draft` and `confirmed` exist in the schema for future workflows that confirm before publishing. No module uses them yet.
- Legal effectiveness: `effective` and `not_effective` apply to types whose registry entry has `legal: True`. Other types
  (a meeting being held, a resolution passing) are `not_applicable`. `pending_review` is reserved.

## 4. Creating an event (CorporateEventService)

`corporate_events.process(con, kb, user, company, event_type, record_type, record_id, event_date, summary, ..., stage="effective"|"pending", links=(), correction_of=None)`
is called by the source module inside its own transaction (`D.transaction` is re-entrant). It:

1. Checks the type against the registry. An unknown type raises `ValueError` (a programming error). An inactive type
   raises `Unsupported`, which is a validation error.
2. Checks that the source record exists **in this company** and has the record type the registry requires.
3. Applies idempotency on `dedupe_key`. The default key is `type:record_type:record_id`, so the same record cannot produce
   the same event twice. A second call raises `Duplicate`, unless the existing event is pending and this call makes it
   effective, in which case it confirms it.
4. Writes the event, the `source` relationship and any extra links, a `created` history row, and the audit entry
   (`corporate.<type>` on publish, `corporate_event.pending` for a pending event). Sample data is not audited, as in
   Phase 4.
5. When the event is published, writes one processing row per enabled subscriber. This is the **transactional outbox**:
   the business record, the event and its outbox rows commit together, or not at all.
6. Registers an **after-commit hook** (`D.after_commit`) that processes the event once the caller's transaction commits.
   A rollback discards the hook. The returned dictionary is filled with the outcome
   (`reassessed`, `tasks_created`, ..., `status`). Callers and API responses therefore show the result as before v8.

Other operations:
- `cancel_for_record` is called by a source module when it withdraws or cancels the record.
- `annotate_record` records a workflow step that is not an event of its own on the waiting event, for example an
  appointment approved internally, linked to its resolution.
- `act_via_source` handles the confirm, cancel and reverse requests from the event page by calling the source module.

## 5. Processing (CorporateEventProcessor) and reliability

- **Claim.** A conditional `UPDATE` takes a row only if it is `pending`, `failed` and due for retry, or `processing`
  with an expired 10-minute lease. Exactly one worker gets each row (tested with concurrent connections and threads).
- **Exactly-once effect.** A subscriber's work and its row's `completed` mark commit in **one transaction**. If the claim
  was lost meanwhile (lease expired and taken over), that transaction is rolled back. A completed subscriber is never
  run again: re-running an event, the worker pass and a manual retry all skip completed rows. The subscribers are also
  idempotent themselves: relationships are unique, notifications are deduplicated per user and event, and `tasks.sync` is
  idempotent.
- **Partial processing.** Each subscriber runs and fails independently, in registry order
  (governance → compliance → documents → notifications → history).
- **Retries.** Any exception is *temporary* and retried with back-off: 1, 5, 30, 120 and 720 minutes, 5 attempts.
  `PermanentError` is not retried. Once no automatic retry is left, the event becomes `partially_processed` or
  `failed`, and the company's administrators (`events.process`) receive one notification. An administrator can retry
  from the event page, which gives the failed rows one more attempt and is audited.
- **Inline and background.** Processing runs right after the commit in the same request, so the user sees the result.
  The worker thread (`Worker`) runs `run_events` every 60 seconds for anything left over: a crash between commit and
  processing, retries that are due, and expired claims. The CLI equivalent is `python3 -m server run-events`.
- **Failure never undoes the business record.** If, for example, the compliance subscriber fails, the director is still
  appointed. The event shows what did not finish.

## 6. Subscribers (event_handlers.py)

| Subscriber | What it does | Not required when |
|---|---|---|
| `compliance` | `assessment.run(..., "profile_update", "<label>: <summary>")` then `tasks.sync`, exactly as Phase 4 did synchronously. Links the tasks whose `trigger_event_id` is the source record (or the director). | sample data (the loader reassesses once); no completed assessment yet; company archived |
| `documents` | For each template configured for the type, checks against the template's own record slot and filter (from its current version config) that the record qualifies, then links it as `recommended_template`. Links documents already generated for the record. Documents generated later are linked by `docgen.generate`. Generates nothing. | no template applies |
| `notifications` | `notify.create(type="corporate_event")` for every member with `events.read` except the person who acted. Deduplicated per user and event; respects the user's preference and e-mail setting. | sample data; type does not notify; nobody else has access |
| `governance` | Links the director, shareholders, the approving resolution and its meeting. For a meeting held, links the resolutions passed at it, including resolutions approved after the meeting is marked held. | nothing to link |
| `history` | `tasks.history(..., "corporate.<type>", ...)`: the company's compliance history, as before v8. Not used by types whose module already writes its own history entry, so nothing is recorded twice. | – |

To add an event type, add a definition to `EVENTS` in `event_registry.py`, call `process()` from the source module, and
regenerate the registry document. To add a subscriber, add it to `SUBSCRIBERS`, `ORDER` and `HANDLERS`.
The processor does not change in either case.

## 7. Integration with the modules

| Module | Change | Events |
|---|---|---|
| Directors | `add` (existing → effective; proposed → **pending**), `resign` (future or unconfirmed → **pending**), `advance` effective (**confirms** the pending event), approve (**annotates** + links the resolution), withdraw (**cancels**), file | `director_appointed`, `director_resigned`, `director_filing_recorded` |
| Share ledger | `_make_effective` (unchanged trigger: only legally effective transactions); reversal passes `correction_of` = the original's event, which becomes `reversed`; new holders | `opening_balance_recorded`, `shares_allotted`, `shares_transferred`, `shareholding_corrected`, `shares_reversed`, `shareholder_added` |
| Meetings | create, held, cancel (the cancellation event links to and cancels the scheduling event), minutes approved | `meeting_scheduled`, `meeting_held`, `meeting_cancelled`, `minutes_finalised` |
| Resolutions | submit, approve, reject, withdraw, execute | `resolution_proposed`, `resolution_approved`, `resolution_rejected`, `resolution_withdrawn`, `resolution_executed` |
| Document generator | a generated document is linked to the events about the record it was made from | – |
| Sample data | Nexora: as before, plus a proposed independent director (pending event) | – |

The engine never calculates ownership. Holdings, percentages and balance checks stay in `shares.py`. A reversal is a ledger
reversal entry, and the event only records it.

## 8. Reversal and correction

The behaviour is defined per type in the registry (`reversal`):
- `source_correction`: share transactions. Only through the share ledger's reversal workflow (permission
  `shares.correct`). It creates a new `shares_reversed` event with `correction_of_id`, `corrects` / `corrected_by` links,
  and the original moves to `reversed` with a history row. The reversal event re-runs compliance and notifies users.
- `source_cancel`: a scheduled meeting is cancelled through the Meetings module.
- `not_supported`: for example, an effective appointment. The opposite change is recorded instead (a resignation).

A pending change that is withdrawn becomes `cancelled`. Nothing is deleted. History is never edited, only appended to.
Generated documents keep their own status.

## 9. Permissions and security

- Every company route resolves the company through `store.company_for` (404 outside the user's companies), and every
  query filters by `company_id`. Event ids from another company return 404 on all routes. This is tested directly and by
  the tenancy route sweep, which covers every `/api/companies/{id}/...` route.
- `events.read`: all company roles (owner, admin, compliance manager, legal professional, director, employee, auditor, viewer).
- `events.process` (retry): tenant owner and admin; tenant-configurable.
- Confirm, cancel and reverse need the source module's permission (`governance.manage`; `shares.correct` for reversals).
- Technical details (error messages, attempts, idempotency key, payload, history metadata) are returned only to users
  with `events.process`. Others see plain-language results.
- Platform: `GET /api/admin/events` (super admin and support) shows processing health and failures across tenants.
  `POST /api/admin/event-subscribers/{id}` (super admin only) switches a subscriber on or off for one event type.
- Audit: `corporate.<type>`, `corporate_event.pending`, `corporate_event.cancelled`, `corporate_event.retry`,
  `corporate_event.subscriber`.

## 10. API

| Method and path | |
|---|---|
| `GET /api/companies/{cid}/events?category&status&type&source&legal&priority&from&to&q&page&attention` | dashboard: counts, needs attention, upcoming meetings, filtered events (50 per page) |
| `GET /api/companies/{cid}/events/{eid}` | detail: event, definition, processing, relationships, history, available actions |
| `POST /api/companies/{cid}/events/{eid}/source/{confirm\|cancel\|reverse}` | performed by the source module; body `effective_date` or `reason` |
| `POST /api/companies/{cid}/events/{eid}/retry` | `{subscriber?}`; `events.process` |
| `GET /api/companies/{cid}/corporate-events` | unchanged (Phase 4); items now also carry `ref`, `status`, `legal` |
| `GET /api/event-types` | the registry |
| `GET /api/admin/events`, `POST /api/admin/event-subscribers/{id}` | platform monitoring and configuration |

## 11. Upgrade and deployment

- `D.migrate` (run at every start) upgrades v7 databases (and older) once. `corporate_events` is rebuilt and every row is kept and
  numbered per company in creation order. Statuses map to `processed` / `reversed`; category, source module and legal
  status come from the registry; each row gets a `migrated` history entry. `notifications` is rebuilt for the new type,
  with rows kept and foreign keys checked. The preference column and new tables are added.
- This was verified on a v6 database built by the production code (125758a) with sample data: 11 of 11 events kept
  unchanged field by field, notifications kept, `foreign_key_check` and `integrity_check` clean, and a second start is a no-op.
- The background worker now wakes every 60 seconds for the outbox. The compliance jobs keep their own interval (default 15 minutes).
- Back up the database before deploying, as for every schema change (`python3 -m server backup <dir>`).

## 12. Tests

`tests/phase2/run_all.sh` runs every suite, including the events suites. The spec's mandatory tests map as follows:

| Spec | Test |
|---|---|
| 1–6 creation | `test_events.Creation` (valid event, invalid/inactive types, another company's record, source record checks, permissions, duplicates) |
| 7–15 processing | `test_events.Processing` (dispatch by registry, independent statuses, failure, partial processing with admin alert, manual retry, no repeat of completed work) |
| 16–23 integration | `test_events.Integration` (appointment, resignation, allotment, transfer, meeting held, resolution approved, documents, notifications and preferences) |
| 24–28 reversal | `test_events.Reversal` (cancel a pending change, correct and reverse through the share ledger, history preserved, compliance re-run, meeting cancellation, pending resignation confirmed in place) |
| 29–35 security and reliability | `test_events.Reliability` (isolation, role matrix, concurrent claims across connections and threads, duplicates, rollback consistency, retry after temporary failure and max attempts, append-only history and audit); `test_events_api` (the same over HTTP) |
| 36–44 regression | all existing suites (Phases 1–4, tenancy, all browser suites) plus `test_events.Regression` smoke checks, the registry self-check and the schema version |
| Upgrade | `test_migration` |
| Scenarios A–E | `test_events.Nexora` (Nexora Technologies Private Limited: appointment through meeting, resolution, approval and confirmation; allotment through approval and effectiveness; transfer with balance validation; board meeting with resolutions; resignation received then confirmed) |
| UI | `tests/browser/run_events_test.sh` (navigation, dashboard, filters, detail, reversal and confirmation from the event page, preference) |

## 13. Known limitations

- Auditor and company-level events (registered office, name, financial year) and buyback and cancellation are defined
  but inactive: no module records those changes as records yet. Auditor appointments are still recorded as resolutions.
- `director_filing_recorded` records the company's own report of a filing. Nothing is verified with the MCA.
- Processing is in-process (request thread plus one worker thread per server). That suits the current single-process
  deployment. Several processes would also be safe, because claims are atomic.
- The tenant "Configure role permissions" screen lists `events.process` with the other configurable permissions. No
  separate screen was added.
