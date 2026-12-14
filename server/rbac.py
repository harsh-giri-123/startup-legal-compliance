"""Roles and action-level permissions (platform defaults).

This module is the single source of the *default* role → permission mapping. db.migrate() copies it into the
roles / permissions / role_permissions tables at every start, so the database always matches the code. Tenants can then
grant or revoke permissions marked tenant_configurable for the roles marked editable (tenant_role_permissions).

Platform roles come from Keycloak realm roles in the verified token. Organisation roles live only in the application
database (organisation_members.access_role, company_memberships.role_id), scoped to one tenant or one company.

The matrix follows docs/tenancy/03_tenant_isolation_and_rbac.md. "Assigned" cells in the brief are the *_assigned
permissions: they apply only to compliance tasks assigned to the user.
"""
from __future__ import annotations

PLATFORM_ROLES = ("platform_super_admin", "platform_support", "platform_template_manager", "platform_template_reviewer")
# Document templates are platform content (one controlled library for every tenant). Managers create, edit and submit
# versions; reviewers record the outcome of a qualified legal review. platform_super_admin holds both.
TEMPLATE_MANAGERS = {"platform_super_admin", "platform_template_manager"}
TEMPLATE_REVIEWERS = {"platform_super_admin", "platform_template_reviewer"}

# id, label, description, scope, rank (higher = more authority; used to stop admins from editing owners)
ROLES = [
    ("tenant_owner", "Owner", "Owns the organisation: everything, including users, roles and companies.", "tenant", 100),
    ("tenant_admin", "Administrator", "Manages the organisation, its users and companies.", "tenant", 90),
    ("compliance_manager", "Compliance manager", "Runs compliance for the companies they can access: tasks, evidence, reports.", "company", 70),
    ("legal_professional", "Legal professional", "Company secretary or lawyer working on assigned companies.", "company", 60),
    ("company_director", "Director", "Views everything for their companies, updates tasks assigned to them, comments.", "company", 50),
    ("compliance_employee", "Compliance employee", "Works on compliance tasks assigned to them and uploads their evidence.", "company", 40),
    ("auditor", "Auditor", "Read-only access including reports and audit logs.", "company", 30),
    ("viewer", "Viewer", "Read-only access.", "company", 10),
]
ROLE_IDS = [r[0] for r in ROLES]
ROLE_LABEL = {r[0]: r[1] for r in ROLES}
ROLE_LABEL["platform_viewer"] = "Platform administrator (read-only view)"
ROLE_RANK = {r[0]: r[4] for r in ROLES}
TENANT_WIDE = {"tenant_owner", "tenant_admin"}          # always see every company; cannot be given per company
COMPANY_ROLES = [r for r in ROLE_IDS if r not in TENANT_WIDE]
NOT_EDITABLE = TENANT_WIDE                               # tenants cannot change what owners and admins may do

# id, label, module, tenant_configurable
PERMISSIONS = [
    ("dashboard.read", "View dashboard", "dashboard", False),
    ("tenant.read", "View organisation", "tenant", False),
    ("tenant.update", "Edit organisation details and settings", "tenant", False),
    ("tenant.users.read", "View organisation users", "tenant", True),
    ("tenant.users.invite", "Invite users", "tenant", False),
    ("tenant.users.manage", "Change roles, suspend and remove users", "tenant", False),
    ("tenant.roles.manage", "Configure role permissions", "tenant", False),
    ("company.create", "Create companies", "company", False),
    ("company.read", "View companies", "company", False),
    ("company.update", "Edit company profile", "company", True),
    ("company.delete", "Archive companies", "company", False),
    ("company.members.manage", "Assign users to companies", "company", False),
    ("obligations.read", "View obligations and applicability", "compliance", False),
    ("compliance.read", "View compliance tasks", "compliance", False),
    ("compliance.update", "Manage any compliance task", "compliance", True),
    ("compliance.update_assigned", "Update compliance tasks assigned to me", "compliance", True),
    ("compliance.assign", "Assign compliance tasks", "compliance", True),
    ("compliance.note", "Add notes to compliance tasks", "compliance", True),
    ("compliance.evidence.upload", "Upload evidence to any task", "compliance", True),
    ("compliance.evidence.upload_assigned", "Upload evidence to tasks assigned to me", "compliance", True),
    ("compliance.evidence.verify", "Verify evidence", "compliance", True),
    ("compliance.report.read", "View reports", "reports", True),
    ("compliance.report.generate", "Generate and download reports", "reports", True),
    ("governance.read", "View directors, shareholders, meetings", "governance", False),
    ("governance.manage", "Manage directors, shares, meetings, resolutions", "governance", True),
    ("governance.comment", "Comment on governance records", "governance", True),
    ("minutes.approve", "Approve minutes", "governance", True),
    ("shares.correct", "Correct or reverse share ledger entries", "governance", True),
    ("events.read", "View corporate events and their processing", "governance", False),
    ("events.process", "Retry failed corporate event processing", "governance", True),
    ("documents.read", "View documents", "documents", False),
    ("documents.manage", "Upload, version and generate documents", "documents", True),
    ("documents.review", "Review and approve generated documents", "documents", True),
    ("documents.template_exception", "Use a deprecated template for an exceptional case", "documents", False),
    ("audit_logs.read", "View the organisation audit log", "audit", True),
    ("audit_logs.read_company", "View the audit log of my companies", "audit", True),
    ("legal_rules.read", "View the legal database", "legal", False),
    ("legal_rules.manage", "Manage legal rules and templates (platform)", "platform", False),
    ("platform.admin", "Platform administration", "platform", False),
]
PERMISSION_IDS = [p[0] for p in PERMISSIONS]
PERMISSION_LABEL = {p[0]: p[1] for p in PERMISSIONS}
CONFIGURABLE = {p[0] for p in PERMISSIONS if p[3]}
TENANT_LEVEL = {"tenant.read", "tenant.update", "tenant.users.read", "tenant.users.invite", "tenant.users.manage",
                "tenant.roles.manage", "company.create", "company.members.manage", "audit_logs.read"}

