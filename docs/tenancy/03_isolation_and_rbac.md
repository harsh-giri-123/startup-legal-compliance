# Tenant isolation design and RBAC matrix

Covers deliverables 4 (tenant isolation design) and 5 (RBAC matrix).

## Isolation: where it is enforced

All authorisation runs on the server. The browser hides buttons only as a convenience.

| Layer | Mechanism | Code |
|---|---|---|
| Identity | Every request is authenticated by a server session or a validated Keycloak access token. The user row, membership and organisation status are re-read on **every** request: there is no cached authorisation. | `server/auth.py`, `Handler.authenticate` in `server/api.py` |
| Tenant context | Never taken from the client. A `tenant_id`, `organisation_id` or `?tenant=` value is only a *choice* among the caller's own memberships, and anything else returns **404**. Company routes derive the organisation from the company row. | `store.tenant_for_create`, `tenancy._tenant`, `store.company_for` |
| Company boundary | Every `/api/companies/{id}/…` route loads the company through `store.company_for`, which joins `COMPANY_ACCESS_SQL`: the caller must be an active member of the company's organisation **and** hold scope `all` or a `company_memberships` row. Otherwise **404** (existence is not revealed). | `server/access.py`, `server/store.py` |
| Child records | Tasks, evidence, documents, meetings, share transactions and reports are always looked up as `… WHERE company_id = ? AND id = ?` under an already-authorised company. An ID from another company is "not found". | each module |
| Actions | `access.require(con, user, company, permission)` resolves the effective role for that company and checks the permission set (defaults plus organisation overrides). Organisation actions use `require_tenant`. | `server/access.py`, `server/rbac.py` |
| Database | Composite foreign keys tie `company_memberships` and `invitation_companies` to companies of the **same** organisation. Audit rows are append-only by trigger. | `db/tenancy_schema.sql` |
| Background jobs | Reminder and email recipients come from `access.company_members`, so removed, suspended or unassigned users get nothing. | `server/notify.py`, `server/tasks.py` |
| Platform staff | `/api/admin/*` needs a Keycloak realm role (`platform_super_admin` for changes, `platform_support` read-only). These routes are separate from tenant routes, and platform roles do not grant organisation membership. | `Handler.dispatch` |

### Status codes

- **401**: not signed in, or the session ended (`reason: signed_out`). The UI shows "session ended" and a sign-in
  button.
- **403**: a member lacks the permission (`reason: forbidden`). The UI shows "Access denied".
- **404**: another tenant's resource, or a company the member is not assigned to.

### Why not row-level security?

The application database is SQLite, which has no RLS. Isolation therefore rests on one query helper used by every
company route, and on a test that sweeps **every** company route with another tenant's IDs
(`test_tenant_a_cannot_access_tenant_b_company_on_any_route`). A new route cannot skip the check unnoticed: the test
enumerates the route table. Moving to Postgres with RLS is listed in [08](08_known_limitations.md).

## Roles

| Role | Scope | Description |
|---|---|---|
| `tenant_owner` | organisation (all companies) | Owns the organisation: everything, including users, roles and companies. |
| `tenant_admin` | organisation (all companies) | Manages the organisation, its users and companies. |
| `compliance_manager` | per company (all, or assigned companies) | Runs compliance for the companies they can access: tasks, evidence, reports. |
| `legal_professional` | per company (all, or assigned companies) | Company secretary or lawyer working on assigned companies. |
| `company_director` | per company (all, or assigned companies) | Views everything for their companies, updates tasks assigned to them, comments. |
| `compliance_employee` | per company (all, or assigned companies) | Works on compliance tasks assigned to them and uploads their evidence. |
| `auditor` | per company (all, or assigned companies) | Read-only access including reports and audit logs. |
| `viewer` | per company (all, or assigned companies) | Read-only access. |

Platform roles (Keycloak realm roles, not organisation roles): `platform_super_admin` and `platform_support`.

