# Phase 3 – Deployment and migration

## Migration

- Run automatically when the server starts: `db.migrate()` applies `db/phase3_schema.sql` (schema version 2).
- It adds `organisation_members.access_role`: owners become administrators and other members become contributors.
- It needs no downtime and can be run more than once.
- The first sync creates tasks for every company. It happens on the first job run, or when someone opens a company and its assessment runs.

To create tasks straight away:

```bash
python3 -m server run-jobs --db ~/law-data/legalops.db
```

## Running

```bash
TZ=Asia/Kolkata LOT_SECURE_COOKIES=1 python3 -m server --db ~/law-data/legalops.db --port 4180
# options: --no-worker, --job-interval 900; email: LOT_SMTP_HOST, LOT_SMTP_PORT, LOT_SMTP_USER, LOT_SMTP_PASSWORD, LOT_SMTP_FROM, LOT_SMTP_TLS, LOT_APP_URL
```

- `TZ` decides what "today" is for due dates and reminders.
- Evidence files are stored in `<db dir>/evidence/`. Include that folder in backups.

## Tests

```bash
tests/phase2/run_all.sh                  # Phase 1 engine + build QA + Phase 2 + Phase 3 suites
tests/browser/run_account_test.sh        # Phase 2 account flow (headless Chromium)
tests/browser/run_phase3_test.sh         # Phase 3 dashboard, tasks, evidence, calendar, history, notifications
tests/browser/run_sample_data_test.sh    # Phase 1 static mode sample data
```

## Rollback

- Stop the server and restore the previous code.
- The Phase 3 tables are additive. The Phase 2 code ignores them, and `access_role` has a default.
