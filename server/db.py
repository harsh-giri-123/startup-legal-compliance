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
SCHEMA_VERSION = 2   # 1 = Phase 2, 2 = Phase 3 (tasks, evidence, notifications, access roles)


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
        with transaction(con):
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
