# Phase 3 – Test report and acceptance criteria

Run on 14 December 2026 (Python 3.14 locally; the server test run on Python 3.12 is recorded in the deployment notes).

| Suite | Result |
|---|---|
| Phase 1 engine tests (`tests/test_engine.py`) | 36 passed |
| Phase 1 build and QA (`src/build.py`) | passed |
| Phase 2 tests (`tests/phase2`) | 59 passed |
| Phase 3 tests (`tests/phase3`: test_tasks 28, test_notifications 11, test_api3 10) | 49 passed |
| Browser: Phase 2 account flow (`run_account_test.sh`) | all passed |
| Browser: Phase 3 (`run_phase3_test.sh`, 58 checks) | all passed |
| Browser: Phase 1 static sample data (`run_sample_data_test.sh`) | all passed |

## Spec test mapping (Part 16)

| Spec area | Tests |
|---|---|
| Generation 1–8 | `test_1_applicable_obligation_generates_task_with_engine_deadline` … `test_8_event_task_only_after_the_event`, `test_5b_unverified_deadline_rule_blocks_the_date` |
| Deadlines 1–8 | `test_incorporation_based`, `test_first_financial_year_and_month_end_clamp`, `test_boundary_incorporation_on_1_january`, `test_fixed_annual_and_after_agm_chain`, `test_event_date_entered_by_user`, `test_recurring_board_meetings_standard_company`, `test_small_company_exemption_uses_half_years`, `test_unverified_kyc_rule_never_dated`, `test_reassessment_after_profile_change_and_frozen_completed_dates`, `test_legal_rule_change_recalculates_open_tasks_and_records_it` |
| Management | status changes, overdue computation, assignment, evidence requirement, optional policy, reopen, not-applicable closure, information-required hold, dashboard counts |
| Notifications | the 11 tests in `test_notifications.py`, covering dedupe, tightest threshold, overdue once, preferences, email delivery and skip, retries, read isolation, jobs without a browser, new financial year, and the lease |
| Security | `test_other_user_cannot_see_or_touch_anything`, `test_upload_validation_and_download`, `test_sniffing`, `test_roles_and_permissions`, `test_admin_job_routes_hidden_from_founders`; in the browser: unknown task id refused, admin API refused, fake PDF rejected |
| Regression | the Phase 1 and Phase 2 suites, plus both earlier browser tests |

## Acceptance criteria (Part 18)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Applicable obligations generate tasks | Met | Generation 1; browser dashboard |
| 2 | Duplicates prevented | Met | UNIQUE key; Generation 6 |
| 3 | Every task references its obligation | Met | `legal_obligation_id` and `applicability_assessment_id`; legal details are read from the knowledge base |
| 4 | Deadlines come from verified rules | Met | Phase 1 `DeadlineEngine`; deadline tests |
| 5 | Unverified deadlines blocked | Met | Generation 5 and 5b; `test_unverified_kyc_rule_never_dated` |
| 6 | Founders see all company tasks | Met | My Compliance; browser checks |
| 7 | Assignment | Met | `test_assignment_and_history`; browser assign |
| 8 | Status updates | Met | `test_status_changes_are_recorded`; browser update from the dashboard |
| 9 | Completed tasks keep their history | Met | Frozen dates; reopen keeps history; not-applicable keeps completed tasks |
| 10 | Correct dashboard statistics | Met | `test_dashboard_counts_and_progress_method` |
| 11 | Monthly and yearly calendars | Met | `test_calendar_and_exports`; browser month, year and list views plus exports |
| 12 | Recurring compliance | Met | Generation 7; board-meeting tests; next financial year created by the job |
| 13 | Event-based compliance | Met | Generation 8; `test_event_date_entered_by_user` |
| 14 | Documents uploaded and linked | Met | Upload tests; browser upload, preview and My Documents |
| 15 | Evidence restricted to authorised users | Met | Cross-organisation 404; files outside the web root; no public URLs; audit log |
| 16 | In-app notifications | Met | Notification tests; browser notification centre |
| 17 | Reminders independent of the browser | Met | Worker thread and `run-jobs`; `test_jobs_run_without_a_browser_and_are_idempotent` |
| 18 | Email where configured | Met (needs SMTP) | `test_email_channel_delivery_and_unconfigured_skip`. No SMTP is configured on the server yet. |
| 19 | Compliance history | Met | Compliance History page; history tests |
| 20 | Multi-company isolation | Met | `test_other_user_cannot_see_or_touch_anything` |
| 21 | Sample data | Met | `test_sample_data_is_simulated_and_marked`; removal deletes files; browser checks |
| 22 | Phase 1 and 2 intact | Met | Regression suites and browser tests |
| 23 | Automated tests pass | Met | Tables above |

## What completion means

A task marked complete is recorded as **reported by the user** (`verification_status = self_reported`). The platform does not file anything with the MCA and never generates or implies a filing confirmation. Professional verification is a separate action that is recorded separately.

The sample data:
- labels its completions "Simulated";
- uses sample documents headed "SAMPLE DOCUMENT – FICTIONAL … not an MCA filing";
- includes no fake acknowledgements.
