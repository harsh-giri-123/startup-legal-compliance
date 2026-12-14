# Local development setup

Deliverable 7. The application needs only **Python 3.12+** (the standard library; nothing to `pip install`). Choose
an identity provider:

## Option 1: no Keycloak (fastest)

The development identity provider in `tests/support/fake_idp.py` speaks the same OIDC protocol: RS256 tokens,
PKCE, refresh, logout. It has no passwords: you type any email and are signed in as that user, with a verified email.
**It is for development only and must never run in production.**

```bash
# terminal 1: identity provider on :8090 (emails starting with "platform-admin" get platform_super_admin)
python3 -m tests.support.fake_idp --port 8090
# terminal 2: the app on :4180
LOT_OIDC_ISSUER=http://127.0.0.1:8090/realms/test LOT_OIDC_CLIENT_SECRET=test-client-secret-0123456789 \
LOT_OIDC_ALLOW_HTTP=1 LOT_APP_URL=http://127.0.0.1:4180 python3 -m server --db var/dev.db
```

Open http://127.0.0.1:4180, click **Sign in**, type an email. The first time, create an organisation. To try
invitations without email, the inviter's screen shows the invitation link. Open it in a private window and sign in
with the invited address.

## Option 2: real Keycloak with Docker

```bash
cd deploy
docker compose -f docker-compose.dev.yml up --build
```

| URL | What |
|---|---|
| http://localhost:4180 | the app |
| http://localhost:8081 | Keycloak (admin console: admin / admin, development only) |
| http://localhost:8025 | Mailpit: every email Keycloak and the app send, such as verification and invitations |

The `legalops` realm is imported on first start. Register through the app, then open the verification mail in
Mailpit. To make yourself a platform admin, add your user to the `platform-admins` group in the Keycloak console and
sign in again.

## Option 3: real Keycloak without Docker

Download Keycloak 26.x and a JDK 21, copy `deploy/keycloak/legalops-realm.json` into `data/import/`, then:

```bash
KC_BOOTSTRAP_ADMIN_USERNAME=admin KC_BOOTSTRAP_ADMIN_PASSWORD=<local password> \
LEGALOPS_CLIENT_SECRET=<local secret> LEGALOPS_APP_URL=http://127.0.0.1:4180 LEGALOPS_APP_BACKCHANNEL_URL=http://127.0.0.1:4180 \
LEGALOPS_SMTP_HOST=127.0.0.1 LEGALOPS_SMTP_PORT=2525 LEGALOPS_SMTP_FROM=kc@localhost LEGALOPS_SMTP_AUTH=false LEGALOPS_SMTP_STARTTLS=false \
bin/kc.sh start-dev --http-port 8081 --import-realm
python3 tests/support/smtp_sink.py --port 2525 --dir /tmp/mail     # writes each email as a .eml file
```

Keycloak 26 sets `Secure` cookies even in dev mode. Use `localhost` or `127.0.0.1` URLs, which browsers treat as
secure.

## Tests

```bash
bash tests/phase2/run_all.sh                 # every Python suite (engine, phases 2–4, tenancy, backup)
bash tests/browser/run_auth_test.sh          # sign-in page: states, real redirects, organisation choice
bash tests/browser/run_tenancy_test.sh       # organisations UI in headless Chromium
bash tests/browser/run_account_test.sh       # also run_phase3_test.sh, run_phase4_test.sh, run_sample_data_test.sh
KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=… LEGALOPS_CLIENT_SECRET=… MAIL_DIR=/tmp/mail \
  python3 tests/keycloak/run_e2e.py          # against a real Keycloak (option 3 above)
```

The browser tests use Playwright's headless Chromium from `~/.cache/ms-playwright` (or set `CHROME=`). They start the
development identity provider and the app behind `tests/support/dev_proxy.py`, so both share one origin, as Keycloak
and the app do behind Caddy.

## Useful commands

```bash
python3 -m server migrate --db var/dev.db
python3 -m server link-user someone@example.com <keycloak-user-id> --db var/dev.db
python3 -m server backup var/backups --db var/dev.db
python3 -m server run-jobs --db var/dev.db
python3 src/build.py                          # rebuild the legal KB and stamp ?v= on scripts after editing site/*.js
```
