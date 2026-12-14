"""DocumentGenerationService, DocumentValidationService, DocumentReviewService and DocumentRepositoryIntegrationService.

One engine for every document. Nothing here knows what a notice, a resolution or a certificate says: the template (its
DOCX file and its configuration of records, inputs, required fields and rules) carries all document-specific content.

  generate:  select the template version (approved → standard; under review → draft only, watermarked; deprecated →
             only with a recorded exceptional-use reason by an organisation owner/admin) → build the context through
             DocumentContextService (selected company only) → validate required fields, inputs and the template's rules →
             render DOCX → produce the PDF from the rendered DOCX → store both in the existing document repository, linked
             to the company and every record used → record the inputs (record references, entered values and fingerprints of
             the printed values, not copies of personal data) → review history → audit.
  Missing required information stops generation with a message naming the field and where to correct it. Nothing is
  written back to company records from document inputs.

Review statuses: Generated → (save as draft) Draft → (submit) Under review → Approved | Changes requested | Rejected;
Approved → Signed (as recorded by the user) → Filed (only with a filing reference the user supplies). Archived at any
point. Generated ≠ approved ≠ signed ≠ filed. Documents from a template that is not approved, and sample documents, can
never be marked signed or filed.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from collections import defaultdict

from . import access as AC
from . import db as D
from . import doc_templates as TPL
from . import docgen_context as CTX
from . import docgen_docx as G
from . import docgen_lang as L
from . import evidence as EV
from . import pdf as PDF
from . import security as S
from . import store as ST

SLOT_RECORD_TYPE = {"meeting": "meeting", "resolution": "resolution", "director": "director", "director_change": "director_event",
                    "shareholder": "shareholder", "transaction": "share_transaction", "task": "task"}
REVIEW = {"generated": "Generated – not reviewed", "draft": "Draft", "under_review": "Under review", "changes_requested": "Changes requested",
          "approved": "Approved (internal review)", "rejected": "Rejected", "signed": "Signed (as recorded by you)",
          "filed": "Filed (as recorded by you)", "archived": "Archived"}
MODE = {"standard": "Approved template", "draft": "Draft – template not yet legally reviewed",
        "exceptional": "Deprecated template – exceptional use", "legacy": "Generated before the template engine"}
BANNER_DRAFT = "DRAFT – NOT LEGALLY REVIEWED"
BANNER_EXCEPTION = "DEPRECATED TEMPLATE – EXCEPTIONAL USE"
BANNER_SAMPLE = "FICTIONAL DEMO DOCUMENT – NOT A REAL COMPANY RECORD"
FLOW = {   # action: (from statuses, to status, permission, needs comment)
    "save_draft": ({"generated", "changes_requested"}, "draft", "documents.manage", False),
    "submit": ({"generated", "draft", "changes_requested"}, "under_review", "documents.manage", False),
    "approve": ({"under_review"}, "approved", "documents.review", False),
    "request_changes": ({"under_review"}, "changes_requested", "documents.review", True),
    "reject": ({"under_review"}, "rejected", "documents.review", True),
    "sign": ({"approved"}, "signed", "documents.manage", False),
    "file": ({"signed"}, "filed", "documents.manage", False),
    "archive": ({"generated", "draft", "under_review", "changes_requested", "approved", "rejected", "signed", "filed"}, "archived", "documents.manage", False),
}
REGENERABLE = {"generated", "draft", "changes_requested", "rejected"}
_TREES = {}


# ---------------------------------------------------------------- template selection
def _tree(db_path, sha):
    if sha not in _TREES:
        tree, _ = G.template_tree(TPL.read_file(db_path, sha))
        _TREES[sha] = tree
        if len(_TREES) > 64:
            _TREES.pop(next(iter(_TREES)))
    return _TREES[sha]


def _select(con, user, company, tid, body, sample=False):
    t = TPL.get_template(con, tid)
    if company["company_type"] not in (D.jload(t["applicable_company_types"]) or []):
        raise S.ValidationError({"template": "This template is not for this type of company."})
    vid = body.get("version_id")
    if vid:
        v = TPL.get_version(con, vid)
        if v["template_id"] != tid:
            raise ST.NotFound()
        if v["status"] == "approved":
            mode = "standard"
        elif v["status"] == "under_review":
            mode = "draft"
        elif v["status"] == "deprecated":
            reason = (body.get("exceptional_reason") or "").strip() if isinstance(body.get("exceptional_reason"), str) else ""
            if not reason:
                raise S.ValidationError({"version_id": "This template version is deprecated. It can be used only for a historical or exceptional "
                                                       "case, with the reason recorded, by your organisation's owner or administrator."})
            if not sample:
                AC.require(con, user, company, "documents.template_exception")
            mode = "exceptional"
        elif v["status"] == "draft":
            raise S.ValidationError({"version_id": "Draft templates cannot be used to generate documents."})
        else:
            raise S.ValidationError({"version_id": "Archived templates are kept for reference only."})
    else:
        hit = next(((tt, vv, m) for tt, vv, m in TPL.usable_versions(con, company["company_type"]) if tt["id"] == tid), None)
        if not hit:
            raise S.ValidationError({"template": "This template is not available for new documents (it has no approved version and none under review)."})
        _, v, mode = hit
    if body.get("mode") == "standard" and mode != "standard":
        raise S.ValidationError({"mode": "This template has not been approved by a legal reviewer, so only a draft (watermarked) document can be generated."})
    return t, v, mode


# ---------------------------------------------------------------- context, validation
def _when(conds, ctx, cat):
    """None → True; a condition string or a list (any of them)."""
    if not conds:
        return True
    for c in ([conds] if isinstance(conds, str) else conds):
        if L.truthy(L.parse_cond(c), [(ctx, cat)]):
            return True
    return False


def _label(cat, path):
    s = CTX.schema_at(cat, path) or {}
    root = path.split(".")[0].replace("[]", "")
    rs = (cat.get("fields") or {}).get(root) or {}
    lbl = s.get("label") or path
    return lbl if root in ("company", "inputs", "document") else f"{rs.get('label', root)}: {lbl}"


def _clean_records(body, cfg):
    recs = body.get("records") if isinstance(body.get("records"), dict) else {}
    if body.get("record_id") and cfg.get("records") and not recs.get(cfg["records"][0]["slot"]):
        recs = {**recs, cfg["records"][0]["slot"]: body.get("record_id")}
    return {k: v for k, v in recs.items() if isinstance(k, str) and isinstance(v, str) and v and k in CTX.SLOTS}


def assemble(con, company, t, v, mode, body, sample=False):
    meta, cfg = D.jload(v["metadata_json"]) or {}, D.jload(v["config_json"]) or {}
    e = {}
    doc_date = S.clean_date(body.get("document_date"), "document_date", e) or dt.date.today().isoformat()
    place = S.clean_text(body.get("place"), "place", e, max_len=100) if body.get("place") is not None else None
    sig = body.get("signatory_id") if isinstance(body.get("signatory_id"), str) else None
    records = _clean_records(body, cfg)
    ctx, sources, problems = CTX.build(con, company, cfg, records, None, doc_date, place, sig)
    problems.update(e)
    slots = [r["slot"] for r in cfg.get("records") or []]
    cat = CTX.catalogue(slots, cfg.get("inputs") or [])
    raw = body.get("inputs") if isinstance(body.get("inputs"), dict) else (body.get("values") if isinstance(body.get("values"), dict) else {})
    ctx["inputs"] = {}
    ctx["template"] = TPL.template_info(meta, v)
    inputs = CTX.input_values(cfg, ctx, raw, problems)
    ctx["inputs"] = inputs
    shown = {}
    record_missing = any(k.startswith("record.") for k in problems)
    for i in cfg.get("inputs") or []:
        k = i["key"]
        show = record_missing or _when(i.get("show_when"), ctx, cat)
        req = bool(i.get("required")) or (bool(i.get("required_when")) and not record_missing and _when(i.get("required_when"), ctx, cat))
        shown[k] = {"show": show, "required": req and show}
        if not show:
            inputs[k] = None
        elif req and L.empty(inputs.get(k)) and f"inputs.{k}" not in problems:
            problems[f"inputs.{k}"] = f"{i.get('label') or k} is required for this document."
    warnings, labels = [], []
    if not record_missing:
        for item in cfg.get("required") or []:
            path = item if isinstance(item, str) else item.get("path")
            if not isinstance(item, str) and item.get("when") and not _when(item.get("when"), ctx, cat):
                continue
            vals = CTX.values_at(ctx, path)
            if not vals or any(L.empty(x) for x in vals):
                s = CTX.schema_at(cat, path) or {}
                fix = s.get("fix")
                msg = (item.get("message") if not isinstance(item, str) else None) or \
                    (f"{_label(cat, path)} is missing." + (f" Add it in {fix}, then generate again." if fix else ""))
                problems[path] = msg
        for r in cfg.get("rules") or []:
            if r.get("check") == "range_count":
                a, b, n = (CTX.values_at(ctx, r[k])[0] for k in ("from", "to", "equals"))
                if None not in (a, b, n):
                    try:
                        ok = int(b) - int(a) + 1 == int(n)
                    except (TypeError, ValueError):
                        ok = False
                    if not ok:
                        problems[r.get("field") or "rules"] = r["message"]
                continue
            if not L.truthy(L.parse_cond(r["if"]), [(ctx, cat)]):
                continue
            if r["effect"] == "block":
                problems[r.get("field") or "rules"] = r["message"]
            elif r["effect"] == "warn":
                warnings.append(r["message"])
            elif r["effect"] == "draft_label":
                labels.append(r.get("label") or "DRAFT – SUBJECT TO REVIEW")
                warnings.append(r["message"])
    if cfg.get("warning"):
        warnings.append(cfg["warning"])
    if cfg.get("complex"):
        warnings.insert(0, "This document should be reviewed by a Company Secretary or lawyer before it is used.")
    if mode == "draft":
        warnings.insert(0, "This template has not been approved by a legal reviewer yet. The document is a watermarked draft only.")
    if mode == "exceptional":
        warnings.insert(0, "This template version is deprecated. It is being used for an exceptional case, as recorded.")
    banners = ([BANNER_DRAFT] if mode == "draft" else []) + ([BANNER_EXCEPTION] if mode == "exceptional" else []) + labels + \
        ([BANNER_SAMPLE] if sample or company.get("is_sample") else [])
    norm_inputs = {}
    for i in cfg.get("inputs") or []:
        val = inputs.get(i["key"])
        norm_inputs[i["key"]] = (val.get(i.get("option_value", "shareholder_id")) if isinstance(val, dict) else val)
    return {"ctx": ctx, "cat": cat, "cfg": cfg, "meta": meta, "sources": sources, "problems": problems, "warnings": list(dict.fromkeys(warnings)),
            "banners": banners, "records": records, "inputs": norm_inputs, "shown": shown, "document_date": doc_date,
            "place": ctx["document"]["place"], "signatory_id": next((rid for p, _, rid in sources if p == "signatory"), None)}


# ---------------------------------------------------------------- the library as companies see it
def _tpl_card(t, v, mode):
    meta, cfg = D.jload(v["metadata_json"]) or {}, D.jload(v["config_json"]) or {}
    return {"id": t["id"], "name": meta.get("name") or t["name"], "description": meta.get("description"), "category": meta.get("category"),
            "category_label": TPL.CATEGORY_LABEL.get(meta.get("category"), meta.get("category")), "document_format": meta.get("document_format"),
            "format_label": TPL.FORMATS.get(meta.get("document_format")), "company_types": [TPL.COMPANY_TYPES.get(x, x) for x in meta.get("company_types") or []],
            "legal_references": meta.get("legal_references") or [], "provisions": meta.get("legal_references") or [],
            "version": v["version_number"], "version_id": v["id"], "status": v["status"], "status_label": TPL.STATUS[v["status"]],
            "mode": mode, "mode_label": MODE[mode], "ready": mode == "standard", "updated_at": v["approved_at"] or v["updated_at"],
            "records": [{"slot": r["slot"], "label": CTX.SLOT_LABEL[r["slot"]]} for r in cfg.get("records") or []],
            "record": (cfg.get("records") or [{}])[0].get("slot"), "complex": bool(cfg.get("complex")), "warning": cfg.get("warning"),
            "reviewed_by": v["reviewer_name"], "reviewed_at": v["approved_at"]}


def library(con, user, company):
    cards = [_tpl_card(t, v, m) for t, v, m in TPL.usable_versions(con, company["company_type"])]
    cats = []
    for k, lbl in TPL.CATEGORIES:
        items = [c for c in cards if c["category"] == k]
        if items:
            cats.append({"value": k, "label": lbl, "templates": items})
    return {"templates": cards, "categories": cats, "generated": listing(con, user, company)["documents"],
            "statuses": TPL.STATUS, "review_statuses": REVIEW, "can_generate": AC.can(con, user, company, "documents.manage"),
            "can_review": AC.can(con, user, company, "documents.review")}


def prepare(con, db_path, user, company, tid, body):
    """Everything the generation wizard needs: records to choose, inputs, signatory, and the data review (what is available
    and what is missing) once records are chosen. Never raises for missing data; it reports it."""
    company = dict(company)
    t, v, mode = _select(con, user, company, tid, body)
    a = assemble(con, company, t, v, mode, body)
    cfg, cat, ctx = a["cfg"], a["cat"], a["ctx"]
    recs = []
    for r in cfg.get("records") or []:
        recs.append({"slot": r["slot"], "label": CTX.SLOT_LABEL[r["slot"]], "required": r.get("required", True),
                     "choices": CTX.slot_choices(con, company, r["slot"], r.get("filter")), "selected": a["records"].get(r["slot"])})
    picks = CTX.pick_options(cfg, ctx)
    inputs = []
    for i in cfg.get("inputs") or []:
        sh = a["shown"].get(i["key"], {"show": True, "required": bool(i.get("required"))})
        if not sh["show"]:
            continue
        val = a["inputs"].get(i["key"])
        inputs.append({"key": i["key"], "label": i.get("label") or i["key"], "type": i.get("type", "text"), "required": sh["required"],
                       "help": i.get("help"), "options": picks.get(i["key"]) if i.get("type") == "pick" else i.get("options"),
                       "value": val})
    # data review: every field the template prints or requires, grouped by source
    used = set()
    for n in _walk_used(_tree(db_path, v["file_sha256"]), cat):
        used.add(n)
    req = {(x if isinstance(x, str) else x.get("path")) for x in cfg.get("required") or []}
    groups = defaultdict(list)
    seen = set()
    for path in sorted(req | used | set(cfg.get("optional") or [])):
        root = path.split(".")[0].replace("[]", "")
        if root in ("template", "inputs") or path in seen:
            continue
        seen.add(path)
        s = CTX.schema_at(cat, path) or {}
        if s.get("type") in ("object",):
            continue
        vals = CTX.values_at(ctx, path)
        missing = (not vals) or any(L.empty(x) for x in vals)
        status = ("missing" if path in a["problems"] or (path in req and missing) else "optional_missing" if missing else "available")
        shown_val = None
        if not missing and s.get("type") != "list" and len(vals) == 1 and not isinstance(vals[0], (list, dict)):
            shown_val = L.fmt(vals[0], s, [], cfg.get("settings") or {})[:120]
        elif not missing and len(vals) > 1:
            shown_val = f"{len(vals)} entries"
        groups[root].append({"path": path, "label": s.get("label") or path, "status": status, "value": shown_val, "required": path in req,
                             "fix": s.get("fix")})
    order = ["company", "signatory", "directors", "shareholders", "share_capital"] + list(CTX.SLOTS) + ["document"]
    review = [{"group": (cat["fields"].get(k) or {}).get("label", k), "key": k, "items": groups[k]} for k in order if groups.get(k)]
    dirs = CTX.directors(con, company["id"])
    return {"template": _tpl_card(t, v, mode), "records": recs, "inputs": inputs, "fields": inputs,
            "signatories": [{"value": d["id"], "label": f"{d['full_name']} ({d['designation']})"} for d in dirs],
            "document": {"date": a["document_date"], "place": a["place"], "signatory_id": a["signatory_id"]},
            "review": review, "problems": a["problems"], "warnings": a["warnings"], "banners": a["banners"],
            "ready": not a["problems"], "can_generate": AC.can(con, user, company, "documents.manage"),
            "repo_categories": [{"value": k, "label": l} for k, l in EV.REPO_CATEGORIES],
            "default_category": TPL.REPO_OF.get(a["meta"].get("category"), "compliance"),
            "can_exception": AC.can(con, user, company, "documents.template_exception")}


def _walk_used(tree, cat):
    return L.validate(tree, cat)["used"].keys()


# ---------------------------------------------------------------- generate
def _primary_label(a):
    ctx = a["ctx"]
    for slot, key in (("resolution", "title"), ("meeting", "title"), ("director_change", None), ("transaction", "ref"), ("director", "full_name"),
                      ("shareholder", "full_name"), ("task", "title")):
        r = ctx.get(slot)
        if r:
            if slot == "director_change":
                return f"{r['kind_label']} of {r['director']['full_name']}"
            return str(r.get(key) or "")
    return None


def _fingerprint(v):
    return hashlib.sha256(D.jdump(v).encode("utf-8")).hexdigest()


def _render(con, db_path, a, v, title):
    printed = defaultdict(list)
    try:
        docx = G.render_docx(TPL.read_file(db_path, v["file_sha256"]), a["ctx"], a["cat"], a["cfg"].get("settings") or {}, banners=a["banners"],
                             on_value=lambda k, val: printed[k].append(val), title=title)
    except G.RenderError as ex:
        raise S.ValidationError({"template": "The document could not be produced from this template: " + " ".join(ex.problems)})
    blocks, header = G.extract_blocks(docx, a["banners"])
    pdf = PDF.render_blocks(blocks, header=header, banner=" · ".join(a["banners"]) or None)
    return docx, pdf, printed


def generate(con, db_path, user, company, tid, body, ip=None, sample=False, _regen=None):
    company = dict(company)
    if not sample:
        AC.require(con, user, company, "documents.manage")
    body = body if isinstance(body, dict) else {}
    t, v, mode = _select(con, user, company, tid, body, sample)
    a = assemble(con, company, t, v, mode, body, sample)
    e = {}
    meta = a["meta"]
    allowed = {"docx": ["docx"], "pdf": ["pdf"], "docx_pdf": ["docx", "pdf"]}[meta.get("document_format") or "docx_pdf"]
    fmts = [f for f in (body.get("formats") or allowed) if f in allowed] or allowed
    category = S.clean_enum(body.get("category"), "category", e, list(EV.REPO_LABEL)) if body.get("category") else TPL.REPO_OF.get(meta.get("category"), "compliance")
    reason = S.clean_text(body.get("exceptional_reason"), "exceptional_reason", e, max_len=500, multiline=True) if mode == "exceptional" else None
    task_id = body.get("task_id") if isinstance(body.get("task_id"), str) else None
    if task_id and not D.row(con, "SELECT 1 FROM compliance_tasks WHERE id = ? AND company_id = ?", (task_id, company["id"])):
        e["task_id"] = "Choose a compliance task of this company."
    name = S.clean_text(body.get("document_name"), "document_name", e, max_len=150)
    a["problems"].update(e)
    if a["problems"]:
        raise S.ValidationError(a["problems"])
    label = _primary_label(a)
    title = name or (meta.get("name") + (f" – {label}" if label else ""))
    docx, pdf, printed = _render(con, db_path, a, v, title)
    gid = D.new_id()
    uid = user["id"] if user else None
    now = D.now()
    old = _regen
    links = [(SLOT_RECORD_TYPE[p], rid) for p, src, rid in a["sources"] if p in SLOT_RECORD_TYPE] + [("company", company["id"])]
    dc = a["ctx"].get("director_change")
    if a["records"].get("director_change"):
        did = D.row(con, "SELECT director_id FROM director_events WHERE id = ? AND company_id = ?", (a["records"]["director_change"], company["id"]))
        if did and did["director_id"]:
            links.append(("director", did["director_id"]))
    for i in a["cfg"].get("inputs") or []:
        val = a["ctx"]["inputs"].get(i["key"])
        if isinstance(val, dict) and val.get("shareholder_id"):
            links.append(("shareholder", val["shareholder_id"]))
    if task_id:
        links.append(("task", task_id))
    links = list(dict.fromkeys(links))
    base = "".join(ch if ch.isalnum() or ch in " -" else " " for ch in title).strip()
    base = " ".join(base.split())[:80] or "Document"
    suffix = " (draft)" if mode != "standard" else ""
    ids = {}
    inputs_json = {"records": a["records"], "inputs": a["inputs"], "document_date": a["document_date"], "place": a["place"],
                   "signatory_id": a["signatory_id"], "formats": fmts, "banners": a["banners"], "category": category,
                   "exceptional_reason": reason, "task_id": task_id, "document_name": name, "version_id": v["id"]}
    with D.transaction(con):
        root, vno = (old["root_id"] or old["id"], old["version_no"] + 1) if old else (gid, 1)
        con.execute("INSERT INTO generated_documents(id, company_id, template_id, template_version, template_version_id, template_version_label, template_status, "
                    "document_name, document_category, output_format, generation_status, review_status, mode, inputs_json, context_sha256, related_record_type, "
                    "related_record_id, root_id, version_no, draft_label, warnings_json, is_sample, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,'generated','generated',?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (gid, company["id"], t["id"], v["seq"], v["id"], v["version_number"], v["status"], title, category,
                     "docx_pdf" if len(fmts) == 2 else fmts[0], mode, D.jdump(inputs_json), _fingerprint(dict(printed)),
                     links[0][0] if links else None, links[0][1] if links else None, root, vno, " · ".join(a["banners"]) or None,
                     D.jdump(a["warnings"]), 1 if sample or company.get("is_sample") else 0, uid, now, now))
        for fmt, data_ in (("docx", docx), ("pdf", pdf)):
            if fmt not in fmts:
                continue
            ids[fmt] = EV.store(con, db_path, uid, company, data_, fmt, f"{base}{suffix}.{fmt}", a["cfg"].get("settings", {}).get("doc_type") or "other",
                                f"Generated from template {meta.get('name')} v{v['version_number']} – {MODE[mode]}", title=f"{title}{suffix}",
                                repo_category=category, source="generated", sample=bool(sample or company.get("is_sample")), links=links,
                                generated_id=gid, replaces=(old.get(f"{fmt}_document_id") if old else None))
        con.execute("UPDATE generated_documents SET docx_document_id = ?, pdf_document_id = ? WHERE id = ?", (ids.get("docx"), ids.get("pdf"), gid))
        rows = [(slot, None, None, slot, rid, 0) for slot, rid in a["records"].items()]
        if a["signatory_id"]:
            rows.append(("signatory", None, None, "director", a["signatory_id"], 0))
        rows += [(f"inputs.{k}", D.jdump(val), _fingerprint(val), "manual", None, 1) for k, val in a["inputs"].items() if val not in (None, "")]
        rows += [("document.date", D.jdump(a["document_date"]), None, "system", None, 0), ("document.place", D.jdump(a["place"]), None, "system", None, 0)]
        rows += [(k, None, _fingerprint(vals), k.split(".")[0].split("[")[0], None, 0) for k, vals in sorted(printed.items())
                 if not k.startswith(("inputs.", "document."))]
        for key, val, fp, src, rid, manual in rows:
            con.execute("INSERT INTO generated_document_inputs(id, generated_id, input_key, input_value, value_sha256, source_type, source_record_id, "
                        "is_manually_entered, created_at) VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), gid, key, val, fp, src, rid, manual, now))
        if old:
            con.execute("UPDATE generated_documents SET superseded_at = ?, updated_at = ? WHERE id = ?", (now, now, old["id"]))
        _review_row(con, company, gid, uid, "regenerated" if old else "generated", None, "generated",
                    (f"Version {vno}. " if old else "") + (f"Exceptional use: {reason}" if reason else MODE[mode]))
        from . import corporate_events as CE   # the document appears on the events about the records it was made from
        for slot, rid in a["records"].items():
            rt = SLOT_RECORD_TYPE.get(slot)
            for ev in D.rows(con, "SELECT * FROM corporate_events WHERE company_id = ? AND related_record_type = ? AND related_record_id = ?",
                             (company["id"], rt, rid)) if rt and rid else []:
                CE.link(con, ev, "generated_document", gid, "generated_document", title, subscriber="documents")
        for eff in a["cfg"].get("effects") or []:
            if eff == "meeting.notice_prepared" and a["records"].get("meeting"):
                con.execute("UPDATE meetings SET notice_status = CASE WHEN notice_status = 'sent' THEN 'sent' ELSE 'prepared' END, updated_at = ? "
                            "WHERE id = ? AND company_id = ?", (now, a["records"]["meeting"], company["id"]))
        if not sample:
            D.audit(con, uid, company["id"], "document.generated", "generated_document", gid,
                    {"template": t["id"], "version": v["version_number"], "mode": mode, "regenerated_from": old["id"] if old else None,
                     **({"exceptional_reason": reason} if reason else {})}, ip)
    return {"id": gid, "documents": ids, "warnings": a["warnings"], "template_status": v["status"], "template_status_label": TPL.STATUS[v["status"]],
            "mode": mode, "mode_label": MODE[mode], "title": title, "review_status": "generated", "version_no": vno if old else 1}


def _review_row(con, company, gid, uid, action, frm, to, comments=None):
    con.execute("INSERT INTO generated_document_reviews(id, generated_id, company_id, user_id, action, comments, from_status, to_status, at) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), gid, company["id"], uid, action, comments, frm, to, D.now()))


def _get(con, company, gid):
    g = D.row(con, "SELECT * FROM generated_documents WHERE id = ? AND company_id = ?", (gid if isinstance(gid, str) else "", company["id"]))
    if not g:
        raise ST.NotFound()
    return g


def regenerate(con, db_path, user, company, gid, body, ip=None):
    """A new version of a generated document, from current records (and optionally the latest usable template version).
    The previous version is kept in the repository's version history."""
    AC.require(con, user, company, "documents.manage")
    g = _get(con, company, gid)
    if g["superseded_at"]:
        raise S.ValidationError({"document": "A newer version of this document exists. Regenerate the latest version."})
    if g["review_status"] not in REGENERABLE:
        raise S.ValidationError({"document": f"A document that is {REVIEW[g['review_status']].lower()} is kept as it is. Generate a new document instead."})
    if g["mode"] == "legacy":
        raise S.ValidationError({"document": "This document was made before the template engine. Generate a new document from the template."})
    prev = D.jload(g["inputs_json"]) or {}
    body = body if isinstance(body, dict) else {}
    merged = {"records": {**(prev.get("records") or {}), **(body.get("records") or {})},
              "inputs": {**(prev.get("inputs") or {}), **(body.get("inputs") or {})},
              "document_date": body.get("document_date") or prev.get("document_date"), "place": body.get("place", prev.get("place")),
              "signatory_id": body.get("signatory_id") or prev.get("signatory_id"), "formats": prev.get("formats"), "category": prev.get("category"),
              "task_id": prev.get("task_id"), "document_name": body.get("document_name") or prev.get("document_name"),
              "exceptional_reason": body.get("exceptional_reason") or prev.get("exceptional_reason")}
    if not body.get("use_latest_template"):
        merged["version_id"] = g["template_version_id"]
    return generate(con, db_path, user, company, g["template_id"], merged, ip, sample=False, _regen=g)


