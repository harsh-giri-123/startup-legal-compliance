# Production deployment, backup and restoration

Covers deliverables 8 (production deployment guide) and 9 (backup and restoration guide).

There are two supported layouts:

- **A. Docker Compose.** Caddy, app, Keycloak and Postgres on one host.
- **B. Existing host.** The current pm2 + Caddy setup, using an existing Keycloak.

## A. Docker Compose

```text
Internet ──443──► Caddy (automatic HTTPS, HSTS)
                    ├── APP_DOMAIN  ──► app:4180        (Python server: API + static frontend; volume app_data:/data)
                    └── AUTH_DOMAIN ──► keycloak:8080   (/admin blocked publicly) ──► postgres:5432 (internal network only)
```

1. DNS: point `APP_DOMAIN` and `AUTH_DOMAIN` at the host. Open ports 80 and 443.
2. Create the secrets. This writes `deploy/secrets/*` and `deploy/.env`, mode 600, both ignored by git:
   ```bash
   deploy/scripts/init-secrets.sh
   $EDITOR deploy/.env        # domains, ACME email, SMTP for Keycloak and for the app
   ```
3. Start:
   ```bash
   cd deploy && docker compose -f docker-compose.prod.yml --env-file .env up -d --build
   ```
   Keycloak imports the `legalops` realm on first start, with the client secret from `.env`.
4. Admin console, through a tunnel only: `ssh -L 8180:127.0.0.1:8180 host`, then http://127.0.0.1:8180. Create a
   named admin user in the `master` realm, then delete the bootstrap admin. Clear `KC_BOOTSTRAP_ADMIN_PASSWORD` from
   `.env`.
5. Make yourself platform admin: register at `https://APP_DOMAIN`, verify your email, add yourself to
   `platform-admins` in the `legalops` realm, then sign in again.

**Secrets.** The client secret and session key reach the app as Docker secrets (`*_FILE` variables). Postgres reads
`POSTGRES_PASSWORD_FILE`. Keycloak's database password, bootstrap admin and SMTP password come from `.env`, because
Keycloak has no `_FILE` variants. Nothing secret is in the image or the repository.

**HTTPS.** Caddy obtains and renews certificates. The app sets `Secure` cookies (`LOT_SECURE_COOKIES=1`) and trusts
`X-Forwarded-For` only from the Docker networks (`LOT_TRUSTED_PROXIES`). Keycloak runs with
`KC_PROXY_HEADERS=xforwarded` and a fixed `KC_HOSTNAME`.

**Upgrades.** Run `git pull && docker compose … up -d --build app`. The app migrates its schema at start. Take a
backup first.

## B. Existing host (pm2 + Caddy + shared Keycloak)

This is the layout of the current server.

1. Back up the live database: `python3 -m server backup ~/law-backups --db ~/law-data/legalops.db`.
2. Create the realm in the existing Keycloak with `deploy/keycloak/setup_realm.py` (see
   [02](02_keycloak_configuration.md)):
   - `APP_URL=https://<app domain>`;
   - `BACKCHANNEL_URL=http://<address where Keycloak's container reaches the app>`.
3. Store secrets outside the repository, mode 600: for example `~/law-data/oidc_client_secret` and
   `~/law-data/session.key`. A `session.key` is created automatically next to the database when none is given.
4. Set the environment for the pm2 process (an ecosystem file outside git, or `pm2 start … --update-env`):
   ```bash
   LOT_DB=$HOME/law-data/legalops.db LOT_PORT=4180 LOT_SECURE_COOKIES=1
   LOT_APP_URL=https://<app domain>
   LOT_OIDC_ISSUER=https://<auth domain>/realms/legalops
   LOT_OIDC_CLIENT_SECRET_FILE=$HOME/law-data/oidc_client_secret
   # LOT_OIDC_INTERNAL_URL=http://127.0.0.1:<keycloak port>   optional: skip the public round trip
   ```
5. Deploy the code and restart. The first start migrates the database to v5:
   - existing users are kept and lose their passwords;
   - everyone signs in again through Keycloak.
6. Existing users register in Keycloak with the **same email** and verify it. They are linked automatically.
   Alternatively: `python3 -m server link-user EMAIL KEYCLOAK_ID`.

## Backup

| What | How | Contains secrets? |
|---|---|---|
| App database + evidence files | `python3 -m server backup DIR` uses SQLite's online backup API (safe while running), runs an integrity check and writes `MANIFEST.json` with row counts and SHA-256 sums. | Personal and business data: protect it. No passwords or tokens: sealed session tokens are in `sessions`, unreadable without the session key, and expire anyway. |
| Keycloak | `pg_dump --format=custom` of its database | Password hashes, OTP secrets, client secret: treat as highly sensitive. |
| Secrets | `deploy/secrets/*`, `deploy/.env` | Yes. Keep them in a password manager or vault, not next to the backups. |

With Compose, `deploy/scripts/backup.sh [OUT]` does all of the above and writes `SHA256SUMS`. Schedule it daily
(cron), copy the output off the host (encrypted, for example `age` or `restic`), keep 7 daily and 4 weekly copies,
and **test a restore every quarter**.

## Restore

`python3 -m server restore BACKUP_DIR --db PATH` (run with the server stopped):

1. verifies the manifest checksums and the integrity of the backup database, and refuses a damaged backup;
2. renames the current database (with `-wal` and `-shm`) and the evidence folder to `*.pre-restore-<time>`, so
   nothing is deleted;
3. copies the backup in and checks the row counts against the manifest;
4. migrates to the current schema.

With Compose: `deploy/scripts/restore.sh BACKUP_DIR [--keycloak]`. It asks you to type RESTORE, stops the app,
restores, and optionally restores Keycloak with `pg_restore --clean`. Then it starts the app again.

After a restore:

- users who signed up in Keycloak after the backup exist in Keycloak but not in the app. They are re-provisioned at
  their next sign-in, but their memberships must be re-granted;
- if Keycloak was restored and the app was not, nothing breaks. Users are matched by their Keycloak ID.

Both directions were exercised by `tests/tenancy/test_backup.py` (round trip, damaged backup refused, replaced data
kept).
