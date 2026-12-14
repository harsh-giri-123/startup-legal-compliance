"""Organisations (tenants): details, members, invitations, company access, role permissions and the audit log viewer.

Every function takes the acting user and an organisation id that came from the URL. The id is only used to look up
the actor's *own* active membership; without one the organisation is reported as not found (404), so ids of other
organisations reveal nothing. Each change checks a permission (server/access.py) and is written to the audit log in
the same transaction.
"""
from __future__ import annotations

import datetime as dt
import secrets

from . import access as AC
from . import db as D
from . import rbac as R
from . import security as S
from .store import NotFound

INVITE_DAYS = 7
MAX_PENDING_INVITES = 200


def _now_dt():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _tenant(con, user, tid, perm=None):
    """The organisation, if the user is an active member of it (or a platform administrator viewing it read-only);
    raises NotFound otherwise and Denied without perm."""
    if not isinstance(tid, str) or len(tid) > 64:
        raise NotFound()
    m = AC.org_access(con, user["id"], tid)
    if not m:
        raise NotFound()
    if perm:
        AC.require_tenant(con, user, tid, perm)
    return D.row(con, "SELECT * FROM organisations WHERE id = ?", (tid,)), m


def _out_tenant(con, user, o, m):
    perms = AC.role_perms(con, o["id"], m["access_role"])
    return {"id": o["id"], "name": o["name"], "slug": o["slug"], "status": o["status"], "created_at": o["created_at"],
            "settings": D.jload(o["settings_json"]) or {}, "my_role": m["access_role"], "my_role_label": R.ROLE_LABEL[m["access_role"]],
            "company_scope": m["company_scope"], "permissions": sorted(perms), "platform_view": bool(m.get("platform_view"))}


# ---------------------------------------------------------------- the signed-in user's organisations and invitations
def my_tenants(con, user):
    out = []
    for m in D.rows(con, "SELECT m.organisation_id FROM organisation_members m JOIN organisations o ON o.id = m.organisation_id "
                         "WHERE m.user_id = ? AND m.status = 'active' AND o.status = 'active' ORDER BY m.created_at", (user["id"],)):
        o, mm = _tenant(con, user, m["organisation_id"])
        out.append(_out_tenant(con, user, o, mm))
    return out


# ---------------------------------------------------------------- platform view (organisation switcher of platform administrators)
VIEW_AUDIT_GAP = dt.timedelta(minutes=30)


def all_organisations(con, user, search=""):
    """Every organisation, for the organisation switcher of a platform administrator. Names, statuses and counts only:
    no company or member data. Suspended or archived organisations are listed but cannot be opened."""
    rows = D.rows(con, "SELECT o.id, o.name, o.status, o.created_at, "
                       "(SELECT COUNT(*) FROM companies c WHERE c.organisation_id = o.id AND c.company_status = 'active') AS companies, "
                       "(SELECT COUNT(*) FROM organisation_members m WHERE m.organisation_id = o.id AND m.status = 'active') AS members, "
                       "(SELECT m.access_role FROM organisation_members m WHERE m.organisation_id = o.id AND m.user_id = ? AND m.status = 'active') AS my_role "
                       "FROM organisations o ORDER BY o.name COLLATE NOCASE", (user["id"],))
    q = (search or "").strip().lower()
    out = []
    for r in rows:
        if q and q not in r["name"].lower():
            continue
        out.append({"id": r["id"], "name": r["name"], "status": r["status"], "status_label": (r["status"] or "").replace("_", " ").capitalize(),
                    "companies": r["companies"], "members": r["members"], "member": bool(r["my_role"]),
                    "my_role_label": R.ROLE_LABEL.get(r["my_role"]) if r["my_role"] else None,
                    "can_open": r["status"] == "active"})
    return {"organisations": out, "total": len(rows)}


def _view_entry(con, user, tid):
    m = AC.org_access(con, user["id"], tid)
    if not m:
        return None
    o = D.row(con, "SELECT * FROM organisations WHERE id = ?", (tid,))
    return _out_tenant(con, user, o, m)


