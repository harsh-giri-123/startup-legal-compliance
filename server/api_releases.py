"""HTTP routes for version information and release management. Logic and validation are in server/releases.py.

Every signed-in user (read-only):
  GET  /api/version                              this server: running version, environment, build, its release notes
  GET  /api/releases                             published releases, newest first, with categorised notes

Platform administrators only (admin=True: platform_super_admin writes, platform_support reads; organisation roles never
reach these routes, whatever they are):
  GET  /api/admin/releases                       all releases incl. the draft, current version, suggested next versions
  POST /api/admin/releases                       new draft {release_type, version?, manual_reason?, release_name, release_date, summary, notes}
  GET|PUT|DELETE /api/admin/releases/{id}        read; edit or discard a draft (published releases: 422, they never change)
  POST /api/admin/releases/{id}/publish          {confirm: true}
  POST /api/admin/releases/{id}/amendments       correction to a published release {note, reason}; appended, never edited
  GET|POST /api/admin/deployments                registry; record a deployment
  GET|PUT /api/admin/deployments/{id}            detail with history; correct metadata {..., reason}

Future CI (Jenkins): the same POST /api/admin/deployments with a bearer token of a Keycloak service account holding a
platform role. Such records are marked source "api". See docs/releases/README.md.
"""
from __future__ import annotations

from . import releases as REL
from .api import ID, route


@route("GET", "/api/version")
def version_info(h, ctx):
    h.json(200, REL.about(ctx["con"]))


@route("GET", "/api/releases")
def release_history(h, ctx):
    h.json(200, {"releases": REL.public_history(ctx["con"])})


@route("GET", "/api/admin/releases", admin=True)
def rel_list(h, ctx):
    h.json(200, REL.admin_list(ctx["con"]))


@route("POST", "/api/admin/releases", admin=True)
def rel_create(h, ctx):
    h.json(201, REL.create(ctx["con"], ctx["user"], ctx["body"], ctx["ip"]))


@route("GET", f"/api/admin/releases/{ID}", admin=True)
def rel_get(h, ctx, rid):
    h.json(200, REL.admin_get(ctx["con"], rid))


@route("PUT", f"/api/admin/releases/{ID}", admin=True)
def rel_put(h, ctx, rid):
    h.json(200, REL.update(ctx["con"], ctx["user"], rid, ctx["body"], ctx["ip"]))


@route("DELETE", f"/api/admin/releases/{ID}", admin=True)
def rel_del(h, ctx, rid):
    h.json(200, REL.discard(ctx["con"], ctx["user"], rid, ctx["ip"]))


@route("POST", f"/api/admin/releases/{ID}/publish", admin=True)
def rel_publish(h, ctx, rid):
    h.json(200, REL.publish(ctx["con"], ctx["user"], rid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/admin/releases/{ID}/amendments", admin=True)
def rel_amend(h, ctx, rid):
    h.json(201, REL.amend(ctx["con"], ctx["user"], rid, ctx["body"], ctx["ip"]))


@route("GET", "/api/admin/deployments", admin=True)
def dep_list(h, ctx):
    h.json(200, REL.deployments(ctx["con"]))


@route("POST", "/api/admin/deployments", admin=True)
def dep_create(h, ctx):
    source = "api" if ctx.get("auth_kind") == "bearer" else "manual"
    h.json(201, REL.record_deployment(ctx["con"], ctx["user"], ctx["body"], ctx["ip"], source=source))


@route("GET", f"/api/admin/deployments/{ID}", admin=True)
def dep_get(h, ctx, did):
    h.json(200, REL.deployment_detail(ctx["con"], did))


@route("PUT", f"/api/admin/deployments/{ID}", admin=True)
def dep_put(h, ctx, did):
    h.json(200, REL.correct_deployment(ctx["con"], ctx["user"], did, ctx["body"], ctx["ip"]))
