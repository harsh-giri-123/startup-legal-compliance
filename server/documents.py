"""Corporate document repository (Phase 4, Part 5) on the Phase 3 evidence store.

One store for every company document: task evidence, uploads from the repository, signed minutes and generated drafts.
A document can be linked to several records (document_links). Replacing a document keeps every earlier version
(superseded, file kept). Files are read only through the company's access check (protected downloads).
"""
from __future__ import annotations

from . import access as AC
from . import db as D
from . import evidence as EV
from . import security as S
from . import store as ST
from .tasks import EVIDENCE_LABEL

RECORD_TYPES = {"task": "Compliance task", "director": "Director", "director_event": "Director change", "shareholder": "Shareholder",
                "share_transaction": "Share transaction", "meeting": "Meeting", "resolution": "Resolution", "corporate_event": "Corporate event",
                "company": "Company"}
SOURCE_LABEL = {"upload": "Uploaded", "generated": "Generated", "sample": "Sample (fictional)"}
SORTS = {"newest": "e.uploaded_at DESC", "oldest": "e.uploaded_at ASC", "name": "COALESCE(e.title, e.file_name) COLLATE NOCASE ASC"}


def _record_names(con, company_id):
    """Display names for linked records (never internal ids)."""
    n = {}
    for r in D.rows(con, "SELECT id, task_title, period_label FROM compliance_tasks WHERE company_id = ?", (company_id,)):
        n[("task", r["id"])] = r["task_title"] + (f" – {r['period_label']}" if r["period_label"] else "")
    for r in D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (company_id,)):
        n[("director", r["id"])] = r["full_name"]
    for r in D.rows(con, "SELECT e.id, e.event_type, COALESCE(d.full_name, e.proposed_name) AS name FROM director_events e "
                         "LEFT JOIN company_directors d ON d.id = e.director_id WHERE e.company_id = ?", (company_id,)):
        n[("director_event", r["id"])] = f"{'Appointment' if r['event_type'] == 'appointment' else 'Resignation'} of {r['name']}"
    for r in D.rows(con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (company_id,)):
        n[("shareholder", r["id"])] = r["shareholder_name"]
    for r in D.rows(con, "SELECT id, ref_no, transaction_type, COALESCE(effective_date, transaction_date) AS d FROM share_transactions WHERE company_id = ?",
                    (company_id,)):
        n[("share_transaction", r["id"])] = f"SH-{r['ref_no']:03d} {r['transaction_type'].replace('_', ' ').capitalize()} ({r['d']})"
    for r in D.rows(con, "SELECT id, title, meeting_date FROM meetings WHERE company_id = ?", (company_id,)):
        n[("meeting", r["id"])] = f"{r['title']} ({r['meeting_date']})"
    for r in D.rows(con, "SELECT id, title FROM resolutions WHERE company_id = ?", (company_id,)):
        n[("resolution", r["id"])] = r["title"]
    for r in D.rows(con, "SELECT id, company_name FROM companies WHERE id = ?", (company_id,)):
        n[("company", r["id"])] = r["company_name"]
    for r in D.rows(con, "SELECT id, summary FROM corporate_events WHERE company_id = ?", (company_id,)):
        n[("corporate_event", r["id"])] = r["summary"]
    return n


def _links(con, company_id, doc_ids, names=None):
    names = names if names is not None else _record_names(con, company_id)
    out = {d: [] for d in doc_ids}
    if not doc_ids:
        return out
    for l in D.rows(con, f"SELECT document_id, record_type, record_id FROM document_links WHERE company_id = ? AND document_id IN ({','.join('?' * len(doc_ids))})",
                    (company_id, *doc_ids)):
        out[l["document_id"]].append({"type": l["record_type"], "type_label": RECORD_TYPES[l["record_type"]], "id": l["record_id"],
                                      "name": names.get((l["record_type"], l["record_id"])) or RECORD_TYPES[l["record_type"]]})
    return out


def _row(e, links, names):
    lk = list(links.get(e["id"], []))
    if e["task_id"] and not any(l["type"] == "task" and l["id"] == e["task_id"] for l in lk):
        lk.insert(0, {"type": "task", "type_label": RECORD_TYPES["task"], "id": e["task_id"], "name": names.get(("task", e["task_id"])) or "Compliance task"})
    return {"id": e["id"], "name": e["title"] or e["file_name"], "file_name": e["file_name"], "file_type": e["file_type"], "size": e["file_size"],
            "category": e["repo_category"] or EV.REPO_OF.get(e["document_category"], "compliance"),
            "category_label": EV.REPO_LABEL.get(e["repo_category"] or EV.REPO_OF.get(e["document_category"], "compliance")),
            "doc_type": e["document_category"], "doc_type_label": EVIDENCE_LABEL.get(e["document_category"], e["document_category"]),
            "description": e["description"], "uploaded_at": e["uploaded_at"], "uploader": e.get("uploader"), "version": e["version_no"] or 1,
            "source": e["source"] or "upload", "source_label": SOURCE_LABEL.get(e["source"] or "upload"),
            "verification_status": e["verification_status"], "sample": bool(e["is_sample"]), "links": lk,
            "previewable": e["file_type"] in EV.PREVIEWABLE, "superseded_at": e["superseded_at"]}