def reproduce(con, db_path, user, company, gid):
    """Re-renders the document from its original template version and recorded inputs, with today's records, and compares.
    identical=True means the same bytes would be produced; otherwise the fields whose source data changed are listed."""
    company = dict(company)
    g = _get(con, company, gid)
    if g["mode"] == "legacy" or not g["template_version_id"]:
        return {"supported": False, "reason": "This document was made before the template engine, so it cannot be reproduced."}
    if g["manually_edited"]:
        return {"supported": False, "reason": "This document was edited after it was generated, so it cannot be reproduced from its inputs."}
    prev = D.jload(g["inputs_json"]) or {}
    v = TPL.get_version(con, g["template_version_id"])
    t = TPL.get_template(con, g["template_id"])
    body = {"records": prev.get("records"), "inputs": prev.get("inputs"), "document_date": prev.get("document_date"), "place": prev.get("place"),
            "signatory_id": prev.get("signatory_id")}
    a = assemble(con, company, t, v, g["mode"], body, bool(g["is_sample"]))
    a["banners"] = prev.get("banners") or a["banners"]
    if a["problems"]:
        return {"supported": True, "identical": False, "template_version": v["version_number"],
                "reason": "The original records or inputs are no longer complete: " + "; ".join(list(a["problems"].values())[:3])}
    docx, _, printed = _render(con, db_path, a, v, g["document_name"])
    first = D.row(con, "SELECT sha256 FROM evidence WHERE generated_id = ? AND file_type = 'docx' ORDER BY version_no LIMIT 1", (gid,))
    identical = bool(first) and hashlib.sha256(docx).hexdigest() == first["sha256"]
    stored = {r["input_key"]: r["value_sha256"] for r in D.rows(con, "SELECT input_key, value_sha256 FROM generated_document_inputs WHERE generated_id = ? "
                                                                         "AND value_sha256 IS NOT NULL AND is_manually_entered = 0", (gid,))}
    now = {k: _fingerprint(vals) for k, vals in printed.items() if not k.startswith(("inputs.", "document."))}
    changed = sorted(k for k in set(stored) | set(now) if stored.get(k) != now.get(k))
    return {"supported": True, "identical": identical, "template_version": v["version_number"],
            "changed_fields": [{"path": k, "label": _label(a["cat"], k)} for k in changed]}


