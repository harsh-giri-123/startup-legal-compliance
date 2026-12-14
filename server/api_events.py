"""Corporate events HTTP routes (schema v7): dashboard, event detail, actions through the source module, manual retry,
the event type registry, and platform monitoring.

Company routes resolve the company with store.company_for() (404 outside the user's companies); the services check
events.read / events.process / governance.manage. Platform routes need a platform role (admin=True: super admin and support,
support read-only).
"""
from __future__ import annotations

from . import corporate_events as CE
from . import event_processor as P
from . import event_registry as ER
from .api import ID, route
from .api_p3 import _co, _q

ACT = r"([a-z_]{3,20})"


@route("GET", f"/api/companies/{ID}/events")
def ev_dash(h, ctx, cid):
    q = {k: _q(ctx, k, 100) for k in ("category", "status", "type", "source", "legal", "priority", "from", "to", "q", "page", "attention")}
    h.json(200, CE.dashboard(ctx["con"], ctx["user"], _co(ctx, cid), {k: v for k, v in q.items() if v}))


@route("GET", f"/api/companies/{ID}/events/{ID}")
def ev_get(h, ctx, cid, eid):
    h.json(200, CE.detail(ctx["con"], ctx["user"], _co(ctx, cid), eid))


@route("POST", f"/api/companies/{ID}/events/{ID}/source/{ACT}")
def ev_source(h, ctx, cid, eid, action):
    h.json(200, CE.act_via_source(ctx["con"], ctx["kb"], ctx["user"], _co(ctx, cid), eid, action, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/events/{ID}/retry")
def ev_retry(h, ctx, cid, eid):
    c = _co(ctx, cid)
    sub = ctx["body"].get("subscriber") if isinstance(ctx["body"].get("subscriber"), str) else None
    P.retry(ctx["con"], ctx["kb"], ctx["user"], c, eid, sub, ctx["ip"])
    h.json(200, CE.detail(ctx["con"], ctx["user"], c, eid))


@route("GET", "/api/event-types")
def ev_types(h, ctx):
    h.json(200, {"types": ER.public(), "subscribers": ER.SUBSCRIBERS, "statuses": ER.STATUSES, "legal": ER.LEGAL,
                 "categories": ER.CATEGORIES})


@route("GET", "/api/admin/events", admin=True)
def ev_admin(h, ctx):
    h.json(200, CE.platform_overview(ctx["con"]))


@route("POST", f"/api/admin/event-subscribers/{ID}", admin=True)
def ev_admin_sub(h, ctx, sid):
    h.json(200, CE.set_subscriber(ctx["con"], ctx["user"], sid, ctx["body"].get("enabled"), ctx["ip"]))
