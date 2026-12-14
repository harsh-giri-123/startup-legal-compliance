"""EvidenceManagementService: documents that prove a compliance task was done.

Security (docs/phase3/02_api.md §Evidence):
  * files live outside the web root, in <db dir>/evidence/<company id>/<random storage id>, mode 0600;
  * the type is decided from the content (magic bytes; ZIP structure for DOCX/XLSX), never from the name or header;
  * 10 MB per file; names are sanitised and used only for display and Content-Disposition;
  * every read goes through store.company_for() (organisation membership) and the task's company;
  * deletion is recorded: the row stays (deleted_at/by) for history, the stored bytes are removed.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import secrets
import zipfile

from . import access as AC
from . import db as D
from . import security as S
from .tasks import EVIDENCE_LABEL, _task, history

MAX_BYTES = 10 * 1024 * 1024
MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
EXT_OK = {"pdf": {"pdf"}, "png": {"png"}, "jpg": {"jpg", "jpeg"}, "docx": {"docx"}, "xlsx": {"xlsx"}}
PREVIEWABLE = {"pdf", "png", "jpg"}


def storage_root(db_path):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "evidence")


def sniff(data: bytes):
    """Returns pdf/png/jpg/docx/xlsx or None. Content decides; the file name is only checked for consistency."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if len(names) > 2000:
                    return None
                if "[Content_Types].xml" not in names:
                    return None
                if "word/document.xml" in names:
                    return "docx"
                if "xl/workbook.xml" in names:
                    return "xlsx"
        except zipfile.BadZipFile:
            return None
    return None


def clean_name(name):
    name = os.path.basename(str(name or "document"))
    name = re.sub(r"[^\w.\- ()]+", "_", name, flags=re.UNICODE).strip(" .") or "document"
    return name[:120]


def validate_file(data, file_name, e):
    """Content checks shared by task evidence and the document repository. Returns (kind, clean name)."""
    if not data:
        e["file"] = "The file is empty."
    elif len(data) > MAX_BYTES:
        e["file"] = "Files can be up to 10 MB."
    kind = sniff(data) if data else None
    name = clean_name(file_name)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if data and not kind:
        e["file"] = "Only PDF, Word (.docx), Excel (.xlsx), JPG and PNG files can be uploaded."
    elif kind and ext not in EXT_OK[kind]:
        e["file"] = f"The file's content is {kind.upper()} but its name ends in .{ext or '(none)'}. Rename it and try again."
    return kind, name


def store(con, db_path, user_id, company, data, kind, name, category, description, *, task_id=None, title=None, repo_category=None,
          replaces=None, source="upload", sample=False, links=(), generated_id=None, history_task_id=None):
    """Writes the file and its row (one transaction). Replacing keeps the earlier version (superseded, file kept).
    Caller has already validated the file and checked permissions."""
    root = os.path.join(storage_root(db_path), company["id"])
    os.makedirs(root, mode=0o700, exist_ok=True)
    ref = secrets.token_hex(16)
    path = os.path.join(root, ref)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    eid = D.new_id()
    try:
        with D.transaction(con):
            root_id, version = eid, 1
            old = None
            if replaces:
                old = D.row(con, "SELECT * FROM evidence WHERE id = ? AND company_id = ? AND deleted_at IS NULL AND superseded_at IS NULL",
                            (replaces, company["id"]))
                if not old:
                    raise S.ValidationError({"replaces": "The document to replace was not found (it may already have a newer version)."})
                root_id, version = old["root_id"] or old["id"], (old["version_no"] or 1) + 1
                task_id = task_id or old["task_id"]
                title = title or old["title"]
                repo_category = repo_category or old["repo_category"]
            con.execute("INSERT INTO evidence(id, company_id, task_id, file_name, file_type, file_size, sha256, storage_reference, document_category, "
                        "description, uploaded_by, uploaded_at, is_sample, replaces_id, title, repo_category, version_no, root_id, source, generated_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, company["id"], task_id, name, kind, len(data), hashlib.sha256(data).hexdigest(), ref, category,
                         description, user_id, D.now(), 1 if sample else 0, replaces, title, repo_category, version, root_id,
                         "sample" if sample else source, generated_id))
            if old:
                con.execute("UPDATE evidence SET superseded_at = ? WHERE id = ?", (D.now(), old["id"]))
                for l in D.rows(con, "SELECT record_type, record_id FROM document_links WHERE document_id = ?", (old["id"],)):
                    links = list(links) + [(l["record_type"], l["record_id"])]
            for rt, rid in links:
                con.execute("INSERT OR IGNORE INTO document_links(id, company_id, document_id, record_type, record_id, created_by, created_at) "
                            "VALUES (?,?,?,?,?,?,?)", (D.new_id(), company["id"], eid, rt, rid, user_id, D.now()))
            history(con, company["id"], task_id or history_task_id, user_id, "evidence.replaced" if old else "evidence.uploaded",
                    old["file_name"] if old else None, name, (f"Version {version}. " if old else "") + EVIDENCE_LABEL.get(category, category),
                    {"evidence_id": eid, "size": len(data), "type": kind, "version": version})
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return eid


