# Multi-tenancy and Keycloak: architecture assessment and plan

Written before any code for this change (Phase A deliverable). It records what exists, what is reused, what changes and why, and the order of work. The later documents in this folder describe what was built.

**Status (2026-12-14):** implemented and tested. See [README.md](README.md) for the documents and [07](07_security_test_report.md) for test results.

## 1. What exists (inspected 2026-12-14)

| Area | Implementation found | Assessment |
|---|---|---|
| Frontend | Vanilla JS single-page app in `site/` (`app.js` router and views, `phase2.js` account mode, `phase3.js` tasks, `phase4.js` governance). Served as static files by the backend. No build step. Falls back to a browser-only "Phase 1 local mode" when `/api/health` is missing. | **Keep.** Add sign-in through Keycloak, an organisation selector, an organisation settings area and permission-aware actions. No redesign. |
| Backend | Python 3 standard library only: `http.server.ThreadingHTTPServer`, a regex route table (`server/api.py` `@route`), handlers in `api.py`, `api_p3.py`, `api_p4.py`. Errors are mapped centrally in `Handler.dispatch` (401/403/404/422/429/500). | **Keep.** Authentication, tenant resolution and permission checks are added to the existing dispatch and to the existing company resolver. |
| Database | SQLite (WAL), raw SQL, no ORM. Schema files `db/phase2_schema.sql`, `phase3_schema.sql`, `phase4_schema.sql`; `server/db.py migrate()` applies them and upgrades older databases in place (schema version 4 with the uncommitted share-ledger v2 work). | **Keep SQLite** for the application. PostgreSQL is not installed in the development environment, and the app has no driver for it (no pip). Postgres is used only by Keycloak, which needs it. See decision D2. |
| Authentication | Local accounts: `users.password_hash` (scrypt), lockout after failures, cookie session (`sessions` stores only the SHA-256 of the token), CSRF header, origin check, per-IP rate limiting. | **Replace** with Keycloak OIDC. Passwords leave the application database. The cookie session, CSRF and origin checks are kept: they become the session of a server-side OIDC client (BFF). |
| Platform admin | `users.role = 'admin'`, granted by `python3 -m server make-admin`. `/api/admin/*` routes. | Becomes the Keycloak realm roles `platform_super_admin` / `platform_support`, read from the verified token. |
| Tenancy | `organisations` + `organisation_members(role owner/member, access_role)`. Every company has `organisation_id`. Every other business table hangs off `company_id`. Registration creates one organisation per user. | **The organisation already is the tenant.** It is extended (slug, status, settings), not duplicated. |
| Roles | `server/access.py`: five roles (administrator, compliance_manager, director, contributor, read_only) at organisation level, a hard-coded `PERMS` table, `require()`/`can()`; `Denied` → 403. | **Extend**: eight organisation roles from the brief, action-level permissions in the database, tenant overrides, company-level roles. Existing permission names stay as aliases so Phase 3 and Phase 4 modules keep working unchanged. |
| Company access | `store.company_for()` is the single place that loads a company for a user (join on organisation membership; foreign/archived → 404). Used by every company route in all three API modules. | **The key reuse.** Rewritten once to also check user status, membership status, tenant status and company assignment. Every existing route inherits the stricter check. |
| Team members | `access.add_member` adds an *already registered* user directly by email, no consent, no invitation. | **Replace** with invitations that must be accepted by the invitee (the brief forbids access by email match alone). |
| Legal database | `src/legal_data.py` (Phase 1) is the single source of truth, loaded by `server/kb.py`. Only obligation ids are mirrored (`kb_obligation_keys`) for foreign keys. | **Global reference data already, untouched.** No per-tenant copies. |
| Applicability, deadlines | `server/assessment.py`, `facts.py`, `deadline_service.py` (Phase 1 trees and deadline rules, unchanged since Phase 2). Results stored per company. | **Untouched.** Tenant isolation comes from the company they belong to. Regression tests must still pass. |
| Compliance, governance, documents | Phase 3 tasks, evidence, notifications, worker; Phase 4 directors, share ledger, meetings, documents. All keyed by `company_id`. Files stored outside the web root, downloaded only through company routes. | Unchanged code paths; isolation is enforced by the company resolver. Notification recipients and assignee lists must respect company assignment (changed). |
| Audit | `audit_log` (user, organisation, company, action, entity, entity id, detail, IP). Append-only by convention only. | Keep the table. Add database triggers that refuse UPDATE and DELETE, derive the tenant from the company when missing, strip secrets from details, and add a tenant-scoped audit viewer. |
| Background jobs | Worker thread inside the server process (`server/worker.py`): task sync, reminders, e-mail. Iterates over all companies. | Work is per company already. Recipients are changed to respect membership status and company assignment. |
| Deployment | Production on `giri-server`: pm2 process `law-site` on 127.0.0.1:4180 behind Caddy (automatic HTTPS) at `law.213-199-50-59.sslip.io`; database in `~/law-data`. No Docker for this app. | Keep this route for the live server. Add a Docker Compose deployment for new installations. |
| Configuration and secrets | Environment variables `LOT_*` (DB path, host, port, secure cookies, SMTP, worker). No secrets in the repository. | Add `LOT_OIDC_*` and a session sealing key, all from the environment or from files. |
| Identity provider | **A Keycloak 26.7.4 already runs on the same server** (Docker, Postgres-backed, `https://auth.quixtalia.in`, used by DPDP ControlMap). | Reuse it: one centralised identity provider, one new realm `legalops`. No second Keycloak. |

