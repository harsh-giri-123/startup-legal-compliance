# API authentication

Deliverable 6. The API accepts two credentials:

1. **Browser session (BFF).** The web app uses the HttpOnly cookie `lot_session` plus the CSRF header.
2. **Bearer token.** Scripts and integrations send a Keycloak access token issued to an allowed client. No CSRF
   header is needed.

When both are present, the `Authorization: Bearer` header wins.

## 1. Browser sign-in (Authorization Code + PKCE)

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as App server (BFF)
    participant K as Keycloak
    B->>A: GET /api/auth/login?return_to=/index.html#home
    A->>A: create state, nonce, PKCE verifier, browser binding (stored hashed, 10 min)
    A-->>B: 302 to Keycloak /auth (code_challenge S256), Set-Cookie lot_oidc (Lax, /api/auth/)
    B->>K: sign in (password, OTP)
    K-->>B: 302 /api/auth/callback?code&state
    B->>A: GET /api/auth/callback (with lot_oidc)
    A->>A: state single-use + binding matches the cookie
    A->>K: POST /token (code, code_verifier, client secret)
    K-->>A: access, refresh, ID token
    A->>A: verify ID token (RS256 via JWKS, iss, aud, azp, exp, nonce) and access token
    A->>A: provision or link user, seal tokens, create session
    A-->>B: 200 page with meta refresh to return_to; Set-Cookie lot_session (HttpOnly, SameSite=Strict, Secure)
```

The callback answers with a small page instead of a 302. A `SameSite=Strict` cookie set during a cross-site redirect
chain would otherwise not be sent on the very next request.

**Failures** never show technical details. The callback sends the browser to `/?auth_error=<code>#home`, and the sign-in page shows a plain message for `cancelled`, `expired`, `failed`, `provider` or `refused`, then removes the code from the address bar.

`GET /api/auth/config` (public) tells the sign-in page whether sign-in is configured, whether registration and the email option are on, Keycloak's account and password-reset URLs, and any configured legal links.

`return_to` must be a local path (`/…`, no `//`). Anything else becomes `/`. `login_hint` (an email) is passed to
Keycloak to pre-fill the username, and nothing is trusted from it. `register=1` opens Keycloak's registration page.

### Token checks (pure-Python RS256, `server/oidc.py`)

- `alg` must be RS256. `none`, HS* and the `crit` header are refused. The key must be at least 2048 bits. The
  PKCS#1 v1.5 encoding is compared exactly.
- `iss` equals the configured issuer. `aud` contains `legalops-api`. `azp` is `legalops-web` or listed in
  `LOT_OIDC_ALLOWED_AZP`. `typ` is `Bearer` (access) or `ID` (ID token).
- `exp`, `nbf` and `iat` are checked with 60 s leeway.
- Unknown `kid` → JWKS re-fetch, at most every 30 s.

### Session lifecycle

| Event | Behaviour |
|---|---|
| Each request | Session looked up by the SHA-256 of the cookie. User, membership and organisation status re-read. |
| Access token expires within 30 s | Refreshed with the refresh token, under a per-session lock. `invalid_grant` (user disabled, session ended in Keycloak) → session deleted → **401**. Keycloak unreachable → **503** (the session is kept). |
| Maximum | 24 h, or Keycloak's SSO max (10 h), whichever ends first. |
| `POST /api/auth/logout` | Deletes the session, revokes it at Keycloak (refresh token to end-session), returns `logout_url` (end-session with `id_token_hint`) for the browser. |
| Keycloak back-channel logout | `POST /api/auth/backchannel-logout` with a signed `logout_token` (validated like an ID token, with the back-channel event claim). Deletes the matching `sid` or all of the user's sessions. |

## 2. Bearer tokens

```bash
TOKEN=$(curl -s https://auth.example.com/realms/legalops/protocol/openid-connect/token \
  -d grant_type=… -d client_id=… … | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" https://law.example.com/api/tenants
```

The token must pass the same checks. A first-time user is provisioned exactly as at a first browser sign-in, with the
same linking rules (an existing account is linked only through a verified email). A user who belongs to no
organisation can reach nothing beyond `/api/auth/me` and `/api/tenants`. Platform roles come from
`realm_access.roles` in the token.

## 3. Calling the API

| Header | When |
|---|---|
| `Cookie: lot_session=…` | Browser. |
| `X-CSRF-Token: <csrf from /api/auth/me>` | Browser, every non-GET request. Compared in constant time. |
| `Authorization: Bearer <access token>` | Integrations. |

`GET /api/auth/me` returns the user (no secrets), the CSRF token, the user's organisations with role and permission
list, pending invitations for their verified email, and the Keycloak account-console URL.

### Tenant-aware endpoints

| Method and path | Permission |
|---|---|
| `GET /api/tenants` · `POST /api/tenants` | signed in (create: up to 10 owned organisations, rate limited) |
| `GET/PUT /api/tenants/{tid}` | member / `tenant.update` |
| `GET /api/tenants/{tid}/users` | `tenant.users.read` |
| `PUT /api/tenants/{tid}/users/{uid}` (role, company_scope, status) | `tenant.users.manage` |
| `PUT /api/tenants/{tid}/users/{uid}/companies` | `company.members.manage` |
| `DELETE /api/tenants/{tid}/users/{uid}` | `tenant.users.manage` (or yourself, to leave) |
| `POST /api/tenants/{tid}/invitations` · `…/{iid}/resend` · `DELETE …/{iid}` | `tenant.users.invite` |
| `GET/POST /api/tenants/{tid}/companies` · `GET …/companies/{cid}/people` | member / `company.create` / `tenant.users.read` |
| `GET /api/tenants/{tid}/roles` · `PUT …/roles/{role}` | `tenant.users.read` / `tenant.roles.manage` |
| `GET /api/tenants/{tid}/audit?company=&action=&limit=` | `audit_logs.read` (whole organisation) or `audit_logs.read_company` (own companies) |
| `GET /api/invitations` · `POST /api/invitations/accept {token}` · `POST /api/invitations/{iid}/accept|decline` | signed in, verified email equal to the invitation's |
| `GET /api/companies?tenant={tid}` and every `/api/companies/{cid}/…` route | company access + the route's permission |
| `/api/admin/*` | Keycloak realm role (`platform_support` read-only, `platform_super_admin` all) |

### Rate limits (per client IP)

| Limit | Default |
|---|---|
| Sign-in start and callback | 30 per 5 min |
| Organisation creation | 20 per hour |
| Invitations and membership changes | 60 per 5 min |

Behind a proxy, set `LOT_TRUSTED_PROXIES` so the real client address is used (see [06](06_production_deployment_and_backup.md)).
