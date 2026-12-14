"""TemplateManagementService: the central, versioned template library (platform content shared by every tenant).

  * A template (document_templates) has versions (document_template_versions). A version's content can change only while
    it is a Draft; Under review, Approved, Deprecated and Archived versions are immutable (database trigger). Changing an
    approved template means creating a new version, which needs its own review. Generated documents keep the exact
    version they were made from; nothing is regenerated when a template changes.
  * Lifecycle: Draft → (submit) Under review → (approve) Approved | (request changes) Draft | (reject) Archived;
    Approved → (deprecate) Deprecated → (archive) Archived. Approving a new version deprecates the previous approved one.
  * Roles (Keycloak realm roles, rbac.TEMPLATE_MANAGERS / TEMPLATE_REVIEWERS): managers create, edit, upload, validate,
    submit, deprecate and archive; reviewers approve, request changes or reject, and must name the qualified professional
    and state whether the legal references were verified. Nobody approves a version they created or submitted.
  * Built-in templates (server/template_library) are seeded once as version 1.0, "Under review". Seeding never approves
    anything and never overwrites a template that already exists.
  * Template files are DOCX, stored content-addressed in <db dir>/templates/<sha256>.docx (mode 0600), outside the web root.

Validation (validate) checks metadata, file safety, placeholder syntax, unknown fields, section structure, required and
optional field definitions, rules and inputs, then renders the template with fictional sample data.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re

from . import db as D
from . import docgen_context as CTX
from . import docgen_docx as G
from . import docgen_lang as L
from . import evidence as EV
from . import rbac as R
from . import security as S
from . import store as ST

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template_library")
CATEGORIES = [("incorporation", "Incorporation documents"), ("board_meetings", "Board meetings"), ("resolutions", "Resolutions"),
              ("directors", "Directors"), ("shareholders", "Shareholders"), ("share_capital", "Share capital"), ("auditors", "Auditors"),
              ("general", "General corporate documents")]
CATEGORY_LABEL = dict(CATEGORIES)
REPO_OF = {"incorporation": "incorporation", "board_meetings": "meeting", "resolutions": "resolution", "directors": "director",
           "shareholders": "shareholder", "share_capital": "share_capital", "auditors": "financial", "general": "general"}
STATUS = {"draft": "Draft", "under_review": "Under review", "approved": "Approved", "deprecated": "Deprecated", "archived": "Archived"}
FORMATS = {"docx": "Word (DOCX)", "pdf": "PDF", "docx_pdf": "Word and PDF"}
COMPANY_TYPES = {"PRIVATE_LIMITED": "Private limited company", "OPC": "One person company"}
LEGAL_REF_STATUS = {"not_verified": "Not verified", "verified": "Verified by the reviewer", "not_applicable": "Not applicable (no statutory content)"}
RULE_EFFECTS = {"block", "warn", "draft_label"}
EFFECTS = {"meeting.notice_prepared"}
PREVIEW_BANNER = "FICTIONAL SAMPLE DATA – TEMPLATE PREVIEW"


# ---------------------------------------------------------------- storage
def templates_dir(db_path):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "templates")


def store_file(db_path, data):
    sha = hashlib.sha256(data).hexdigest()
    d = templates_dir(db_path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, sha + ".docx")
    if not os.path.exists(path):
        tmp = path + f".{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    return sha


def read_file(db_path, sha):
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise ST.NotFound()
    path = os.path.join(templates_dir(db_path), sha + ".docx")
    if not os.path.isfile(path):
        raise ST.NotFound()
    with open(path, "rb") as f:
        return f.read()


# ---------------------------------------------------------------- built-in library
def expand_includes(src):
    out = []
    for line in src.splitlines():
        if line.strip().startswith("@include "):
            with open(os.path.join(LIB, os.path.basename(line.strip()[9:].strip())), encoding="utf-8") as f:
                out.append(f.read().rstrip("\n"))
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def library():
    with open(os.path.join(LIB, "library.json"), encoding="utf-8") as f:
        return json.load(f)


def _cfg_from_entry(e, common):
    return {"records": e.get("records") or [], "inputs": e.get("inputs") or [], "required": list(common) + list(e.get("required") or []),
            "optional": e.get("optional") or [], "rules": e.get("rules") or [], "effects": e.get("effects") or [],
            "settings": {"date_format": L.DEFAULT_DATE_FORMAT, **(e.get("settings") or {})}, "complex": bool(e.get("complex")),
            "warning": e.get("warning")}


def _meta_from_entry(e):
    return {"name": e["name"], "category": e["category"], "description": e.get("description"), "document_format": e.get("format", "docx_pdf"),
            "company_types": e.get("company_types") or list(COMPANY_TYPES), "legal_references": e.get("legal_references") or []}


def seed_builtin(con, db_path):
    """Adds built-in templates that do not exist yet (version 1.0, Under review). Never approves, never overwrites."""
    lib = library()
    have = {r["id"] for r in D.rows(con, "SELECT id FROM document_templates")}
    now = D.now()
    for e in lib["templates"]:
        if e["id"] in have:
            continue
        with open(os.path.join(LIB, e["source"]), encoding="utf-8") as f:
            src = expand_includes(f.read())
        sha = store_file(db_path, G.compile_markup(src, title=e["name"]))
        meta, cfg = _meta_from_entry(e), _cfg_from_entry(e, lib["common_required"])
        con.execute("INSERT INTO document_templates(id, name, category, description, document_format, applicable_company_types, legal_reference_json, "
                    "is_builtin, created_at, updated_at) VALUES (?,?,?,?,?,?,?,1,?,?)",
                    (e["id"], meta["name"], meta["category"], meta["description"], meta["document_format"], D.jdump(meta["company_types"]),
                     D.jdump(meta["legal_references"]), now, now))
        vid = D.new_id()
        con.execute("INSERT INTO document_template_versions(id, template_id, seq, version_number, status, source_kind, source_text, file_sha256, file_name, "
                    "config_json, metadata_json, change_summary, legal_reference_status, created_at, updated_at) "
                    "VALUES (?,?,1,'1.0','under_review','markup',?,?,?,?,?,?,?,?,?)",
                    (vid, e["id"], src, sha, f"{e['id']}-1.0.docx", D.jdump(cfg), D.jdump(meta),
                     "Built-in draft wording (Phase 4). Awaiting review by a qualified professional.",
                     e.get("legal_reference_status", "not_verified"), now, now))
        con.execute("INSERT INTO template_approval_history(id, template_id, template_version_id, version_number, action, to_status, comments, at) "
                    "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), e["id"], vid, "1.0", "seeded", "under_review",
                                                 "Built-in template added by the platform. Not approved: awaiting review by a qualified professional.", now))
        # reviews recorded for the code-based Phase 4 template stay visible in the history (they do not approve this version)
        for r in D.rows(con, "SELECT * FROM template_reviews WHERE template_id = ? ORDER BY at", (e["id"],)):
            con.execute("INSERT INTO template_approval_history(id, template_id, version_number, user_id, action, to_status, comments, reviewer_name, at) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (D.new_id(), e["id"], f"v{r['template_version']} (before the template engine)", r["reviewer_user_id"],
                                                       "legacy_review", r["review_status"], r["notes"], r["reviewer_name"], r["at"]))


# ---------------------------------------------------------------- reading
VSQL = ("SELECT v.*, cu.name AS creator, su.name AS submitter, ru.name AS reviewer FROM document_template_versions v "
        "LEFT JOIN users cu ON cu.id = v.created_by LEFT JOIN users su ON su.id = v.submitted_by LEFT JOIN users ru ON ru.id = v.reviewed_by ")


def _version_row(v, tpl=None):
    meta, cfg = D.jload(v["metadata_json"]) or {}, D.jload(v["config_json"]) or {}
    return {"id": v["id"], "template_id": v["template_id"], "version": v["version_number"], "seq": v["seq"], "status": v["status"],
            "status_label": STATUS[v["status"]], "source_kind": v["source_kind"], "file_name": v["file_name"], "file_sha256": v["file_sha256"],
            "metadata": meta, "config": cfg, "effective_from": v["effective_from"], "change_summary": v["change_summary"],
            "legal_reference_status": v["legal_reference_status"], "legal_reference_status_label": LEGAL_REF_STATUS[v["legal_reference_status"]],
            "reviewer_name": v["reviewer_name"], "approved_at": v["approved_at"], "review_notes": v["review_notes"],
            "created_at": v["created_at"], "updated_at": v["updated_at"], "submitted_at": v["submitted_at"],
            "created_by": v.get("creator"), "submitted_by": v.get("submitter"), "reviewed_by": v.get("reviewer"),
            "validation": D.jload(v["validation_json"]) if v["validation_json"] else None, "editable": v["status"] == "draft",
            "is_current": bool(tpl and tpl["current_version_id"] == v["id"])}


def get_version(con, vid):
    v = D.row(con, VSQL + "WHERE v.id = ?", (vid if isinstance(vid, str) else "",))
    if not v:
        raise ST.NotFound()
    return v


def versions(con, tid):
    return D.rows(con, VSQL + "WHERE v.template_id = ? ORDER BY v.seq DESC", (tid,))


def get_template(con, tid):
    t = D.row(con, "SELECT * FROM document_templates WHERE id = ?", (tid if isinstance(tid, str) else "",))
    if not t:
        raise ST.NotFound()
    return t


def _tpl_row(con, t, vs=None):
    vs = vs if vs is not None else versions(con, t["id"])
    cur = next((v for v in vs if v["id"] == t["current_version_id"]), None)
    latest = vs[0] if vs else None
    status = "archived" if t["archived_at"] else (cur["status"] if cur else (latest["status"] if latest else "draft"))
    return {"id": t["id"], "name": t["name"], "category": t["category"], "category_label": CATEGORY_LABEL.get(t["category"], t["category"]),
            "description": t["description"], "document_format": t["document_format"], "format_label": FORMATS.get(t["document_format"]),
            "company_types": D.jload(t["applicable_company_types"]), "legal_references": D.jload(t["legal_reference_json"]),
            "builtin": bool(t["is_builtin"]), "archived": bool(t["archived_at"]), "status": status, "status_label": STATUS[status],
            "current_version": cur["version_number"] if cur else None, "current_version_id": t["current_version_id"],
            "latest_version": latest["version_number"] if latest else None, "latest_status": latest["status"] if latest else None,
            "versions": [{"id": v["id"], "version": v["version_number"], "status": v["status"], "status_label": STATUS[v["status"]],
                          "approved_at": v["approved_at"], "reviewer_name": v["reviewer_name"], "created_at": v["created_at"]} for v in vs],
            "created_at": t["created_at"], "updated_at": t["updated_at"]}


def admin_list(con, q=None):
    q = q or {}
    e = {}
    search = S.clean_text(q.get("search"), "search", e, max_len=100) if q.get("search") else None
    cat = S.clean_enum(q.get("category"), "category", e, list(CATEGORY_LABEL)) if q.get("category") else None
    st = S.clean_enum(q.get("status"), "status", e, list(STATUS)) if q.get("status") else None
    if e:
        raise S.ValidationError(e)
    out = []
    for t in D.rows(con, "SELECT * FROM document_templates ORDER BY category, name"):
        r = _tpl_row(con, t)
        if search and search.lower() not in (r["name"] + " " + (r["description"] or "") + " " + r["id"]).lower():
            continue
        if cat and r["category"] != cat:
            continue
        if st and st not in {v["status"] for v in r["versions"]} | {r["status"]}:
            continue
        out.append(r)
    return {"templates": out, "categories": [{"value": k, "label": v} for k, v in CATEGORIES], "statuses": STATUS, "formats": FORMATS,
            "company_types": COMPANY_TYPES, "legal_reference_statuses": LEGAL_REF_STATUS}


def history(con, tid):
    return D.rows(con, "SELECT h.*, u.name AS user_name FROM template_approval_history h LEFT JOIN users u ON u.id = h.user_id "
                       "WHERE h.template_id = ? ORDER BY h.at DESC, h.rowid DESC", (tid,))


def admin_detail(con, tid):
    t = get_template(con, tid)
    vs = versions(con, tid)
    return {"template": _tpl_row(con, t, vs), "versions": [_version_row(v, t) for v in vs], "history": history(con, tid)}


def version_detail(con, db_path, vid, user=None):
    v = get_version(con, vid)
    t = get_template(con, v["template_id"])
    out = _version_row(v, t)
    out["source_text"] = v["source_text"]
    try:
        out["text"] = G.template_text(read_file(db_path, v["file_sha256"]))
    except Exception:                                     # noqa: BLE001 – a damaged file is reported by validate()
        out["text"] = None
    cfg = out["config"]
    out["fields"] = CTX.field_list(CTX.catalogue([r.get("slot") for r in cfg.get("records") or []], cfg.get("inputs") or []))
    out["slots"] = CTX.SLOT_LABEL
    out["categories"] = [{"value": k, "label": l} for k, l in CATEGORIES]
    out["template"] = _tpl_row(con, t)
    out["history"] = [h for h in history(con, v["template_id"]) if h["template_version_id"] == vid]
    roles = set((user or {}).get("platform_roles", "").split())
    mine = bool(user) and user["id"] in (v["created_by"], v["submitted_by"])
    out["can"] = {"edit": v["status"] == "draft" and bool(roles & R.TEMPLATE_MANAGERS),
                  "submit": v["status"] == "draft" and bool(roles & R.TEMPLATE_MANAGERS),
                  "review": v["status"] == "under_review" and bool(roles & R.TEMPLATE_REVIEWERS) and not mine,
                  "own_version": mine,
                  "deprecate": v["status"] == "approved" and bool(roles & R.TEMPLATE_MANAGERS),
                  "archive": v["status"] in ("draft", "deprecated") and bool(roles & R.TEMPLATE_MANAGERS),
                  "new_version": bool(roles & R.TEMPLATE_MANAGERS)}
    return out


# ---------------------------------------------------------------- validation
def _conds(c):
    return [c] if isinstance(c, str) else list(c or [])


def _check_cond(c, cat, what, errors):
    try:
        cc = L.parse_cond(c)
    except ValueError as ex:
        errors.append(str(ex))
        return
    if CTX.schema_at(cat, cc["path"]) is None:
        errors.append(f"The condition “{c}” {what} uses an unknown field.")


def validate(con, db_path, v, data=None):
    """Full template check. Returns {"ok", "errors", "warnings", "placeholders"} (plain language)."""
    meta, cfg = D.jload(v["metadata_json"]) or {}, D.jload(v["config_json"]) or {}
    errors, warnings = [], []
    if not (meta.get("name") or "").strip():
        errors.append("The template needs a name.")
    if meta.get("category") not in CATEGORY_LABEL:
        errors.append("Choose a category.")
    if not (meta.get("description") or "").strip():
        errors.append("Add a short description of what the template is for.")
    if meta.get("document_format") not in FORMATS:
        errors.append("Choose the output format.")
    if not meta.get("company_types") or any(x not in COMPANY_TYPES for x in meta.get("company_types") or []):
        errors.append("Choose the company types the template applies to.")
    if meta.get("category") != "general" and v["legal_reference_status"] != "not_applicable" and not meta.get("legal_references"):
        errors.append("Add the legal reference (Act section, rule and form, where relevant). Statutory templates must name their legal basis.")
    try:
        data = data if data is not None else read_file(db_path, v["file_sha256"])
    except ST.NotFound:
        return {"ok": False, "errors": errors + ["The template file is missing. Upload it again."], "warnings": [], "placeholders": {}}
    if v["source_kind"] == "docx":
        errors += G.inspect_docx(data)
    try:
        tree, problems = G.template_tree(data)
    except Exception:                                     # noqa: BLE001
        return {"ok": False, "errors": errors + ["The template file could not be read as a Word document."], "warnings": warnings, "placeholders": {}}
    errors += problems
    slots = [r.get("slot") for r in cfg.get("records") or []]
    for s in slots:
        if s not in CTX.SLOTS:
            errors.append(f"Unknown record type “{s}”. Use one of: {', '.join(CTX.SLOTS)}.")
    if len(set(slots)) != len(slots):
        errors.append("Each record type can be asked for only once.")
    keys = [i.get("key") for i in cfg.get("inputs") or []]
    for i in cfg.get("inputs") or []:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", i.get("key") or ""):
            errors.append(f"Input key “{i.get('key')}” must be lower-case letters, digits and underscores.")
        if i.get("type") not in ("text", "textarea", "date", "number", "money", "select", "bool", "pick"):
            errors.append(f"Input “{i.get('key')}” has an unknown type.")
        if i.get("type") == "select" and not i.get("options"):
            errors.append(f"Input “{i.get('key')}” needs options to choose from.")
        if i.get("type") == "pick" and not i.get("options_from"):
            errors.append(f"Input “{i.get('key')}” needs the list it picks from (for example transaction.recipients).")
    if len(set(keys)) != len(keys):
        errors.append("Input keys must be unique.")
    cat = CTX.catalogue([s for s in slots if s in CTX.SLOTS], cfg.get("inputs") or [])
    res = L.validate(tree, cat)
    errors += res["problems"]
    for root in sorted(res["roots"]):
        if root in CTX.SLOTS and root not in slots:
            errors.append(f"The template uses {CTX.SLOT_LABEL[root].lower()} fields ({root}.…) but does not ask the user to choose a "
                          f"{CTX.SLOT_LABEL[root].lower()}. Add it under “Records the document needs”.")
    req_paths = []
    for item in cfg.get("required") or []:
        p = item if isinstance(item, str) else item.get("path")
        req_paths.append(p)
        if not p or CTX.schema_at(cat, p) is None:
            errors.append(f"Required field “{p}” is not an available field.")
        for c in _conds(None if isinstance(item, str) else item.get("when")):
            _check_cond(c, cat, f"of required field “{p}”", errors)
    for p in cfg.get("optional") or []:
        if CTX.schema_at(cat, p) is None:
            errors.append(f"Optional field “{p}” is not an available field.")
        if p in req_paths:
            errors.append(f"“{p}” is listed as both required and optional.")
    for i in cfg.get("inputs") or []:
        for c in _conds(i.get("required_when")) + _conds(i.get("show_when")):
            _check_cond(c, cat, f"on input “{i.get('key')}”", errors)
        if i.get("type") == "pick" and i.get("options_from") and (CTX.schema_at(cat, i["options_from"]) or {}).get("type") != "list":
            errors.append(f"Input “{i.get('key')}” picks from “{i['options_from']}”, which is not a list of this template's records.")
        if not any(k.startswith(f"inputs.{i.get('key')}") for k in res["used"]):
            warnings.append(f"Input “{i.get('label') or i.get('key')}” is asked for but not used in the document.")
    for rule in cfg.get("rules") or []:
        if rule.get("check") == "range_count":
            for k in ("from", "to", "equals"):
                if CTX.schema_at(cat, rule.get(k) or "") is None:
                    errors.append(f"Rule “{rule.get('message', 'range check')}” refers to an unknown field “{rule.get(k)}”.")
        elif rule.get("check"):
            errors.append(f"Unknown rule check “{rule.get('check')}”.")
        else:
            if rule.get("effect") not in RULE_EFFECTS:
                errors.append(f"Rule effect must be one of {', '.join(sorted(RULE_EFFECTS))}.")
            _check_cond(rule.get("if") or "", cat, "of a rule", errors)
        if not (rule.get("message") or "").strip():
            errors.append("Every rule needs a message that explains it to the user.")
    for eff in cfg.get("effects") or []:
        if eff not in EFFECTS:
            errors.append(f"Unknown effect “{eff}”.")
    fmt = (cfg.get("settings") or {}).get("date_format")
    if fmt and not re.search(r"YYYY|MM|DD|Month|Mon|D", fmt):
        errors.append(f"The date format “{fmt}” has no day, month or year.")
    declared = set(req_paths) | set(cfg.get("optional") or [])
    loose = [p for p in res["used"] if not p.startswith(("inputs.", "template.", "document.", "signatory.", "company.")) and p not in declared
             and not any(p.startswith(d + ".") or p.startswith(d + "[]") for d in declared)]
    if loose:
        warnings.append("Fields used but not marked required or optional (treated as optional, left blank when missing): "
                        + ", ".join(sorted(loose)[:12]) + (" …" if len(loose) > 12 else ""))
    if not errors:
        try:
            ctx = CTX.sample_context(cat)
            ctx["template"] = template_info(meta, v)
            G.render_docx(data, ctx, cat, cfg.get("settings") or {}, banners=[PREVIEW_BANNER])
        except G.RenderError as ex:
            errors += ex.problems
        except Exception as ex:                           # noqa: BLE001
            errors.append(f"The template could not be rendered with sample data ({type(ex).__name__}).")
    ph = {"fields": sorted(res["used"]), "conditions": sorted(set(res["ifs"])), "repeating_sections": sorted(set(res["eaches"])),
          "records": sorted(r for r in res["roots"] if r in CTX.SLOTS)}
    return {"ok": not errors, "errors": list(dict.fromkeys(errors)), "warnings": warnings, "placeholders": ph}


def template_info(meta, v):
    refs = "; ".join(r.get("reference", "") for r in meta.get("legal_references") or []) or "none"
    return {"id": v["template_id"], "name": meta.get("name"), "version": v["version_number"], "status": STATUS[v["status"]], "references": refs}


# ---------------------------------------------------------------- editing (managers)
def _clean_meta(data, e, base=None):
    base = dict(base or {})
    fresh = not base
    if "name" in data or fresh:
        base["name"] = S.clean_text(data.get("name"), "name", e, max_len=150, required=True)
    if "category" in data or fresh:
        base["category"] = S.clean_enum(data.get("category"), "category", e, list(CATEGORY_LABEL), required=True)
    if "description" in data or fresh:
        base["description"] = S.clean_text(data.get("description"), "description", e, max_len=1000, multiline=True, required=True)
    if "document_format" in data or fresh:
        base["document_format"] = S.clean_enum(data.get("document_format") or "docx_pdf", "document_format", e, list(FORMATS), required=True)
    if "company_types" in data or fresh:
        ct = data.get("company_types") or list(COMPANY_TYPES)
        if not isinstance(ct, list) or not ct or any(x not in COMPANY_TYPES for x in ct):
            e["company_types"] = "Choose at least one company type."
        base["company_types"] = ct if isinstance(ct, list) else []
    if "legal_references" in data or fresh:
        refs = data.get("legal_references") or []
        if isinstance(refs, str):
            refs = [{"reference": x.strip()} for x in refs.splitlines() if x.strip()]
        if not isinstance(refs, list) or len(refs) > 30:
            e["legal_references"] = "List one legal reference per line."
            refs = []
        out = []
        for r in refs:
            ref = r.get("reference") if isinstance(r, dict) else r
            if isinstance(ref, str) and ref.strip():
                out.append({"reference": ref.strip()[:300], **({"source_id": r["source_id"]} if isinstance(r, dict) and r.get("source_id") else {})})
        base["legal_references"] = out
    return base


CFG_KEYS = {"records", "inputs", "required", "optional", "rules", "effects", "settings", "complex", "warning"}


def _clean_cfg(raw, e):
    if raw is None:
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            e["config"] = "The configuration is not valid JSON."
            return None
    if not isinstance(raw, dict):
        e["config"] = "The configuration must be an object."
        return None
    extra = set(raw) - CFG_KEYS
    if extra:
        e["config"] = f"Unknown configuration keys: {', '.join(sorted(extra))}."
    cfg = {k: raw.get(k) for k in CFG_KEYS if k in raw}
    for k in ("records", "inputs", "required", "optional", "rules", "effects"):
        cfg[k] = cfg.get(k) or []
        if not isinstance(cfg[k], list):
            e["config"] = f"“{k}” must be a list."
    cfg["settings"] = cfg.get("settings") if isinstance(cfg.get("settings"), dict) else {"date_format": L.DEFAULT_DATE_FORMAT}
    if len(json.dumps(cfg)) > 100_000:
        e["config"] = "The configuration is too large."
    return cfg


def _roles(user):
    return set((user.get("platform_roles") or "").split())


def _manager(user):
    if not _roles(user) & R.TEMPLATE_MANAGERS:
        raise ST.Forbidden("Only template managers can change templates.")


def _reviewer(user):
    if not _roles(user) & R.TEMPLATE_REVIEWERS:
        raise ST.Forbidden("Only template reviewers can approve templates.")


def _manager_or_reviewer(user):
    if not _roles(user) & (R.TEMPLATE_MANAGERS | R.TEMPLATE_REVIEWERS | {"platform_support"}):
        raise ST.Forbidden("Only template managers and reviewers can do this.")


def _hist(con, v, user, action, frm, to, comments=None, reviewer_name=None, lrs=None):
    con.execute("INSERT INTO template_approval_history(id, template_id, template_version_id, version_number, user_id, action, from_status, to_status, "
                "comments, reviewer_name, legal_reference_status, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (D.new_id(), v["template_id"], v["id"], v["version_number"], user["id"] if user else None, action, frm, to, comments, reviewer_name, lrs, D.now()))


def _new_id_for(con, name):
    base = "TPL-" + (re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")[:24].strip("-") or "DOC")
    tid, n = base, 2
    while D.row(con, "SELECT 1 FROM document_templates WHERE id = ?", (tid,)):
        tid, n = f"{base[:26]}-{n}", n + 1
    return tid


def create(con, db_path, user, data, ip=None):
    """New template with a first Draft version, from markup text (source_text); a Word file can be uploaded to it next."""
    _manager(user)
    e = {}
    meta = _clean_meta(data, e)
    src = S.clean_text(data.get("source_text"), "source_text", e, max_len=200_000, multiline=True) if data.get("source_text") else None
    cfg = _clean_cfg(data.get("config"), e) if data.get("config") is not None else \
        {"records": [], "inputs": [], "required": [], "optional": [], "rules": [], "effects": [], "settings": {"date_format": L.DEFAULT_DATE_FORMAT}}
    if e:
        raise S.ValidationError(e)
    src = src or "# " + meta["name"].upper() + "\n[Write the template text here, or upload a Word file.]\n"
    sha = store_file(db_path, G.compile_markup(src, title=meta["name"]))
    tid = _new_id_for(con, meta["name"])
    now = D.now()
    with D.transaction(con):
        con.execute("INSERT INTO document_templates(id, name, category, description, document_format, applicable_company_types, legal_reference_json, "
                    "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (tid, meta["name"], meta["category"], meta["description"], meta["document_format"], D.jdump(meta["company_types"]),
                     D.jdump(meta.get("legal_references") or []), user["id"], now, now))
        vid = D.new_id()
        con.execute("INSERT INTO document_template_versions(id, template_id, seq, version_number, status, source_kind, source_text, file_sha256, file_name, "
                    "config_json, metadata_json, change_summary, created_by, created_at, updated_at) VALUES (?,?,1,'1.0','draft','markup',?,?,?,?,?,?,?,?,?)",
                    (vid, tid, src, sha, f"{tid}-1.0.docx", D.jdump(cfg), D.jdump(meta), "First version.", user["id"], now, now))
        _hist(con, get_version(con, vid), user, "created", None, "draft")
        D.audit(con, user["id"], None, "template.created", "template", tid, {"version": "1.0"}, ip)
    return {"template_id": tid, "version_id": vid}


def new_version(con, db_path, user, tid, data, ip=None):
    """A new Draft version copied from an existing one (default: the current approved version, else the latest)."""
    _manager(user)
    t = get_template(con, tid)
    if t["archived_at"]:
        raise S.ValidationError({"template": "This template is archived."})
    vs = versions(con, tid)
    if any(v["status"] == "draft" for v in vs):
        raise S.ValidationError({"template": "This template already has a draft version. Edit that draft instead."})
    src_id = data.get("from_version_id") or t["current_version_id"] or vs[0]["id"]
    base = next((v for v in vs if v["id"] == src_id), None)
    if not base:
        raise S.ValidationError({"from_version_id": "Choose a version of this template to start from."})
    top = vs[0]
    mj, mn = (int(x) for x in top["version_number"].split("."))
    number = f"{mj + 1}.0" if data.get("major") else f"{mj}.{mn + 1}"
    e = {}
    summary = S.clean_text(data.get("change_summary"), "change_summary", e, max_len=500, multiline=True)
    if e:
        raise S.ValidationError(e)
    now = D.now()
    with D.transaction(con):
        vid = D.new_id()
        con.execute("INSERT INTO document_template_versions(id, template_id, seq, version_number, status, source_kind, source_text, file_sha256, file_name, "
                    "config_json, metadata_json, change_summary, legal_reference_status, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,'draft',?,?,?,?,?,?,?,?,?,?,?)",
                    (vid, tid, top["seq"] + 1, number, base["source_kind"], base["source_text"], base["file_sha256"], f"{tid}-{number}.docx",
                     base["config_json"], base["metadata_json"], summary or f"Based on version {base['version_number']}.",
                     "not_applicable" if base["legal_reference_status"] == "not_applicable" else "not_verified", user["id"], now, now))
        _hist(con, get_version(con, vid), user, "version_created", None, "draft", f"Based on version {base['version_number']}.")
        D.audit(con, user["id"], None, "template.version_created", "template", tid, {"version": number, "from": base["version_number"]}, ip)
    return {"template_id": tid, "version_id": vid, "version": number}


def update_version(con, db_path, user, vid, data, ip=None):
    """Edit a Draft version: metadata, markup source and configuration. Locked versions cannot be edited (also enforced in the DB)."""
    _manager(user)
    v = get_version(con, vid)
    if v["status"] != "draft":
        raise S.ValidationError({"version": "Only a draft version can be edited. Create a new version to change an approved template."})
    e = {}
    meta = _clean_meta(data, e, D.jload(v["metadata_json"]))
    cfg = _clean_cfg(data.get("config"), e) if "config" in data else D.jload(v["config_json"])
    src, kind, sha = v["source_text"], v["source_kind"], v["file_sha256"]
    if "source_text" in data:
        src = S.clean_text(data.get("source_text"), "source_text", e, max_len=200_000, multiline=True, required=True)
    eff = S.clean_date(data.get("effective_from"), "effective_from", e) if data.get("effective_from") else v["effective_from"]
    summary = S.clean_text(data.get("change_summary"), "change_summary", e, max_len=500, multiline=True) if "change_summary" in data else v["change_summary"]
    lrs = S.clean_enum(data.get("legal_reference_status"), "legal_reference_status", e, ["not_verified", "not_applicable"]) \
        if data.get("legal_reference_status") else v["legal_reference_status"]
    if e:
        raise S.ValidationError(e)
    if "source_text" in data:
        sha, kind = store_file(db_path, G.compile_markup(src, title=meta["name"])), "markup"
    with D.transaction(con):
        con.execute("UPDATE document_template_versions SET metadata_json = ?, config_json = ?, source_text = ?, source_kind = ?, file_sha256 = ?, "
                    "effective_from = ?, change_summary = ?, legal_reference_status = ?, validation_json = NULL, updated_at = ? WHERE id = ?",
                    (D.jdump(meta), D.jdump(cfg), src if kind == "markup" else None, kind, sha, eff, summary, lrs, D.now(), vid))
        if not D.row(con, "SELECT 1 FROM document_template_versions WHERE template_id = ? AND status != 'draft'", (v["template_id"],)):
            _sync_template(con, v["template_id"], meta)      # never published: the library entry follows the draft
        D.audit(con, user["id"], None, "template.version_edited", "template", v["template_id"], {"version": v["version_number"]}, ip)
    return version_detail(con, db_path, vid, user)


def upload_file(con, db_path, user, vid, data, file_name, ip=None):
    """Replace a Draft version's file with an uploaded Word document (checked for macros and unsafe content)."""
    _manager(user)
    v = get_version(con, vid)
    if v["status"] != "draft":
        raise S.ValidationError({"file": "Only a draft version can receive a new file. Create a new version first."})
    probs = G.inspect_docx(data)
    if not probs and EV.sniff(data) != "docx":
        probs = ["This is not a Word (.docx) document."]
    name = EV.clean_name(file_name or "template.docx")
    if not name.lower().endswith(".docx"):
        probs.append("The file name must end in .docx.")
    if probs:
        raise S.ValidationError({"file": " ".join(probs)})
    sha = store_file(db_path, data)
    with D.transaction(con):
        con.execute("UPDATE document_template_versions SET source_kind = 'docx', source_text = NULL, file_sha256 = ?, file_name = ?, validation_json = NULL, "
                    "updated_at = ? WHERE id = ?", (sha, name, D.now(), vid))
        _hist(con, v, user, "file_uploaded", "draft", "draft", name)
        D.audit(con, user["id"], None, "template.file_uploaded", "template", v["template_id"], {"version": v["version_number"], "sha256": sha}, ip)
    return version_detail(con, db_path, vid, user)


