# Phase 3 – Database schema

Source: `db/phase3_schema.sql`. Applied by `server/db.py:migrate()` as schema version 2, after the Phase 2 schema (version 1). Migration is idempotent and runs at every server start.

No legal data is copied. Each task points at its obligation (`legal_obligation_id`, the Phase 1 obligation id) and at the Phase 2 assessment that produced it (`applicability_assessment_id`). Obligation names, sections, forms, penalties and sources are read from the knowledge base whenever a task is shown.

## Change to an existing table

| Table | Change |
|---|---|
| `organisation_members` | New column `access_role`: administrator, compliance_manager, director or contributor ("Other authorised user"). Existing owners become `administrator`; other members become `contributor`. |

## New tables

| Table | Purpose | Key constraints |
|---|---|---|
| `compliance_tasks` | One row per company, obligation and period. See the column notes below. | UNIQUE(company_id, legal_obligation_id, period_key) |
| `task_notes` | Free-text notes on a task. | FK task |
| `compliance_history` | Append-only log of task events: action, previous value, new value, reason, user, timestamp and detail JSON. | Never updated or deleted by the application |
| `evidence` | Uploaded files: metadata, a random storage key, size, sniffed type, category, description, uploader, verification status, `replaces_id`, `deleted_at`. | Soft delete: the row is kept and the file is removed |
| `notifications` | In-app notifications. | UNIQUE(user_id, dedupe_key) |
| `notification_deliveries` | One row per notification per external channel (email): status, attempts, last error. | |
| `notification_preferences` | Per user: reminder days, due-soon window, and on/off switches for each notification type and for email. | PK user_id |
| `company_task_state` | Per company: last sync and last job date. | |
| `job_locks` | Lease for the background worker, so only one process runs jobs at a time. | PK name |
| `job_runs` | Log of background runs. | |

### `compliance_tasks` columns

- **Identity:** `company_id`, `legal_obligation_id`, `period_key`.
- **Provenance:** `applicability_assessment_id`, `applicability_status`, `kb_version`, `deadline_rule_id`, `deadline_rule_version`.
- **What to show:** `task_title`, `task_category`, `task_type`, `authority`, `period_label`.
- **Deadline:** `statutory_due_date`, `deadline_state`, `deadline_json`, `anchors_json`.
- **Status:** `status`, `status_reason`, `hold_reason`.
- **Assignment:** `assigned_user_id` or `assigned_director_id`.
- **Evidence rules:** `evidence_policy`, `evidence_categories`.
- **Completion:** `completed_on`, `completion_source`, `filing_reference`, `verification_status`, `verified_by`, `verified_at`, `is_simulated`.

## Values

| Column | Values |
|---|---|
| `status` | not_started, in_progress, waiting_for_documents, ready_for_review, completed, not_required. "Overdue" is never stored; it is worked out when a task is read. |
| `authority` | authoritative, information_required, professional_review. Only authoritative tasks have dates and can be completed. |
| `deadline_state` | computed, no_fixed_date, needs_event_date, review_required, not_applicable |
| `completion_source` | user, questionnaire, sample |
| `verification_status` | self_reported, professionally_verified |
| `task_type` | one_time, recurring, event, ongoing, precondition, review |

Completion is always stored as reported by the user. It is never recorded as a government filing confirmation. `filing_reference` holds exactly what the user typed, and nothing checks it against the MCA.
