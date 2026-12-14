# Database schema, ER diagram and migration report (schema version 5)

Covers deliverables 3 (database schema and ER diagram) and 11 (database migration report).

The application database stays **SQLite** (WAL mode, foreign keys on), as before. Keycloak has its own Postgres
database. The application stores **no passwords**. Users are identified by their Keycloak user ID (`sub`).

The DDL lives in [db/tenancy_schema.sql](../../db/tenancy_schema.sql). The migration code is `_upgrade_tenancy`,
`_seed_rbac` and `migrate()` in [server/db.py](../../server/db.py). The role and permission catalogue lives in
[server/rbac.py](../../server/rbac.py).

## Tenancy tables

| Table | Purpose | Key constraints |
|---|---|---|
| `organisations` (extended) | The tenant. New columns: `slug`, `status`, `settings_json`, `updated_at`. | `id` is a random 128-bit hex ID. `slug` is unique and derived from name + ID, so a name alone never identifies a tenant. |
| `users` (rebuilt) | A person known to Keycloak. Holds `keycloak_user_id`, `email`, `email_verified`, `name`, `status` (active / suspended / deactivated), `platform_roles` (copied from the token at sign-in, display only), `last_login_at`. | `keycloak_user_id` UNIQUE. **No password columns.** |
| `organisation_members` (rebuilt) | Membership: `organisation_id`, `user_id`, `access_role`, `company_scope` (all / assigned), `status`, `invited_by`. | PK (organisation_id, user_id). FK `access_role` → `roles`. CHECK: owner and admin ⇒ scope `all`. |
| `roles` | The eight organisation roles (seeded from `rbac.ROLES`). | |
| `permissions` | 35 action-level permissions (seeded from `rbac.PERMISSIONS`). | |
| `role_permissions` | Platform defaults, re-seeded at every start. | |
| `tenant_role_permissions` | Per-organisation `grant` or `revoke` overrides. | Only for permissions marked configurable, and never for owner or admin (enforced in code). |
| `company_memberships` | Which companies a member with scope `assigned` can access, with an optional company-specific role. | Composite FKs `(organisation_id, company_id)` → `companies(organisation_id, id)` and `(organisation_id, user_id)` → `organisation_members`. A membership can therefore never point at another tenant's company. ON DELETE CASCADE. |
| `tenant_invitations` | Pending, accepted, cancelled or declined invitations. Stores `token_hash` (SHA-256), `expires_at` (7 days), `send_count`, `last_sent_at`. | `token_hash` UNIQUE. Partial unique index: one pending invitation per (organisation, email). |
| `invitation_companies` | Companies (and optional role) granted on acceptance. | |
| `oidc_login_states` | Short-lived sign-in state: hashed `state` and browser binding, `nonce`, PKCE `code_verifier`, `return_to`. | Single use. Deleted on read. 10-minute expiry. |
| `sessions` (extended) | Server-side session. New: `auth_kind`, `kc_sid`, `kc_sub`, `tokens_sealed` (tokens encrypted and authenticated with the session key), `access_expires_at`. | Only the SHA-256 of the cookie value is stored. |
| `audit_log` (protected) | Append-only. `organisation_id` is derived from the company when not given. | Triggers `audit_log_no_update` and `audit_log_no_delete` abort any UPDATE or DELETE. |

Business tables were **not** duplicated per tenant. `companies` already carried `organisation_id`, and every
company-scoped table (tasks, evidence, documents, meetings, share ledger and so on) hangs off `company_id`. Isolation
is therefore enforced at the company boundary. A new unique index `ux_companies_org_id(organisation_id, id)` makes the
composite foreign keys possible.

Legal knowledge (`kb_*` tables, rules, deadlines) stays **global** and read-only to tenants.

## ER diagram