# ---------------------------------------------------------------- listing and detail
def _gen_row(g, names=None):
    return {"id": g["id"], "name": g["document_name"] or g["template_id"], "template_id": g["template_id"], "template": g.get("template_name") or g["template_id"],
            "version": g["template_version_label"] or str(g["template_version"]), "template_version_id": g["template_version_id"],
            "template_status": TPL.STATUS.get(g["template_status"], g["template_status"]), "mode": g["mode"], "mode_label": MODE[g["mode"]],
            "review_status": g["review_status"], "review_label": REVIEW[g["review_status"]], "category": g["document_category"],
            "category_label": EV.REPO_LABEL.get(g["document_category"] or "", None), "docx": g["docx_document_id"], "pdf": g["pdf_document_id"],
            "version_no": g["version_no"], "superseded": bool(g["superseded_at"]), "edited": bool(g["manually_edited"]),
            "author": g.get("author"), "created_at": g["created_at"], "updated_at": g["updated_at"], "sample": bool(g["is_sample"]),
            "draft_label": g["draft_label"]}


GSQL = ("SELECT g.*, u.name AS author, t.name AS template_name FROM generated_documents g LEFT JOIN users u ON u.id = g.created_by "
        "LEFT JOIN document_templates t ON t.id = g.template_id ")


