# Phase 2 – Deployment and migration

## Requirements
Python ≥ 3.12 with the standard library (`sqlite3`, `hashlib.scrypt`). No pip packages, no Node and no database server.

## Run locally
```bash
python3 -m server --db var/legalops.db --port 4180      # serves site/ and /api on http://127.0.0.1:4180
python3 -m server make-admin you@example.com --db var/legalops.db   # after registering in the UI
```
Environment variables (optional): `LOT_DB`, `LOT_HOST`, `LOT_PORT`, `LOT_SECURE_COOKIES=1`, `LOT_ACCESS_LOG=1`, `TZ`.

## Production (giri-server)
* Code is in `~/law-app` (`server/`, `src/`, `site/`, `db/`, `tests/`). The database is `~/law-data/legalops.db`, outside the code directory, so deploys never touch it.
* pm2 process `law-site` (the same name and port as the Phase 1 static process it replaces):
  ```bash
  cd ~/law-app
  TZ=Asia/Kolkata LOT_SECURE_COOKIES=1 pm2 start /usr/bin/python3 --name law-site --cwd /home/giri/law-app -- -m server --db /home/giri/law-data/legalops.db --port 4180
  pm2 save
  ```
* Caddy is unchanged: `law.quixtalia.in, law.213-199-50-59.sslip.io { reverse_proxy 127.0.0.1:4180 }`. Caddy terminates TLS and sends `X-Forwarded-For`/`-Proto`; the server trusts these only from 127.0.0.1.
* **Updating:** rsync the code directories, run the tests on the server, then `pm2 restart law-site`. The schema is created or migrated at start-up (`CREATE TABLE IF NOT EXISTS` + `schema_migrations`), and the Phase 1 obligation keys are re-synced.
* **Rollback:** the Phase 1 static site is kept in `~/law-site`. Run `pm2 delete law-site && pm2 start /usr/bin/python3 --name law-site -- -m http.server 4180 --bind 127.0.0.1 --directory /home/giri/law-site`.
* **Backup:** `sqlite3 ~/law-data/legalops.db ".backup ~/law-data/backup-$(date +%F).db"` (safe while running, WAL mode).

## Static deployments
GitHub Pages and the Claude artifact serve `site/` without a backend. `GET /api/health` fails there, so the app runs in Phase 1 local mode (browser storage, local engine), exactly as before Phase 2.

## Migrating to PostgreSQL later
`db/phase2_schema.sql` avoids SQLite-only types. To move:
1. Change `TEXT` timestamps to `timestamptz` and the JSON `TEXT` columns to `jsonb` (optional).
2. Replace partial unique indexes as needed (PostgreSQL supports them with the same syntax).
3. Swap `server/db.py` for a psycopg connection. Queries use `?` placeholders, which need converting to `%s`.
4. Copy the data table by table in foreign-key order: users → organisations → members → companies → children → assessments → responses/obligations/history/logs → compliance_records → audit_log.

## Schema versions
| Version | Date | Change |
|---|---|---|
| 1 | 2026-12-13 | Initial Phase 2 schema |
