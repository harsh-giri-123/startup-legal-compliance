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
SCHEMA_VERSION = 4   # 1 = Phase 2, 2 = Phase 3 (tasks, evidence, notifications, access roles), 3 = Phase 4 (governance, documents)
                     # 4 = share ledger v2 (references, effective dates, full lifecycle, reversals)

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
SHARE_CLASS_COLS = {"class_code": "TEXT", "currency": "TEXT DEFAULT 'INR'", "liquidation_preference": "TEXT", "class_status": "TEXT DEFAULT 'active'"}
SHARE_PARTY_COLS = {"consideration_amount": "REAL"}
SNAPSHOT_COLS = {"snapshot_type": "TEXT DEFAULT 'transaction'", "class_totals_json": "TEXT", "requested_by": "TEXT"}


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


def _share_tx_ddl():
    """The CREATE TABLE statement for share_transactions, read from db/phase4_schema.sql (the single definition)."""
    with open(SCHEMA_P4, encoding="utf-8") as f:
        sql = f.read()
    i = sql.index("CREATE TABLE IF NOT EXISTS share_transactions (")
    return sql[i:sql.index("\n);", i) + 3]


def _upgrade_share_ledger(con):
    """Share ledger v2: rebuilds a Phase 4 share_transactions table into the v2 layout. Every row is kept. References
    (SH-001...) are numbered per company in the order the transactions were created; effective transactions get their
    transaction date as effective date; face value is copied from the class. Runs once (skipped when ref_no exists)."""
    cols = {r["name"] for r in con.execute("PRAGMA table_info(share_transactions)")}
    if not cols or "ref_no" in cols:
        return
    old_cols = [c for c in ("id", "company_id", "transaction_type", "transaction_date", "share_class_id", "status", "issue_method", "issue_price",
                            "consideration_type", "consideration_amount", "application_money_received_on", "instrument_executed_on",
                            "instrument_received_on", "approval_details", "resolution_id", "reference", "notes", "is_sample", "created_by",
                            "created_at", "updated_at", "effective_at", "effective_by") if c in cols]
    ddl = _share_tx_ddl().replace("CREATE TABLE IF NOT EXISTS share_transactions (", "CREATE TABLE share_transactions_v2 (")
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(ddl)
            sel = ", ".join(f"t.{c}" for c in old_cols)
            con.execute(f"INSERT INTO share_transactions_v2 ({', '.join(old_cols)}, ref_no, effective_date, face_value, premium_per_share) "
                        f"SELECT {sel}, (SELECT COUNT(*) FROM share_transactions o WHERE o.company_id = t.company_id AND "
                        f"(o.created_at < t.created_at OR (o.created_at = t.created_at AND o.id <= t.id))), "
                        f"CASE WHEN t.status = 'effective' THEN t.transaction_date END, c.face_value, "
                        f"CASE WHEN t.issue_price IS NOT NULL AND c.face_value IS NOT NULL THEN t.issue_price - c.face_value END "
                        f"FROM share_transactions t LEFT JOIN share_classes c ON c.id = t.share_class_id")
            n_old = con.execute("SELECT COUNT(*) FROM share_transactions").fetchone()[0]
            n_new = con.execute("SELECT COUNT(*) FROM share_transactions_v2").fetchone()[0]
            if n_old != n_new:
                raise RuntimeError(f"share ledger upgrade copied {n_new} of {n_old} rows")
            con.execute("DROP TABLE share_transactions")
            con.execute("ALTER TABLE share_transactions_v2 RENAME TO share_transactions")
            con.execute("CREATE INDEX IF NOT EXISTS ix_sharetx_company ON share_transactions(company_id, status, transaction_date)")
            tables = ["share_transactions", "share_transaction_parties", "shareholding_snapshots"]
            bad = [r for t in tables for r in con.execute(f"PRAGMA foreign_key_check('{t}')").fetchall()]
            if bad:
                raise RuntimeError(f"foreign key check failed after the share ledger upgrade: {len(bad)} rows")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.execute("PRAGMA foreign_keys = ON")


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
        _upgrade_share_ledger(con)
        with transaction(con):
            # Phase 4: extra director and shareholder details on the existing tables (no second register)
            for table, extra in (("company_directors", DIRECTOR_COLS), ("company_shareholders", SHAREHOLDER_COLS), ("share_classes", SHARE_CLASS_COLS),
                                 ("share_transaction_parties", SHARE_PARTY_COLS), ("shareholding_snapshots", SNAPSHOT_COLS)):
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