def listing(con, user, company, q=None):
    q = q or {}
    e = {}
    where, args = ["g.company_id = ?", "g.superseded_at IS NULL"], [company["id"]]
    if q.get("status"):
        where.append("g.review_status = ?")
        args.append(S.clean_enum(q.get("status"), "status", e, list(REVIEW)))
    elif not q.get("include_archived"):
        where.append("g.review_status != 'archived'")
    if q.get("template"):
        where.append("g.template_id = ?")
        args.append(str(q.get("template"))[:40])
    if q.get("search"):
        s = S.clean_text(q.get("search"), "search", e, max_len=100) or ""
        where.append("(g.document_name LIKE ? ESCAPE '\\' OR t.name LIKE ? ESCAPE '\\')")
        like = "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [like, like]
    if e:
        raise S.ValidationError(e)
    rows = D.rows(con, GSQL + "WHERE " + " AND ".join(where) + " ORDER BY g.updated_at DESC LIMIT 300", args)
    counts = {k: 0 for k in REVIEW}
    for r in D.rows(con, "SELECT review_status, COUNT(*) AS n FROM generated_documents WHERE company_id = ? AND superseded_at IS NULL GROUP BY review_status",
                    (company["id"],)):
        counts[r["review_status"]] = r["n"]
    return {"documents": [_gen_row(r) for r in rows], "statuses": [{"value": k, "label": v, "count": counts[k]} for k, v in REVIEW.items()]}


