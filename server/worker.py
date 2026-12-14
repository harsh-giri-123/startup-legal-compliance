"""Scheduled jobs: run by a background thread in the server and by `python3 -m server run-jobs` (cron).

Each run, under a database lease so two processes never run jobs at the same time:
  1. once per company per day (or when the legal knowledge base changes): re-check applicability for today's date
     (a new version is stored only if something changed) and reconcile tasks (new periods, recalculated deadlines);
  2. create due-date reminders and overdue notices (deduplicated);
  3. deliver pending e-mail notifications.
Nothing depends on a browser being open.
"""
from __future__ import annotations

import datetime as dt
import os
import socket
import threading
import traceback

from . import assessment as A
from . import db as D
from . import notify as N
from . import tasks as T

LEASE_MINUTES = 10


def _acquire(con, name, holder):
    now = dt.datetime.now(dt.timezone.utc)
    exp = (now + dt.timedelta(minutes=LEASE_MINUTES)).replace(microsecond=0).isoformat()
    with D.transaction(con):
        con.execute("INSERT INTO job_locks(name, holder, expires_at) VALUES (?, NULL, NULL) ON CONFLICT(name) DO NOTHING", (name,))
        n = con.execute("UPDATE job_locks SET holder = ?, expires_at = ? WHERE name = ? AND (holder IS NULL OR expires_at < ?)",
                        (holder, exp, name, now.replace(microsecond=0).isoformat())).rowcount
    return n == 1


def _release(con, name, holder):
    with D.transaction(con):
        con.execute("UPDATE job_locks SET holder = NULL, expires_at = NULL WHERE name = ? AND holder = ?", (name, holder))


def run_jobs(db_path, kb, today=None, channel=None, force_sync=False):
    today = today or dt.date.today()
    con = D.connect(db_path)
    holder = f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"
    rid = D.new_id()
    out = {"companies": 0, "synced": 0, "reassessed": 0, "reminders": 0, "emails": 0, "errors": 0, "skipped": False}
    try:
        if not _acquire(con, "compliance-jobs", holder):
            out["skipped"] = True
            return out
        with D.transaction(con):
            con.execute("INSERT INTO job_runs(id, job, started_at, status) VALUES (?,?,?,?)", (rid, "compliance-jobs", D.now(), "running"))
        companies = D.rows(con, "SELECT c.id, s.last_synced_on, s.last_kb_version FROM companies c LEFT JOIN company_task_state s "
                                "ON s.company_id = c.id WHERE c.company_status = 'active'")
        for c in companies:
            out["companies"] += 1
            if not force_sync and c["last_synced_on"] == today.isoformat() and c["last_kb_version"] == kb.version:
                continue
            try:
                with D.transaction(con):
                    if not A.latest_completed(con, c["id"]):
                        continue
                    res = A.run(con, kb, c["id"], None, "refresh", "Daily re-check (date or legal rules changed)", as_of=today)
                    if res["created"]:
                        out["reassessed"] += 1
                    T.sync(con, kb, c["id"], None, as_of=today, reason="Daily schedule update")
                    out["synced"] += 1
            except Exception:   # noqa: BLE001 - one company's failure must not stop the others
                out["errors"] += 1
                traceback.print_exc()
        with D.transaction(con):
            out["reminders"] = N.run_reminders(con, today)
        out["emails"] = N.deliver_pending(con, channel)
        try:                                              # month-end ownership snapshots (derived records; idempotent)
            from . import shares as SH
            out["snapshots"] = SH.periodic_snapshots(con, today)
        except Exception:   # noqa: BLE001
            out["errors"] += 1
            traceback.print_exc()
        with D.transaction(con):
            con.execute("UPDATE job_runs SET finished_at = ?, status = ?, detail_json = ? WHERE id = ?",
                        (D.now(), "ok" if not out["errors"] else "partial", D.jdump(out), rid))
        return out
    finally:
        try:
            _release(con, "compliance-jobs", holder)
        finally:
            con.close()


def run_events(db_path, kb, limit=100):
    """Corporate events outbox pass: subscribers not run inline (crash), retries that are due, expired claims.
    Safe to run from several processes: each processing row is claimed atomically."""
    from . import event_processor as P
    con = D.connect(db_path)
    try:
        return P.run_due(con, kb, limit)
    finally:
        con.close()


class Worker(threading.Thread):
    """Compliance jobs every interval_seconds (default 15 min); the corporate events outbox every events_interval (1 min)."""
    def __init__(self, db_path, kb, interval_seconds=900, events_interval=60):
        super().__init__(daemon=True, name="compliance-worker")
        self.db_path, self.kb, self.interval = db_path, kb, interval_seconds
        self.events_interval = max(5, min(events_interval, interval_seconds))
        self.stop_event = threading.Event()

    def run(self):
        self.stop_event.wait(5)   # let the server start first
        last_jobs = None
        while not self.stop_event.is_set():
            now = dt.datetime.now().timestamp()
            if last_jobs is None or now - last_jobs >= self.interval:
                last_jobs = now
                try:
                    run_jobs(self.db_path, self.kb)
                except Exception:   # noqa: BLE001
                    traceback.print_exc()
            try:
                run_events(self.db_path, self.kb)
            except Exception:   # noqa: BLE001
                traceback.print_exc()
            self.stop_event.wait(self.events_interval)

    def stop(self):
        self.stop_event.set()
