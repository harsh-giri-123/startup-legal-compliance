"""Authorisation: tenant membership, company access and action-level permissions.

Every decision is read from the database for the tenant and company being accessed. Nothing the browser sends
(tenant id, company id, role) is trusted. See docs/tenancy/03_tenant_isolation_and_rbac.md.

  * A user acts in a tenant only through an *active* membership of an *active* organisation, and only while their
    own account is active.
  * Company access: owners and admins, and members whose company scope is "all", see every company of the tenant.
    Other members see only companies they are assigned to (company_memberships). An assignment may carry a
    company-specific role.
  * Permissions come from role_permissions (platform defaults from server/rbac.py) adjusted by the tenant's
    tenant_role_permissions. Tenant-level permissions (users, roles, company creation, organisation audit log) are
    always evaluated with the member's organisation role, never with a company role.

Phase 3 and Phase 4 modules call require()/can() with their original permission names; rbac.LEGACY translates them.
"""
from __future__ import annotations

from . import db as D
from . import rbac as R

ROLES = R.ROLE_IDS
ROLE_LABEL = R.ROLE_LABEL
MANAGERS = {"tenant_owner", "tenant_admin", "compliance_manager", "legal_professional"}   # receive escalations

# SQL condition: company alias c is visible to user ? (one parameter). Used for listings that cannot go through
# company_for() one company at a time (company lists, notifications).
COMPANY_ACCESS_SQL = (
    "EXISTS (SELECT 1 FROM organisation_members am JOIN organisations ao ON ao.id = am.organisation_id "
    "JOIN users au ON au.id = am.user_id "
    "WHERE am.user_id = ? AND am.organisation_id = c.organisation_id AND am.status = 'active' AND ao.status = 'active' "
    "AND au.status = 'active' AND (am.company_scope = 'all' OR EXISTS (SELECT 1 FROM company_memberships acm "
    "WHERE acm.company_id = c.id AND acm.user_id = am.user_id)))")


class Denied(Exception):
    """Raised when the user can see the resource but lacks the permission (HTTP 403)."""


# ---------------------------------------------------------------- memberships
def membership(con, user_id, org_id):
    """The active membership of an active user in an active organisation, or None."""
    return D.row(con, "SELECT m.*, o.name AS organisation_name, o.status AS organisation_status FROM organisation_members m "
                      "JOIN organisations o ON o.id = m.organisation_id JOIN users u ON u.id = m.user_id "
                      "WHERE m.organisation_id = ? AND m.user_id = ? AND m.status = 'active' AND o.status = 'active' AND u.status = 'active'",
                 (org_id, user_id))


def platform_view(con, user_id, org_id):
    """Platform view: an active platform administrator (Keycloak realm role, as stored at their last sign-in) may open
    any *active* organisation read-only without being a member. Returns a membership-like dict (never stored), or None.
    Members always get their own membership instead, so nobody is ever downgraded or upgraded by this path."""
    if not isinstance(org_id, str) or len(org_id) > 64:
        return None
    u = D.row(con, "SELECT platform_roles, status FROM users WHERE id = ?", (user_id,))
    if not u or u["status"] != "active" or not set((u["platform_roles"] or "").split()) & R.PLATFORM_VIEW_ROLES:
        return None
    o = D.row(con, "SELECT id, name FROM organisations WHERE id = ? AND status = 'active'", (org_id,))
    if not o:
        return None
    return {"id": None, "organisation_id": o["id"], "user_id": user_id, "access_role": R.PLATFORM_VIEWER, "company_scope": "all",
            "status": "active", "organisation_name": o["name"], "organisation_status": "active", "platform_view": True}


def org_access(con, user_id, org_id):
    """The user's membership of the organisation, or else their read-only platform view of it, or None."""
    return membership(con, user_id, org_id) or platform_view(con, user_id, org_id)


def is_platform_view(con, user_id, org_id) -> bool:
    """True when the user reaches this organisation only through platform view (not as a member)."""
    return not membership(con, user_id, org_id) and platform_view(con, user_id, org_id) is not None


def _company_role(con, user_id, company):
    m = membership(con, user_id, company["organisation_id"])
    if not m:
        pv = platform_view(con, user_id, company["organisation_id"])
        return (pv, R.PLATFORM_VIEWER) if pv else (None, None)
    if m["access_role"] in R.TENANT_WIDE:
        return m, m["access_role"]
    cm = D.row(con, "SELECT role_id FROM company_memberships WHERE company_id = ? AND user_id = ? AND organisation_id = ?",
               (company["id"], user_id, company["organisation_id"]))
    if cm:
        return m, cm["role_id"] or m["access_role"]
    if m["company_scope"] == "all":
        return m, m["access_role"]
    return m, None


