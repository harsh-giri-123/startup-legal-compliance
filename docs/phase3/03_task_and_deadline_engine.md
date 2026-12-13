# Phase 3 – Task generation and deadline engine

Code: `server/tasks.py` (`sync`, `plan`) and `server/deadline_service.py`. Both sit on top of the unchanged Phase 1 `src/engine/deadlines.py`.

## Flow

```
Phase 1 obligations ──> Phase 2 company_obligations (latest completed assessment)
                              │
                         tasks.sync()  ── idempotent reconciliation, one transaction
                              │
               compliance_tasks ──> deadlines (DeadlineEngine.compute) ──> evidence ──> notifications ──> compliance_history
```

`sync` runs at these points:
- after every assessment (create, reassess, refresh, questionnaire completion, compliance record change);
- from the daily background job;
- on demand, from "Check for new tasks now".

## What each applicability status produces

| Phase 2 status | Result |
|---|---|
| Applicable | Authoritative tasks, one per period (see below). |
| Not applicable / Conditional | Nothing new. Open tasks become **Not required**, with the reason recorded. Completed tasks are never touched. Director-event tasks stay open while their director record still holds. |
| Information required / Professional review required | One **review item**: no date, cannot be completed, shown as "Information needed" or "Ask a professional". Existing open tasks for that obligation are put **on hold** with the reason. |

## Periods (uniqueness key)

- **Once-only tasks:** `once`.
- **Standing duties:** `ongoing`.
- **Annual tasks:** the financial-year label (e.g. `2025-26`), or `first` for the first financial year.
- **Half-year board meetings for small companies:** `2026-H2`.
- **MSME-1:** `2026-27-H1` / `-H2`.
- **120-day board meetings:** `after-<date>` / `next`.
- **Director appointments and resignations:** `dir-<id>-appointed` / `dir-<id>-resigned`.
- **Questionnaire events:** `evt-<fy>`.
- **Review items:** `review`.

Generation never runs open-ended:
- annual tasks cover the last closed financial year and the current one (plus the first financial year if its AGM has not been held);
- the next period appears only when its financial year starts.

## Deadlines

Every date comes from `DeadlineEngine.compute(rule_id, anchors)`, using the obligation's own `deadline_rule_ids`. The browser never computes a date. Each step stores:
- the rule id and version;
- the anchor and the trigger date;
- the basis and the rule's verification status;
- a plain explanation.

| Engine result | Task |
|---|---|
| COMPUTED | `computed`; the earliest computed step is the due date |
| NEEDS_INPUT on a date the user can enter (event anchors) | `needs_event_date`; the task page asks for that date |
| REVIEW_REQUIRED (rule marked Needs-Verification, or manual review) | `review_required`: **no date is shown**, and the explanation is flagged "not yet verified" |
| CONTINUOUS / PRECONDITION | `no_fixed_date` ("Ongoing") |

### Rules

- **No weekend or holiday shift.** Dates are never moved for weekends or holidays. The engine only warns.
- **Completed dates are frozen.** A completed task keeps the deadline it had.
- **Amendments.** When the knowledge base version changes, open tasks are recalculated. The previous date, the new date, the rule version and the reason ("Legal rule update") are written to the history, and a `legal_change` notification is sent.
- **AGM chain.** AOC-4, MGT-7 and ADT-1 are counted from the actual AGM date once it is recorded, otherwise from the last permissible AGM date. The AGM itself is capped at 15 months after the previous AGM.

## Display status and priority (computed when a task is read, never stored)

- **Overdue:** open, authoritative, with a due date before today.
- **Confirm it was done:** an overdue task dated before the start of the last closed financial year. A company that joins the platform has usually done these already, so they are not shown as fresh alarms.
- **Priority:**

  | Priority | When |
  |---|---|
  | High | Overdue, or due within 30 days |
  | Medium | Due within 90 days, needs an event date, on hold, or a review item |
  | Low | Everything else |

## Completion

Completion is **self-reported**:
- The user gives a date, and optionally a filing reference and a note.
- If the evidence policy is "required", one document of an accepted category must be uploaded first.
- Defaults: MCA form filings need a filing acknowledgement or the filed form; board meetings need minutes. These defaults are product configuration in `EVIDENCE_DEFAULTS`, not legal rules, and a manager can change them per task.

**Professional verification** is a separate action and is recorded separately. Reopening a task requires a reason. It keeps the earlier completion in the history and removes the matching Phase 2 compliance record.

## Dashboard progress

Progress = completed tasks ÷ authoritative tasks for this company that are due by the end of the current financial year (or have no fixed date). Review items, Not required tasks and later periods are excluded. The same definition is shown in the app under "How we calculate this".