def _allowed(con, user, company, g):
    perms = {p: AC.can(con, user, company, p) for p in ("documents.manage", "documents.review")}
    out = []
    if g["superseded_at"]:
        return out
    for act, (frm, _, perm, _) in FLOW.items():
        if g["review_status"] in frm and perms[perm]:
            if act in ("sign", "file") and (g["mode"] != "standard" or g["is_sample"]):
                continue
            out.append(act)
    if perms["documents.manage"] and g["review_status"] in REGENERABLE and g["mode"] != "legacy":
        out += ["regenerate", "upload_edited"]
    return out


def detail(con, db_path, user, company, gid):
    g = D.row(con, GSQL + "WHERE g.id = ? AND g.company_id = ?", (gid if isinstance(gid, str) else "", company["id"]))
    if not g:
        raise ST.NotFound()
    root = g["root_id"] or g["id"]
    chain = D.rows(con, GSQL + "WHERE g.company_id = ? AND (g.root_id = ? OR g.id = ?) ORDER BY g.version_no DESC", (company["id"], root, root))
    reviews = D.rows(con, "SELECT r.action, r.comments, r.from_status, r.to_status, r.at, u.name AS user_name FROM generated_document_reviews r "
                          "LEFT JOIN users u ON u.id = r.user_id WHERE r.generated_id IN (" + ",".join("?" * len(chain)) + ") ORDER BY r.at DESC, r.rowid DESC",
                     [c["id"] for c in chain])
    preview, header = [], []
    if g["docx_document_id"]:
        try:
            _, data = EV.read(con, db_path, company, g["docx_document_id"])
            preview, header = G.extract_blocks(data, [])
        except (ST.NotFound, KeyError, ValueError):
            preview = []
    elif g["pdf_document_id"]:
        preview = [("note", "Only a PDF was generated. Download it to view.")]
    inputs = D.rows(con, "SELECT input_key, input_value, source_type, source_record_id, is_manually_entered FROM generated_document_inputs "
                         "WHERE generated_id = ? AND (is_manually_entered = 1 OR source_record_id IS NOT NULL OR source_type = 'system') ORDER BY rowid", (gid,))
    from .documents import _record_names
    names = _record_names(con, company["id"])
    recs = []
    for i in inputs:
        if i["source_record_id"]:
            rt = SLOT_RECORD_TYPE.get(i["input_key"], i["source_type"])
            recs.append({"key": i["input_key"], "label": CTX.SLOT_LABEL.get(i["input_key"], "Signatory" if i["input_key"] == "signatory" else i["input_key"]),
                         "type": rt, "id": i["source_record_id"],
                         "name": names.get((rt if rt != "director" else "director", i["source_record_id"])) or "(record no longer available)"})
    v = TPL.get_version(con, g["template_version_id"]) if g["template_version_id"] else None
    cfg = D.jload(v["config_json"]) if v else {}
    labels = {i["key"]: i.get("label") or i["key"] for i in (cfg or {}).get("inputs") or []}
    entered = [{"key": i["input_key"], "label": labels.get(i["input_key"][7:], i["input_key"]) if i["input_key"].startswith("inputs.") else
                ("Document date" if i["input_key"] == "document.date" else "Place"), "value": D.jload(i["input_value"])}
               for i in inputs if i["is_manually_entered"] or i["source_type"] == "system"]
    from .documents import detail as doc_detail
    files = {}
    for fmt in ("docx", "pdf"):
        if g[f"{fmt}_document_id"]:
            try:
                files[fmt] = doc_detail(con, user, company, g[f"{fmt}_document_id"])
            except ST.NotFound:
                pass
    return {"document": {**_gen_row(g), "signed_on": g["signed_on"], "signed_by_names": g["signed_by_names"], "filing_reference": g["filing_reference"],
                         "filed_on": g["filed_on"], "warnings": D.jload(g["warnings_json"]) or [], "draft_label": g["draft_label"],
                         "template_version_status": TPL.STATUS[v["status"]] if v else None},
            "versions": [_gen_row(c) for c in chain], "reviews": reviews, "preview": preview, "header": header,
            "records": recs, "inputs": entered, "files": files, "actions": _allowed(con, user, company, g),
            "review_statuses": REVIEW, "repo_categories": [{"value": k, "label": l} for k, l in EV.REPO_CATEGORIES]}