_ALL_READ = {"dashboard.read", "tenant.read", "company.read", "obligations.read", "compliance.read", "compliance.report.read",
             "governance.read", "events.read", "documents.read", "legal_rules.read"}
_WORK = {"company.update", "compliance.update", "compliance.update_assigned", "compliance.assign", "compliance.note",
         "compliance.evidence.upload", "compliance.evidence.upload_assigned", "compliance.evidence.verify",
         "compliance.report.generate", "governance.manage", "governance.comment", "minutes.approve", "documents.manage"}
_TENANT_ADMIN = {"tenant.update", "tenant.users.read", "tenant.users.invite", "tenant.users.manage", "tenant.roles.manage",
                 "company.create", "company.delete", "company.members.manage", "shares.correct", "audit_logs.read", "events.process",
                 "documents.review", "documents.template_exception"}

# A platform administrator viewing an organisation they are not a member of (platform view): read only, never a
# member role, never stored in role_permissions, and not configurable by the organisation.
PLATFORM_VIEWER = "platform_viewer"
PLATFORM_VIEW_PERMS = frozenset(_ALL_READ | {"tenant.users.read", "audit_logs.read"})
PLATFORM_VIEW_ROLES = {"platform_super_admin"}      # realm roles that may open any organisation read-only

DEFAULTS = {
    "tenant_owner": _ALL_READ | _WORK | _TENANT_ADMIN,
    "tenant_admin": _ALL_READ | _WORK | _TENANT_ADMIN,
    "compliance_manager": _ALL_READ | _WORK | {"audit_logs.read"},
    "legal_professional": _ALL_READ | _WORK | {"audit_logs.read_company", "documents.review"},
    "company_director": _ALL_READ | {"compliance.update_assigned", "compliance.note", "governance.comment", "documents.review"},
    "compliance_employee": _ALL_READ | {"compliance.update_assigned", "compliance.note", "compliance.evidence.upload_assigned",
                                        "governance.comment"},
    "auditor": _ALL_READ | {"audit_logs.read"},
    "viewer": set(_ALL_READ),
}

# Names used by the Phase 3 / Phase 4 modules before this change. access.require() translates them, so those modules
# did not have to change.
LEGACY = {
    "company.edit": "company.update",
    "members.manage": "tenant.users.manage",
    "task.manage": "compliance.update",
    "task.update_assigned": "compliance.update_assigned",
    "task.note": "compliance.note",
    "evidence.verify": "compliance.evidence.verify",
    "view": "company.read",
}

# Existing roles (schema v4) → new roles. Used once by the migration.
MIGRATION_ROLE_MAP = {"administrator": "tenant_admin", "compliance_manager": "compliance_manager", "director": "company_director",
                      "contributor": "compliance_employee", "read_only": "viewer"}


def check_catalogue():
    """Self-check used by the tests: every default references known permissions and every role has a default set."""
    for role, perms in DEFAULTS.items():
        assert role in ROLE_IDS, role
        unknown = perms - set(PERMISSION_IDS)
        assert not unknown, (role, unknown)
    assert set(DEFAULTS) == set(ROLE_IDS)
    assert "platform.admin" not in set().union(*DEFAULTS.values())
    assert "legal_rules.manage" not in set().union(*DEFAULTS.values())
    return True
