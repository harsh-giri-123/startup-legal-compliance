# Keycloak configuration guide

Deliverable 2. Tested with Keycloak **26.7.4**: the realm file was imported into a real Keycloak and exercised by
`tests/keycloak/run_e2e.py` (44/44 checks).

## Design

- **One realm, `legalops`, for all tenants.** Organisations are application data, not realms or Keycloak groups.
  Per-tenant realms are not used.
- Realm roles hold only **platform** roles: `platform_super_admin` and `platform_support`. The eight organisation
  roles (owner … viewer) are stored per organisation in the application database, because the same person can hold
  different roles in different organisations and companies.
- The application is a **BFF** (backend for frontend). The server is a confidential client and runs Authorization
  Code + PKCE (S256). Tokens never reach browser JavaScript: the browser gets an HttpOnly session cookie.

## Realm file

[deploy/keycloak/legalops-realm.json](../../deploy/keycloak/legalops-realm.json) contains no secrets. Values come
from `${ENV}` placeholders when Keycloak imports it.

| Setting | Value | Why |
|---|---|---|
| Registration | on, email as username | Self-service sign-up. The application then asks the user to create or join an organisation. |
| Verify email | on | Invitations and account linking require `email_verified = true`. |
| Reset password | on | Handled entirely by Keycloak. |
| Brute-force detection | 5 failures, wait 60 s doubling to 900 s | Account lockout lives in Keycloak, not in the app. |
| Password policy | length ≥ 12, not the username or email, not recently used | |
| OTP | TOTP, 6 digits, 30 s | Users enrol from the account console. Required-action `CONFIGURE_TOTP` is available. |
| Access token | 5 min | Short life limits the window after a disable without back-channel logout. |
| SSO idle / max | 30 min / 10 h | |
| Refresh tokens | rotated, reuse 0 | A stolen refresh token is detected on its next use. |
| Events | login and admin events on | Keycloak keeps its own security audit. |
| SMTP | `${LEGALOPS_SMTP_*}` | Needed for verification and reset mails. |

### Clients

| Client | Type | Settings |
|---|---|---|
| `legalops-web` | confidential (client secret `${LEGALOPS_CLIENT_SECRET}`) | Standard flow only (no implicit, no direct grants). PKCE S256 required. Redirect URI `${LEGALOPS_APP_URL}/api/auth/callback`. Post-logout redirect `${LEGALOPS_APP_URL}/*`. Back-channel logout URL `${LEGALOPS_APP_BACKCHANNEL_URL}/api/auth/backchannel-logout`, with session required. Mappers: audience `legalops-api`, groups. |
| `legalops-api` | bearer-only | The audience the API checks (`aud` must contain `legalops-api`). |

### Groups

`platform-admins` (realm role `platform_super_admin`) and `platform-support` (realm role `platform_support`). To make
someone a platform administrator, add them to the group. It applies at their next sign-in. Platform roles grant the
`/api/admin/*` screens (rule review, assessments, jobs). They do **not** grant membership of any organisation.

## Setting it up

### A. New Keycloak (Docker Compose)

`docker-compose.prod.yml` starts Keycloak with `--import-realm` and the realm file mounted. The import runs once and
is skipped when the realm exists. See [06](06_production_deployment_and_backup.md).

### B. Existing Keycloak (for example the shared one at the platform's auth domain)

```bash
ssh -L 8180:127.0.0.1:8180 server          # the admin API is not exposed publicly
KC_URL=http://127.0.0.1:8180 KC_ADMIN_USER=admin \
APP_URL=https://law.example.com BACKCHANNEL_URL=http://127.0.0.1:4180 \
CLIENT_SECRET_FILE=deploy/secrets/oidc_client_secret \
LEGALOPS_SMTP_HOST=smtp.example.com LEGALOPS_SMTP_FROM=no-reply@example.com LEGALOPS_SMTP_USER=… LEGALOPS_SMTP_PASSWORD=… \
python3 deploy/keycloak/setup_realm.py      # asks for the admin password
```

The script is idempotent:

- A missing realm is created from the file.
- An existing realm keeps its users and settings. Only the `legalops-web` redirect URIs, logout URLs and secret are
  updated.
- Without SMTP settings it leaves email out and says so. Add SMTP later in *Realm settings → Email*.

### C. Application settings

| Variable | Example | Notes |
|---|---|---|
| `LOT_OIDC_ISSUER` | `https://auth.example.com/realms/legalops` | Must equal the `iss` claim exactly. |
| `LOT_OIDC_CLIENT_ID` | `legalops-web` | Default. |
| `LOT_OIDC_CLIENT_SECRET_FILE` | `/run/secrets/oidc_client_secret` | Or `LOT_OIDC_CLIENT_SECRET`. Never commit either. |
| `LOT_OIDC_API_AUDIENCE` | `legalops-api` | Default. |
| `LOT_OIDC_INTERNAL_URL` | `http://keycloak:8080` | Optional. Server-to-Keycloak calls go here instead of the public URL. The issuer is still checked against the public one. |
| `LOT_OIDC_ALLOWED_AZP` | | Extra client IDs whose bearer tokens are accepted (for example a future mobile client). |
| `LOT_OIDC_REGISTRATION` | `1` | `0` hides "Create account". |
| `LOT_OIDC_ALLOW_HTTP` | | `1` only for local development. Otherwise plain-HTTP issuers are refused. |
| `LOT_APP_URL` | `https://law.example.com` | Builds the redirect URI and invitation links. |
| `LOT_AUTH_EMAIL_HINT` | `1` | `0` hides "Or continue with email" on the sign-in page (SSO button only). The email option only pre-fills Keycloak's username; the password is always typed at Keycloak. |
| `LOT_TERMS_URL`, `LOT_PRIVACY_URL`, `LOT_COOKIES_URL`, `LOT_DISCLAIMER_URL` | | Footer links on the sign-in page, shown only when set (a local path or an https URL). Without `LOT_DISCLAIMER_URL` the footer shows the built-in disclaimer text. |
| `LOT_SESSION_KEY_FILE` | `/run/secrets/session_key` | Seals stored tokens. Without it, a random `session.key` is created next to the database. |

Without `LOT_OIDC_ISSUER` the server still serves the site and the legal library, but sign-in answers 503.

## Operations

- **Disable a user:** *Users → user → Enabled off*, then *Sessions → Sign out*. Back-channel logout removes their
  application sessions immediately. Without it, the next token refresh fails within the 5-minute access-token life.
- **Force MFA for someone:** add the required action *Configure OTP* to the user. A realm-wide or per-organisation MFA
  requirement is not built in; see [08](08_known_limitations.md).
- **Rotate the client secret:** *Clients → legalops-web → Credentials → Regenerate*. Write the new value to
  `deploy/secrets/oidc_client_secret`, then restart the app. Sessions survive.
- **Signing keys:** Keycloak rotates them. The app re-fetches the JWKS when it sees an unknown `kid` (at most every
  30 s).