def _audit_view(con, user, tid, ip, action):
    with D.transaction(con):
        D.audit(con, user["id"], None, action, "organisation", tid, {"access": "platform_view", "read_only": True}, ip, tid)


def start_view(con, user, tid, ip=None):
    """A platform administrator switches to an organisation. Members get their own membership; others get the
    read-only platform view. Each switch is written to that organisation's audit log."""
    if not isinstance(tid, str) or len(tid) > 64:
        raise NotFound()
    o = D.row(con, "SELECT id, status FROM organisations WHERE id = ?", (tid,))
    if not o:
        raise NotFound()
    if o["status"] != "active":
        raise S.ValidationError({"organisation": "This organisation is not active, so it cannot be opened."})
    entry = _view_entry(con, user, tid)
    if not entry:
        raise NotFound()
    if entry["platform_view"]:
        _audit_view(con, user, tid, ip, "platform.view_organisation")
    return {"tenant": entry}


def viewed_tenant(con, user, tid, ip=None):
    """For /api/auth/me?tenant=: the organisation a platform administrator is viewing (not one of their memberships),
    as a read-only entry; [] for everyone else. Re-opening it (page load) is audited at most every 30 minutes."""
    if not tid or AC.membership(con, user["id"], tid):
        return []
    pv = AC.platform_view(con, user["id"], tid)
    if not pv:
        return []
    since = (_now_dt() - VIEW_AUDIT_GAP).isoformat()
    if not D.row(con, "SELECT 1 FROM audit_log WHERE user_id = ? AND organisation_id = ? AND action LIKE 'platform.view%' AND at >= ? LIMIT 1",
                 (user["id"], tid, since)):
        _audit_view(con, user, tid, ip, "platform.view_resumed")
    return [_view_entry(con, user, tid)]


def my_invitations(con, user):
    """Pending invitations addressed to this user's email. Shown only once Keycloak has verified that email."""
    if not user.get("email_verified"):
        return []
    return D.rows(con, "SELECT i.id, i.organisation_id, o.name AS organisation_name, i.role_id, i.expires_at, u.name AS invited_by_name "
                       "FROM tenant_invitations i JOIN organisations o ON o.id = i.organisation_id LEFT JOIN users u ON u.id = i.invited_by "
                       "WHERE i.email = ? AND i.status = 'pending' AND i.expires_at > ? AND o.status = 'active' ORDER BY i.created_at",
                  (user["email"], D.now()))


# ---------------------------------------------------------------- organisation
def get(con, user, tid):
    o, m = _tenant(con, user, tid)
    out = _out_tenant(con, user, o, m)
    out["counts"] = D.row(con, "SELECT (SELECT COUNT(*) FROM organisation_members WHERE organisation_id = ?) AS members, "
                               "(SELECT COUNT(*) FROM companies WHERE organisation_id = ? AND company_status = 'active') AS companies, "
                               "(SELECT COUNT(*) FROM tenant_invitations WHERE organisation_id = ? AND status = 'pending' AND expires_at > ?) AS invitations",
                          (tid, tid, tid, D.now()))
    out["subscription"] = {"plan": "self-hosted", "status": "active"}   # placeholder for a future billing integration
    return out


SETTINGS = {"legal_name": 200, "contact_email": 254, "phone": 30, "address": 500, "website": 200, "description": 1000}


def update(con, user, tid, data, ip=None):
    o, _ = _tenant(con, user, tid, "tenant.update")
    e = {}
    name = S.clean_text(data.get("name", o["name"]), "name", e, required=True, max_len=120)
    settings = D.jload(o["settings_json"]) or {}
    for k, n in SETTINGS.items():
        if k in data:
            settings[k] = S.clean_text(data.get(k), k, e, max_len=n, multiline=(k in ("address", "description")))
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        con.execute("UPDATE organisations SET name = ?, settings_json = ?, updated_at = ? WHERE id = ?", (name, D.jdump(settings), D.now(), tid))
        D.audit(con, user["id"], None, "tenant.update", "organisation", tid, {"name": name, "fields": sorted(k for k in data if k in SETTINGS)}, ip, tid)
    return get(con, user, tid)


