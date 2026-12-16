"""Phase 4 HTTP routes: directors, shareholders and the share ledger, meetings, resolutions, document repository,
document generation engine (server/docgen.py), corporate events and template administration (platform template roles).

Every company route resolves the company with store.company_for() (organisation membership; 404 otherwise); every change
checks the user's role in the service it calls. Ids sent by the browser are only looked up inside that company.
"""
from __future__ import annotations


from . import corporate_events as CE
from . import doc_templates as TPL
from . import docgen as GEN
from . import documents as DOC
from . import decisions as DEC
from . import directors as DIR
from . import evidence as EV
from . import founders as FO
from . import meetings as MT
from . import resolution_templates as RT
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


# Founder Ownership Setup (server/founders.py): a proposed split, kept apart from the ledger until it is converted
@route("GET", f"/api/companies/{ID}/founder-ownership")
def fo_get(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, FO.get(con, user, c))


@route("PUT", f"/api/companies/{ID}/founder-ownership")
def fo_put(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, FO.save(con, user, c, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/founder-ownership/conversion-preview")
def fo_preview(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, FO.preview(con, user, c, ctx["body"]))


@route("POST", f"/api/companies/{ID}/founder-ownership/convert")
def fo_convert(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, FO.convert(con, kb, user, c, ctx["body"], ctx["ip"]))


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


# ---------------------------------------------------------------- document generation engine (server/docgen.py)
TID = r"(TPL-[A-Z0-9-]{2,40})"


def _gen_body(ctx):
    """GET parameters of the wizard: record.<slot>=id, input.<key>=value, document_date, place, signatory_id, version_id."""
    q = ctx["query"]
    body = {"records": {k[7:]: v[0] for k, v in q.items() if k.startswith("record.") and v},
            "inputs": {k[6:]: v[0] for k, v in q.items() if k.startswith("input.") and v}}
    for k in ("record_id", "document_date", "place", "signatory_id", "version_id", "exceptional_reason"):
        if _q(ctx, k, 500):
            body[k] = _q(ctx, k, 500)
    return body


@route("GET", f"/api/companies/{ID}/templates")
def tpl_list(h, ctx, cid):
    c = _co(ctx, cid)
    h.json(200, GEN.library(ctx["con"], ctx["user"], c))


@route("GET", f"/api/companies/{ID}/templates/{TID}")
def tpl_get(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, GEN.prepare(ctx["con"], h.app.db_path, ctx["user"], c, tid, _gen_body(ctx)))


@route("POST", f"/api/companies/{ID}/templates/{TID}/check")
def tpl_check(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(200, GEN.prepare(ctx["con"], h.app.db_path, ctx["user"], c, tid, ctx["body"]))


@route("POST", f"/api/companies/{ID}/templates/{TID}/generate")
def tpl_gen(h, ctx, cid, tid):
    c = _co(ctx, cid)
    h.json(201, GEN.generate(ctx["con"], h.app.db_path, ctx["user"], c, tid, ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}/generated")
def gen_list(h, ctx, cid):
    c = _co(ctx, cid)
    q = {k: _q(ctx, k, 100) for k in ("status", "template", "search", "include_archived")}
    h.json(200, GEN.listing(ctx["con"], ctx["user"], c, {k: v for k, v in q.items() if v}))


@route("GET", f"/api/companies/{ID}/generated/{ID}")
def gen_get(h, ctx, cid, gid):
    c = _co(ctx, cid)
    h.json(200, GEN.detail(ctx["con"], h.app.db_path, ctx["user"], c, gid))


@route("POST", f"/api/companies/{ID}/generated/{ID}/regenerate")
def gen_regen(h, ctx, cid, gid):
    c = _co(ctx, cid)
    h.json(201, GEN.regenerate(ctx["con"], h.app.db_path, ctx["user"], c, gid, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/generated/{ID}/reproduce")
def gen_repro(h, ctx, cid, gid):
    c = _co(ctx, cid)
    h.json(200, GEN.reproduce(ctx["con"], h.app.db_path, ctx["user"], c, gid))


def _gen_edited(h, ctx, cid, gid):
    c = _co(ctx, cid)
    data = h.raw_body(EV.MAX_BYTES)
    h.json(200, GEN.upload_edited(ctx["con"], h.app.db_path, ctx["user"], c, gid, data, _q(ctx, "name", 200), ctx["ip"]))


_gen_edited.raw = True
route("POST", f"/api/companies/{ID}/generated/{ID}/edited")(_gen_edited)


@route("POST", f"/api/companies/{ID}/generated/{ID}/{ACT}")
def gen_act(h, ctx, cid, gid, action):
    c = _co(ctx, cid)
    h.json(200, GEN.review_action(ctx["con"], ctx["user"], c, gid, action, ctx["body"], ctx["ip"]))


# ---------------------------------------------------------------- template administration (platform template managers / reviewers)
@route("GET", "/api/admin/templates", admin="templates")
def adm_tpl(h, ctx):
    q = {k: _q(ctx, k, 100) for k in ("search", "category", "status")}
    out = TPL.admin_list(ctx["con"], {k: v for k, v in q.items() if v})
    roles = set(ctx["user"]["platform_roles"].split())
    from . import rbac as R
    out["can_manage"] = bool(roles & R.TEMPLATE_MANAGERS)
    out["can_review"] = bool(roles & R.TEMPLATE_REVIEWERS)
    h.json(200, out)


@route("POST", "/api/admin/templates", admin="templates")
def adm_tpl_create(h, ctx):
    h.json(201, TPL.create(ctx["con"], h.app.db_path, ctx["user"], ctx["body"], ctx["ip"]))


@route("GET", f"/api/admin/templates/{TID}", admin="templates")
def adm_tpl_get(h, ctx, tid):
    h.json(200, TPL.admin_detail(ctx["con"], tid))


@route("POST", f"/api/admin/templates/{TID}/versions", admin="templates")
def adm_tpl_newver(h, ctx, tid):
    h.json(201, TPL.new_version(ctx["con"], h.app.db_path, ctx["user"], tid, ctx["body"], ctx["ip"]))


@route("GET", f"/api/admin/template-versions/{ID}", admin="templates")
def adm_ver_get(h, ctx, vid):
    h.json(200, TPL.version_detail(ctx["con"], h.app.db_path, vid, ctx["user"]))


@route("PUT", f"/api/admin/template-versions/{ID}", admin="templates")
def adm_ver_put(h, ctx, vid):
    h.json(200, TPL.update_version(ctx["con"], h.app.db_path, ctx["user"], vid, ctx["body"], ctx["ip"]))


def _adm_ver_upload(h, ctx, vid):
    data = h.raw_body(EV.MAX_BYTES)
    h.json(200, TPL.upload_file(ctx["con"], h.app.db_path, ctx["user"], vid, data, _q(ctx, "name", 200), ctx["ip"]))


_adm_ver_upload.raw = True
route("POST", f"/api/admin/template-versions/{ID}/file", admin="templates")(_adm_ver_upload)


@route("GET", f"/api/admin/template-versions/{ID}/file", admin="templates")
def adm_ver_file(h, ctx, vid):
    v = TPL.get_version(ctx["con"], vid)
    data = TPL.read_file(h.app.db_path, v["file_sha256"])
    h.send(200, data, EV.MIME["docx"], (("Content-Disposition", f'attachment; filename="{v["template_id"]}-{v["version_number"]}.docx"'),
                                         ("Cache-Control", "private, no-store")))


@route("POST", f"/api/admin/template-versions/{ID}/validate", admin="templates")
def adm_ver_validate(h, ctx, vid):
    h.json(200, TPL.run_validation(ctx["con"], h.app.db_path, ctx["user"], vid))


@route("GET", f"/api/admin/template-versions/{ID}/preview", admin="templates")
def adm_ver_preview(h, ctx, vid):
    fmt = _q(ctx, "format", 10)
    out = TPL.preview(ctx["con"], h.app.db_path, ctx["user"], vid, fmt if fmt in ("docx", "pdf") else None)
    if isinstance(out, bytes):
        h.send(200, out, EV.MIME[fmt], (("Content-Disposition", f'attachment; filename="template-preview-sample.{fmt}"'), ("Cache-Control", "private, no-store")))
    else:
        h.json(200, out)


@route("POST", f"/api/admin/template-versions/{ID}/{ACT}", admin="templates")
def adm_ver_act(h, ctx, vid, action):
    h.json(200, TPL.action(ctx["con"], h.app.db_path, ctx["user"], vid, action, ctx["body"], ctx["ip"]))


@route("PUT", f"/api/admin/templates/{TID}", admin="templates")
def adm_tpl_put(h, ctx, tid):
    TPL.get_template(ctx["con"], tid)
    raise ST.Forbidden("Templates are changed through their versions: edit the draft version, or create a new version.")


# ---------------------------------------------------------------- guided resolutions, decisions, meeting sources
@route("GET", f"/api/companies/{ID}/resolutions/overview")
def res_overview(h, ctx, cid):
    h.json(200, DEC.overview(*_args(ctx, cid)))


@route("GET", f"/api/companies/{ID}/resolutions/templates")
def res_templates(h, ctx, cid):
    h.json(200, RT.catalogue(ctx["con"], _co(ctx, cid)))


@route("POST", f"/api/companies/{ID}/resolutions/draft")
def res_draft(h, ctx, cid):
    h.json(200, RT.draft(ctx["con"], _co(ctx, cid), ctx["body"]))


@route("GET", f"/api/companies/{ID}/decisions")
def dec_list(h, ctx, cid):
    h.json(200, {"decisions": DEC.listing(ctx["con"], _co(ctx, cid))})


@route("POST", f"/api/companies/{ID}/decisions")
def dec_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, DEC.detail(con, user, c, DEC.create(con, user, c, ctx["body"], ctx["ip"])))


@route("GET", f"/api/companies/{ID}/decisions/{ID}")
def dec_get(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DEC.detail(con, user, c, did))


@route("PUT", f"/api/companies/{ID}/decisions/{ID}")
def dec_put(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DEC.update(con, user, c, did, ctx["body"], ctx["ip"]))


@route("POST", f"/api/companies/{ID}/decisions/{ID}/convert")
def dec_convert(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    rid = DEC.convert(con, kb, user, c, did, ctx["body"], ctx["ip"])
    h.json(201, MT.resolution_detail(con, kb, user, c, rid))


@route("POST", f"/api/companies/{ID}/decisions/{ID}/documents")
def dec_doc(h, ctx, cid, did):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, DEC.attach_document(con, user, c, did, ctx["body"].get("document_id"), ctx["ip"]))


@route("GET", f"/api/companies/{ID}/meeting-sources")
def src_list(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(200, {"sources": DEC.sources(con, user, c, _q(ctx, "meeting_id", 32)), "types": DEC.SOURCE_TYPES,
                 "available": sorted(DEC.SOURCE_AVAILABLE)})


@route("POST", f"/api/companies/{ID}/meeting-sources")
def src_add(h, ctx, cid):
    con, kb, user, c = _args(ctx, cid)
    h.json(201, DEC.add_source(con, user, c, ctx["body"], ctx["ip"]))