def run_validation(con, db_path, user, vid):
    _manager_or_reviewer(user)
    v = get_version(con, vid)
    res = validate(con, db_path, v)
    if v["status"] == "draft":
        with D.transaction(con):
            con.execute("UPDATE document_template_versions SET validation_json = ?, placeholder_schema_json = ? WHERE id = ?",
                        (D.jdump(res), D.jdump(res["placeholders"]), vid))
    return res


def preview(con, db_path, user, vid, fmt=None):
    """Renders the version with FICTIONAL sample data. Returns blocks, or the DOCX / PDF bytes when fmt is given."""
    _manager_or_reviewer(user)
    v = get_version(con, vid)
    meta, cfg = D.jload(v["metadata_json"]) or {}, D.jload(v["config_json"]) or {}
    cat = CTX.catalogue([r.get("slot") for r in cfg.get("records") or [] if r.get("slot") in CTX.SLOTS], cfg.get("inputs") or [])
    ctx = CTX.sample_context(cat)
    ctx["template"] = template_info(meta, v)
    try:
        docx = G.render_docx(read_file(db_path, v["file_sha256"]), ctx, cat, cfg.get("settings") or {}, banners=[PREVIEW_BANNER], title=meta.get("name"))
    except G.RenderError as ex:
        raise S.ValidationError({"template": " ".join(ex.problems)})
    except (ValueError, KeyError, TypeError, AttributeError):
        raise S.ValidationError({"template": "The template could not be rendered. Run the validation to see why."})
    if fmt == "docx":
        return docx
    blocks, header = G.extract_blocks(docx, [PREVIEW_BANNER])
    if fmt == "pdf":
        from . import pdf as PDF
        return PDF.render_blocks(blocks, header=header, banner=PREVIEW_BANNER)
    return {"blocks": blocks, "header": header, "banner": PREVIEW_BANNER}