A member can have a **company-specific role** that overrides their organisation role for that company. For example,
"viewer" in the organisation but "compliance manager" for one company. Owners and administrators always cover every
company.

## Permission matrix (defaults)

✓ = granted by default. Generated from `server/rbac.py`. Permissions marked *configurable* can be granted to, or
revoked from, a role by an organisation's owner or admin (Organisation settings → Roles & permissions). Owner and
admin rows can never be changed. "Assigned" permissions apply only to tasks assigned to that person.

| Permission | Module | Configurable | Owner | Admin | Compl. mgr | Legal prof. | Director | Employee | Auditor | Viewer |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `dashboard.read` View dashboard | dashboard | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tenant.read` View organisation | tenant | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tenant.update` Edit organisation details and settings | tenant | — | ✓ | ✓ |  |  |  |  |  |  |
| `tenant.users.read` View organisation users | tenant | yes | ✓ | ✓ |  |  |  |  |  |  |
| `tenant.users.invite` Invite users | tenant | — | ✓ | ✓ |  |  |  |  |  |  |
| `tenant.users.manage` Change roles, suspend and remove users | tenant | — | ✓ | ✓ |  |  |  |  |  |  |
| `tenant.roles.manage` Configure role permissions | tenant | — | ✓ | ✓ |  |  |  |  |  |  |
| `company.create` Create companies | company | — | ✓ | ✓ |  |  |  |  |  |  |
| `company.read` View companies | company | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `company.update` Edit company profile | company | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `company.delete` Archive companies | company | — | ✓ | ✓ |  |  |  |  |  |  |
| `company.members.manage` Assign users to companies | company | — | ✓ | ✓ |  |  |  |  |  |  |
| `obligations.read` View obligations and applicability | compliance | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `compliance.read` View compliance tasks | compliance | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `compliance.update` Manage any compliance task | compliance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `compliance.update_assigned` Update compliance tasks assigned to me | compliance | yes | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |  |  |
| `compliance.assign` Assign compliance tasks | compliance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `compliance.note` Add notes to compliance tasks | compliance | yes | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |  |  |
| `compliance.evidence.upload` Upload evidence to any task | compliance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `compliance.evidence.upload_assigned` Upload evidence to tasks assigned to me | compliance | yes | ✓ | ✓ | ✓ | ✓ |  | ✓ |  |  |
| `compliance.evidence.verify` Verify evidence | compliance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `compliance.report.read` View reports | reports | yes | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `compliance.report.generate` Generate and download reports | reports | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `governance.read` View directors, shareholders, meetings | governance | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `governance.manage` Manage directors, shares, meetings, resolutions | governance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `governance.comment` Comment on governance records | governance | yes | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |  |  |
| `minutes.approve` Approve minutes | governance | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `shares.correct` Correct or reverse share ledger entries | governance | yes | ✓ | ✓ |  |  |  |  |  |  |
| `documents.read` View documents | documents | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `documents.manage` Upload, version and generate documents | documents | yes | ✓ | ✓ | ✓ | ✓ |  |  |  |  |
| `audit_logs.read` View the organisation audit log | audit | yes | ✓ | ✓ | ✓ |  |  |  | ✓ |  |
| `audit_logs.read_company` View the audit log of my companies | audit | yes |  |  |  | ✓ |  |  |  |  |
| `legal_rules.read` View the legal database | legal | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `legal_rules.manage` Manage legal rules and templates (platform) | platform | — |  |  |  |  |  |  |  |  |
| `platform.admin` Platform administration | platform | — |  |  |  |  |  |  |  |  |

### Rules that are not configurable

- Only an owner can change another owner, or make someone an owner. Admins manage everyone else.
- An organisation always keeps at least one active owner.
- Nobody can change their own role or status (they can leave, unless they are the last owner).
- An invitation can be accepted only by a signed-in user whose **Keycloak-verified** email equals the invited email.
  Matching email domains grant nothing.
- Organisation overrides cannot touch platform roles, owner or admin permissions, or non-configurable permissions.
