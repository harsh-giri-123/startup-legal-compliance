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


def upload(con, db_path, user, company, task_id, data: bytes, file_name, category, description, ip=None, sample=False, replaces=None):
    e = {}
    category = S.clean_enum(category or "other", "category", e, list(EVIDENCE_LABEL), required=True)
    description = S.clean_text(description, "description", e, max_len=500, multiline=True)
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
    if e:
        raise S.ValidationError(e)
    t = _task(con, company["id"], task_id)
    if not sample:
        AC.require_task_update(con, user, company, t)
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
            if replaces:
                old = D.row(con, "SELECT * FROM evidence WHERE id = ? AND task_id = ? AND deleted_at IS NULL", (replaces, t["id"]))
                if not old:
                    raise S.ValidationError({"replaces": "The document to replace was not found."})
            con.execute("INSERT INTO evidence(id, company_id, task_id, file_name, file_type, file_size, sha256, storage_reference, document_category, "
                        "description, uploaded_by, uploaded_at, is_sample, replaces_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, company["id"], t["id"], name, kind, len(data), hashlib.sha256(data).hexdigest(), ref, category,
                         description, user["id"], D.now(), 1 if sample else 0, replaces))
            history(con, company["id"], t["id"], user["id"], "evidence.uploaded", None, name, EVIDENCE_LABEL[category],
                    {"evidence_id": eid, "size": len(data), "type": kind})
            if replaces:
                _soft_delete(con, db_path, company, old, user, "Replaced by " + name, action="evidence.replaced")
            if not sample:
                D.audit(con, user["id"], company["id"], "evidence.upload", "evidence", eid, {"task": t["id"], "type": kind, "size": len(data)}, ip)
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return eid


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
    t = _task(con, company["id"], e["task_id"])
    if not (AC.can(con, user, company, "task.manage") or (e["uploaded_by"] == user["id"] and AC.can_update_task(con, user, company, t))):
        raise AC.Denied("Only the uploader, a compliance manager or an administrator can delete this document.")
    with D.transaction(con):
        _soft_delete(con, db_path, company, e, user, reason or "Deleted")
        D.audit(con, user["id"], company["id"], "evidence.delete", "evidence", e["id"], None, ip)


def update_meta(con, user, company, evidence_id, data, ip=None):
    e = _get(con, company, evidence_id)
    t = _task(con, company["id"], e["task_id"])
    AC.require_task_update(con, user, company, t)
    err, upd = {}, {}
    if "description" in data:
        upd["description"] = S.clean_text(data.get("description"), "description", err, max_len=500, multiline=True)
    if "category" in data:
        upd["document_category"] = S.clean_enum(data.get("category"), "category", err, list(EVIDENCE_LABEL), required=True)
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
                       "FROM evidence e JOIN compliance_tasks t ON t.id = e.task_id LEFT JOIN users u ON u.id = e.uploaded_by "
                       "WHERE e.company_id = ? ORDER BY e.uploaded_at DESC", (company["id"],))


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
