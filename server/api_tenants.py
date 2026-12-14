"""HTTP routes for organisations (tenants). Business logic and authorisation are in server/tenancy.py.

  /api/tenants                                   my organisations; create one
  /api/tenants/{tid}                             details; update
  /api/tenants/{tid}/users[/{uid}[/companies]]   members, role/status, company access, removal
  /api/tenants/{tid}/invitations[/{iid}[/resend]] invite, resend, cancel
  /api/tenants/{tid}/companies[/{cid}/people]    companies of the organisation, who can access one
  /api/tenants/{tid}/roles[/{role}]              role permission matrix and tenant changes
  /api/tenants/{tid}/audit                       audit log
  /api/invitations[/{iid}/(accept|decline)], /api/invitations/accept  (the invitee's side)
"""
from __future__ import annotations

from . import store as ST
from . import tenancy as TN
from .api import ID, route

ROLE = r"([a-z_]{3,40})"


def _app_url(h):
    p = h.app.oidc
    return p.cfg.app_url if p else ""


@route("GET", "/api/tenants")
def t_list(h, ctx):
    h.json(200, {"tenants": TN.my_tenants(ctx["con"], ctx["user"]), "invitations": TN.my_invitations(ctx["con"], ctx["user"])})


@route("POST", "/api/tenants")
def t_create(h, ctx):
    h.app.register_limit.check(ctx["ip"])
    o = ST.create_tenant(ctx["con"], ctx["user"], ctx["body"].get("name"), ctx["ip"])
    h.json(201, TN.get(ctx["con"], ctx["user"], o["id"]))


@route("GET", f"/api/tenants/{ID}")
def t_get(h, ctx, tid):
    h.json(200, TN.get(ctx["con"], ctx["user"], tid))


@route("PUT", f"/api/tenants/{ID}")
def t_put(h, ctx, tid):
    h.json(200, TN.update(ctx["con"], ctx["user"], tid, ctx["body"], ctx["ip"]))


@route("GET", f"/api/tenants/{ID}/users")
def t_users(h, ctx, tid):
    h.json(200, TN.users(ctx["con"], ctx["user"], tid))


@route("PUT", f"/api/tenants/{ID}/users/{ID}")
def t_user_put(h, ctx, tid, uid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.update_member(ctx["con"], ctx["user"], tid, uid, ctx["body"], ctx["ip"]))


@route("PUT", f"/api/tenants/{ID}/users/{ID}/companies")
def t_user_companies(h, ctx, tid, uid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.set_member_companies(ctx["con"], ctx["user"], tid, uid, ctx["body"], ctx["ip"]))


@route("DELETE", f"/api/tenants/{ID}/users/{ID}")
def t_user_del(h, ctx, tid, uid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.remove_member(ctx["con"], ctx["user"], tid, uid, ctx["ip"]))


@route("POST", f"/api/tenants/{ID}/invitations")
def t_invite(h, ctx, tid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(201, TN.invite(ctx["con"], ctx["user"], tid, ctx["body"], _app_url(h), ctx["ip"]))


@route("POST", f"/api/tenants/{ID}/invitations/{ID}/resend")
def t_invite_resend(h, ctx, tid, iid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.resend(ctx["con"], ctx["user"], tid, iid, _app_url(h), ctx["ip"]))


@route("DELETE", f"/api/tenants/{ID}/invitations/{ID}")
def t_invite_cancel(h, ctx, tid, iid):
    h.json(200, TN.cancel(ctx["con"], ctx["user"], tid, iid, ctx["ip"]))


@route("GET", f"/api/tenants/{ID}/companies")
def t_companies(h, ctx, tid):
    h.json(200, TN.companies(ctx["con"], ctx["user"], tid))


@route("POST", f"/api/tenants/{ID}/companies")
def t_company_create(h, ctx, tid):
    TN._tenant(ctx["con"], ctx["user"], tid)
    h.json(201, ST.create_company(ctx["con"], ctx["kb"], ctx["user"], ctx["body"], ctx["ip"], tenant_id=tid))


@route("GET", f"/api/tenants/{ID}/companies/{ID}/people")
def t_company_people(h, ctx, tid, cid):
    h.json(200, TN.company_people(ctx["con"], ctx["user"], tid, cid))


@route("GET", f"/api/tenants/{ID}/roles")
def t_roles(h, ctx, tid):
    h.json(200, TN.roles(ctx["con"], ctx["user"], tid))


@route("PUT", f"/api/tenants/{ID}/roles/{ROLE}")
def t_role_put(h, ctx, tid, role):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.set_role_permissions(ctx["con"], ctx["user"], tid, role, ctx["body"], ctx["ip"]))


@route("GET", f"/api/tenants/{ID}/audit")
def t_audit(h, ctx, tid):
    h.json(200, TN.audit(ctx["con"], ctx["user"], tid, ctx["query"]))


# ---------------------------------------------------------------- the invitee
@route("GET", "/api/invitations")
def inv_mine(h, ctx):
    h.json(200, {"invitations": TN.my_invitations(ctx["con"], ctx["user"])})


@route("POST", "/api/invitations/accept")
def inv_accept_token(h, ctx):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.accept(ctx["con"], ctx["user"], token=ctx["body"].get("token"), ip=ctx["ip"]))


@route("POST", f"/api/invitations/{ID}/accept")
def inv_accept(h, ctx, iid):
    h.app.sensitive_limit.check(ctx["ip"])
    h.json(200, TN.accept(ctx["con"], ctx["user"], iid=iid, ip=ctx["ip"]))


@route("POST", f"/api/invitations/{ID}/decline")
def inv_decline(h, ctx, iid):
    h.json(200, TN.decline(ctx["con"], ctx["user"], iid, ctx["ip"]))
