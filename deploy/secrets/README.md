# deploy/secrets/

Files here are mounted as Docker secrets by `docker-compose.prod.yml`. They are ignored by git: never commit them.

| File | Contents | Create with |
|---|---|---|
| `session_key` | Key that seals stored Keycloak tokens (≥ 32 characters). Changing it signs everyone out. | `openssl rand -base64 48 > session_key` |
| `oidc_client_secret` | Secret of the `legalops-web` client; must equal `LEGALOPS_CLIENT_SECRET` in `.env`. | `openssl rand -hex 32 > oidc_client_secret` |
| `postgres_password` | Password of Keycloak's Postgres database; must equal `KC_DB_PASSWORD` in `.env`. | `openssl rand -hex 24 > postgres_password` |

Set `chmod 600` on every file. `deploy/scripts/init-secrets.sh` creates all three and the matching `.env` lines.