# ---------------------------------------------------------------- members
def _invitation_status(i):
    return "expired" if i["status"] == "pending" and i["expires_at"] <= D.now() else i["status"]


def users(con, user, tid):
    _tenant(con, user, tid, "tenant.users.read")
    ms = D.rows(con, "SELECT u.id, u.name, u.email, u.status AS account_status, u.last_login_at, m.access_role, m.company_scope, m.status, "
                     "m.created_at AS joined_at FROM organisation_members m JOIN users u ON u.id = m.user_id WHERE m.organisation_id = ? "
                     "ORDER BY m.created_at", (tid,))
    assigned = {}
    for r in D.rows(con, "SELECT cm.user_id, cm.company_id, cm.role_id, c.company_name FROM company_memberships cm JOIN companies c ON c.id = cm.company_id "
                         "WHERE cm.organisation_id = ? AND c.company_status = 'active' ORDER BY c.company_name", (tid,)):
        assigned.setdefault(r["user_id"], []).append({"company_id": r["company_id"], "company_name": r["company_name"], "role": r["role_id"],
                                                     "role_label": R.ROLE_LABEL.get(r["role_id"]) if r["role_id"] else None})
    for m in ms:
        m["role_label"] = R.ROLE_LABEL[m["access_role"]]
        m["companies"] = assigned.get(m["id"], [])
        m["is_me"] = m["id"] == user["id"]
    inv = D.rows(con, "SELECT i.id, i.email, i.role_id, i.company_scope, i.status, i.created_at, i.expires_at, i.last_sent_at, i.send_count, "
                      "u.name AS invited_by_name FROM tenant_invitations i LEFT JOIN users u ON u.id = i.invited_by "
                      "WHERE i.organisation_id = ? AND i.status = 'pending' ORDER BY i.created_at DESC", (tid,))
    for i in inv:
        i["status"] = _invitation_status(i)
        i["role_label"] = R.ROLE_LABEL[i["role_id"]]
        i["companies"] = D.rows(con, "SELECT ic.company_id, c.company_name, ic.role_id AS role FROM invitation_companies ic "
                                     "JOIN companies c ON c.id = ic.company_id WHERE ic.invitation_id = ?", (i["id"],))
    return {"members": ms, "invitations": inv, "roles": roles_brief(), "companies": _companies_brief(con, tid)}


def roles_brief():
    return [{"value": r[0], "label": r[1], "description": r[2], "tenant_wide": r[0] in R.TENANT_WIDE} for r in R.ROLES]


def _companies_brief(con, tid):
    return D.rows(con, "SELECT id, company_name FROM companies WHERE organisation_id = ? AND company_status = 'active' ORDER BY company_name", (tid,))


def _clean_assignment(con, tid, data, e, field="companies"):
    """[{company_id, role}] → validated list. Company ids must belong to this organisation (the composite foreign key
    enforces it again in the database)."""
    items = data.get(field) or []
    if not isinstance(items, list) or len(items) > 500:
        e[field] = "Send a list of companies."
        return []
    own = {c["id"] for c in _companies_brief(con, tid)}
    out, seen = [], set()
    for it in items:
        cid = it.get("company_id") if isinstance(it, dict) else it
        role = it.get("role") if isinstance(it, dict) else None
        if cid not in own:
            e[field] = "One of the companies does not belong to this organisation."
            return []
        if role not in (None, "") and role not in R.COMPANY_ROLES:
            e[field] = "Company roles can be: " + ", ".join(R.ROLE_LABEL[r] for r in R.COMPANY_ROLES) + "."
            return []
        if cid not in seen:
            seen.add(cid)
            out.append((cid, role or None))
    return out


