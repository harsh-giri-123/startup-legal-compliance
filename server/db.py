"""SQLite access: one connection per request, foreign keys on, explicit transactions."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import sqlite3
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "db", "phase2_schema.sql")
SCHEMA_P3 = os.path.join(ROOT, "db", "phase3_schema.sql")
SCHEMA_P4 = os.path.join(ROOT, "db", "phase4_schema.sql")
SCHEMA_TENANCY = os.path.join(ROOT, "db", "tenancy_schema.sql")
SCHEMA_DOCGEN = os.path.join(ROOT, "db", "docgen_schema.sql")
SCHEMA_RELEASES = os.path.join(ROOT, "db", "release_schema.sql")
SCHEMA_EVENTS = os.path.join(ROOT, "db", "events_schema.sql")
SCHEMA_FOUNDERS = os.path.join(ROOT, "db", "founders_schema.sql")
SCHEMA_DECISIONS = os.path.join(ROOT, "db", "decisions_schema.sql")
SCHEMA_VERSION = 10  # 10 = company decisions, meeting sources and guided resolution fields; 9 = proposed founder ownership (planning tables only; the share ledger is unchanged); 8 = corporate events engine (event lifecycle, per-subscriber processing outbox, history, relationships); 7 = release management (releases, notes, amendments, deployment registry); 6 = document generation engine (template library and versions, generation review workflow); 5 = multi-tenancy (Keycloak identities, roles/permissions, company access, invitations); 1 = Phase 2, 2 = Phase 3 (tasks, evidence, notifications, access roles), 3 = Phase 4 (governance, documents),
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
SHARE_CLASS_COLS = {"class_code": "TEXT", "currency": "TEXT DEFAULT 'INR'", "liquidation_preference": "TEXT", "class_status": "TEXT DEFAULT 'active'"}
SHARE_PARTY_COLS = {"consideration_amount": "REAL"}
SNAPSHOT_COLS = {"snapshot_type": "TEXT DEFAULT 'transaction'", "class_totals_json": "TEXT", "requested_by": "TEXT"}
ORGANISATION_COLS = {"slug": "TEXT", "status": "TEXT NOT NULL DEFAULT 'active'", "settings_json": "TEXT", "updated_at": "TEXT"}
# Schema v10: resolutions gain where they came from (decision, template) and a review request. All nullable.
RESOLUTION_COLS = {"decision_id": "TEXT REFERENCES company_decisions(id) ON DELETE SET NULL", "template_id": "TEXT", "template_version": "TEXT",
                   "review_requested_at": "TEXT", "review_requested_by": "TEXT", "updated_by": "TEXT"}
SESSION_COLS = {"auth_kind": "TEXT NOT NULL DEFAULT 'oidc'", "kc_sid": "TEXT", "kc_sub": "TEXT", "tokens_sealed": "TEXT",
                "access_expires_at": "TEXT"}
# Schema v6: generated documents gain the template version, review workflow, version chain and filing details.
GENERATED_V6 = """CREATE TABLE generated_documents_v6 (
  id                    TEXT PRIMARY KEY,
  company_id            TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  template_id           TEXT NOT NULL,
  template_version      INTEGER NOT NULL DEFAULT 1,
  template_version_id   TEXT REFERENCES document_template_versions(id) ON DELETE SET NULL,
  template_version_label TEXT,
  template_status       TEXT NOT NULL,
  document_name         TEXT,
  document_category     TEXT,
  output_format         TEXT NOT NULL DEFAULT 'docx_pdf' CHECK (output_format IN ('docx','pdf','docx_pdf')),
  generation_status     TEXT NOT NULL DEFAULT 'generated' CHECK (generation_status IN ('generated','failed')),
  review_status         TEXT NOT NULL DEFAULT 'generated' CHECK (review_status IN ('generated','draft','under_review','changes_requested',
                                                                                     'approved','rejected','signed','filed','archived')),
  mode                  TEXT NOT NULL DEFAULT 'draft' CHECK (mode IN ('standard','draft','exceptional','legacy')),
  inputs_json           TEXT NOT NULL,
  context_sha256        TEXT,
  docx_document_id      TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  pdf_document_id       TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  related_record_type   TEXT,
  related_record_id     TEXT,
  root_id               TEXT,
  version_no            INTEGER NOT NULL DEFAULT 1,
  superseded_at         TEXT,
  draft_label           TEXT,
  warnings_json         TEXT,
  manually_edited       INTEGER NOT NULL DEFAULT 0 CHECK (manually_edited IN (0,1)),
  signed_on             TEXT,
  signed_by_names       TEXT,
  filing_reference      TEXT,
  filed_on              TEXT,
  is_sample             INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by            TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at            TEXT NOT NULL,
  updated_at            TEXT NOT NULL
)"""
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


# ---------------------------------------------------------------- schema v5: multi-tenancy
def make_slug(name, ident):
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40].strip("-") or "org"
    return f"{base}-{ident[:6]}"


def _upgrade_docgen(con):
    """v6: rebuild generated_documents with the review workflow (rows kept; old review states mapped), then the new tables."""
    cols = {r["name"] for r in con.execute("PRAGMA table_info(generated_documents)")}
    with open(SCHEMA_DOCGEN, encoding="utf-8") as f:
        ddl = f.read()
    if "template_version_id" not in cols:
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            con.execute("BEGIN IMMEDIATE")
            # the template tables first, so the rebuilt table can reference them
            for stmt in [x for x in ddl.split(";\n") if "CREATE TABLE IF NOT EXISTS document_template" in x]:
                con.execute(stmt)
            con.execute(GENERATED_V6)
            con.execute("INSERT INTO generated_documents_v6 (id, company_id, template_id, template_version, template_status, inputs_json, "
                        "docx_document_id, pdf_document_id, related_record_type, related_record_id, review_status, is_sample, created_by, created_at, "
                        "updated_at, root_id, mode, template_version_label) "
                        "SELECT id, company_id, template_id, template_version, template_status, inputs_json, docx_document_id, pdf_document_id, "
                        "related_record_type, related_record_id, CASE review_status WHEN 'draft' THEN 'draft' ELSE 'approved' END, is_sample, "
                        "created_by, created_at, created_at, id, 'legacy', 'v' || template_version || ' (before the template engine)' FROM generated_documents")
            con.execute("DROP TABLE generated_documents")
            con.execute("ALTER TABLE generated_documents_v6 RENAME TO generated_documents")
            bad = con.execute("PRAGMA foreign_key_check('generated_documents')").fetchall()
            if bad:
                raise RuntimeError(f"foreign key check failed after the generated documents upgrade: {len(bad)} rows")
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.execute("PRAGMA foreign_keys = ON")
    con.execute("CREATE INDEX IF NOT EXISTS ix_generated_company ON generated_documents(company_id, created_at)")
    con.executescript(ddl)


# ---------------------------------------------------------------- schema v8: corporate events engine
def _table_ddl(path, table, new_name):
    with open(path, encoding="utf-8") as f:
        sql = f.read()
    i = sql.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    return sql[i:sql.index("\n);", i) + 3].replace(f"CREATE TABLE IF NOT EXISTS {table} (", f"CREATE TABLE {new_name} (")


def _upgrade_events(con):
    """v8: rebuild corporate_events into the lifecycle layout (every row kept: numbered EV-00001... per company in creation
    order, status processed/reversed, category and source module from the registry), add the 'corporate_event'
    notification type and preference, create the engine's tables. Each step runs once."""
    from . import event_registry as ER
    cols = {r["name"] for r in con.execute("PRAGMA table_info(corporate_events)")}
    migrated = []
    if cols and "ref_no" not in cols:
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(_table_ddl(SCHEMA_P4, "corporate_events", "corporate_events_v7"))
            seq = {}
            old = rows(con, "SELECT * FROM corporate_events ORDER BY company_id, created_at, id")
            for e in old:
                d = ER.get(e["event_type"]) or {"category": "company", "source_module": "company", "legal": False, "priority": "medium"}
                seq[e["company_id"]] = seq.get(e["company_id"], 0) + 1
                status = "reversed" if e.get("event_status") == "reversed" else "processed"
                con.execute("INSERT INTO corporate_events_v7 (id, company_id, ref_no, event_type, event_category, source_module, event_date, "
                            "effective_date, status, legal_effectiveness_status, priority, related_record_type, related_record_id, summary, "
                            "payload_json, outcome_json, dedupe_key, is_sample, created_by, confirmed_by, confirmed_at, published_at, "
                            "processed_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (e["id"], e["company_id"], seq[e["company_id"]], e["event_type"], d["category"], d["source_module"],
                             e["event_date"], e["event_date"] if d["legal"] else None, status,
                             "effective" if d["legal"] else "not_applicable", d["priority"], e["related_record_type"],
                             e["related_record_id"], e["summary"], e["payload_json"], e["outcome_json"], e["dedupe_key"], e["is_sample"],
                             e["created_by"], e["created_by"], e["created_at"], e["created_at"], e["created_at"], e["created_at"],
                             e["created_at"]))
                migrated.append((e["id"], e["company_id"], status))
            n_new = con.execute("SELECT COUNT(*) FROM corporate_events_v7").fetchone()[0]
            if n_new != len(old):
                raise RuntimeError(f"corporate events upgrade copied {n_new} of {len(old)} rows")
            con.execute("DROP TABLE corporate_events")
            con.execute("ALTER TABLE corporate_events_v7 RENAME TO corporate_events")
            con.execute("CREATE INDEX IF NOT EXISTS ix_corpevents ON corporate_events(company_id, event_date)")
            bad = con.execute("PRAGMA foreign_key_check('corporate_events')").fetchall()
            if bad:
                raise RuntimeError(f"foreign key check failed after the corporate events upgrade: {len(bad)} rows")
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.execute("PRAGMA foreign_keys = ON")
    ddl = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'notifications'").fetchone()
    if ddl and "'corporate_event'" not in ddl[0]:
        con.execute("PRAGMA foreign_keys = OFF")
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(_table_ddl(SCHEMA_P3, "notifications", "notifications_v7"))
            names = ", ".join(r["name"] for r in con.execute("PRAGMA table_info(notifications)"))
            con.execute(f"INSERT INTO notifications_v7 ({names}) SELECT {names} FROM notifications")
            con.execute("DROP TABLE notifications")
            con.execute("ALTER TABLE notifications_v7 RENAME TO notifications")
            con.execute("CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id, read_at, created_at)")
            bad = [r for t in ("notifications", "notification_deliveries") for r in con.execute(f"PRAGMA foreign_key_check('{t}')")]
            if bad:
                raise RuntimeError(f"foreign key check failed after the notifications upgrade: {len(bad)} rows")
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.execute("PRAGMA foreign_keys = ON")
    with open(SCHEMA_EVENTS, encoding="utf-8") as f:
        con.executescript(f.read())
    with transaction(con):
        have = {r["name"] for r in con.execute("PRAGMA table_info(notification_preferences)")}
        if "corporate_events" not in have:
            con.execute("ALTER TABLE notification_preferences ADD COLUMN corporate_events INTEGER NOT NULL DEFAULT 1")
        ts = now()
        for eid, cid, status in migrated:
            con.execute("INSERT INTO corporate_event_history(id, event_id, company_id, action, previous_status, new_status, comments, "
                        "created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (new_id(), eid, cid, "migrated", None, status,
                         "Recorded before the corporate events engine (schema v8); processed at the time.", ts))