def role_for(con, user, company):
    """The user's effective role for this company (None = no access)."""
    return _company_role(con, user["id"], company)[1]


def has_company_access(con, user_id, company):
    return _company_role(con, user_id, company)[1] is not None


def role_perms(con, org_id, role):
    """Permissions of a role inside one tenant: platform defaults plus the tenant's grants, minus its revocations."""
    if not role:
        return set()
    if role == R.PLATFORM_VIEWER:
        return set(R.PLATFORM_VIEW_PERMS)
    base = {r["permission_id"] for r in D.rows(con, "SELECT permission_id FROM role_permissions WHERE role_id = ?", (role,))}
    if role in R.NOT_EDITABLE:
        return base
    for o in D.rows(con, "SELECT permission_id, effect FROM tenant_role_permissions WHERE organisation_id = ? AND role_id = ?", (org_id, role)):
        if o["permission_id"] not in R.CONFIGURABLE:
            continue
        (base.add if o["effect"] == "grant" else base.discard)(o["permission_id"])
    return base


def tenant_perms(con, user_id, org_id):
    m = org_access(con, user_id, org_id)
    return (m, role_perms(con, org_id, m["access_role"])) if m else (None, set())


def company_perms(con, user_id, company):
    m, role = _company_role(con, user_id, company)
    if not role:
        return set()
    perms = {p for p in role_perms(con, company["organisation_id"], role) if p not in R.TENANT_LEVEL}
    perms |= role_perms(con, company["organisation_id"], m["access_role"]) & R.TENANT_LEVEL
    return perms


def can(con, user, company, perm) -> bool:
    return R.LEGACY.get(perm, perm) in company_perms(con, user["id"], company)


def require(con, user, company, perm):
    if not can(con, user, company, perm):
        raise Denied("Your role does not allow this. Ask your organisation's administrator.")


def can_tenant(con, user, org_id, perm) -> bool:
    return R.LEGACY.get(perm, perm) in tenant_perms(con, user["id"], org_id)[1]


def require_tenant(con, user, org_id, perm):
    if not can_tenant(con, user, org_id, perm):
        raise Denied("Your role does not allow this. Ask your organisation's administrator.")


# ---------------------------------------------------------------- task-level checks
def _assigned(task, user):
    return task.get("assigned_user_id") == user["id"]


def can_update_task(con, user, company, task) -> bool:
    p = company_perms(con, user["id"], company)
    return "compliance.update" in p or ("compliance.update_assigned" in p and _assigned(task, user))


def require_task_update(con, user, company, task):
    if not can_update_task(con, user, company, task):
        raise Denied("Only the person this task is assigned to, a compliance manager or an administrator can change it.")


def can_upload_evidence(con, user, company, task) -> bool:
    p = company_perms(con, user["id"], company)
    return "compliance.evidence.upload" in p or ("compliance.evidence.upload_assigned" in p and _assigned(task, user))


def require_evidence_upload(con, user, company, task):
    if not can_upload_evidence(con, user, company, task):
        raise Denied("Your role does not allow uploading evidence to this task.")


# ---------------------------------------------------------------- people who can see a company
def company_members(con, company, perm=None):
    """Active members who can access this company, with their effective role; optionally only those holding perm."""
    out = []
    for u in D.rows(con, "SELECT u.id, u.name, u.email FROM organisation_members m JOIN users u ON u.id = m.user_id "
                         "WHERE m.organisation_id = ? AND m.status = 'active' AND u.status = 'active' ORDER BY m.created_at",
                    (company["organisation_id"],)):
        role = role_for(con, u, company)
        if not role:
            continue
        if perm and R.LEGACY.get(perm, perm) not in company_perms(con, u["id"], company):
            continue
        out.append({**u, "access_role": role, "role_label": ROLE_LABEL.get(role, role)})
    return out


def members(con, org_id):
    """All members of an organisation (any status). Kept for callers that list people by tenant."""
    return D.rows(con, "SELECT u.id, u.name, u.email, m.access_role, m.status, m.company_scope, m.created_at FROM organisation_members m "
                       "JOIN users u ON u.id = m.user_id WHERE m.organisation_id = ? ORDER BY m.created_at", (org_id,))
