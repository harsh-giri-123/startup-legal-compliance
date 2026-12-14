"""Phase 4 HTTP routes: directors, shareholders and the share ledger, meetings, resolutions, document repository,
document generator, corporate events and template review (platform administrators).

Every company route resolves the company with store.company_for() (organisation membership; 404 otherwise); every change
checks the user's role in the service it calls. Ids sent by the browser are only looked up inside that company.
"""
from __future__ import annotations


from . import corporate_events as CE
from . import doc_templates as TPL
from . import documents as DOC
from . import directors as DIR
from . import evidence as EV
from . import meetings as MT
from . import shares as SH
from . import store as ST
from .api import ID, route
from .api_p3 import _co, _q

ACT = r"([a-z_]{3,20})"


def _args(ctx, cid):
    return ctx["con"], ctx["kb"], ctx["user"], _co(ctx, cid)


# ---------------------------------------------------------------- directors
@route("GET", f"/api/companies/{ID}/directors")
def dir_dash(h, ctx, cid):
    h.json(200, DIR.dashboard(*_args(ctx, cid)))


# writes use /board and /share-register: /directors and /shareholders POST/PUT/DELETE are the Phase 2 profile routes
@route("POST", f"/api/companies/{ID}/board")
def dir_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, DIR.add(con, kb, user, c, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/directors/{ID}")
def dir_get(h, ctx, cid, did):
    h.json(200, DIR.profile(*_args(ctx, cid), did))


@route("PUT", f"/api/companies/{ID}/board/{ID}")
def dir_put(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DIR.update(con, kb, user, c, did, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/board/{ID}/resign")
def dir_resign(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DIR.resign(con, kb, user, c, did, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/director-events/{ID}/{ACT}")
def dir_event(h, ctx, cid, eid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DIR.advance(con, kb, user, c, eid, action, ctx["body"], ctx["ip"]))


# ---------------------------------------------------------------- shareholders and the share ledger
# Reads: GET /shareholders (overview), /cap-table, /shareholders/history (timeline), /shareholders/compare, /shareholders/snapshots,
# /shareholders/reconcile, /shareholders/reports/<kind>.<csv|pdf>, /shareholders/{id}, /share-transactions[?filters], /share-transactions/{id}
def _date_q(ctx, key):
    from . import security as S
    v = _q(ctx, key, 10)
    if not v:
        return None
    e = {}
    d = S.clean_date(v, key, e)
    if e:
        raise S.ValidationError(e)
    return d


@route("GET", f"/api/companies/{ID}/shareholders")
def sh_dash(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    out = SH.dashboard(con, kb, user, c)
    d = _date_q(ctx, "as_of")
    if d:
        out["as_of"] = {"date": d, "register": SH.cap_table(con, c["id"], d)}
    h.json(200, out)


@route("GET", f"/api/companies/{ID}/cap-table")
def cap_table(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, SH.cap_table(ctx["con"], c["id"], _date_q(ctx, "as_of")))


@route("GET", f"/api/companies/{ID}/shareholders/history")
def sh_hist(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, {"history": SH.history(ctx["con"], c["id"])})


@route("GET", f"/api/companies/{ID}/shareholders/compare")
def sh_compare(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, SH.compare(ctx["con"], c["id"], _q(ctx, "from", 10), _q(ctx, "to", 10)))


@route("GET", f"/api/companies/{ID}/shareholders/snapshots")
def sh_snaps(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, {"snapshots": SH.snapshots(ctx["con"], c["id"])})


@route("POST", f"/api/companies/{ID}/shareholders/snapshots")
def sh_snap_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, {"id": SH.take_snapshot(con, user, c, ctx["body"], ctx["ip"])})


@route("GET", f"/api/companies/{ID}/shareholders/reconcile")
def sh_reconcile(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, SH.reconcile(ctx["con"], c["id"]))


@route("GET", f"/api/companies/{ID}/shareholders/reports/(cap-table|historical|holdings|transactions|changes|classes)\\.(csv|pdf)")
def sh_report(h, ctx, cid, kind, fmt):
    import re
    from . import db as D
    from . import share_reports as RP
    c = _co(ctx, cid)
    q = {k: _q(ctx, k, 100) for k in ("as_of", "from", "to", "type", "status", "shareholder_id", "search", "date_from", "date_to")}
    title, meta, heads, rows = RP.build(ctx["con"], c, kind, {k: v for k, v in q.items() if v})
    body = RP.to_csv(title, meta, heads, rows) if fmt == "csv" else RP.to_pdf(c, title, meta, heads, rows)
    with D.transaction(ctx["con"]):
        D.audit(ctx["con"], ctx["user"]["id"], c["id"], "shares.report", "company", c["id"], {"report": kind, "format": fmt}, ctx["ip"])
    name = (re.sub(r"[^A-Za-z0-9]+", "-", c["company_name"]).strip("-")[:60] or "company") + f"-{kind}.{fmt}"
    h.send(200, body, "text/csv; charset=utf-8" if fmt == "csv" else "application/pdf",
           (("Content-Disposition", f'attachment; filename="{name}"'), ("Cache-Control", "no-store")))


@route("POST", f"/api/companies/{ID}/share-register/holders")
def sh_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, {"id": SH.add_holder(con, user, c, ctx["body"], ctx["ip"])})


@route("GET", f"/api/companies/{ID}/shareholders/{ID}")
def sh_get(h, ctx, cid, sid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, SH.holder_detail(con, c, sid, user))


@route("PUT", f"/api/companies/{ID}/share-register/holders/{ID}")
def sh_put(h, ctx, cid, sid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, SH.update_holder(con, user, c, sid, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/share-transactions")
def tx_list(h, ctx, cid):
    c = _co(ctx, cid)
    q = {k: _q(ctx, k, 100) for k in ("search", "type", "status", "shareholder_id", "date_from", "date_to")}
    h.json(200, {"transactions": SH.transactions(ctx["con"], c["id"], {k: v for k, v in q.items() if v}), "options": SH.options()})


@route("POST", f"/api/companies/{ID}/share-transactions")
def tx_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, SH.record(con, kb, user, c, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/share-transactions/opening")
def tx_opening(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, SH.confirm_opening(con, kb, user, c, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/share-transactions/{ID}")
def tx_get(h, ctx, cid, tid):
    h.json(200, SH.tx_detail(*_args(ctx, cid), tid))


@route("PUT", f"/api/companies/{ID}/share-transactions/{ID}")
def tx_put(h, ctx, cid, tid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, SH.update(con, kb, user, c, tid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/share-transactions/{ID}/{ACT}")
def tx_act(h, ctx, cid, tid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, SH.transition(con, kb, user, c, tid, action, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/share-classes")
def cls_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, {"id": SH.save_class(con, user, c, ctx["body"], None, ctx["ip"])})


@route("PUT", f"/api/companies/{ID}/share-classes/{ID}")
def cls_put(h, ctx, cid, clid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, {"id": SH.save_class(con, user, c, ctx["body"], clid, ctx["ip"])})


# ---------------------------------------------------------------- meetings and resolutions
@route("GET", f"/api/companies/{ID}/meetings")
def mt_dash(h, ctx, cid):
    h.json(200, MT.dashboard(*_args(ctx, cid)))


@route("POST", f"/api/companies/{ID}/meetings")
def mt_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    mid = MT.create(con, kb, user, c, ctx["body"], ctx["ip"])
    h.json(201, MT.detail(con, kb, user, c, mid))


@route("GET", f"/api/companies/{ID}/meetings/{ID}")
def mt_get(h, ctx, cid, mid):
    h.json(200, MT.detail(*_args(ctx, cid), mid))


@route("PUT", f"/api/companies/{ID}/meetings/{ID}")
def mt_put(h, ctx, cid, mid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.update(con, kb, user, c, mid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/meetings/{ID}/agenda/{ACT}")
def mt_agenda(h, ctx, cid, mid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.agenda(con, kb, user, c, mid, action, ctx["body"], ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/meetings/{ID}/attendance")
def mt_att(h, ctx, cid, mid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.attendance(con, kb, user, c, mid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/meetings/{ID}/status/{ACT}")
def mt_status(h, ctx, cid, mid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.set_status(con, kb, user, c, mid, action, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/meetings/{ID}/minutes/{ACT}")
def mt_minutes(h, ctx, cid, mid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.minutes(con, kb, user, c, mid, action, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/governance")
def gov_get(h, ctx, cid):
    h.json(200, MT.governance_view(ctx["con"], _co(ctx, cid)))


@route("PUT", f"/api/companies/{ID}/governance")
def gov_put(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.save_governance(con, user, c, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/resolutions")
def res_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    rid = MT.create_resolution(con, kb, user, c, ctx["body"], ctx["ip"])
    h.json(201, MT.resolution_detail(con, kb, user, c, rid))


@route("GET", f"/api/companies/{ID}/resolutions/{ID}")
def res_get(h, ctx, cid, rid):
    h.json(200, MT.resolution_detail(*_args(ctx, cid), rid))


@route("PUT", f"/api/companies/{ID}/resolutions/{ID}")
def res_put(h, ctx, cid, rid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.update_resolution(con, kb, user, c, rid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/resolutions/{ID}/{ACT}")
def res_act(h, ctx, cid, rid, action):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, MT.resolution_action(con, kb, user, c, rid, action, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/corporate-events")
def ce_list(h, ctx, cid):
    h.json(200, {"events": CE.listing(ctx["con"], _co(ctx, cid))})


# ---------------------------------------------------------------- documents
@route("GET", f"/api/companies/{ID}/documents")
def doc_list(h, ctx, cid):
    c = _co(ctx, cid)
    q = {k: _q(ctx, k, 100) for k in ("search", "category", "doc_type", "record_type", "record_id", "date_from", "date_to", "sort")}
    out = DOC.listing(ctx["con"], ctx["user"], c, {k: v for k, v in q.items() if v})
    out["max_bytes"] = EV.MAX_BYTES
    h.json(200, out)


@route("GET", f"/api/companies/{ID}/documents/records")
def doc_records(h, ctx, cid):
    h.json(200, DOC.record_options(ctx["con"], _co(ctx, cid)))


@route("GET", f"/api/companies/{ID}/documents/{ID}")
def doc_get(h, ctx, cid, did):
    c = _co(ctx, cid)
    h.json(200, DOC.detail(ctx["con"], ctx["user"], c, did))


def _doc_upload(h, ctx, cid):
    c = _co(ctx, cid)
    data = h.raw_body(EV.MAX_BYTES)
    links = []
    if _q(ctx, "link_type") and _q(ctx, "link_id"):
        links = [{"type": _q(ctx, "link_type"), "id": _q(ctx, "link_id")}]
    form = {"doc_type": _q(ctx, "doc_type"), "category": _q(ctx, "category"), "title": _q(ctx, "title", 150),
            "description": _q(ctx, "description", 500), "replaces": _q(ctx, "replaces", 40), "links": links}
    h.json(201, DOC.upload(ctx["con"], h.app.db_path, ctx["user"], c, data, _q(ctx, "name", 200), form, ctx["ip"]))


_doc_upload.raw = True
route("POST", f"/api/companies/{ID}/documents")(_doc_upload)


@route("POST", f"/api/companies/{ID}/documents/{ID}/links")
def doc_link(h, ctx, cid, did):
    c = _co(ctx, cid)
    h.json(200, DOC.link(ctx["con"], ctx["user"], c, did, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/documents/{ID}/unlink")
def doc_unlink(h, ctx, cid, did):
    c = _co(ctx, cid)
    h.json(200, DOC.unlink(ctx["con"], ctx["user"], c, did, ctx["body"], ctx["ip"]))


# ---------------------------------------------------------------- generator
@route("GET", f"/api/companies/{ID}/templates")
def tpl_list(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, {"templates": TPL.registry(ctx["con"], c), "generated": TPL.generated_list(ctx["con"], c),
                 "statuses": TPL.STATUS, "review_statuses": TPL.DOC_REVIEW})


@route("GET", f"/api/companies/{ID}/templates/(TPL-[A-Z0-9-]{{3,30}})")
def tpl_get(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, TPL.prefill(ctx["con"], c, tid, _q(ctx, "record_id", 40)))


@route("POST", f"/api/companies/{ID}/templates/(TPL-[A-Z0-9-]{{3,30}})/generate")
def tpl_gen(h, ctx, cid, tid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, TPL.generate(con, h.app.db_path, kb, user, c, tid, ctx["body"], ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/generated/{ID}")
def gen_mark(h, ctx, cid, gid):
    c = _co(ctx, cid)
    h.json(200, TPL.mark_generated(ctx["con"], ctx["user"], c, gid, ctx["body"], ctx["ip"]))


# ---------------------------------------------------------------- template review (platform administrators)
@route("GET", "/api/admin/templates", admin=True)
def adm_tpl(h, ctx):
    h.json(200, {"templates": [{**t, "history": TPL.review_history(ctx["con"], t["id"])} for t in TPL.registry(ctx["con"])],
                 "statuses": TPL.STATUS})


@route("PUT", "/api/admin/templates/(TPL-[A-Z0-9-]{3,30})", admin=True)
def adm_tpl_review(h, ctx, tid):
    h.json(200, TPL.set_review(ctx["con"], ctx["user"], tid, ctx["body"], ctx["ip"]))
