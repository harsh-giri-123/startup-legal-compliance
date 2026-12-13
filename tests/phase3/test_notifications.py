"""Part 16: reminder scheduling, delivery, duplicate prevention, overdue notices, preferences, the worker."""
from __future__ import annotations

import datetime as dt
import unittest

from helpers3 import AS_OF, DBCase, KB

from server import db as D
from server import notify as N
from server import worker as W

NEW = {"D_COMMENCEMENT": "no", "D_FIRST_AGM_HELD": "no"}


class FakeChannel:
    name = "email"

    def __init__(self, configured=True, fail=False):
        self.configured, self.fail, self.sent = configured, fail, []

    def send(self, to, n):
        if self.fail:
            raise ConnectionError("smtp down")
        self.sent.append((to, n["title"]))


class Notifications(DBCase):
    def n(self, kind=None):
        q = "SELECT * FROM notifications WHERE user_id = ?" + (" AND notification_type = ?" if kind else "")
        return D.rows(self.con, q, (self.user["id"], kind) if kind else (self.user["id"],))

    def remind(self, today):
        with D.transaction(self.con):
            return N.run_reminders(self.con, today)

    def test_generation_notifies_once_per_sync(self):
        self.company(inc="2026-06-15", answers=NEW)
        self.assertEqual(len(self.n("task_generated")), 1)

    def test_reminder_uses_tightest_threshold_and_dedupes(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        t = self.task(cid, "OB-POST-003", "once")            # due 2026-12-12
        self.remind(dt.date(2026, 11, 5))                       # 37 days before: nothing yet
        self.assertEqual([x for x in self.n("deadline_reminder") if x["task_id"] == t["id"]], [])
        self.remind(dt.date(2026, 11, 20))                      # 22 days: the 30-day reminder
        self.remind(dt.date(2026, 11, 20))                      # same day again: no duplicate
        r = [x for x in self.n("deadline_reminder") if x["task_id"] == t["id"]]
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0]["dedupe_key"].endswith(":30"))
        self.remind(dt.date(2026, 12, 9))                       # 3 days: one more (3-day), not 15 and 7 as well
        r = [x for x in self.n("deadline_reminder") if x["task_id"] == t["id"]]
        self.assertEqual(sorted(x["dedupe_key"].rsplit(":", 1)[1] for x in r), ["3", "30"])

    def test_overdue_notice_once(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        t = self.task(cid, "OB-POST-003", "once")
        for _ in range(3):
            self.remind(AS_OF)
        self.assertEqual(len([x for x in self.n("overdue") if x["task_id"] == t["id"]]), 1)

    def test_preferences_switch_reminders_off(self):
        N.save_prefs(self.con, self.user, {"deadline_reminders": False, "overdue_reminders": False, "reminder_days": "10,2"})
        self.company(inc="2026-06-15", answers=NEW)
        self.remind(AS_OF)
        self.assertEqual(self.n("deadline_reminder") + self.n("overdue"), [])
        self.assertEqual(N.prefs(self.con, self.user["id"])["reminder_days_list"], [10, 2])

    def test_preferences_validation(self):
        from server import security as S
        with self.assertRaises(S.ValidationError):
            N.save_prefs(self.con, self.user, {"reminder_days": "0,500"})

    def test_email_channel_delivery_and_unconfigured_skip(self):
        N.save_prefs(self.con, self.user, {"email_enabled": True})
        self.company(inc="2026-06-15", answers=NEW)
        self.remind(AS_OF)
        pend = D.row(self.con, "SELECT COUNT(*) n FROM notification_deliveries WHERE status = 'pending'")["n"]
        self.assertGreater(pend, 0)
        ch = FakeChannel()
        self.assertEqual(N.deliver_pending(self.con, ch), pend)
        self.assertTrue(all(to == "owner@example.com" for to, _ in ch.sent))
        self.assertEqual(N.deliver_pending(self.con, ch), 0)               # never sent twice
        # unconfigured channel: recorded as skipped, nothing raised
        D.rows(self.con, "SELECT 1")
        self.con.execute("UPDATE notification_deliveries SET status = 'pending'")
        N.deliver_pending(self.con, FakeChannel(configured=False))
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM notification_deliveries WHERE status != 'skipped'")["n"], 0)

    def test_failed_delivery_retries_then_fails(self):
        N.save_prefs(self.con, self.user, {"email_enabled": True})
        self.company(inc="2026-06-15", answers=NEW)
        bad = FakeChannel(fail=True)
        for _ in range(5):
            N.deliver_pending(self.con, bad)
        self.assertEqual({r["status"] for r in D.rows(self.con, "SELECT status FROM notification_deliveries")}, {"failed"})

    def test_mark_read_only_touches_own_notifications(self):
        from server import store as ST
        self.company(inc="2026-06-15", answers=NEW)
        other = ST.register(self.con, "other@example.com", "password12345", "Other")
        N.mark_read(self.con, other)
        self.assertTrue(all(x["read_at"] is None for x in self.n()))
        out = N.mark_read(self.con, self.user)
        self.assertEqual(out["unread"], 0)


class Worker(DBCase):
    def test_jobs_run_without_a_browser_and_are_idempotent(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        out = W.run_jobs(self.path, KB, today=AS_OF, channel=FakeChannel(configured=False), force_sync=True)
        self.assertEqual((out["synced"], out["errors"], out["skipped"]), (1, 0, False))
        self.assertGreater(out["reminders"], 0)
        again = W.run_jobs(self.path, KB, today=AS_OF, channel=FakeChannel(configured=False))
        self.assertEqual((again["synced"], again["reminders"]), (0, 0))   # already synced today; reminders deduplicated
        runs = D.rows(self.con, "SELECT * FROM job_runs WHERE job = 'compliance-jobs'")
        self.assertEqual(len(runs), 2)
        self.assertTrue(all(r["status"] == "ok" for r in runs))
        self.assertTrue(self.tasks(cid))

    def test_new_financial_year_creates_next_period(self):
        cid = self.company()
        W.run_jobs(self.path, KB, today=dt.date(2027, 4, 3), channel=FakeChannel(configured=False))
        keys = {t["period_key"] for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-002"}
        self.assertIn("2027-28", keys)

    def test_lease_prevents_concurrent_runs(self):
        con = D.connect(self.path)
        self.assertTrue(W._acquire(con, "compliance-jobs", "other-process"))
        out = W.run_jobs(self.path, KB, today=AS_OF, channel=FakeChannel(configured=False))
        self.assertTrue(out["skipped"])
        W._release(con, "compliance-jobs", "other-process")
        con.close()
        self.assertFalse(W.run_jobs(self.path, KB, today=AS_OF, channel=FakeChannel(configured=False))["skipped"])


if __name__ == "__main__":
    unittest.main()