BASE = ("SELECT e.*, u.name AS uploader FROM evidence e LEFT JOIN users u ON u.id = e.uploaded_by "
        "WHERE e.company_id = ? AND e.deleted_at IS NULL")


def listing(con, user, company, q=None):
    """Repository list (current versions). q: search, category, doc_type, record_type, record_id, date_from, date_to, sort."""
    q = q or {}
    e = {}
    where, args = [BASE + " AND e.superseded_at IS NULL"], [company["id"]]
    if q.get("search"):
        s = S.clean_text(q.get("search"), "search", e, max_len=100)
        like = "%" + (s or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("AND (e.title LIKE ? ESCAPE '\\' OR e.file_name LIKE ? ESCAPE '\\' OR e.description LIKE ? ESCAPE '\\')")
        args += [like, like, like]
    if q.get("category"):
        cat = S.clean_enum(q.get("category"), "category", e, list(EV.REPO_LABEL))
        where.append("AND e.repo_category = ?")
        args.append(cat)
    if q.get("doc_type"):
        dt_ = S.clean_enum(q.get("doc_type"), "doc_type", e, list(EVIDENCE_LABEL))
        where.append("AND e.document_category = ?")
        args.append(dt_)
    for k, op in (("date_from", ">="), ("date_to", "<=")):
        if q.get(k):
            d = S.clean_date(q.get(k), k, e)
            where.append(f"AND substr(e.uploaded_at, 1, 10) {op} ?")
            args.append(d)
    if q.get("record_type"):
        rt = S.clean_enum(q.get("record_type"), "record_type", e, list(RECORD_TYPES))
        where.append("AND (e.id IN (SELECT document_id FROM document_links WHERE record_type = ? AND record_id = ?)" +
                     (" OR e.task_id = ?)" if rt == "task" else ")"))
        args += [rt, str(q.get("record_id") or "")] + ([str(q.get("record_id") or "")] if rt == "task" else [])
    if e:
        raise S.ValidationError(e)
    sort = SORTS.get(q.get("sort") or "newest", SORTS["newest"])
    rows = D.rows(con, " ".join(where) + f" ORDER BY {sort} LIMIT 1000", args)
    names = _record_names(con, company["id"])
    links = _links(con, company["id"], [r["id"] for r in rows], names)
    docs = [_row(r, links, names) for r in rows]
    counts = {k: 0 for k in EV.REPO_LABEL}
    for r in D.rows(con, BASE + " AND e.superseded_at IS NULL", (company["id"],)):
        counts[r["repo_category"] or EV.REPO_OF.get(r["document_category"], "compliance")] += 1
    return {"documents": docs, "categories": [{"value": k, "label": v, "count": counts[k]} for k, v in EV.REPO_CATEGORIES],
            "doc_types": [{"value": k, "label": v, "category": EV.REPO_OF.get(k, "compliance")} for k, v in EVIDENCE_LABEL.items()],
            "record_types": RECORD_TYPES, "can_manage": AC.can(con, user, company, "documents.manage")}


def for_records(con, company, pairs):
    """Current documents linked to any of the (record_type, record_id) pairs (or attached to one of the tasks)."""
    pairs = [(t, i) for t, i in pairs if i]
    if not pairs:
        return []
    cond = " OR ".join("(record_type = ? AND record_id = ?)" for _ in pairs)
    args = [x for p in pairs for x in p]
    tasks = [i for t, i in pairs if t == "task"]
    sql = BASE + f" AND e.superseded_at IS NULL AND (e.id IN (SELECT document_id FROM document_links WHERE company_id = ? AND ({cond}))"
    sql += (f" OR e.task_id IN ({','.join('?' * len(tasks))}))" if tasks else ")") + " ORDER BY e.uploaded_at DESC"
    rows = D.rows(con, sql, (company["id"], company["id"], *args, *tasks))
    names = _record_names(con, company["id"])
    links = _links(con, company["id"], [r["id"] for r in rows], names)
    return [_row(r, links, names) for r in rows]


def detail(con, user, company, doc_id):
    e = EV._get(con, company, doc_id)
    root = e["root_id"] or e["id"]
    versions = D.rows(con, BASE + " AND (e.root_id = ? OR e.id = ?) ORDER BY e.version_no DESC", (company["id"], root, root))
    names = _record_names(con, company["id"])
    links = _links(con, company["id"], [v["id"] for v in versions], names)
    cur = next((v for v in versions if not v["superseded_at"]), versions[0])
    gen = D.row(con, "SELECT g.id, g.template_id, COALESCE(g.template_version_label, g.template_version) AS template_version, g.template_status, "
                     "g.review_status, g.mode, t.name AS template_name FROM generated_documents g LEFT JOIN document_templates t ON t.id = g.template_id "
                     "WHERE g.id = ? AND g.company_id = ?", (cur["generated_id"], company["id"])) if cur["generated_id"] else None
    return {"document": _row(cur, links, names), "versions": [_row(v, links, names) for v in versions], "generated": gen,
            "can_manage": AC.can(con, user, company, "documents.manage")}


def _check_links(con, company, raw, e):
    out = []
    for l in (raw or [])[:20]:
        if not isinstance(l, dict):
            continue
        rt, rid = l.get("type"), l.get("id")
        if rt not in RECORD_TYPES or not isinstance(rid, str):
            e["links"] = "Choose what the document relates to."
            continue
        table = {"task": "compliance_tasks", "director": "company_directors", "director_event": "director_events",
                 "shareholder": "company_shareholders", "share_transaction": "share_transactions", "meeting": "meetings",
                 "resolution": "resolutions", "corporate_event": "corporate_events", "company": "companies"}[rt]
        where = "company_id = ?" if rt != "company" else "id = ?"
        if not D.row(con, f"SELECT 1 FROM {table} WHERE id = ? AND {where}", (rid, company["id"])):
            e["links"] = "One of the linked records was not found."
            continue
        out.append((rt, rid))
    return out


def upload(con, db_path, user, company, data, file_name, form, ip=None):
    """Repository upload (or a new version with form['replaces'])."""
    AC.require(con, user, company, "documents.manage")
    e = {}
    kind, name = EV.validate_file(data, file_name, e)
    doc_type = S.clean_enum(form.get("doc_type") or "other", "doc_type", e, list(EVIDENCE_LABEL))
    cat = S.clean_enum(form.get("category") or EV.REPO_OF.get(doc_type, "compliance"), "category", e, list(EV.REPO_LABEL))
    title = S.clean_text(form.get("title"), "title", e, max_len=150)
    desc = S.clean_text(form.get("description"), "description", e, max_len=500, multiline=True)
    links = _check_links(con, company, form.get("links"), e)
    if e:
        raise S.ValidationError(e)
    eid = EV.store(con, db_path, user["id"], company, data, kind, name, doc_type, desc, title=title, repo_category=cat,
                   replaces=form.get("replaces") or None, links=links)
    with D.transaction(con):
        D.audit(con, user["id"], company["id"], "document.upload", "evidence", eid, {"type": kind, "size": len(data), "links": len(links)}, ip)
    return detail(con, user, company, eid)


def link(con, user, company, doc_id, data, ip=None):
    AC.require(con, user, company, "documents.manage")
    e = EV._get(con, company, doc_id)
    err = {}
    pairs = _check_links(con, company, [data], err)
    if err or not pairs:
        raise S.ValidationError(err or {"links": "Choose what the document relates to."})
    with D.transaction(con):
        for rt, rid in pairs:
            con.execute("INSERT OR IGNORE INTO document_links(id, company_id, document_id, record_type, record_id, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                        (D.new_id(), company["id"], e["id"], rt, rid, user["id"], D.now()))
        D.audit(con, user["id"], company["id"], "document.link", "evidence", e["id"], {"record_type": pairs[0][0]}, ip)
    return detail(con, user, company, doc_id)


def unlink(con, user, company, doc_id, data, ip=None):
    AC.require(con, user, company, "documents.manage")
    e = EV._get(con, company, doc_id)
    with D.transaction(con):
        con.execute("DELETE FROM document_links WHERE company_id = ? AND document_id = ? AND record_type = ? AND record_id = ?",
                    (company["id"], e["id"], str(data.get("type") or ""), str(data.get("id") or "")))
        D.audit(con, user["id"], company["id"], "document.unlink", "evidence", e["id"], {"record_type": data.get("type")}, ip)
    return detail(con, user, company, doc_id)


def record_options(con, company):
    """Records a document can be linked to, grouped, with display names (for the upload form)."""
    names = _record_names(con, company["id"])
    out = {}
    for (rt, rid), n in names.items():
        if rt in ("corporate_event",):
            continue
        out.setdefault(rt, []).append({"id": rid, "name": n})
    for v in out.values():
        v.sort(key=lambda x: x["name"].lower())
    return {"types": {k: v for k, v in RECORD_TYPES.items() if k != "corporate_event"}, "records": out}