def _sync_template(con, tid, meta):
    con.execute("UPDATE document_templates SET name = ?, category = ?, description = ?, document_format = ?, applicable_company_types = ?, "
                "legal_reference_json = ?, updated_at = ? WHERE id = ?",
                (meta.get("name"), meta.get("category"), meta.get("description"), meta.get("document_format") or "docx_pdf",
                 D.jdump(meta.get("company_types") or list(COMPANY_TYPES)), D.jdump(meta.get("legal_references") or []), D.now(), tid))


def action(con, db_path, user, vid, act, data, ip=None):
    """submit | approve | request_changes | reject | deprecate | archive."""
    v = get_version(con, vid)
    e = {}
    comments = S.clean_text(data.get("comments") or data.get("notes"), "comments", e, max_len=2000, multiline=True)
    now = D.now()
    if act == "submit":
        _manager(user)
        if v["status"] != "draft":
            raise S.ValidationError({"version": "Only a draft can be submitted for review."})
        res = validate(con, db_path, v)
        with D.transaction(con):
            if not res["ok"]:
                con.execute("UPDATE document_template_versions SET validation_json = ? WHERE id = ?", (D.jdump(res), vid))
            else:
                con.execute("UPDATE document_template_versions SET status = 'under_review', validation_json = ?, placeholder_schema_json = ?, "
                            "submitted_by = ?, submitted_at = ?, updated_at = ? WHERE id = ? AND status = 'draft'",
                            (D.jdump(res), D.jdump(res["placeholders"]), user["id"], now, now, vid))
                _hist(con, v, user, "submitted", "draft", "under_review", comments)
                D.audit(con, user["id"], None, "template.submitted", "template", v["template_id"], {"version": v["version_number"]}, ip)
        if not res["ok"]:
            raise S.ValidationError({"validation": "Fix the validation errors before submitting: " + " ".join(res["errors"][:5])})
    elif act in ("approve", "request_changes", "reject"):
        _reviewer(user)
        if v["status"] != "under_review":
            raise S.ValidationError({"version": "Only a version under review can be reviewed."})
        if user["id"] in (v["created_by"], v["submitted_by"]):
            raise ST.Forbidden("You created or submitted this version, so someone else must review it.")
        if act == "approve":
            name = S.clean_text(data.get("reviewer_name"), "reviewer_name", e, max_len=150)
            lrs = S.clean_enum(data.get("legal_reference_status"), "legal_reference_status", e, ["verified", "not_applicable"])
            eff = S.clean_date(data.get("effective_from"), "effective_from", e) or dt.date.today().isoformat()
            if not name and "reviewer_name" not in e:
                e["reviewer_name"] = "Record the name and qualification of the professional who reviewed this version."
            if not lrs and "legal_reference_status" not in e:
                e["legal_reference_status"] = "Record whether the legal references were verified."
            meta = D.jload(v["metadata_json"]) or {}
            if lrs == "not_applicable" and meta.get("legal_references"):
                e["legal_reference_status"] = "This template lists legal references: confirm that they were verified."
            if e:
                raise S.ValidationError(e)
            res = validate(con, db_path, v)
            if not res["ok"]:
                raise S.ValidationError({"validation": "This version no longer passes validation: " + " ".join(res["errors"][:5])})
            t = get_template(con, v["template_id"])
            with D.transaction(con):
                old = D.row(con, "SELECT * FROM document_template_versions WHERE id = ?", (t["current_version_id"],)) if t["current_version_id"] else None
                if old and old["status"] == "approved":
                    con.execute("UPDATE document_template_versions SET status = 'deprecated', updated_at = ? WHERE id = ?", (now, old["id"]))
                    _hist(con, old, user, "superseded", "approved", "deprecated", f"Replaced by version {v['version_number']}.")
                con.execute("UPDATE document_template_versions SET status = 'approved', reviewed_by = ?, reviewer_name = ?, approved_at = ?, review_notes = ?, "
                            "legal_reference_status = ?, effective_from = ?, updated_at = ? WHERE id = ?", (user["id"], name, now, comments, lrs, eff, now, vid))
                con.execute("UPDATE document_templates SET current_version_id = ?, archived_at = NULL WHERE id = ?", (vid, v["template_id"]))
                _sync_template(con, v["template_id"], meta)
                _hist(con, v, user, "approved", "under_review", "approved", comments, name, lrs)
                D.audit(con, user["id"], None, "template.approved", "template", v["template_id"],
                        {"version": v["version_number"], "reviewer_name": name, "legal_reference_status": lrs}, ip)
        else:
            if not comments and "comments" not in e:
                e["comments"] = "Explain what needs to change." if act == "request_changes" else "Give the reason for rejecting this version."
            if e:
                raise S.ValidationError(e)
            to = "draft" if act == "request_changes" else "archived"
            with D.transaction(con):
                con.execute("UPDATE document_template_versions SET status = ?, reviewed_by = ?, review_notes = ?, submitted_by = NULL, updated_at = ? WHERE id = ?",
                            (to, user["id"], comments, now, vid))
                _hist(con, v, user, "changes_requested" if act == "request_changes" else "rejected", "under_review", to, comments)
                D.audit(con, user["id"], None, f"template.{act}", "template", v["template_id"], {"version": v["version_number"]}, ip)
    elif act == "deprecate":
        _manager(user)
        if v["status"] != "approved":
            raise S.ValidationError({"version": "Only an approved version can be deprecated."})
        with D.transaction(con):
            con.execute("UPDATE document_template_versions SET status = 'deprecated', updated_at = ? WHERE id = ?", (now, vid))
            con.execute("UPDATE document_templates SET current_version_id = NULL, updated_at = ? WHERE id = ? AND current_version_id = ?", (now, v["template_id"], vid))
            _hist(con, v, user, "deprecated", "approved", "deprecated", comments)
            D.audit(con, user["id"], None, "template.deprecated", "template", v["template_id"], {"version": v["version_number"]}, ip)
    elif act == "archive":
        _manager(user)
        if v["status"] not in ("draft", "deprecated"):
            raise S.ValidationError({"version": "Deprecate an approved version before archiving it."})
        with D.transaction(con):
            con.execute("UPDATE document_template_versions SET status = 'archived', updated_at = ? WHERE id = ?", (now, vid))
            _hist(con, v, user, "archived", v["status"], "archived", comments)
            if not D.row(con, "SELECT 1 FROM document_template_versions WHERE template_id = ? AND status IN ('draft','under_review','approved','deprecated')",
                         (v["template_id"],)):
                con.execute("UPDATE document_templates SET archived_at = ?, updated_at = ? WHERE id = ?", (now, now, v["template_id"]))
            D.audit(con, user["id"], None, "template.archived", "template", v["template_id"], {"version": v["version_number"]}, ip)
    else:
        raise ST.NotFound()
    return version_detail(con, db_path, vid, user)


# ---------------------------------------------------------------- the library as companies see it
def usable_versions(con, company_type=None):
    """Per template, the version offered for new documents: the approved current version (standard generation), otherwise
    the latest version Under review (draft generation only, watermarked). Drafts, deprecated-only and archived templates
    are not offered."""
    out = []
    for t in D.rows(con, "SELECT * FROM document_templates WHERE archived_at IS NULL ORDER BY category, name"):
        if company_type and company_type not in (D.jload(t["applicable_company_types"]) or []):
            continue
        vs = versions(con, t["id"])
        cur = next((v for v in vs if v["id"] == t["current_version_id"] and v["status"] == "approved"), None)
        rev = next((v for v in vs if v["status"] == "under_review"), None)
        if cur or rev:
            out.append((t, cur or rev, "standard" if cur else "draft"))
    return out