def upload(con, db_path, user, company, task_id, data: bytes, file_name, category, description, ip=None, sample=False, replaces=None):
    e = {}
    category = S.clean_enum(category or "other", "category", e, list(EVIDENCE_LABEL), required=True)
    description = S.clean_text(description, "description", e, max_len=500, multiline=True)
    kind, name = validate_file(data, file_name, e)
    if e:
        raise S.ValidationError(e)
    t = _task(con, company["id"], task_id)
    if not sample:
        AC.require_evidence_upload(con, user, company, t)
    if replaces:
        old = D.row(con, "SELECT task_id FROM evidence WHERE id = ? AND company_id = ?", (replaces, company["id"]))
        if not old or old["task_id"] != t["id"]:
            raise S.ValidationError({"replaces": "The document to replace was not found."})
    eid = store(con, db_path, user["id"], company, data, kind, name, category, description, task_id=t["id"], replaces=replaces,
                sample=sample, repo_category=REPO_OF.get(category, "compliance"))
    if not sample:
        with D.transaction(con):
            D.audit(con, user["id"], company["id"], "evidence.upload", "evidence", eid, {"task": t["id"], "type": kind, "size": len(data)}, ip)
    return eid


# Phase 4 repository categories (Part 5.1) and the default for each Phase 3 evidence category
REPO_CATEGORIES = [("incorporation", "Incorporation documents"), ("director", "Director documents"),
                   ("shareholder", "Shareholder documents"), ("meeting", "Meeting documents"),
                   ("financial", "Financial and audit documents"), ("compliance", "Compliance documents"),
                   ("resolution", "Resolutions"), ("share_capital", "Share capital documents"), ("general", "General corporate documents")]
REPO_LABEL = dict(REPO_CATEGORIES)
REPO_OF = {"board_minutes": "meeting", "board_resolution": "meeting", "share_certificate": "shareholder",
           "financial_statements": "financial", "auditor_appointment": "financial", "filing_acknowledgement": "compliance",
           "filed_form": "compliance", "register_extract": "compliance", "other": "compliance",
           "incorporation_certificate": "incorporation", "moa_aoa": "incorporation", "pan_tan": "incorporation",
           "director_appointment": "director", "director_resignation": "director", "director_consent": "director",
           "din_kyc": "director", "share_allotment": "shareholder", "share_transfer": "shareholder", "register_of_members": "shareholder",
           "meeting_notice": "meeting", "agenda": "meeting", "attendance": "meeting", "audit_report": "financial"}


def _get(con, company, evidence_id, include_deleted=False):
    if not isinstance(evidence_id, str) or len(evidence_id) > 64:
        from .store import NotFound
        raise NotFound()
    e = D.row(con, "SELECT * FROM evidence WHERE id = ? AND company_id = ?" + ("" if include_deleted else " AND deleted_at IS NULL"),
              (evidence_id, company["id"]))
    if not e:
        from .store import NotFound
        raise NotFound()
    return e


def read(con, db_path, company, evidence_id):
    e = _get(con, company, evidence_id)
    path = os.path.join(storage_root(db_path), company["id"], e["storage_reference"])
    if not re.fullmatch(r"[0-9a-f]{32}", e["storage_reference"]) or not os.path.isfile(path):
        from .store import NotFound
        raise NotFound()
    with open(path, "rb") as f:
        data = f.read()
    return e, data


