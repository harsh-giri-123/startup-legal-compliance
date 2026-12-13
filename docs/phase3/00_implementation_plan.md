# Phase 3 – Technical implementation plan

Written before any Phase 3 code was changed, after inspecting the Phase 1 knowledge base, the Phase 2 server and the
site. It records what exists, what Phase 3 reuses, and the decisions that shape the build.

## 1. What exists (inspection results)

| Area | Where | What Phase 3 reuses |
|---|---|---|
| Legal obligations (65: 56 in scope, 9 out of scope with referral) | `src/legal_data.py` → `server/kb.py` (read-only, version hash) | Obligation ids, names, forms, sections, required documents, deadline rule ids, review status. **Never copied** into task rows (only the id and a title snapshot). |
| Deadline rules (44 versions) and the deadline engine | `src/engine/deadlines.py` (`DeadlineEngine.compute`) | Used unchanged for every due date. It already refuses `Needs-Verification` and `MANUAL_REVIEW` rules and never rolls dates for weekends or holidays (spec §4). |
| Applicability | `server/assessment.py` (Phase 2) → `company_obligations` per assessment version | The **only** input deciding whether a task exists. Statuses are not recomputed in Phase 3. |
| Company data | `companies`, `company_directors`, `company_shareholders`, `company_financial_profiles` | Incorporation date, director appointment/cessation dates (event triggers with real dates). |
| Completion records | `compliance_records` (Phase 2: questionnaire answers, sample data, "mark done") | Imported into tasks as completed (with their source). Kept in sync when tasks are completed or reopened. |
| Accounts and isolation | `users`, `organisations`, `organisation_members`, `sessions`; `store.company_for()` | Every Phase 3 route resolves the company through `company_for()` first. |
| Client-side scheduler | `site/app.js` `schedule()` (AGM chain, board-meeting gaps, DPT-3, MSME half-years) | **Moved to the server** for account mode (the spec forbids frontend deadlines). The static Phase 1 mode keeps the browser scheduler because it has no backend. |
| Stack | Python 3 standard library, SQLite (WAL), static JS, no build step | Kept. No new dependencies: PDF export, ICS, CSV, e-mail (`smtplib`) and the job worker are written with the standard library. |

## 2. Decisions

1. **Task source of truth.** `compliance_tasks` holds one row per *(company, obligation, compliance period)*, enforced
   by a unique index. Generation is a reconciliation (`server/tasks.py: sync`), so running it again never duplicates.
2. **What creates a task.**
   * `APPLICABLE` → authoritative task(s), dated by the Phase 1 deadline engine.
   * `NOT_APPLICABLE` → no task. Open tasks of that obligation become **Not Required**, with the reason recorded.
   * `CONDITIONAL` → no task until the trigger is reported (the Phase 2 engine then returns `APPLICABLE`).
   * `INFORMATION_REQUIRED` / `PROFESSIONAL_REVIEW_REQUIRED` → **no authoritative task**. A *review item* is created
     instead ("Tell us …" / "Ask a professional …") with no due date. It is excluded from overdue counts and progress.
   * A deadline rule that is unverified (`Needs-Verification`, `MANUAL_REVIEW`) → the task exists (the obligation
     applies) but has **no due date**. Its deadline state is `review_required` and it is flagged for professional review.
3. **Compliance periods** (recurrence uses the obligation's own deadline rule type, never a new interval):
   * one-time rules anchored on incorporation → period `once`;
   * the AGM chain (AGM, board's report, financial statements, audit, AOC-4, MGT-7, ADT-1) → one period per financial
     year: the year just closed and the current year (plus an unheld first-year AGM that the founder reported as not
     held). AOC-4 and MGT-7 run from the actual AGM date once recorded, otherwise from the last permissible AGM date
     (s.137(1), s.92(4));
   * `FIXED_ANNUAL` (DPT-3, DIR-3 KYC) → per financial year; `HALF_YEARLY` (MSME Form I, small-company board meetings)
     → per half year; `RECURRING_GAP` (board meetings ≤120 days apart) → the next meeting after the last recorded one;
   * event rules → one task per reported event; director appointments and resignations come from director records
     (with their dates), other events from questionnaire answers (the founder enters the event date on the task);
   * `CONTINUOUS` → one ongoing task; `PRECONDITION` → an undated "before …" task.
   Older periods (before the last closed financial year) are not generated: the platform starts tracking from there.
   This is documented as a limitation.
4. **Deadline integrity.** A completed task's due date is frozen. Open tasks are recalculated on every sync. Any change
   is written to `compliance_history` with the old and new value, the rule version and the reason.
5. **Statuses.** Stored: `not_started`, `in_progress`, `waiting_for_documents`, `ready_for_review`, `completed`,
   `not_required`. **Overdue is computed** (open, authoritative, due date before today), never stored. Completion is
   recorded as *self-reported*. Professional verification is a separate field, and the platform never claims a
   government filing happened.
6. **Evidence.** Uploads are stored outside the web root (`<db dir>/evidence/<company>/<random id>`), with type checked
   by content (magic bytes, and ZIP structure for DOCX/XLSX), 10 MB limit, served only through authorised endpoints,
   never as public URLs. Evidence requirements are configurable per obligation (default) and per task (override).
7. **Roles.** Organisation membership gains an access role: *administrator* (existing owners),
   *compliance manager*, *director*, *contributor*. Administrators can add registered users to their organisation.
8. **Notifications.** A `notifications` table with a unique dedupe key per user. Channels are modular: in-app always,
   e-mail when SMTP is configured. A background worker thread (and a `run-jobs` CLI for cron) refreshes assessments
   daily, syncs tasks, sends reminders (30/15/7/3/1 days by default, configurable) and overdue notices once per due date,
   and delivers e-mail. A database lease stops two workers running jobs at once.
9. **Frontend.** A new `site/phase3.js` adds the account-mode Home dashboard, My Compliance, task pages, Compliance
   Calendar, Compliance History, My Documents, notifications and settings. It reads everything from the API. The static
   Phase 1 mode is unchanged.

## 3. Sprints as executed

1. Schema, task generation, idempotency, obligation links.
2. Task management (statuses, assignment, notes), My Compliance, task page, dashboard.
3. Deadline service, recurrence, event dates, calendar (month/year/list), CSV/ICS/PDF export.
4. Evidence, notification centre, reminders, e-mail channel, worker.
5. History and audit, sample data, security and regression tests, documentation.