# ---------------------------------------------------------------- review workflow
def review_action(con, user, company, gid, act, data, ip=None):
    if act not in FLOW:
        raise ST.NotFound()
    frm, to, perm, need_comment = FLOW[act]
    AC.require(con, user, company, perm)
    g = _get(con, company, gid)
    data = data if isinstance(data, dict) else {}
    if g["superseded_at"]:
        raise S.ValidationError({"document": "A newer version of this document exists. Work on the latest version."})
    if g["review_status"] not in frm:
        raise S.ValidationError({"document": f"This is not possible while the document is {REVIEW[g['review_status']].lower()}."})
    e = {}
    comments = S.clean_text(data.get("comments"), "comments", e, max_len=2000, multiline=True)
    if need_comment and not comments and "comments" not in e:
        e["comments"] = "Explain what needs to change." if act == "request_changes" else "Give the reason."
    extra = {}
    if act in ("sign", "file"):
        if g["is_sample"]:
            raise S.ValidationError({"document": "Sample documents are fictional: they cannot be recorded as signed or filed."})
        if g["mode"] != "standard":
            raise S.ValidationError({"document": "This document was generated from a template that has not been legally approved (or is deprecated). "
                                                 "Upload the final signed version to the Document Repository instead."})
    if act == "sign":
        extra["signed_on"] = S.clean_date(data.get("signed_on"), "signed_on", e, required=True, not_after=dt.date.today().isoformat())
        extra["signed_by_names"] = S.clean_text(data.get("signed_by_names"), "signed_by_names", e, max_len=300, required=True)
    if act == "file":
        extra["filing_reference"] = S.clean_text(data.get("filing_reference"), "filing_reference", e, max_len=60, required=True)
        extra["filed_on"] = S.clean_date(data.get("filed_on"), "filed_on", e, required=True, not_after=dt.date.today().isoformat())
        if not data.get("confirm"):
            e["confirm"] = "Confirm that you have the filing acknowledgement (for example the SRN receipt) for this document."
    if e:
        raise S.ValidationError(e)
    now = D.now()
    with D.transaction(con):
        sets = ", ".join(f"{k} = ?" for k in extra)
        con.execute(f"UPDATE generated_documents SET review_status = ?, updated_at = ?{', ' + sets if sets else ''} WHERE id = ? AND review_status = ?",
                    (to, now, *extra.values(), gid, g["review_status"]))
        note = comments or ""
        if act == "sign":
            note = (f"Signed on {extra['signed_on']} by {extra['signed_by_names']}. " + note).strip()
        if act == "file":
            note = (f"Filing reference {extra['filing_reference']} on {extra['filed_on']} (as recorded by you). " + note).strip()
        _review_row(con, company, gid, user["id"], act, g["review_status"], to, note or None)
        D.audit(con, user["id"], company["id"], f"document.{act}", "generated_document", gid, {"from": g["review_status"], "to": to}, ip)
    return {"id": gid, "review_status": to, "review_label": REVIEW[to]}


