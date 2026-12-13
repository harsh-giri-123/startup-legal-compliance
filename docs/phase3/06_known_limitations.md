# Phase 3 – Known limitations

1. **Older periods are not generated.** Tasks are created for the last closed financial year and the current one only. Earlier periods are not generated and are not closed automatically.
2. **Questionnaire events.** Events reported through the questionnaire (for example a share allotment) create one event task per financial year, not one per occurrence. Each director appointment or resignation does get its own task.
3. **Email needs configuration.** Email is sent only when SMTP is configured (`LOT_SMTP_*`). Without it, notifications are in-app only, and the Settings page says so.
4. **No invitation emails.** A new team member must first register an account. An administrator then adds them by email.
5. **Professional verification is self-attested.** It is recorded against the workspace member (administrator or compliance manager) who clicks it. The platform does not check anyone's qualifications.
6. **Filing references are not checked.** They are stored exactly as entered. Nothing is checked with the MCA, and no MCA acknowledgement is ever generated.
7. **Evidence defaults are product configuration.** Which documents count as evidence per obligation is set in `EVIDENCE_DEFAULTS`, not taken from the law, and a manager can change it per task.
8. **Unverified deadline rules give no date.** Tasks whose deadline rule is marked Needs-Verification (for example director KYC) show no date until the rule is verified in the knowledge base.
9. **Holidays are not modelled.** No dates are shifted for weekends or holidays, because the knowledge base records no statutory relaxation. MCA fee-waiver circulars are not modelled either.
10. **Single-file storage.** Evidence is stored on the server's disk (`<db dir>/evidence`, mode 0600) and is not encrypted at rest. Back it up together with the database.
11. **Navigation changes.** The navigation follows the Phase 3 structure. Applicability assessment, Templates and the Legal library are reached from My Compliance, My Documents, the task legal details and the dashboard footer, rather than from top-level menu items. Old links (`#obligations`, `#deadlines`, `#completed`, `#documents`) redirect.
12. **Static mode has no Phase 3 features.** Static deployments (the artifact) keep the Phase 1 local mode. Phase 3 needs the server.