Production data at the time of writing: 1 user, 1 organisation (owner only), 3 companies, 61 tasks, 5 documents.

## 2. Reuse, modify, introduce

**Reused unchanged:** the Phase 1 knowledge base and engine; applicability, deadline, task, governance, share-ledger and document services; the route table and error mapping; CSRF, origin check, security headers, rate limiter; evidence storage; the worker.

**Modified:**
- `users` (passwords removed, Keycloak subject added, status);
- `organisations` (slug, status, settings);
- `organisation_members` (new roles, status, company scope);
- `sessions` (OIDC session data);
- `server/access.py` (permission engine);
- `store.company_for()` and `list_companies()`;
- `api.py` dispatch (authentication);
- notification recipients and assignee lists;
- `D.audit()`;
- the sign-in part of `site/phase2.js`;
- the Phase 3 team page (now links to organisation settings).

**Introduced:**
- `server/oidc.py` (discovery, JWKS, RS256 verification, code flow with PKCE, refresh, logout, back-channel logout);
- `server/rbac.py` (roles and permission catalogue);
- `server/tenancy.py` (tenants, members, invitations, company access, role configuration, audit viewer);
- `server/api_tenants.py`;
- `db/tenancy_schema.sql` (schema version 5);
- `site/tenancy.js`;
- the Keycloak realm definition and setup script;
- Docker Compose files;
- backup scripts;
- a fake OIDC provider for tests and a test suite for authentication, RBAC and isolation.

**Does the database support multi-tenancy?** Mostly. Every business row reaches a tenant through `company_id → companies.organisation_id`, enforced by foreign keys. Missing pieces:
- company-level membership;
- user and membership status;
- configurable permissions;
- invitations;
- a composite key that guarantees a company assignment belongs to the same tenant as the membership;
- protection of the audit log.

**Do relationships need migration?** Yes, but small and in place:
- each existing membership is mapped to a new role (table in §5);
- each existing user is linked to a Keycloak account at first sign-in;
- password hashes and old sessions are deleted.

## 3. Decisions