def _actor_may_manage(actor_role, target_role, new_role=None):
    """Owners manage everyone. Administrators manage everyone except owners and cannot create owners."""
    if actor_role == "tenant_owner":
        return True
    if target_role == "tenant_owner" or new_role == "tenant_owner":
        return False
    return actor_role == "tenant_admin"


def _active_owners(con, tid):
    return D.row(con, "SELECT COUNT(*) AS n FROM organisation_members m JOIN users u ON u.id = m.user_id WHERE m.organisation_id = ? "
                      "AND m.access_role = 'tenant_owner' AND m.status = 'active' AND u.status = 'active'", (tid,))["n"]


def update_member(con, user, tid, uid, data, ip=None):
    _, me = _tenant(con, user, tid, "tenant.users.manage")
    e = {}
    role = S.clean_enum(data.get("role"), "role", e, R.ROLE_IDS)
    scope = S.clean_enum(data.get("company_scope"), "company_scope", e, ["all", "assigned"])
    status = S.clean_enum(data.get("status"), "status", e, ["active", "suspended"])
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = D.row(con, "SELECT * FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        if not t:
            raise NotFound()
        if uid == user["id"]:
            raise S.ValidationError({"user": "You cannot change your own role or status. Ask another owner or administrator."})
        if not _actor_may_manage(me["access_role"], t["access_role"], role):
            raise AC.Denied("Only an owner can change an owner, or make someone an owner.")
        new_role = role or t["access_role"]
        new_scope = "all" if new_role in R.TENANT_WIDE else (scope or t["company_scope"])
        new_status = status or t["status"]
        losing_owner = t["access_role"] == "tenant_owner" and t["status"] == "active" and (new_role != "tenant_owner" or new_status != "active")
        if losing_owner and _active_owners(con, tid) <= 1:
            raise S.ValidationError({"role": "An organisation must keep at least one active owner. Make someone else an owner first."})
        con.execute("UPDATE organisation_members SET access_role = ?, company_scope = ?, status = ?, updated_at = ? WHERE organisation_id = ? AND user_id = ?",
                    (new_role, new_scope, new_status, D.now(), tid, uid))
        if new_role in R.TENANT_WIDE:
            con.execute("DELETE FROM company_memberships WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        changes = {k: [t[c], v] for k, c, v in (("role", "access_role", new_role), ("company_scope", "company_scope", new_scope),
                                                ("status", "status", new_status)) if t[c] != v}
        if changes:
            D.audit(con, user["id"], None, "member.update", "user", uid, changes, ip, tid)
    return users(con, user, tid)