def _tenancy_ddl(sql, table):
    i = sql.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    return sql[i:sql.index("\n);", i) + 3].replace(f"CREATE TABLE IF NOT EXISTS {table} (", f"CREATE TABLE {table}_v5 (")


def _seed_rbac(con):
    """Roles, permissions and default role permissions from server/rbac.py (the code is the source of the defaults)."""
    from . import rbac as R
    for rid in R.PLATFORM_ROLES:
        con.execute("INSERT INTO roles(id, label, description, scope, rank) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "label=excluded.label, description=excluded.description, scope=excluded.scope, rank=excluded.rank",
                    (rid, rid.replace("_", " ").capitalize(), "Platform role, assigned in Keycloak.", "platform", 1000))
    for rid, label, desc, scope, rank in R.ROLES:
        con.execute("INSERT INTO roles(id, label, description, scope, rank) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "label=excluded.label, description=excluded.description, scope=excluded.scope, rank=excluded.rank",
                    (rid, label, desc, scope, rank))
    for pid, label, module, conf in R.PERMISSIONS:
        con.execute("INSERT INTO permissions(id, label, module, tenant_configurable) VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "label=excluded.label, module=excluded.module, tenant_configurable=excluded.tenant_configurable",
                    (pid, label, module, int(conf)))
    con.execute("DELETE FROM role_permissions")
    for rid, perms in R.DEFAULTS.items():
        for pid in sorted(perms):
            con.execute("INSERT INTO role_permissions(role_id, permission_id) VALUES (?,?)", (rid, pid))
    # a permission that stopped being configurable loses its tenant overrides
    con.execute("DELETE FROM tenant_role_permissions WHERE permission_id NOT IN (SELECT id FROM permissions WHERE tenant_configurable = 1) "
                "OR role_id IN ('tenant_owner','tenant_admin')")


