"""Role-based permissions on top of Phase 2 organisation membership.

Every company belongs to an organisation. A user's access role in that organisation decides what they may do:

  administrator       everything, including team members (existing organisation owners)
  compliance_manager  company data, all tasks, assignment, evidence, verification
  director            view everything; update tasks assigned to them; add notes; upload evidence to their tasks
  contributor         same as director ("other authorised users")
  read_only           view only: no changes, no notes, no uploads (Phase 4)

The role is always read from the database for the company being accessed: nothing the browser sends is trusted.
"""
from __future__ import annotations

from . import db as D
from . import security as S

ROLES = ["administrator", "compliance_manager", "director", "contributor", "read_only"]
ROLE_LABEL = {"administrator": "Company administrator", "compliance_manager": "Compliance manager",
              "director": "Director", "contributor": "Other authorised user", "read_only": "Read-only user"}
MANAGERS = {"administrator", "compliance_manager"}

PERMS = {
    "company.edit": {"administrator", "compliance_manager"},
    "members.manage": {"administrator"},
    "task.manage": {"administrator", "compliance_manager"},           # any task: status, assignment, evidence rules
    "task.update_assigned": {"administrator", "compliance_manager", "director", "contributor"},
    "task.note": {"administrator", "compliance_manager", "director", "contributor"},
    "evidence.verify": {"administrator", "compliance_manager"},
    "view": set(ROLES),
    # Phase 4
    "governance.manage": MANAGERS,         # directors, shareholders, share transactions, meetings, resolutions
    "minutes.approve": MANAGERS,
    "documents.manage": MANAGERS,          # repository uploads, versions, links, generator
    "governance.comment": {"administrator", "compliance_manager", "director", "contributor"},
    "shares.correct": {"administrator"},   # manual adjustments and reversals of the share ledger
}


class Denied(Exception):
    """Raised when the user is a member but lacks the permission (HTTP 403)."""


def role_for(con, user, company) -> str | None:
    r = D.row(con, "SELECT role, access_role FROM organisation_members WHERE organisation_id = ? AND user_id = ?",
              (company["organisation_id"], user["id"]))
    if not r:
        return None
    return r["access_role"] or ("administrator" if r["role"] == "owner" else "contributor")


def can(con, user, company, perm) -> bool:
    return role_for(con, user, company) in PERMS[perm]


def require(con, user, company, perm):
    if not can(con, user, company, perm):
        raise Denied("Your role does not allow this. Ask your company administrator.")


def can_update_task(con, user, company, task) -> bool:
    role = role_for(con, user, company)
    if role in PERMS["task.manage"]:
        return True
    return role in PERMS["task.update_assigned"] and task.get("assigned_user_id") == user["id"]


def require_task_update(con, user, company, task):
    if not can_update_task(con, user, company, task):
        raise Denied("Only the person this task is assigned to, a compliance manager or an administrator can change it.")


# ---------------------------------------------------------------- team members
def members(con, org_id):
    return D.rows(con, "SELECT u.id, u.name, u.email, m.role AS membership, COALESCE(m.access_role, "
                       "CASE m.role WHEN 'owner' THEN 'administrator' ELSE 'contributor' END) AS access_role, m.created_at "
                       "FROM organisation_members m JOIN users u ON u.id = m.user_id WHERE m.organisation_id = ? ORDER BY m.created_at",
                  (org_id,))


def add_member(con, actor, company, email, role, ip=None):
    """Adds an already registered user to the company's organisation. No invitation e-mail is sent."""
    require(con, actor, company, "members.manage")
    e = {}
    email = S.clean_text(email, "email", e, required=True, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address.")
    role = S.clean_enum(role, "access_role", e, ROLES, required=True)
    if e:
        raise S.ValidationError(e)
    u = D.row(con, "SELECT id, name FROM users WHERE email = ?", (email.lower(),))
    if not u:
        raise S.ValidationError({"email": "No account uses this email yet. Ask them to register first, then add them here."})
    with D.transaction(con):
        if D.row(con, "SELECT 1 FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (company["organisation_id"], u["id"])):
            raise S.ValidationError({"email": "This person is already a member."})
        con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES (?,?,?,?,?)",
                    (company["organisation_id"], u["id"], "member", role, D.now()))
        D.audit(con, actor["id"], company["id"], "member.added", "user", u["id"], {"role": role}, ip, company["organisation_id"])
    return members(con, company["organisation_id"])


def set_member_role(con, actor, company, user_id, role, ip=None):
    require(con, actor, company, "members.manage")
    e = {}
    role = S.clean_enum(role, "access_role", e, ROLES, required=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        m = D.row(con, "SELECT * FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (company["organisation_id"], user_id))
        if not m:
            raise S.ValidationError({"user": "Not a member."})
        if m["role"] == "owner" and role != "administrator":
            raise S.ValidationError({"access_role": "The workspace owner always stays an administrator."})
        con.execute("UPDATE organisation_members SET access_role = ? WHERE organisation_id = ? AND user_id = ?",
                    (role, company["organisation_id"], user_id))
        D.audit(con, actor["id"], company["id"], "member.role", "user", user_id, {"role": role}, ip, company["organisation_id"])
    return members(con, company["organisation_id"])


def remove_member(con, actor, company, user_id, ip=None):
    require(con, actor, company, "members.manage")
    with D.transaction(con):
        m = D.row(con, "SELECT * FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (company["organisation_id"], user_id))
        if not m:
            raise S.ValidationError({"user": "Not a member."})
        if m["role"] == "owner":
            raise S.ValidationError({"user": "The workspace owner cannot be removed."})
        con.execute("DELETE FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (company["organisation_id"], user_id))
        # tasks assigned to them in this organisation's companies go back to unassigned (history keeps the record)
        for t in D.rows(con, "SELECT t.id, t.company_id FROM compliance_tasks t JOIN companies c ON c.id = t.company_id "
                             "WHERE c.organisation_id = ? AND t.assigned_user_id = ?", (company["organisation_id"], user_id)):
            con.execute("UPDATE compliance_tasks SET assigned_user_id = NULL, updated_at = ? WHERE id = ?", (D.now(), t["id"]))
            con.execute("INSERT INTO compliance_history(id, company_id, task_id, user_id, action, previous_value, new_value, reason, at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), t["company_id"], t["id"], actor["id"], "task.assigned",
                                                      user_id, None, "Team member removed from the workspace", D.now()))
        D.audit(con, actor["id"], company["id"], "member.removed", "user", user_id, None, ip, company["organisation_id"])
    return members(con, company["organisation_id"])
