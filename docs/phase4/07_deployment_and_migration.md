# Phase 4 – Deployment and migration

## Migration

`db.migrate()` runs when the server starts. It is safe to run more than once.

1. It applies the Phase 2 and Phase 3 schemas (no-ops on an existing database).
2. **Evidence upgrade** (only if `evidence.root_id` is missing):
   - turns foreign keys off and opens `BEGIN IMMEDIATE`;
   - creates `evidence_v4`, copies every row and renames it;
   - checks foreign keys on `evidence` and on the tables that reference it;
   - numbers the replacement chains;
   - on any error it rolls back.
3. It applies `db/phase4_schema.sql` and adds the new director and shareholder columns.
4. It records schema version 3.

Before deploying, **back up the database and the evidence folder**, and run the migration on a copy of production:

```bash
cp ~/law-data/legalops.db ~/law-data/legalops.db.pre-phase4-$(date +%Y%m%d%H%M%S)
cp ~/law-data/legalops.db /tmp/copy.db && python3 -m server migrate --db /tmp/copy.db
```

## Running

The same as Phase 3:

```bash
TZ=Asia/Kolkata LOT_SECURE_COOKIES=1 python3 -m server --db ~/law-data/legalops.db --port 4180
```

No new dependencies or environment variables are needed.

## Tests

```bash
tests/phase2/run_all.sh                  # Phase 1 engine + build QA + Phase 2 + Phase 3 + Phase 4 suites
tests/browser/run_phase4_test.sh         # directors, shareholders, meetings, resolutions, repository, generator
tests/browser/run_phase3_test.sh
tests/browser/run_account_test.sh
tests/browser/run_sample_data_test.sh
```

## Rollback

- Stop the server.
- Restore the pre-Phase-4 database backup and the previous code.
- Restore the backup, not just the code. The Phase 3 code expects every evidence row to have a task, and documents uploaded to the repository after the upgrade have none.
