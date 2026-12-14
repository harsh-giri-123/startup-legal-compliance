# Phase 4 – Test report and acceptance criteria

Run on 14 December 2026 (Python 3.14 locally). The server run on Python 3.12 is recorded in `07_deployment_and_migration.md`.

| Suite | Result |
|---|---|
| Phase 1 engine tests | 36 passed |
| Phase 1 build and QA | passed |
| Phase 2 tests | 59 passed |
| Phase 3 tests | 49 passed |
| Phase 4 tests (`tests/phase4`: test_governance 25, test_documents_api 11, test_integration 12) | 48 passed |
| Browser: Phase 4 (`run_phase4_test.sh`, 80 checks) | all passed |
| Browser: Phase 3 (`run_phase3_test.sh`, updated for the Phase 4 navigation) | all passed |
| Browser: account flow (`run_account_test.sh`, people step updated to the resignation workflow) | all passed |
| Browser: Phase 1 static sample data | all passed |

## Spec test mapping (Part 12)

| Area | Tests |
|---|---|
| Directors | `test_existing_directors_are_reused`, `test_add_director_records_event_and_tasks`, `test_update_director_details`, `test_proposed_appointment_does_not_change_the_board`, `test_resignation_preserves_history`, `test_future_resignation_waits`, `test_din_verified_needs_evidence`, `test_kyc_task_shown_from_compliance_rules` |
| Shareholders | `test_opening_balance_and_percentages`, `test_add_shareholder_without_shares`, `test_allotment_proposed_then_effective`, `test_transfer_and_balance_validation`, `test_balance_checked_over_time`, `test_ownership_history`, `test_multiple_share_classes`, `test_no_direct_edits_once_ledger_exists`, `test_inconsistent_records_rejected`, `test_correction_requires_reason_and_is_audited`, `test_legacy_register_must_be_confirmed_first` |
| Meetings | `test_schedule_agenda_attendance`, `test_quorum_rules`, `test_member_quorum_counts_only_present_members`, `test_notice_check_is_information_only`, `test_decisions_minutes_and_signed_copy`, `test_resolutions` |
| Documents | `test_upload_link_search_download`, `test_versions_are_kept`, `test_file_validation`, `test_generate_docx_and_pdf`, `test_required_fields_are_never_omitted`, `test_every_template_generates_from_sample_records`, `test_template_review_status`, `test_approval_flow`, `test_read_only_role`, `test_other_organisation_cannot_see_anything`, `test_records_of_one_company_cannot_be_used_in_another` |
| Integration 1–7 | `test_1_director_appointment_triggers_compliance_evaluation`, `test_2_resignation_updates_the_register`, `test_3_4_allotment_updates_ownership_and_triggers_reassessment`, `test_5_meeting_resolution_generates_tasks`, `test_6_documents_are_associated_with_records`, `test_7_all_activities_appear_in_the_audit_history`; also `test_events_are_not_processed_twice`, `test_failed_action_rolls_back_everything` |
| Migration, sample data, isolation | `test_existing_evidence_is_preserved` (a Phase 3 database upgraded twice, rows and versions kept, and an unrelated dangling row does not block the upgrade), `test_nexora_governance_sample`, `test_remove_and_reload`, `test_companies_are_isolated` |
| Regression | the Phase 1–3 suites and the three earlier browser tests |

## Acceptance criteria (Part 14)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Existing director information reused | Met | Same `company_directors` rows; `test_existing_directors_are_reused` |
| 2 | Directors added and managed | Met | Directors tests; browser add / edit / view |
| 3 | Appointment and resignation history | Met | `director_events`; never deleted; `test_resignation_preserves_history` |
| 4 | DIN/KYC tracking | Met | Statuses; "Verified" needs a linked document; KYC dates only from the verified Phase 3 rule (none while OB-ANN-008's rule is unverified) |
| 5 | Shareholders managed | Met | Holder add / edit; ledger |
| 6 | Ownership percentages correct | Met | Calculated from the ledger; `test_opening_balance_and_percentages`, sample 50/35/15 |
| 7 | Allotments update ownership | Met | Integration 3 |
| 8 | Transfers update ownership | Met | `test_transfer_and_balance_validation` |
| 9 | Historical ownership preserved | Met | Snapshots, "as of" view; `test_ownership_history` |
| 10 | Multiple share classes | Met | `test_multiple_share_classes` |
| 11 | Board meetings scheduled | Met | Meetings tests; browser |
| 12 | Agendas | Met | Add / edit / reorder / delete |
| 13 | Attendees | Met | Attendance with mode; invitees |
| 14 | Quorum evaluated | Met, within limits | Statutory rules (s.174(1), s.103(1)(b)) once the company confirms its Articles; otherwise "Manual review required" |
| 15 | Decisions recorded | Met | Agenda outcomes |
| 16 | Resolutions | Met | Full lifecycle; `test_resolutions` |
| 17 | Draft minutes | Met | "DRAFT – SUBJECT TO REVIEW"; versions |
| 18 | Signed minutes uploaded | Met | Only after approval |
| 19 | Documents stored and searched | Met | Repository tests |
| 20 | Generated using approved templates | **Mechanism met; human approval pending** | All 11 templates generate. The approval workflow is tested (`test_approval_flow`). **No template has yet been approved by a qualified Company Secretary or lawyer**, so every live template is "Under legal review" and its output is watermarked "DRAFT – NOT LEGALLY REVIEWED". This criterion is fully met only after that human review is recorded. |
| 21 | Versions maintained | Met | `test_versions_are_kept`; minutes versions |
| 22 | Events integrate with Phase 3 | Met | Corporate event service; tasks per record |
| 23 | Changes trigger reassessment | Met | Integration 1, 3/4 |
| 24 | Tasks generated | Met | Integration 1, 4, 5 |
| 25 | Audit history | Met | Integration 7 |
| 26 | Multi-company isolation | Met | API and service isolation tests |
| 27 | Sample data | Met | Sample tests; browser sample test |
| 28 | All automated tests pass | Met | Tables above |
| 29 | Previous phases functional | Met | Regression suites |

## Legal content honesty

- **Quorum and notice rules** are read from the Companies Act, 2013. Their research status is "Verified-Statute" and their legal review is "Pending".
- **Event-code mappings** are product configuration.
- **Filings.** The platform never files, never generates an MCA acknowledgement, and never marks a filing done. "Filed" on a director event is the user's statement, with a reference they enter.

## Share ledger and cap table (2026-12-14)

`tests/phase4/test_cap_table.py` (26 tests) covers the 18 mandatory tests of the share ledger spec, plus migration, permissions, reports and the API. The mapping and results are in `08_share_ledger.md` section 8. All Python suites (Phases 1 to 4) and all four browser suites pass.
