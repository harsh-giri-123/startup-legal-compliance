# Phase 2 – Known limitations

## Legal content and interpretation
1. **No professional sign-off yet.** All 65 Phase 1 entries are still *Pending* professional review. Phase 2 reports applicability faithfully from those rules, but the rules themselves are research, not approved advice. The report says so.
2. **Assumptions pending review.** These are shown in the product and need a Company Secretary to confirm them:
   * nil prior-year figures for companies in their first financial year (the Phase 1 `FRESH` convention);
   * the event window ("current financial year, or planned within three months");
   * the reading of `public_borrowings` as bank borrowings + deposits at the last year end.
3. **One Person Companies are not evaluated.** Only 3 of 65 Phase 1 trees model OPC differences, so OPC is shown in onboarding as "Not available yet" and the server refuses it. Evaluating an OPC with Private Limited rules would be wrong.
4. **Unverified thresholds.** TH-IFC-TO, TH-IFC-BORR, TH-RES-DIR and TH-STARTUP-CN remain Needs-Verification in Phase 1. No current tree compares against them. The rules they concern already return their own review outcome.
5. **Phase 1 tree quirk.** OB-POST-003 compares the incorporation date before checking incorporation. Phase 2 maps the not-yet-incorporated case to *Conditional* and documents this (see `05_rule_evaluation_methodology.md`); the tree itself is unchanged.
6. **Size of unknown-event search.** A rule whose unknown events exceed 8 would be reported as *Information required* without exploring combinations. No current rule comes close.

## Product scope
7. **Deadlines are computed in the browser.** In account mode, applicability comes only from the server. Due dates for applicable items are still computed by the Phase 1 deadline port in `site/app.js`, which existing JS/Python parity tests cover. A server-side deadline API is a candidate for Phase 3.
8. **No document uploads.** Phase 2 stores no user files. "Secure document handling" covers the generated report: it is built on the server from escaped data, served only to the company's members as an attachment, `Cache-Control: no-store`. Meetings and company documents remain Phase 1 demo features and are hidden in account mode.
9. **Progress questions** (first board meeting, first auditor, commencement, first AGM) record completion with today's date, because the actual date is not asked. Founders can correct it by marking the item done with the right date.
10. **Sample companies.** Alpha's net worth, net profit and reserves were not given in the specification, so they are left blank and three of Alpha's requirements show *Information required*. Nothing was invented to make them look complete.

## Platform and security
11. **SQLite runtime.** This suits a single server. The DDL is written to be portable to PostgreSQL, but it has not been run on PostgreSQL. A move needs the steps in `08_deployment_and_migration.md`.
12. **Rate limits are per process and in memory.** They reset on restart and are not shared between processes. Account lockout is stored in the database.
13. **No email verification, password reset or MFA.** There is no reset command yet. These should be added before public launch.
14. **One member per organisation.** The schema supports several members per organisation, but there is no invitation UI yet.
15. **Administrators can read every company** for support and debugging (Part 9). Every such read is written to the audit log.
16. **Dates use the server process's local date.** The host machine is on Europe/Berlin time, so the deployment starts the server with `TZ=Asia/Kolkata`; otherwise "today" could be a day off around midnight IST.
