"""Phase 3 HTTP routes: tasks, dashboard, calendar, evidence, notifications, history, team members, jobs.

Every company route resolves the company with store.company_for() (organisation membership; 404 otherwise) and every
change checks the user's role (server/access.py). Task, evidence and user ids sent by the browser are only used to
look rows up *inside* that company.
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import quote

from . import access as AC
from . import calendar_svc as CAL
from . import db as D
from . import evidence as EV
from . import notify as N
from . import store as ST
from . import tasks as T
from . import worker as W
from .api import ID, route


def _q(ctx, k, max_len=40):
    v = ctx["query"].get(k, [None])[0]
    return v[:max_len] if v else None


def _filters(ctx):
    f = {k: _q(ctx, k) for k in ("category", "status", "priority", "financial_year", "assigned")}
    f["assignee"] = _q(ctx, "assignee", 80)
    return {k: v for k, v in f.items() if v}


def _co(ctx, cid):
    return ST.company_for(ctx["con"], ctx["user"], cid)


def _filename(company, suffix):
    return (re.sub(r"[^A-Za-z0-9]+", "-", company["company_name"]).strip("-")[:60] or "company") + suffix


# ---------------------------------------------------------------- tasks
@route("GET", f"/api/companies/{ID}/dashboard")
def dashboard(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, T.dashboard(ctx["con"], ctx["kb"], ctx["user"], c, filters=_filters(ctx)))


@route("GET", f"/api/companies/{ID}/tasks")
def tasks_list(h, ctx, cid):
    c = _co(ctx, cid)
    rows = T.list_tasks(ctx["con"], ctx["kb"], ctx["user"], c, _filters(ctx))
    all_rows = T.list_tasks(ctx["con"], ctx["kb"], ctx["user"], c)
    h.json(200, {"tasks": rows, "filters": {
        "financial_years": sorted({r["financial_year"] for r in all_rows if r["financial_year"]}, reverse=True),
        "categories": [{"value": k, "label": v} for k, v in T.CATEGORY_LABEL.items()],
        "statuses": [{"value": "open", "label": "All open"}] + [{"value": k, "label": T.STATUS_LABEL[k]} for k in ("overdue",) + T.STATUSES],
        "priorities": [{"value": k, "label": v} for k, v in T.PRIORITY_LABEL.items()],
        "assignees": [{"value": "none", "label": "Unassigned"}] +
                     [{"value": f"{a['kind']}:{a['id']}", "label": a["name"]} for a in T.assignees(ctx["con"], c)]},
        "role": AC.role_for(ctx["con"], ctx["user"], c)})


@route("POST", f"/api/companies/{ID}/tasks/sync")
def tasks_sync(h, ctx, cid):
    c = _co(ctx, cid)
    AC.require(ctx["con"], ctx["user"], c, "company.edit")
    with D.transaction(ctx["con"]):
        st = T.sync(ctx["con"], ctx["kb"], c["id"], ctx["user"]["id"], reason="Refreshed by a user")
    h.json(200, {k: v for k, v in st.items() if k != "new_ids"})


@route("GET", f"/api/companies/{ID}/tasks/{ID}")
def task_get(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.task_detail(ctx["con"], ctx["kb"], ctx["user"], c, tid))


@route("PUT", f"/api/companies/{ID}/tasks/{ID}/status")
def task_status(h, ctx, cid, tid):
    c = _co(ctx, cid)
    b = ctx["body"]
    h.json(200, T.set_status(ctx["con"], ctx["kb"], ctx["user"], c, tid, b.get("status"), b.get("reason"), ctx["ip"]))


@route("POST", f"/api/companies/{ID}/tasks/{ID}/complete")
def task_complete(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.complete(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/tasks/{ID}/reopen")
def task_reopen(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.reopen(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["body"].get("reason"), ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/tasks/{ID}/assignee")
def task_assign(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.assign(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/tasks/{ID}/notes")
def task_note(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(201, T.add_note(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["body"].get("note"), ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/tasks/{ID}/event-date")
def task_event_date(h, ctx, cid, tid):
    c = _co(ctx, cid)
    b = ctx["body"]
    h.json(200, T.set_event_date(ctx["con"], ctx["kb"], ctx["user"], c, tid, b.get("anchor"), b.get("date"), ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/tasks/{ID}/evidence-policy")
def task_policy(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.set_evidence_policy(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["body"].get("policy"), ctx["ip"]))


@route("POST", f"/api/companies/{ID}/tasks/{ID}/verify")
def task_verify(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, T.verify(ctx["con"], ctx["kb"], ctx["user"], c, tid, ctx["ip"]))


@route("GET", f"/api/companies/{ID}/tasks/{ID}/history")
def task_hist(h, ctx, cid, tid):
    c = _co(ctx, cid)
    T._task(ctx["con"], c["id"], tid)
    h.json(200, {"history": T.task_history(ctx["con"], c, tid)})


@route("GET", f"/api/companies/{ID}/compliance-history")
def comp_hist(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, {"history": T.company_history(ctx["con"], c, 500, _q(ctx, "action", 30)),
                 "actions": [{"value": k, "label": v} for k, v in T.ACTION_LABEL.items()]})


# ---------------------------------------------------------------- evidence
def _upload(h, ctx, cid, tid):
    c = _co(ctx, cid)
    data = h.raw_body(EV.MAX_BYTES)
    eid = EV.upload(ctx["con"], h.app.db_path, ctx["user"], c, tid, data, _q(ctx, "name", 200), _q(ctx, "category"),
                    _q(ctx, "description", 500), ctx["ip"], replaces=_q(ctx, "replaces", 40))
    h.json(201, {"id": eid, "task": T.task_detail(ctx["con"], ctx["kb"], ctx["user"], c, tid)})


_upload.raw = True
route("POST", f"/api/companies/{ID}/tasks/{ID}/evidence")(_upload)


@route("GET", f"/api/companies/{ID}/evidence")
def ev_list(h, ctx, cid):
    c = _co(ctx, cid)
    docs = EV.company_documents(ctx["con"], c)
    for d in docs:
        d["category_label"] = T.EVIDENCE_LABEL.get(d["document_category"], d["document_category"])
    h.json(200, {"documents": docs, "categories": [{"value": k, "label": v} for k, v in T.EVIDENCE_CATEGORIES],
                 "max_bytes": EV.MAX_BYTES})


def _serve(h, ctx, cid, eid, inline):
    c = _co(ctx, cid)
    e, data = EV.read(ctx["con"], h.app.db_path, c, eid)
    if inline and e["file_type"] not in EV.PREVIEWABLE:
        inline = False
    disp = ("inline" if inline else "attachment") + f"; filename*=UTF-8''{quote(e['file_name'])}"
    with D.transaction(ctx["con"]):
        D.audit(ctx["con"], ctx["user"]["id"], c["id"], "evidence.preview" if inline else "evidence.download", "evidence", e["id"], None, ctx["ip"])
    h.send(200, data, EV.MIME[e["file_type"]], (("Content-Disposition", disp), ("Cache-Control", "private, no-store")))


@route("GET", f"/api/companies/{ID}/evidence/{ID}/download")
def ev_download(h, ctx, cid, eid):
    _serve(h, ctx, cid, eid, False)


@route("GET", f"/api/companies/{ID}/evidence/{ID}/preview")
def ev_preview(h, ctx, cid, eid):
    _serve(h, ctx, cid, eid, True)


@route("PUT", f"/api/companies/{ID}/evidence/{ID}")
def ev_update(h, ctx, cid, eid):
    c = _co(ctx, cid)
    EV.update_meta(ctx["con"], ctx["user"], c, eid, ctx["body"], ctx["ip"])
    h.json(200, {"ok": True})


@route("DELETE", f"/api/companies/{ID}/evidence/{ID}")
def ev_delete(h, ctx, cid, eid):
    c = _co(ctx, cid)
    EV.delete(ctx["con"], h.app.db_path, ctx["user"], c, eid, _q(ctx, "reason", 300), ctx["ip"])
    h.json(200, {"ok": True})


# ---------------------------------------------------------------- calendar
def _int(ctx, k, lo, hi, default):
    v = _q(ctx, k, 6)
    return int(v) if v and v.isdigit() and lo <= int(v) <= hi else default


@route("GET", f"/api/companies/{ID}/calendar/month")
def cal_month(h, ctx, cid):
    c = _co(ctx, cid)
    t = dt.date.today()
    h.json(200, CAL.month(ctx["con"], ctx["kb"], ctx["user"], c, _int(ctx, "year", 2000, 2100, t.year), _int(ctx, "month", 1, 12, t.month), _filters(ctx)))


@route("GET", f"/api/companies/{ID}/calendar/year")
def cal_year(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, CAL.year_view(ctx["con"], ctx["kb"], ctx["user"], c, _int(ctx, "year", 2000, 2100, dt.date.today().year), _filters(ctx)))


@route("GET", f"/api/companies/{ID}/calendar/upcoming")
def cal_upcoming(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, {"groups": CAL.upcoming(ctx["con"], ctx["kb"], ctx["user"], c, filters=_filters(ctx))})


@route("GET", f"/api/companies/{ID}/calendar/timeline")
def cal_timeline(h, ctx, cid):
    c = _co(ctx, cid)
    t = dt.date.today()

    def day(k, default):
        v = _q(ctx, k, 10)
        try:
            d = dt.date.fromisoformat(v) if v else default
        except ValueError:
            d = default
        return d if dt.date(2000, 1, 1) <= d <= dt.date(2100, 12, 31) else default
    start = day("start", dt.date(t.year if t.month >= 4 else t.year - 1, 4, 1))
    end = day("end", dt.date(start.year + 1, 3, 31))
    if end < start or (end - start).days > 366 * 4:   # at most four years per request
        end = min(dt.date(start.year + 4, start.month, 1) - dt.timedelta(days=1), dt.date(2100, 12, 31))
    h.json(200, CAL.timeline(ctx["con"], ctx["kb"], ctx["user"], c, start.isoformat(), end.isoformat(), _filters(ctx)))


@route("GET", f"/api/companies/{ID}/calendar/export\\.(csv|ics|pdf)")
def cal_export(h, ctx, cid, fmt):
    c = _co(ctx, cid)
    f = _filters(ctx)
    if fmt == "csv":
        body, ctype = CAL.export_csv(ctx["con"], ctx["kb"], ctx["user"], c, f), "text/csv; charset=utf-8"
    elif fmt == "ics":
        body, ctype = CAL.export_ics(ctx["con"], ctx["kb"], ctx["user"], c, h.headers.get("Host", "").split(":")[0], f), "text/calendar; charset=utf-8"
    else:
        body, ctype = CAL.export_pdf(ctx["con"], ctx["kb"], ctx["user"], c, f), "application/pdf"
    with D.transaction(ctx["con"]):
        D.audit(ctx["con"], ctx["user"]["id"], c["id"], "calendar.export", "company", c["id"], {"format": fmt}, ctx["ip"])
    h.send(200, body, ctype, (("Content-Disposition", f'attachment; filename="{_filename(c, "-compliance." + fmt)}"'),
                              ("Cache-Control", "no-store")))


# ---------------------------------------------------------------- notifications
@route("GET", "/api/notifications")
def notif_list(h, ctx):
    h.json(200, N.listing(ctx["con"], ctx["user"], limit=_int(ctx, "limit", 1, 200, 50), unread_only=_q(ctx, "unread") == "1",
                          category=_q(ctx, "category", 20) or None, org=_q(ctx, "org", 64) or None, before=_q(ctx, "before", 120) or None))


@route("POST", "/api/notifications/read")
def notif_read(h, ctx):
    b = ctx["body"]
    ids = b.get("ids")
    h.json(200, N.mark_read(ctx["con"], ctx["user"], ids if isinstance(ids, list) else None,
                            category=b.get("category") if isinstance(b.get("category"), str) else None,
                            org=b.get("org") if isinstance(b.get("org"), str) else None))


@route("POST", "/api/notifications/unread")
def notif_unread(h, ctx):
    ids = ctx["body"].get("ids")
    h.json(200, N.mark_unread(ctx["con"], ctx["user"], ids if isinstance(ids, list) else None))


@route("GET", "/api/notifications/preferences")
def notif_prefs(h, ctx):
    h.json(200, {**N.prefs(ctx["con"], ctx["user"]["id"]), "email_available": N.email_channel().configured})


@route("PUT", "/api/notifications/preferences")
def notif_prefs_put(h, ctx):
    h.json(200, N.save_prefs(ctx["con"], ctx["user"], ctx["body"]))


# ---------------------------------------------------------------- team members
@route("GET", f"/api/companies/{ID}/members")
def members(h, ctx, cid):
    """People who can access this company. Membership itself is managed under /api/tenants/{tid}/users (invitations)."""
    c = _co(ctx, cid)
    con, u = ctx["con"], ctx["user"]
    h.json(200, {"members": [{**m, "membership": "owner" if m["access_role"] == "tenant_owner" else "member"} for m in AC.company_members(con, c)],
                 "roles": [{"value": r, "label": AC.ROLE_LABEL[r]} for r in AC.ROLES], "tenant_id": c["organisation_id"],
                 "my_role": AC.role_for(con, u, c), "can_manage": AC.can_tenant(con, u, c["organisation_id"], "tenant.users.manage")})


# ---------------------------------------------------------------- administration: jobs and task debugging
@route("GET", "/api/admin/jobs", admin=True)
def adm_jobs(h, ctx):
    con = ctx["con"]
    h.json(200, {"runs": D.rows(con, "SELECT * FROM job_runs ORDER BY started_at DESC LIMIT 30"),
                 "deliveries": D.rows(con, "SELECT channel, status, COUNT(*) AS n FROM notification_deliveries GROUP BY channel, status"),
                 "email_configured": N.email_channel().configured,
                 "lock": D.row(con, "SELECT * FROM job_locks WHERE name = 'compliance-jobs'")})


@route("POST", "/api/admin/jobs/run", admin=True)
def adm_jobs_run(h, ctx):
    out = W.run_jobs(h.app.db_path, ctx["kb"], force_sync=bool(ctx["body"].get("force")))
    with D.transaction(ctx["con"]):
        D.audit(ctx["con"], ctx["user"]["id"], None, "admin.jobs_run", None, None, out, ctx["ip"])
    h.json(200, out)


@route("GET", f"/api/admin/companies/{ID}/tasks", admin=True)
def adm_tasks(h, ctx, cid):
    con = ctx["con"]
    if not D.row(con, "SELECT 1 FROM companies WHERE id = ?", (cid,)):
        raise ST.NotFound()
    rows = D.rows(con, "SELECT id, legal_obligation_id, period_key, task_type, authority, applicability_status, statutory_due_date, "
                       "deadline_state, deadline_rule_id, deadline_rule_version, deadline_json, anchors_json, status, hold_reason, "
                       "kb_version, completion_source, is_simulated FROM compliance_tasks WHERE company_id = ? ORDER BY legal_obligation_id, period_key", (cid,))
    for r in rows:
        r["deadline"] = D.jload(r.pop("deadline_json"))
        r["anchors"] = D.jload(r.pop("anchors_json"))
    with D.transaction(con):
        D.audit(con, ctx["user"]["id"], cid, "admin.view_tasks", "company", cid, None, ctx["ip"])
    h.json(200, {"tasks": rows})