def set_member_companies(con, user, tid, uid, data, ip=None):
    _tenant(con, user, tid, "company.members.manage")
    e = {}
    items = _clean_assignment(con, tid, data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        t = D.row(con, "SELECT * FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        if not t:
            raise NotFound()
        if t["access_role"] in R.TENANT_WIDE:
            raise S.ValidationError({"companies": "Owners and administrators always have every company."})
        before = {r["company_id"]: r["role_id"] for r in D.rows(con, "SELECT company_id, role_id FROM company_memberships WHERE organisation_id = ? AND user_id = ?", (tid, uid))}
        con.execute("DELETE FROM company_memberships WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        for cid, role in items:
            con.execute("INSERT INTO company_memberships(id, organisation_id, company_id, user_id, role_id, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                        (D.new_id(), tid, cid, uid, role, user["id"], D.now()))
        after = dict(items)
        for cid in set(before) | set(after):
            if before.get(cid, "-") != after.get(cid, "-"):
                D.audit(con, user["id"], cid, "company_access.revoke" if cid not in after else "company_access.grant", "user", uid,
                        {"role": after.get(cid)}, ip, tid)
    return users(con, user, tid)


def remove_member(con, user, tid, uid, ip=None):
    """Removes a membership (cascades to company access). Anyone may leave; removing others needs tenant.users.manage."""
    _, me = _tenant(con, user, tid)
    leaving = uid == user["id"]
    if not leaving:
        AC.require_tenant(con, user, tid, "tenant.users.manage")
    with D.transaction(con):
        t = D.row(con, "SELECT * FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        if not t:
            raise NotFound()
        if not leaving and not _actor_may_manage(me["access_role"], t["access_role"]):
            raise AC.Denied("Only an owner can remove an owner.")
        if t["access_role"] == "tenant_owner" and t["status"] == "active" and _active_owners(con, tid) <= 1:
            raise S.ValidationError({"user": "The last owner cannot leave or be removed. Make someone else an owner first."})
        con.execute("DELETE FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (tid, uid))
        # their open tasks in this organisation go back to unassigned (history keeps the record)
        for tk in D.rows(con, "SELECT t.id, t.company_id FROM compliance_tasks t JOIN companies c ON c.id = t.company_id "
                              "WHERE c.organisation_id = ? AND t.assigned_user_id = ?", (tid, uid)):
            con.execute("UPDATE compliance_tasks SET assigned_user_id = NULL, updated_at = ? WHERE id = ?", (D.now(), tk["id"]))
            con.execute("INSERT INTO compliance_history(id, company_id, task_id, user_id, action, previous_value, new_value, reason, at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), tk["company_id"], tk["id"], user["id"], "task.assigned", uid, None,
                                                      "Member left or was removed from the organisation", D.now()))
        D.audit(con, user["id"], None, "member.leave" if leaving else "member.remove", "user", uid, {"role": t["access_role"]}, ip, tid)
    return {"ok": True}


# ---------------------------------------------------------------- invitations
def _send_invitation(con, tid, inv_id, email, token, inviter, app_url):
    """E-mails the link when SMTP is configured; otherwise returns it so the inviter can pass it on (the link alone
    grants nothing: the invitee must sign in with this verified email address to accept)."""
    from . import notify as N
    o = D.row(con, "SELECT name FROM organisations WHERE id = ?", (tid,))
    link = f"{app_url.rstrip('/')}/#invite={token}" if app_url else f"/#invite={token}"
    ch = N.email_channel()
    sent = False
    if ch.configured:
        try:
            ch.send_text(email, f"{inviter['name']} invited you to {o['name']}",
                         f"{inviter['name']} invited you to join {o['name']} on Legally on Track.\n\nAccept the invitation: {link}\n\n"
                         f"Sign in (or create your account) with this email address, {email}. The invitation expires in {INVITE_DAYS} days.\n"
                         "If you did not expect this, ignore this message.\n")
            sent = True
        except OSError:
            sent = False
    return {"email_sent": sent, "link": None if sent else link}


def invite(con, user, tid, data, app_url, ip=None):
    _, me = _tenant(con, user, tid, "tenant.users.invite")
    e = {}
    email = S.clean_text(data.get("email"), "email", e, required=True, max_len=254, pattern=S.EMAIL_RE, pattern_msg="Enter a valid email address.")
    role = S.clean_enum(data.get("role"), "role", e, R.ROLE_IDS, required=True)
    scope = S.clean_enum(data.get("company_scope") or "assigned", "company_scope", e, ["all", "assigned"])
    items = _clean_assignment(con, tid, data, e)
    if e:
        raise S.ValidationError(e)
    email = email.lower()
    if role in R.TENANT_WIDE:
        scope, items = "all", []
    if not _actor_may_manage(me["access_role"], None, role):
        raise AC.Denied("Only an owner can invite another owner.")
    if scope == "assigned" and not items:
        raise S.ValidationError({"companies": "Choose at least one company, or give access to all companies."})
    token = secrets.token_urlsafe(32)
    ts = _now_dt()
    with D.transaction(con):
        if D.row(con, "SELECT 1 FROM organisation_members m JOIN users u ON u.id = m.user_id WHERE m.organisation_id = ? AND u.email = ?", (tid, email)):
            raise S.ValidationError({"email": "This person is already a member of the organisation."})
        con.execute("UPDATE tenant_invitations SET status = 'cancelled', closed_at = ? WHERE organisation_id = ? AND email = ? AND status = 'pending' "
                    "AND expires_at <= ?", (D.now(), tid, email, D.now()))
        if D.row(con, "SELECT 1 FROM tenant_invitations WHERE organisation_id = ? AND email = ? AND status = 'pending'", (tid, email)):
            raise S.ValidationError({"email": "An invitation to this address is already waiting. Resend it instead."})
        if D.row(con, "SELECT COUNT(*) AS n FROM tenant_invitations WHERE organisation_id = ? AND status = 'pending'", (tid,))["n"] >= MAX_PENDING_INVITES:
            raise S.ValidationError({"email": "Too many invitations are waiting. Cancel some first."})
        iid = D.new_id()
        con.execute("INSERT INTO tenant_invitations(id, organisation_id, email, role_id, company_scope, token_hash, status, invited_by, created_at, "
                    "expires_at, last_sent_at, send_count) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (iid, tid, email, role, scope, S.token_id(token), "pending", user["id"], ts.isoformat(),
                     (ts + dt.timedelta(days=INVITE_DAYS)).isoformat(), ts.isoformat(), 1))
        for cid, crole in items:
            con.execute("INSERT INTO invitation_companies(invitation_id, organisation_id, company_id, role_id) VALUES (?,?,?,?)", (iid, tid, cid, crole))
        D.audit(con, user["id"], None, "invitation.create", "invitation", iid,
                {"email": email, "role": role, "company_scope": scope, "companies": [c for c, _ in items]}, ip, tid)
    out = _send_invitation(con, tid, iid, email, token, user, app_url)
    return {"invitation_id": iid, **out}


def resend(con, user, tid, iid, app_url, ip=None):
    _tenant(con, user, tid, "tenant.users.invite")
    token = secrets.token_urlsafe(32)
    ts = _now_dt()
    with D.transaction(con):
        i = D.row(con, "SELECT * FROM tenant_invitations WHERE id = ? AND organisation_id = ? AND status = 'pending'", (iid, tid))
        if not i:
            raise NotFound()
        con.execute("UPDATE tenant_invitations SET token_hash = ?, expires_at = ?, last_sent_at = ?, send_count = send_count + 1 WHERE id = ?",
                    (S.token_id(token), (ts + dt.timedelta(days=INVITE_DAYS)).isoformat(), ts.isoformat(), iid))
        D.audit(con, user["id"], None, "invitation.resend", "invitation", iid, {"email": i["email"]}, ip, tid)
    return {"invitation_id": iid, **_send_invitation(con, tid, iid, i["email"], token, user, app_url)}


def cancel(con, user, tid, iid, ip=None):
    _tenant(con, user, tid, "tenant.users.invite")
    with D.transaction(con):
        i = D.row(con, "SELECT * FROM tenant_invitations WHERE id = ? AND organisation_id = ? AND status = 'pending'", (iid, tid))
        if not i:
            raise NotFound()
        con.execute("UPDATE tenant_invitations SET status = 'cancelled', closed_by = ?, closed_at = ? WHERE id = ?", (user["id"], D.now(), iid))
        D.audit(con, user["id"], None, "invitation.cancel", "invitation", iid, {"email": i["email"]}, ip, tid)
    return {"ok": True}


def _find_invitation(con, user, iid=None, token=None):
    if token is not None:
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            raise NotFound()
        i = D.row(con, "SELECT * FROM tenant_invitations WHERE token_hash = ?", (S.token_id(token),))
    else:
        i = D.row(con, "SELECT * FROM tenant_invitations WHERE id = ?", (iid,)) if isinstance(iid, str) else None
    if not i or i["status"] != "pending" or i["expires_at"] <= D.now():
        raise NotFound()
    # the decisive check: only the person the invitation was sent to, with a Keycloak-verified address
    if not user["email_verified"]:
        raise AC.Denied("Verify your email address first (check your inbox for the verification link), then accept the invitation.")
    if i["email"] != user["email"].lower():
        raise AC.Denied("This invitation was sent to a different email address. Sign in with that address to accept it.")
    if D.row(con, "SELECT status FROM organisations WHERE id = ?", (i["organisation_id"],))["status"] != "active":
        raise NotFound()
    return i


def accept(con, user, iid=None, token=None, ip=None):
    with D.transaction(con):
        i = _find_invitation(con, user, iid, token)
        if D.row(con, "SELECT 1 FROM organisation_members WHERE organisation_id = ? AND user_id = ?", (i["organisation_id"], user["id"])):
            raise S.ValidationError({"invitation": "You are already a member of this organisation."})
        ts = D.now()
        con.execute("INSERT INTO organisation_members(id, organisation_id, user_id, access_role, company_scope, status, invited_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), i["organisation_id"], user["id"], i["role_id"], i["company_scope"], "active",
                                                   i["invited_by"], ts, ts))
        for ic in D.rows(con, "SELECT ic.* FROM invitation_companies ic JOIN companies c ON c.id = ic.company_id "
                              "WHERE ic.invitation_id = ? AND c.company_status = 'active'", (i["id"],)):
            con.execute("INSERT INTO company_memberships(id, organisation_id, company_id, user_id, role_id, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                        (D.new_id(), i["organisation_id"], ic["company_id"], user["id"], ic["role_id"], i["invited_by"], ts))
        con.execute("UPDATE tenant_invitations SET status = 'accepted', accepted_by = ?, accepted_at = ? WHERE id = ?", (user["id"], ts, i["id"]))
        D.audit(con, user["id"], None, "invitation.accept", "invitation", i["id"], {"role": i["role_id"]}, ip, i["organisation_id"])
    return {"organisation_id": i["organisation_id"]}


def decline(con, user, iid, ip=None):
    with D.transaction(con):
        i = _find_invitation(con, user, iid)
        con.execute("UPDATE tenant_invitations SET status = 'declined', closed_by = ?, closed_at = ? WHERE id = ?", (user["id"], D.now(), i["id"]))
        D.audit(con, user["id"], None, "invitation.decline", "invitation", i["id"], None, ip, i["organisation_id"])
    return {"ok": True}


# ---------------------------------------------------------------- companies of the organisation
def companies(con, user, tid):
    from .store import list_companies
    _tenant(con, user, tid)
    cs = list_companies(con, user, tid)
    if AC.can_tenant(con, user, tid, "company.members.manage"):
        counts = {r["company_id"]: r["n"] for r in D.rows(con, "SELECT company_id, COUNT(*) AS n FROM company_memberships WHERE organisation_id = ? "
                                                                "GROUP BY company_id", (tid,))}
        wide = D.row(con, "SELECT COUNT(*) AS n FROM organisation_members WHERE organisation_id = ? AND status = 'active' AND company_scope = 'all'", (tid,))["n"]
        for c in cs:
            c["people"] = counts.get(c["id"], 0) + wide
    return {"companies": [{k: c.get(k) for k in ("id", "company_name", "cin", "company_type", "incorporation_date", "registered_state", "is_sample",
                                                  "my_role", "my_role_label", "permissions", "people", "created_at")} for c in cs],
            "can_create": AC.can_tenant(con, user, tid, "company.create")}


def company_people(con, user, tid, cid):
    """Who can access one company and why (organisation-wide access or an assignment)."""
    from .store import company_for
    _tenant(con, user, tid)
    c = company_for(con, user, cid)
    if c["organisation_id"] != tid:
        raise NotFound()
    AC.require_tenant(con, user, tid, "tenant.users.read")
    out = []
    for m in AC.company_members(con, c):
        cm = D.row(con, "SELECT role_id FROM company_memberships WHERE company_id = ? AND user_id = ?", (cid, m["id"]))
        out.append({**m, "via": "assignment" if cm else "organisation"})
    return {"company": {"id": c["id"], "company_name": c["company_name"]}, "people": out}


# ---------------------------------------------------------------- role permissions
def roles(con, user, tid):
    _tenant(con, user, tid, "tenant.users.read")
    matrix = []
    for rid, label, desc, scope, rank in R.ROLES:
        eff = AC.role_perms(con, tid, rid)
        matrix.append({"role": rid, "label": label, "description": desc, "editable": rid not in R.NOT_EDITABLE,
                       "permissions": sorted(eff), "defaults": sorted(R.DEFAULTS[rid])})
    return {"roles": matrix, "permissions": [{"id": p[0], "label": p[1], "module": p[2], "configurable": p[3]} for p in R.PERMISSIONS],
            "can_edit": AC.can_tenant(con, user, tid, "tenant.roles.manage")}


def set_role_permissions(con, user, tid, role, data, ip=None):
    _tenant(con, user, tid, "tenant.roles.manage")
    if role not in R.ROLE_IDS:
        raise NotFound()
    if role in R.NOT_EDITABLE:
        raise S.ValidationError({"role": "Owner and administrator permissions cannot be changed."})
    wanted = data.get("permissions")
    if not isinstance(wanted, dict):
        raise S.ValidationError({"permissions": "Send {permission: true|false}."})
    bad = [p for p in wanted if p not in R.CONFIGURABLE or not isinstance(wanted[p], bool)]
    if bad:
        raise S.ValidationError({"permissions": "These permissions cannot be changed by an organisation: " + ", ".join(map(str, bad[:10]))})
    with D.transaction(con):
        for p, on in wanted.items():
            default = p in R.DEFAULTS[role]
            if on == default:
                con.execute("DELETE FROM tenant_role_permissions WHERE organisation_id = ? AND role_id = ? AND permission_id = ?", (tid, role, p))
            else:
                con.execute("INSERT INTO tenant_role_permissions(organisation_id, role_id, permission_id, effect, updated_by, updated_at) VALUES (?,?,?,?,?,?) "
                            "ON CONFLICT(organisation_id, role_id, permission_id) DO UPDATE SET effect = excluded.effect, updated_by = excluded.updated_by, "
                            "updated_at = excluded.updated_at", (tid, role, p, "grant" if on else "revoke", user["id"], D.now()))
        D.audit(con, user["id"], None, "role.permissions", "role", role, wanted, ip, tid)
    return roles(con, user, tid)


# ---------------------------------------------------------------- audit log
def audit(con, user, tid, query):
    _tenant(con, user, tid)
    full = AC.can_tenant(con, user, tid, "audit_logs.read")
    where, args = ["a.organisation_id = ?"], [tid]
    if not full:
        from .store import list_companies
        allowed = [c["id"] for c in list_companies(con, user, tid) if "audit_logs.read_company" in c["permissions"]]
        if not allowed:
            raise AC.Denied("Your role does not allow viewing the audit log.")
        where.append(f"a.company_id IN ({','.join('?' * len(allowed))})")
        args += allowed
    cid = (query.get("company", [None])[0] or "")[:64]
    if cid:
        where.append("a.company_id = ?")
        args.append(cid)
    act = (query.get("action", [None])[0] or "")[:60]
    if act:
        where.append("a.action LIKE ?")
        args.append(act.replace("%", "") + "%")
    try:
        limit = max(1, min(500, int(query.get("limit", ["200"])[0])))
    except ValueError:
        limit = 200
    rows = D.rows(con, "SELECT a.id, a.at, a.user_id, u.name AS user_name, u.email AS user_email, a.company_id, c.company_name, a.action, "
                       "a.entity AS resource_type, a.entity_id AS resource_id, a.detail_json, a.ip FROM audit_log a "
                       "LEFT JOIN users u ON u.id = a.user_id LEFT JOIN companies c ON c.id = a.company_id "
                       f"WHERE {' AND '.join(where)} ORDER BY a.at DESC, a.rowid DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["detail"] = D.jload(r.pop("detail_json"))
    return {"events": rows, "scope": "organisation" if full else "companies"}
