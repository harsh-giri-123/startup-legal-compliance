"""Consistent backups and non-destructive restores of the application data (standard library only).

A backup directory holds:
  legalops.db     an online copy made with SQLite's backup API (safe while the server runs), integrity-checked
  evidence.tar.gz uploaded evidence files (<db dir>/evidence), if any
  MANIFEST.json   schema version, row counts and sha256 of each file

Not included: session.key (a secret; losing it only signs everyone out) and Keycloak, which is backed up separately
with pg_dump (deploy/scripts/backup.sh). Restore never deletes anything: the current database and evidence folder are
renamed to *.pre-restore-<time> before the backup is put in place."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import tarfile

COUNTED = ("organisations", "users", "organisation_members", "companies", "company_memberships", "compliance_tasks", "evidence",
           "documents", "share_transactions", "audit_log")


def _stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _counts(con):
    out = {}
    for t in COUNTED:
        try:
            out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.OperationalError:
            pass
    return out


def backup(db_path, out_root):
    if not os.path.exists(db_path):
        raise SystemExit(f"no database at {db_path}")
    target = os.path.join(out_root, "legalops-" + _stamp())
    os.makedirs(target, mode=0o700)
    dst_db = os.path.join(target, "legalops.db")
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_db)
    with dst:
        src.backup(dst)
    ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
    version = dst.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
    counts = _counts(dst)
    src.close()
    dst.close()
    if ok != "ok":
        raise SystemExit(f"backup failed the integrity check: {ok}")
    os.chmod(dst_db, 0o600)
    files = {"legalops.db": _sha256(dst_db)}
    ev = os.path.join(os.path.dirname(os.path.abspath(db_path)), "evidence")
    if os.path.isdir(ev):
        tpath = os.path.join(target, "evidence.tar.gz")
        with tarfile.open(tpath, "w:gz") as t:
            t.add(ev, arcname="evidence")
        os.chmod(tpath, 0o600)
        files["evidence.tar.gz"] = _sha256(tpath)
    manifest = {"created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "source": os.path.abspath(db_path),
                "schema_version": version, "row_counts": counts, "sha256": files}
    with open(os.path.join(target, "MANIFEST.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    return target, manifest


def verify(backup_dir):
    with open(os.path.join(backup_dir, "MANIFEST.json")) as f:
        m = json.load(f)
    for name, digest in m["sha256"].items():
        if _sha256(os.path.join(backup_dir, name)) != digest:
            raise SystemExit(f"{name} does not match MANIFEST.json: the backup is damaged")
    con = sqlite3.connect(f"file:{os.path.join(backup_dir, 'legalops.db')}?mode=ro", uri=True)
    ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    if ok != "ok":
        raise SystemExit(f"backup database failed the integrity check: {ok}")
    return m


def restore(db_path, backup_dir):
    """Run only while the server is stopped. Keeps the current data beside the restored copy."""
    m = verify(backup_dir)
    stamp = _stamp()
    kept = []
    for suffix in ("", "-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.rename(p, f"{p}.pre-restore-{stamp}")
            kept.append(f"{p}.pre-restore-{stamp}")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    shutil.copy2(os.path.join(backup_dir, "legalops.db"), db_path)
    os.chmod(db_path, 0o600)
    ev = os.path.join(os.path.dirname(os.path.abspath(db_path)), "evidence")
    tpath = os.path.join(backup_dir, "evidence.tar.gz")
    if os.path.exists(tpath):
        if os.path.isdir(ev):
            os.rename(ev, f"{ev}.pre-restore-{stamp}")
            kept.append(f"{ev}.pre-restore-{stamp}")
        with tarfile.open(tpath, "r:gz") as t:
            t.extractall(os.path.dirname(os.path.abspath(db_path)), filter="data")
    con = sqlite3.connect(db_path)
    counts = _counts(con)
    con.close()
    if counts != m["row_counts"]:
        raise SystemExit(f"restored row counts differ from the manifest: {counts} vs {m['row_counts']}")
    return m, kept