def upload_edited(con, db_path, user, company, gid, data, file_name, ip=None):
    """The user edited the generated DOCX in Word: the edited file becomes the next version (the PDF is rebuilt from it), the
    document goes back to Draft and is marked as edited (it can no longer be reproduced from its inputs)."""
    AC.require(con, user, company, "documents.manage")
    g = _get(con, company, gid)
    if g["superseded_at"] or g["review_status"] not in REGENERABLE:
        raise S.ValidationError({"file": f"A document that is {REVIEW[g['review_status']].lower()} cannot be replaced."})
    e = {}
    kind, name = EV.validate_file(data, file_name or "document.docx", e)
    if not e and kind != "docx":
        e["file"] = "Upload the edited Word (.docx) file."
    if not e:
        probs = G.inspect_docx(data)
        if probs:
            e["file"] = " ".join(probs)
    if e:
        raise S.ValidationError(e)
    try:
        blocks, header = G.extract_blocks(data, [])
    except Exception:                                    # noqa: BLE001
        raise S.ValidationError({"file": "The Word file could not be read."})
    banners = [b for b in (g["draft_label"] or "").split(" · ") if b]
    pdf = PDF.render_blocks(blocks, header=header, banner=" · ".join(banners) or None)
    now = D.now()
    with D.transaction(con):
        ids = {}
        for fmt, blob in (("docx", data), ("pdf", pdf)):
            old = g[f"{fmt}_document_id"]
            if not old and fmt == "pdf":
                continue
            ids[fmt] = EV.store(con, db_path, user["id"], company, blob, fmt, name if fmt == "docx" else name.rsplit(".", 1)[0] + ".pdf",
                                "other", "Edited after generation", replaces=old, source="generated", generated_id=gid,
                                sample=bool(g["is_sample"]))
        con.execute("UPDATE generated_documents SET docx_document_id = ?, pdf_document_id = COALESCE(?, pdf_document_id), manually_edited = 1, "
                    "review_status = 'draft', updated_at = ? WHERE id = ?", (ids["docx"], ids.get("pdf"), now, gid))
        _review_row(con, company, gid, user["id"], "edited", g["review_status"], "draft", f"Edited file uploaded: {name}")
        D.audit(con, user["id"], company["id"], "document.edited", "generated_document", gid, {"file": name}, ip)
    return {"id": gid, "review_status": "draft", "documents": ids}