def _soft_delete(con, db_path, company, e, user, reason, action="evidence.deleted"):
    con.execute("UPDATE evidence SET deleted_at = ?, deleted_by = ? WHERE id = ?", (D.now(), user["id"], e["id"]))
    history(con, company["id"], e["task_id"], user["id"], action, e["file_name"], None, reason, {"evidence_id": e["id"]})
    path = os.path.join(storage_root(db_path), company["id"], e["storage_reference"])
    try:
        os.remove(path)
    except OSError:
        pass


def delete(con, db_path, user, company, evidence_id, reason=None, ip=None):
    e = _get(con, company, evidence_id)
    if e["task_id"]:
        t = _task(con, company["id"], e["task_id"])
        allowed = AC.can(con, user, company, "task.manage") or (e["uploaded_by"] == user["id"] and AC.can_update_task(con, user, company, t))
    else:
        allowed = AC.can(con, user, company, "documents.manage")
    if not allowed:
        raise AC.Denied("Only the uploader, a compliance manager or an administrator can delete this document.")
    with D.transaction(con):
        _soft_delete(con, db_path, company, e, user, reason or "Deleted")
        D.audit(con, user["id"], company["id"], "evidence.delete", "evidence", e["id"], None, ip)


def update_meta(con, user, company, evidence_id, data, ip=None):
    e = _get(con, company, evidence_id)
    if e["task_id"] and not AC.can(con, user, company, "documents.manage"):
        AC.require_task_update(con, user, company, _task(con, company["id"], e["task_id"]))
    elif not e["task_id"]:
        AC.require(con, user, company, "documents.manage")
    err, upd = {}, {}
    if "description" in data:
        upd["description"] = S.clean_text(data.get("description"), "description", err, max_len=500, multiline=True)
    if "category" in data:
        upd["document_category"] = S.clean_enum(data.get("category"), "category", err, list(EVIDENCE_LABEL), required=True)
    if "title" in data:
        upd["title"] = S.clean_text(data.get("title"), "title", err, max_len=150)
    if "repo_category" in data:
        upd["repo_category"] = S.clean_enum(data.get("repo_category"), "repo_category", err, list(REPO_LABEL), required=True)
    if "verification_status" in data:
        AC.require(con, user, company, "evidence.verify")
        upd["verification_status"] = S.clean_enum(data.get("verification_status"), "verification_status", err,
                                                  ["not_verified", "verified", "rejected"], required=True)
        upd["verified_by"] = user["id"]
    if err:
        raise S.ValidationError(err)
    if upd:
        with D.transaction(con):
            con.execute(f"UPDATE evidence SET {', '.join(k + ' = ?' for k in upd)} WHERE id = ?", (*upd.values(), e["id"]))
            if "verification_status" in upd:
                history(con, company["id"], e["task_id"], user["id"], "evidence.verified", e["verification_status"], upd["verification_status"],
                        e["file_name"])
            D.audit(con, user["id"], company["id"], "evidence.update", "evidence", e["id"], {k: v for k, v in upd.items() if k != "verified_by"}, ip)


def company_documents(con, company):
    return D.rows(con, "SELECT e.id, e.task_id, e.file_name, e.file_type, e.file_size, e.document_category, e.description, e.uploaded_at, "
                       "e.verification_status, e.is_sample, e.deleted_at, u.name AS uploader, t.task_title, t.period_label, t.status AS task_status "
                       "FROM evidence e LEFT JOIN compliance_tasks t ON t.id = e.task_id LEFT JOIN users u ON u.id = e.uploaded_by "
                       "WHERE e.company_id = ? AND e.superseded_at IS NULL ORDER BY e.uploaded_at DESC", (company["id"],))


def remove_company_files(db_path, company_id):
    root = os.path.join(storage_root(db_path), company_id)
    if not re.fullmatch(r"[0-9a-f]{32}", company_id) or not os.path.isdir(root):
        return
    for n in os.listdir(root):
        try:
            os.remove(os.path.join(root, n))
        except OSError:
            pass
    try:
        os.rmdir(root)
    except OSError:
        pass