```mermaid
erDiagram
    organisations ||--o{ organisation_members : has
    users ||--o{ organisation_members : "belongs via"
    roles ||--o{ organisation_members : "access_role"
    organisations ||--o{ companies : owns
    organisation_members ||--o{ company_memberships : "assigned to"
    companies ||--o{ company_memberships : "accessible by"
    roles |o--o{ company_memberships : "company role (optional)"
    roles ||--o{ role_permissions : defaults
    permissions ||--o{ role_permissions : ""
    organisations ||--o{ tenant_role_permissions : overrides
    roles ||--o{ tenant_role_permissions : ""
    permissions ||--o{ tenant_role_permissions : ""
    organisations ||--o{ tenant_invitations : issues
    tenant_invitations ||--o{ invitation_companies : grants
    companies ||--o{ invitation_companies : ""
    users ||--o{ sessions : "signed in"
    companies ||--o{ compliance_tasks : ""
    companies ||--o{ evidence : ""
    companies ||--o{ documents : ""
    organisations ||--o{ audit_log : "scoped to"
    companies |o--o{ audit_log : ""

    organisations { text id PK; text name; text slug UK; text status; text settings_json }
    users { text id PK; text keycloak_user_id UK; text email; int email_verified; text status; text platform_roles; text last_login_at }
    organisation_members { text organisation_id PK; text user_id PK; text access_role FK; text company_scope; text status }
    companies { text id PK; text organisation_id FK; text company_name; text company_status }
    company_memberships { text organisation_id; text company_id; text user_id; text role_id }
    tenant_invitations { text id PK; text organisation_id; text email; text role_id; text token_hash UK; text status; text expires_at }
```

## Effective access (how the tables combine)

1. **Membership.** An active `organisation_members` row for an active user in an active organisation. Every request
   re-reads it, so suspension or removal takes effect on the next request.
2. **Company access.** Owners, admins and members with `company_scope = 'all'` reach every company of the
   organisation. Everyone else reaches only the companies in `company_memberships`.
3. **Role.** For a company, the effective role is the company-specific role if one is set, otherwise the member's
   organisation role. Organisation-level actions (users, roles, audit, creating companies) always use the
   organisation role.
4. **Permissions.** `role_permissions` defaults, plus or minus `tenant_role_permissions` overrides for that
   organisation.

## Migration report (v4 → v5)

`migrate()` runs at every start. It is idempotent: a v5 database is left unchanged.

| Step | What happens | Data effect |
|---|---|---|
| 1 | Create the new tables and indexes (`IF NOT EXISTS`). | None. |
| 2 | `_upgrade_tenancy`, only when `users` still has password columns. Foreign keys off, `BEGIN IMMEDIATE`. | |
| 2a | Rebuild `users` without `password_hash`, `failed_logins` or `locked_until`. Add `keycloak_user_id` (NULL until linked), `email_verified = 0`, `status = 'active'`. | Row count checked before and after. Password hashes are **deleted**: authentication moved to Keycloak. |
| 2b | Rebuild `organisation_members`, mapping old roles: `owner` → `tenant_owner`, `administrator` → `tenant_admin`, `compliance_manager` → `compliance_manager`, `director` → `company_director`, `contributor` → `compliance_employee`, `read_only` → `viewer`. Owners and admins get scope `all`. Other old members get scope `all` too, which preserves exactly the access they had (one organisation, all its companies). | Row count checked. |
| 2c | `DELETE FROM sessions`. Old password sessions cannot be honoured. | Everyone signs in again through Keycloak. |
| 2d | Foreign-key check, limited to the rebuilt parent tables. Any violation rolls back the whole upgrade. | |
| 2e | Audit entry `schema.tenancy_migrated` with the counts. | |
| 3 | Add new columns to `organisations` and `sessions`. Backfill `slug` and `updated_at`. Create `ux_organisations_slug`. | |
| 4 | `_seed_rbac`: upsert roles, permissions and default role permissions. | |
| 5 | Record schema versions 1–5 in `schema_migrations`. Resync the KB keys (unchanged behaviour). | |

**Linking existing users.** At first Keycloak sign-in, an existing row is linked by email **only if Keycloak says the
email is verified**. An email already linked to a different Keycloak user is refused. An administrator can also link
explicitly: `python3 -m server link-user EMAIL KEYCLOAK_USER_ID`.

### Verification performed

| Source database | Result |
|---|---|
| Unit test `tests/tenancy/test_migration.py`: a v4 database with every old role. | Roles mapped as above, passwords and sessions gone, slug generated, triggers present, a second run is a no-op. |
| A database created by the previous release (`git archive HEAD`), with sample data and a Phase 4 share ledger. | Only the intended changes; FK check clean. |
| A read-only snapshot of the production database (copied with the SQLite backup API, migrated locally, then deleted). | The owner kept `tenant_owner` on all 3 companies. Every business table's row count unchanged. FK check clean. |

### Rollback

Take a backup first (`python3 -m server backup DIR`; see [06](06_production_deployment_and_backup.md)). To roll back,
stop the server, restore the backup and deploy the previous release. There is no down-migration: password hashes are
deliberately not kept.
