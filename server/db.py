"""SQLite access: one connection per request, foreign keys on, explicit transactions."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import sqlite3
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "db", "phase2_schema.sql")
SCHEMA_P3 = os.path.join(ROOT, "db", "phase3_schema.sql")
SCHEMA_P4 = os.path.join(ROOT, "db", "phase4_schema.sql")
SCHEMA_VERSION = 3   # 1 = Phase 2, 2 = Phase 3 (tasks, evidence, notifications, access roles), 3 = Phase 4 (governance, documents)

# Phase 4: the evidence table becomes the document repository (task optional, versions kept). Same files, same storage.
EVIDENCE_V4 = """CREATE TABLE evidence_v4 (
  id                   TEXT PRIMARY KEY,
  company_id           TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  task_id              TEXT REFERENCES compliance_tasks(id) ON DELETE SET NULL,
  file_name            TEXT NOT NULL,
  file_type            TEXT NOT NULL CHECK (file_type IN ('pdf','docx','xlsx','jpg','png')),
  file_size            INTEGER NOT NULL,
  sha256               TEXT NOT NULL,
  storage_reference    TEXT NOT NULL UNIQUE,
  document_category    TEXT NOT NULL,
  description          TEXT,
  uploaded_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  uploaded_at          TEXT NOT NULL,
  verification_status  TEXT NOT NULL DEFAULT 'not_verified' CHECK (verification_status IN ('not_verified','verified','rejected')),
  verified_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  is_sample            INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  replaces_id          TEXT REFERENCES evidence_v4(id) ON DELETE SET NULL,
  deleted_at           TEXT,
  deleted_by           TEXT REFERENCES users(id) ON DELETE SET NULL,
  title                TEXT,
  repo_category        TEXT,
  version_no           INTEGER NOT NULL DEFAULT 1,
  root_id              TEXT,
  superseded_at        TEXT,
  source               TEXT NOT NULL DEFAULT 'upload' CHECK (source IN ('upload','generated','sample')),
  generated_id         TEXT
)"""
EVIDENCE_COLS = ("id, company_id, task_id, file_name, file_type, file_size, sha256, storage_reference, document_category, description, "
                 "uploaded_by, uploaded_at, verification_status, verified_by, is_sample, replaces_id, deleted_at, deleted_by")
DIRECTOR_COLS = {"phone": "TEXT", "director_category": "TEXT", "executive_status": "TEXT", "is_nominee": "INTEGER",
                 "nominee_of": "TEXT", "din_status": "TEXT", "kyc_status": "TEXT", "kyc_updated_on": "TEXT", "notes": "TEXT"}
SHAREHOLDER_COLS = {"email": "TEXT", "phone": "TEXT", "address": "TEXT", "holder_category": "TEXT", "is_sample_party": "INTEGER"}


def _upgrade_evidence(con):
    cols = {r["name"]: r for r in con.execute("PRAGMA table_info(evidence)")}
    if "root_id" in cols:
        return
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(EVIDENCE_V4)
            con.execute(f"INSERT INTO evidence_v4 ({EVIDENCE_COLS}, root_id, source) SELECT {EVIDENCE_COLS}, id, "
                        f"CASE WHEN is_sample = 1 THEN 'sample' ELSE 'upload' END FROM evidence")
            con.execute("DROP TABLE evidence")
            con.execute("ALTER TABLE evidence_v4 RENAME TO evidence")
            con.execute("CREATE INDEX IF NOT EXISTS ix_evidence_task ON evidence(task_id)")
            con.execute("CREATE INDEX IF NOT EXISTS ix_evidence_company ON evidence(company_id)")
            # only the rebuilt table and tables pointing at it: an unrelated old row must not block the upgrade
            tables = ["evidence"] + [t["name"] for t in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                                     if any(fk["table"] == "evidence" for fk in con.execute(f"PRAGMA foreign_key_list('{t['name']}')"))]
            bad = [r for t in tables for r in con.execute(f"PRAGMA foreign_key_check('{t}')").fetchall()]
            if bad:
                raise RuntimeError(f"foreign key check failed after the evidence upgrade: {len(bad)} rows")
            # replaced files were deleted before Phase 4; keep the chain readable
            for r in con.execute("SELECT id, replaces_id FROM evidence WHERE replaces_id IS NOT NULL ORDER BY uploaded_at").fetchall():
                root = con.execute("SELECT root_id, version_no FROM evidence WHERE id = ?", (r["replaces_id"],)).fetchone()
                if root:
                    con.execute("UPDATE evidence SET root_id = ?, version_no = ? WHERE id = ?", (root["root_id"], root["version_no"] + 1, r["id"]))
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.execute("PRAGMA foreign_keys = ON")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex


def jdump(v) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)


def jload(s):
    return None if s is None else json.loads(s)


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=10, isolation_level=None)   # autocommit; transactions are explicit
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 10000")
    return con


@contextlib.contextmanager
def transaction(con: sqlite3.Connection):
    """BEGIN IMMEDIATE … COMMIT; any exception rolls back everything written inside the block.
    Re-entrant: a block opened inside another transaction joins it (the outer block commits or rolls back)."""
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def migrate(path: str, kb) -> None:
    """Create/upgrade the schema and sync the key-only obligation index from the Phase 1 knowledge base."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = connect(path)
    try:
        con.execute("PRAGMA journal_mode = WAL")
        for schema in (SCHEMA, SCHEMA_P3):
            with open(schema, encoding="utf-8") as f:
                con.executescript(f.read())
        _upgrade_evidence(con)
        with open(SCHEMA_P4, encoding="utf-8") as f:
            con.executescript(f.read())
        with transaction(con):
            # Phase 4: extra director and shareholder details on the existing tables (no second register)
            for table, extra in (("company_directors", DIRECTOR_COLS), ("company_shareholders", SHAREHOLDER_COLS)):
                have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
                for col, typ in extra.items():
                    if col not in have:
                        con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            # Phase 3: access role per organisation membership (existing owners become administrators)
            cols = {r["name"] for r in con.execute("PRAGMA table_info(organisation_members)")}
            if "access_role" not in cols:
                con.execute("ALTER TABLE organisation_members ADD COLUMN access_role TEXT")
            con.execute("UPDATE organisation_members SET access_role = 'administrator' WHERE access_role IS NULL AND role = 'owner'")
            con.execute("UPDATE organisation_members SET access_role = 'contributor' WHERE access_role IS NULL")
            for v in range(1, SCHEMA_VERSION + 1):
                if not con.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (v,)).fetchone():
                    con.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)", (v, now()))
            for o in kb.obligations:
                con.execute(
                    "INSERT INTO kb_obligation_keys(obligation_id, category, product_status, kb_version, synced_at) "
                    "VALUES (?,?,?,?,?) ON CONFLICT(obligation_id) DO UPDATE SET category=excluded.category, "
                    "product_status=excluded.product_status, kb_version=excluded.kb_version, synced_at=excluded.synced_at",
                    (o["obligation_id"], o["category"], o["product_status"], kb.version, now()))
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def row(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def audit(con, user_id, company_id, action, entity=None, entity_id=None, detail=None, ip=None, organisation_id=None):
    """Append-only audit trail of security-relevant and data-changing actions."""
    con.execute("INSERT INTO audit_log(id, at, user_id, organisation_id, company_id, action, entity, entity_id, detail_json, ip) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (new_id(), now(), user_id, organisation_id, company_id, action, entity, entity_id, jdump(detail), ip))
