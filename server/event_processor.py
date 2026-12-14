"""CorporateEventProcessor: works off the outbox (corporate_event_processing).

Each (event, subscriber) row is claimed atomically (a conditional UPDATE, with a lease so a crashed worker's claim can be
taken over), then the subscriber runs in its own transaction together with the row's "completed" mark: a subscriber's work
is committed exactly once, and a failure rolls back that subscriber's work only. Other subscribers carry on (partial
processing). Temporary failures are retried with back-off; a permanent failure, or the last attempt, waits for an
administrator (retry from the event page). The event's status is recalculated from its rows after every run.

Runs inline right after the source module commits (corporate_events._dispatch_after_commit) and from the background worker
(run_due) for anything left over.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import socket
import threading
import traceback

from . import db as D
from . import event_handlers as H
from . import event_registry as ER

LOG = logging.getLogger("legalops.events")
BACKOFF_MINUTES = [1, 5, 30, 120, 720]
LEASE_MINUTES = 10


def _now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _iso(t):
    return t.isoformat()


def worker_id():
    return f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"


def _claim(con, row_id, holder):
    now = _now()
    with D.transaction(con):
        n = con.execute("UPDATE corporate_event_processing SET processing_status = 'processing', locked_by = ?, locked_until = ?, "
                        "attempt_count = attempt_count + 1, last_attempt_at = ?, updated_at = ? WHERE id = ? AND ("
                        "processing_status = 'pending' OR (processing_status = 'failed' AND retry_after IS NOT NULL AND retry_after <= ?) "
                        "OR (processing_status = 'processing' AND locked_until < ?))",
                        (holder, _iso(now + dt.timedelta(minutes=LEASE_MINUTES)), _iso(now), _iso(now), row_id, _iso(now), _iso(now))).rowcount
        if n:
            ev = D.row(con, "SELECT e.* FROM corporate_events e JOIN corporate_event_processing p ON p.event_id = e.id WHERE p.id = ?", (row_id,))
            if ev["status"] == "published":
                con.execute("UPDATE corporate_events SET status = 'processing', updated_at = ? WHERE id = ?", (D.now(), ev["id"]))
                con.execute("INSERT INTO corporate_event_history(id, event_id, company_id, action, previous_status, new_status, created_at) "
                            "VALUES (?,?,?,?,?,?,?)", (D.new_id(), ev["id"], ev["company_id"], "processing_started", "published", "processing", D.now()))
    return n == 1


def _hist(con, row, action, comments=None, meta=None, user_id=None):
    con.execute("INSERT INTO corporate_event_history(id, event_id, company_id, action, previous_status, new_status, subscriber_name, "
                "performed_by, comments, metadata_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (D.new_id(), row["event_id"], row["company_id"], action, None, None, row["subscriber_name"], user_id, comments,
                 D.jdump(meta), D.now()))


def _run_one(con, kb, row, holder):
    if not _claim(con, row["id"], holder):
        return None
    row = D.row(con, "SELECT * FROM corporate_event_processing WHERE id = ?", (row["id"],))
    try:
        with D.transaction(con):
            ev = D.row(con, "SELECT * FROM corporate_events WHERE id = ?", (row["event_id"],))
            company = D.row(con, "SELECT * FROM companies WHERE id = ?", (ev["company_id"],))
            ctx = H.Context(con, kb, ev, company, ER.get(ev["event_type"]), row)
            status = "completed"
            try:
                result = H.HANDLERS[row["subscriber_name"]](ctx) or {}
            except H.NotRequired as nr:
                status, result = "not_required", {"reason": str(nr)}
            n = con.execute("UPDATE corporate_event_processing SET processing_status = ?, completed_at = ?, result_json = ?, error_kind = NULL, "
                            "error_message = NULL, retry_after = NULL, locked_by = NULL, locked_until = NULL, updated_at = ? "
                            "WHERE id = ? AND locked_by = ?", (status, D.now(), D.jdump(result), D.now(), row["id"], holder)).rowcount
            if n != 1:   # our claim was taken over (lease expired): the other worker's run counts, ours is rolled back
                raise _LostClaim()
            _hist(con, row, "subscriber_" + status, result.get("summary") or result.get("reason"), result)
        return status
    except _LostClaim:
        return None
    except Exception as exc:   # noqa: BLE001 - the subscriber's work is rolled back; the row records why
        permanent = isinstance(exc, H.PermanentError)
        LOG.warning("corporate event %s subscriber %s failed (%s): %s", row["event_id"], row["subscriber_name"],
                    "permanent" if permanent else "temporary", exc)
        LOG.debug("subscriber failure", exc_info=True)
        attempts = row["attempt_count"]
        retry = None
        if not permanent and attempts < row["max_attempts"]:
            retry = _iso(_now() + dt.timedelta(minutes=BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]))
        msg = (str(exc) or exc.__class__.__name__)[:500]
        with D.transaction(con):
            con.execute("UPDATE corporate_event_processing SET processing_status = 'failed', error_kind = ?, error_message = ?, retry_after = ?, "
                        "locked_by = NULL, locked_until = NULL, updated_at = ? WHERE id = ?",
                        ("permanent" if permanent else "temporary", msg, retry, D.now(), row["id"]))
            _hist(con, row, "subscriber_failed", msg, {"attempt": attempts, "kind": "permanent" if permanent else "temporary",
                                                      "retry_after": retry})
        return "failed"


class _LostClaim(Exception):
    pass


def aggregate(con, event_id):
    """Event status from its processing rows; merges subscriber results into outcome_json; alerts on a final failure."""
    with D.transaction(con):
        ev = D.row(con, "SELECT * FROM corporate_events WHERE id = ?", (event_id,))
        if not ev or ev["status"] not in ("published", "processing", "partially_processed", "processed", "failed", "reversed"):
            return ev and ev["status"]
        rows = D.rows(con, "SELECT * FROM corporate_event_processing WHERE event_id = ?", (event_id,))
        st = [r["processing_status"] for r in rows]
        outcome = {}
        for r in rows:
            res = D.jload(r["result_json"]) or {}
            outcome.update(res.get("outcome") or {})
        if not rows or all(s in ("completed", "not_required") for s in st):
            new = "processed"
        elif any(s in ("pending", "processing") for s in st) or any(r["processing_status"] == "failed" and r["retry_after"] for r in rows):
            new = "processing"
        elif any(s in ("completed", "not_required") for s in st):
            new = "partially_processed"
        else:
            new = "failed"
        if ev["status"] == "reversed":   # a reversed event keeps that status; its processing still completes
            new = "reversed"
        ts = D.now()
        con.execute("UPDATE corporate_events SET status = ?, outcome_json = ?, processed_at = CASE WHEN ? = 'processed' THEN ? ELSE processed_at END, "
                    "updated_at = ? WHERE id = ?", (new, D.jdump(outcome), new, ts, ts, event_id))
        if new != ev["status"]:
            con.execute("INSERT INTO corporate_event_history(id, event_id, company_id, action, previous_status, new_status, comments, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), event_id, ev["company_id"], "status_changed", ev["status"], new,
                                                     _status_note(rows, new), ts))
            if new in ("failed", "partially_processed") and not ev["is_sample"]:
                H.alert_failure(con, ev, [r for r in rows if r["processing_status"] == "failed"])
    return new


def _status_note(rows, new):
    if new == "processed":
        return "All subscribers finished."
    failed = [ER.SUBSCRIBERS.get(r["subscriber_name"], r["subscriber_name"]) for r in rows if r["processing_status"] == "failed"]
    if new in ("failed", "partially_processed"):
        return "Needs attention: " + ", ".join(failed) + " failed and will not be retried automatically."
    if failed:
        return "Retrying: " + ", ".join(failed)
    return None


def process_event(con, kb, event_id, holder=None):
    """Run every due subscriber of one event, in registry order, then recalculate the event's status."""
    holder = holder or worker_id()
    rows = D.rows(con, "SELECT * FROM corporate_event_processing WHERE event_id = ?", (event_id,))
    rows.sort(key=lambda r: ER.ORDER.index(r["subscriber_name"]) if r["subscriber_name"] in ER.ORDER else 99)
    ran = {}
    for r in rows:
        res = _run_one(con, kb, r, holder)
        if res:
            ran[r["subscriber_name"]] = res
    status = aggregate(con, event_id)
    return {"event_id": event_id, "ran": ran, "status": status}