def _upgrade_tenancy(con):
    """Schema v5. Rebuilds users (password columns removed) and organisation_members (new roles, status, company scope),
    deletes every pre-Keycloak session. Runs once (skipped when users.keycloak_user_id exists). One transaction; row counts
    and foreign keys are checked before commit. Mapping: docs/tenancy/01_database_schema.md."""
    ucols = {r["name"] for r in con.execute("PRAGMA table_info(users)")}
    if "keycloak_user_id" in ucols:
        return False
    from . import rbac as R
    with open(SCHEMA_TENANCY, encoding="utf-8") as f:
        sql = f.read()
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            _seed_rbac(con)
            counts = {}
            for t in ("users", "organisation_members"):
                counts[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            con.execute(_tenancy_ddl(sql, "users"))
            admin = "CASE role WHEN 'admin' THEN 'platform_super_admin' ELSE '' END" if "role" in ucols else "''"
            con.execute("INSERT INTO users_v5(id, keycloak_user_id, email, email_verified, name, status, platform_roles, last_login_at, "
                        f"created_at, updated_at) SELECT id, NULL, lower(email), 0, name, 'active', {admin}, last_login_at, created_at, "
                        "updated_at FROM users")
            mcols = {r["name"] for r in con.execute("PRAGMA table_info(organisation_members)")}
            con.execute(_tenancy_ddl(sql, "organisation_members"))
            acc = "access_role" if "access_role" in mcols else "NULL"
            mapping = " ".join(f"WHEN '{old}' THEN '{new}'" for old, new in R.MIGRATION_ROLE_MAP.items())
            con.execute("INSERT INTO organisation_members_v5(id, organisation_id, user_id, access_role, company_scope, status, invited_by, "
                        "created_at, updated_at) SELECT lower(hex(randomblob(16))), organisation_id, user_id, "
                        f"CASE WHEN role = 'owner' THEN 'tenant_owner' ELSE CASE {acc} {mapping} ELSE 'compliance_employee' END END, "
                        "'all', 'active', NULL, created_at, created_at FROM organisation_members")
            for t in ("users", "organisation_members"):
                n = con.execute(f"SELECT COUNT(*) FROM {t}_v5").fetchone()[0]
                if n != counts[t]:
                    raise RuntimeError(f"tenancy upgrade copied {n} of {counts[t]} rows of {t}")
                con.execute(f"DROP TABLE {t}")
                con.execute(f"ALTER TABLE {t}_v5 RENAME TO {t}")
            con.execute("CREATE INDEX IF NOT EXISTS ix_members_user ON organisation_members(user_id)")
            con.execute("DELETE FROM sessions")   # password-era sessions have no Keycloak session behind them
            # only references into the rebuilt tables (other tables may carry rows that later steps of migrate() fix up)
            bad = [b for b in con.execute("PRAGMA foreign_key_check").fetchall()
                   if b[2] in ("users", "organisation_members", "organisations", "roles") or b[0] in ("users", "organisation_members")]
            if bad:
                raise RuntimeError(f"foreign key check failed after the tenancy upgrade: {[tuple(b) for b in bad[:5]]}")
            audit(con, None, None, "schema.tenancy_migrated", "schema", "5",
                  {"users": counts["users"], "memberships": counts["organisation_members"], "passwords_removed": True})
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.execute("PRAGMA foreign_keys = ON")
    return True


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


_AFTER_COMMIT = {}   # id(connection) -> callables to run once the outermost transaction() block has committed


def after_commit(con: sqlite3.Connection, fn) -> None:
    """Run fn() after the current transaction commits (immediately when there is none). Discarded on rollback.
    Used by the corporate events outbox: an event and its processing rows commit together; subscribers run afterwards."""
    if not con.in_transaction:
        fn()
        return
    _AFTER_COMMIT.setdefault(id(con), []).append(fn)


def _run_after_commit(con):
    import logging
    for fn in _AFTER_COMMIT.pop(id(con), []):   # taken out first: a hook may open (and commit) transactions of its own
        try:
            fn()
        except Exception:   # the committed work stands; the outbox row records the failure and is retried
            logging.getLogger("legalops").exception("after-commit hook failed")


@contextlib.contextmanager
def transaction(con: sqlite3.Connection):
    """BEGIN IMMEDIATE … COMMIT; any exception rolls back everything written inside the block.
    Re-entrant: a block opened inside another transaction joins it (the outer block commits or rolls back).
    after_commit() hooks registered inside run after the outermost COMMIT and are dropped on ROLLBACK."""
    if con.in_transaction:
        yield con
        return
    _AFTER_COMMIT.pop(id(con), None)
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        _AFTER_COMMIT.pop(id(con), None)
        raise
    else:
        con.execute("COMMIT")
        _run_after_commit(con)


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
            if "role" in cols:   # layout before schema v5 (the v5 rebuild removes "role")
                if "access_role" not in cols:
                    con.execute("ALTER TABLE organisation_members ADD COLUMN access_role TEXT")
                con.execute("UPDATE organisation_members SET access_role = 'administrator' WHERE access_role IS NULL AND role = 'owner'")
                con.execute("UPDATE organisation_members SET access_role = 'contributor' WHERE access_role IS NULL")
        with open(SCHEMA_TENANCY, encoding="utf-8") as f:
            con.executescript(f.read())
        _upgrade_tenancy(con)
        _upgrade_docgen(con)
        with open(SCHEMA_RELEASES, encoding="utf-8") as f:     # v7: new tables only; nothing existing is touched
            con.executescript(f.read())
        _upgrade_events(con)
        with open(SCHEMA_FOUNDERS, encoding="utf-8") as f:     # v9: new tables only; nothing existing is touched
            con.executescript(f.read())
        with open(SCHEMA_DECISIONS, encoding="utf-8") as f:    # v10: new tables; resolutions gain nullable columns below
            con.executescript(f.read())
        with transaction(con):
            for table, extra in (("organisations", ORGANISATION_COLS), ("sessions", SESSION_COLS), ("resolutions", RESOLUTION_COLS)):
                have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
                for col, typ in extra.items():
                    if col not in have:
                        con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            for o in rows(con, "SELECT id, name, created_at FROM organisations WHERE slug IS NULL OR updated_at IS NULL"):
                con.execute("UPDATE organisations SET slug = COALESCE(slug, ?), updated_at = COALESCE(updated_at, ?) WHERE id = ?",
                            (make_slug(o["name"], o["id"]), o["created_at"], o["id"]))
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_organisations_slug ON organisations(slug)")
            _seed_rbac(con)
            from . import event_registry as ER
            ER.seed(con)
            from . import doc_templates as TPL
            TPL.seed_builtin(con, path)
            from . import releases as REL
            REL.seed_history(con)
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


_SECRET_KEY = re.compile(r"(password|passwd|secret|token|authorization|cookie|code_verifier|^code$)", re.I)


def _redact(v):
    if isinstance(v, dict):
        return {k: ("[removed]" if _SECRET_KEY.search(str(k)) else _redact(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [_redact(x) for x in v]
    return v


def audit(con, user_id, company_id, action, entity=None, entity_id=None, detail=None, ip=None, organisation_id=None):
    """Append-only audit trail of security-relevant and data-changing actions (UPDATE/DELETE are refused by triggers).
    The tenant is taken from the company when not given. Keys that look like secrets are never written."""
    if organisation_id is None and company_id:
        r = con.execute("SELECT organisation_id FROM companies WHERE id = ?", (company_id,)).fetchone()
        organisation_id = r[0] if r else None
    detail = _redact(detail)
    con.execute("INSERT INTO audit_log(id, at, user_id, organisation_id, company_id, action, entity, entity_id, detail_json, ip) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (new_id(), now(), user_id, organisation_id, company_id, action, entity, entity_id, jdump(detail), ip))
