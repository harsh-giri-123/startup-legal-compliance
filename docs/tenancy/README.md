# Multi-tenant SaaS with Keycloak: documentation

The compliance platform is now multi-tenant. Each **organisation** (tenant) holds companies and members, and all
sign-in goes through **Keycloak** (OIDC). The legal knowledge base, decision engine and deadline rules are unchanged
and shared by all tenants.

## System architecture (deliverable 1)

```mermaid
flowchart LR
    subgraph Browser
        SPA["Single-page app (site/*.js)<br/>role-aware navigation, org switcher"]
    end
    subgraph Edge["Caddy (HTTPS, HSTS)"]
    end
    subgraph App["App server: Python stdlib (server/)"]
        AUTH["auth.py / oidc.py<br/>BFF: Auth Code + PKCE, RS256/JWKS,<br/>sealed tokens, refresh, back-channel logout"]
        AC["access.py + rbac.py<br/>membership → company access → role → permission"]
        TN["tenancy.py / api_tenants.py<br/>organisations, users, invitations, roles, audit"]
        BIZ["Existing modules: assessment engine, tasks,<br/>evidence, governance, documents, share ledger"]
        JOBS["worker: reminders, re-checks, email"]
    end
    DB[("SQLite (WAL)<br/>tenants + business data<br/>append-only audit_log")]
    KB[("Legal KB (global, read-only)")]
    subgraph IdP["Keycloak: realm legalops"]
        KCDB[("Postgres")]
    end
    SPA -- "HttpOnly session cookie + CSRF" --> Edge --> App
    Edge --> IdP
    SPA -. "redirect: sign-in / registration / account" .-> IdP
    AUTH -- "code exchange, refresh, JWKS (internal URL)" --> IdP
    IdP -- "back-channel logout" --> AUTH
    AUTH --> AC --> BIZ
    TN --> AC
    BIZ --> DB
    TN --> DB
    BIZ --> KB
    JOBS --> AC
    IdP --- KCDB
```

## Documents

| # | Requested deliverable | Where |
|---|---|---|
| — | Architecture assessment, proposed schema, migration plan, roadmap | [00_architecture_assessment.md](00_architecture_assessment.md) |
| 1 | System architecture diagram | this page (above) |
| 2 | Keycloak configuration guide | [02_keycloak_configuration.md](02_keycloak_configuration.md) |
| 3 | Database schema and ER diagram | [01_database_schema_and_migration.md](01_database_schema_and_migration.md) |
| 4 | Tenant isolation design | [03_isolation_and_rbac.md](03_isolation_and_rbac.md) |
| 5 | RBAC matrix | [03_isolation_and_rbac.md](03_isolation_and_rbac.md#permission-matrix-defaults) |
| 6 | API authentication documentation | [04_api_authentication.md](04_api_authentication.md) |
| 7 | Local development setup | [05_local_development.md](05_local_development.md) |
| 8 | Production deployment guide | [06_production_deployment_and_backup.md](06_production_deployment_and_backup.md) |
| 9 | Backup and restoration guide | [06_production_deployment_and_backup.md](06_production_deployment_and_backup.md#backup) |
| 10 | Security testing report | [07_security_test_report.md](07_security_test_report.md) |
| 11 | Database migration report | [01_database_schema_and_migration.md](01_database_schema_and_migration.md#migration-report-v4--v5) |
| 12 | Known limitations | [08_known_limitations.md](08_known_limitations.md) |
| — | Manual-testing tenants and users (local only) | [09_manual_test_tenants.md](09_manual_test_tenants.md) |

## Where things are

| Path | What |
|---|---|
| `server/oidc.py`, `server/auth.py` | OIDC client, token validation, sessions |
| `server/rbac.py`, `server/access.py` | roles, permissions, company access |
| `server/tenancy.py`, `server/api_tenants.py` | organisation administration API |
| `server/backup.py` | `python3 -m server backup / restore` |
| `db/tenancy_schema.sql` | schema v5 tables |
| `site/tenancy.js` | organisation switcher, first run, invitations, Organisation settings |
| `deploy/` | Dockerfile, Compose (dev and prod), Caddyfile, realm file and setup script, backup/restore scripts |
| `tests/tenancy/`, `tests/keycloak/`, `tests/browser/run_tenancy_test.sh` | security and isolation tests |