def due_events(con, limit=50):
    now = D.now()
    return [r["event_id"] for r in D.rows(
        con, "SELECT event_id, MIN(created_at) first FROM corporate_event_processing WHERE processing_status = 'pending' "
             "OR (processing_status = 'failed' AND retry_after IS NOT NULL AND retry_after <= ?) "
             "OR (processing_status = 'processing' AND locked_until < ?) GROUP BY event_id ORDER BY first LIMIT ?", (now, now, limit))]


def run_due(con, kb, limit=50):
    """Background pass: events with pending rows (not run inline, e.g. after a crash), due retries, expired claims."""
    out = {"events": 0, "completed": 0, "failed": 0}
    for eid in due_events(con, limit):
        try:
            r = process_event(con, kb, eid)
        except Exception:   # noqa: BLE001 - one event must not stop the others
            traceback.print_exc()
            continue
        out["events"] += 1
        out["completed"] += sum(1 for v in r["ran"].values() if v in ("completed", "not_required"))
        out["failed"] += sum(1 for v in r["ran"].values() if v == "failed")
    return out


def retry(con, kb, user, company, event_id, subscriber=None, ip=None):
    """Manual retry by an administrator: failed rows (or one subscriber's) get one more attempt, now."""
    from . import access as AC
    from . import corporate_events as CE
    from . import security as S
    AC.require(con, user, company, "events.process")
    ev = CE._get(con, company, event_id)
    with D.transaction(con):
        sql = "SELECT * FROM corporate_event_processing WHERE event_id = ? AND processing_status = 'failed'"
        args = [ev["id"]]
        if subscriber:
            sql += " AND subscriber_name = ?"
            args.append(subscriber)
        rows = D.rows(con, sql, args)
        if not rows:
            raise S.ValidationError({"retry": "Nothing has failed for this event."})
        for r in rows:
            con.execute("UPDATE corporate_event_processing SET processing_status = 'pending', retry_after = NULL, error_kind = NULL, "
                        "max_attempts = MAX(max_attempts, attempt_count + 1), updated_at = ? WHERE id = ?", (D.now(), r["id"]))
            _hist(con, r, "retry_requested", "Retry requested", {"previous_error": r["error_message"]}, user["id"])
        if ev["status"] in ("failed", "partially_processed"):
            con.execute("UPDATE corporate_events SET status = 'processing', updated_at = ? WHERE id = ?", (D.now(), ev["id"]))
        D.audit(con, user["id"], company["id"], "corporate_event.retry", "corporate_event", ev["id"],
                {"subscribers": [r["subscriber_name"] for r in rows]}, ip)
    return process_event(con, kb, ev["id"])