| # | Decision | Why |
|---|---|---|
| D1 | **Server-side OIDC client (BFF).** The backend is a *confidential* Keycloak client using Authorization Code + PKCE (S256). Tokens never reach the browser. The browser keeps the existing HttpOnly, SameSite=Strict session cookie and CSRF header. Access and refresh tokens are stored server-side, sealed (encrypted and authenticated) with a key from the environment. | The frontend is served by the backend from the same origin, and the existing security model (cookie + CSRF) is sound. The brief allows a confidential client for a BFF. This removes token theft through XSS and needs no JavaScript OIDC library. |
| D2 | **SQLite stays the application database.** Keycloak gets its own PostgreSQL. | No Postgres driver is available in the standard library, and the brief says not to replace the stack without a compelling reason. Tenant isolation is enforced in the application (as the brief requires anyway) and by foreign keys. PostgreSQL Row-Level Security is therefore not applicable. The SQL stays portable for a later move (docs/phase2/08). |
| D3 | **JWT validation in the standard library.** RS256 only (Keycloak's default). Signature checked with the JWKS public key (PKCS#1 v1.5, constant-time comparison of the full encoded block). Keys of at least 2048 bits. `alg: none`, HMAC and unknown key ids are refused. Checks: issuer, audience, `azp`, expiry/not-before with 60 s leeway, `typ`, nonce (ID token). | No third-party crypto library is available (stdlib-only project). RSA signature *verification* is simple modular exponentiation plus an exact byte comparison. |
| D4 | **One realm, `legalops`**, in the existing Keycloak. Only `platform_super_admin` and `platform_support` are realm roles. Organisation roles live in the application database, scoped to tenant and company. | The brief: one realm, no realm per tenant, no global realm roles for application roles. |
| D5 | **The organisation is the tenant.** Table names stay (`organisations`, `organisation_members`). The API and UI use "organisation". | Avoids duplicate tables. Every existing query keeps working. |
| D6 | **Effective role per company.** The tenant role applies to every company when the member has company scope "all" (always the case for owners and admins). Otherwise it applies only to companies with a `company_memberships` row, which may carry a company-specific role (for example "auditor, read-only, on Company 1"). Tenant-level permissions (users, companies, audit) always use the tenant role. | Matches §7 of the brief (User B: compliance manager on companies 1 and 2 only), while the default for owners, admins and compliance managers is all companies. |
| D7 | **Permissions are data.** `roles`, `permissions` and `role_permissions` hold the platform defaults, seeded from `server/rbac.py` at every migration. `tenant_role_permissions` holds per-tenant grants and revocations, limited to permissions marked tenant-configurable. The owner and admin roles cannot be edited by a tenant. Platform permissions cannot be granted. | "Configurable role-permission mappings" without letting a tenant escalate itself or touch platform configuration. |
| D8 | **Invitations must be accepted by the invitee.** The invitee must be signed in with a Keycloak account whose email is verified and equal to the invited address. A token alone is not enough, and the inviter cannot add an account directly. Tokens are random, only their hash is stored, and they expire after 7 days. When SMTP is not configured, the link is shown to the inviter to pass on. | The brief: no self-invitation, no access by email match alone. |
| D9 | **Linking existing users.** Existing accounts have no Keycloak id. They are linked once, at the first Keycloak sign-in with a **verified** email equal to the account email, or explicitly with `python3 -m server link-user`. The migration deletes every password hash and every old session. | Passwords cannot be moved: Keycloak does not accept scrypt hashes, and passwords must not stay in the database. There is one production user. |
| D10 | **Immediate loss of access.** Every request re-reads user status, membership status, tenant status and company assignment from the database. Nothing is cached in the session. Keycloak-side disabling takes effect at the next token refresh (access tokens last 5 minutes) or immediately through back-channel logout. | The brief: a removed user immediately loses access. |
| D11 | **Bearer tokens are also accepted** for API clients (`Authorization: Bearer`), with the same validation and the audience `legalops-api`. No CSRF is needed for them, because they are not cookies. | API documentation and automation. |
| D12 | **Audit log is append-only in the database** (BEFORE UPDATE/DELETE triggers raise). Detail keys that look like secrets (`token`, `password`, `secret`, `code`, `authorization`) are removed before writing. | The brief §11. |
| D13 | **The legacy local sign-in is removed**, not kept as a fallback. Without OIDC configuration the server still serves the site and the KB, but sign-in answers 503 "Sign-in is not configured". | A password fallback would keep passwords in the database. |

## 4. Proposed schema (version 5)

```text
users(id, keycloak_user_id UNIQUE, email UNIQUE, email_verified, name, status[active|suspended|deactivated],
      platform_roles, last_login_at, created_at, updated_at)                -- rebuilt: password_hash, failed_logins, locked_until, role removed
organisations(+ slug UNIQUE, status[active|suspended], settings_json, updated_at)   -- the tenant
organisation_members(id UNIQUE, organisation_id, user_id, access_role → roles, company_scope[all|assigned],
      status[active|suspended], invited_by, created_at (joined), updated_at, PK(organisation_id, user_id))   -- rebuilt
companies(+ UNIQUE(organisation_id, id))                                    -- target of composite foreign keys
company_memberships(id, organisation_id, company_id, user_id, role_id → roles NULL, created_by, created_at,
      UNIQUE(company_id, user_id),
      FK(organisation_id, company_id) → companies(organisation_id, id) ON DELETE CASCADE,
      FK(organisation_id, user_id)   → organisation_members(organisation_id, user_id) ON DELETE CASCADE)
roles(id, label, description, scope[platform|tenant|company], rank)
permissions(id, label, description, module, tenant_configurable)
role_permissions(role_id, permission_id)                                    -- platform defaults (from server/rbac.py)
tenant_role_permissions(organisation_id, role_id, permission_id, effect[grant|revoke], updated_by, updated_at)
tenant_invitations(id, organisation_id, email, role_id, company_scope, token_hash UNIQUE, status, invited_by,
      created_at, expires_at, last_sent_at, send_count, accepted_by, accepted_at, cancelled_by, cancelled_at)
invitation_companies(invitation_id, company_id, role_id)
oidc_login_states(id = sha256(state), nonce, code_verifier, binding_hash, return_to, created_at, expires_at)
sessions(+ kc_sid, kc_sub, tokens_sealed, access_expires_at, auth_kind)
audit_log(unchanged columns; append-only triggers)
```

The composite foreign keys mean the database itself refuses two things:
- a company assignment for a company of another tenant;
- a company assignment for someone who is not a member of that tenant.

Removing a member cascades to their company assignments.

## 5. Migration plan

Runs automatically in `db.migrate()` (schema version 4 → 5), in one transaction, with `PRAGMA foreign_key_check` before commit. Steps:

1. Create the new tables. Seed roles, permissions and role permissions.
2. Rebuild `users` without password columns. Map `role = 'admin'` to `platform_roles = 'platform_super_admin'`, which is replaced by the token's realm roles at the first sign-in.
3. Rebuild `organisation_members` with the role mapping below. Add `slug` and `status` to organisations, with the slug made from the name plus 6 characters of the id.
4. Delete all sessions. Old cookie sessions have no Keycloak session behind them.
5. Install the audit triggers. Record the migration in `audit_log` and `schema_migrations`.

Role mapping:

| Old (`role`, `access_role`) | New `access_role` | Company scope |
|---|---|---|
| owner, administrator | tenant_owner | all |
| member, administrator | tenant_admin | all |
| compliance_manager | compliance_manager | all |
| director | company_director | all |
| contributor | compliance_employee | all |
| read_only | viewer | all |

Every existing member keeps today's access to every company (scope "all"). Narrowing access is an explicit later decision by the owner.

**Before migrating production:**
- back up the database: `legalops.db.pre-tenancy-*` and the evidence tarball;
- run the migration on a copy;
- compare the row counts of every business table.

**Rollback:** stop the server, restore the backup and the previous code.

## 6. Roadmap

| Phase | Work | Exit test |
|---|---|---|
| A | This document; schema and migration code | Migration of a copy of a v4 database: counts equal, FK check clean |
| B | `oidc.py`, auth routes, sessions, bearer tokens, back-channel logout; fake IdP for tests; realm definition; run against a real Keycloak 26.7.4 locally | Auth tests (valid/invalid/expired/tampered token, refresh, logout, disabled account) pass with the fake IdP. The same browser flow works against real Keycloak. |
| C | Tenant creation at first sign-in, membership resolution, rewritten `company_for`, tenant-aware company creation | Two tenants with no visibility of each other |
| D | `rbac.py`, permission engine with tenant overrides, company memberships, invitations, member management | RBAC matrix tests, invitation tests |
| E | Existing modules on the new access model (aliases, recipients, assignees, team page); full Phase 1–4 regression | All 192 existing tests pass (auth tests rewritten) |
| F | Isolation suite (2 tenants, 3 companies, 6+ users, direct API requests), Docker Compose, realm setup script, backups, docs; deployment to production only after approval | All mandatory security tests pass |
