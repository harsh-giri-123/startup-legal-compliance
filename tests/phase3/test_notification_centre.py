"""Notification centre: no same-run overdue pairs, legacy pairs listed once, categories, organisation filter, paging,
read/unread ownership and tenant isolation."""
from __future__ import annotations

import datetime as dt
import unittest

from helpers3 import DBCase, db_user

from server import db as D
from server import notify as N
from server import security as S
from server import store as ST

NEW = {"D_COMMENCEMENT": "no", "D_FIRST_AGM_HELD": "no"}


class Centre(DBCase):
    def remind(self, today):
        with D.transaction(self.con):
            return N.run_reminders(self.con, today)

    def keys(self, tid):
        return sorted(r["dedupe_key"].split(":")[0] for r in D.rows(self.con, "SELECT dedupe_key FROM notifications WHERE user_id = ? AND task_id = ?",
                                                                     (self.user["id"], tid)) if r["dedupe_key"].startswith("overdue"))

    def note(self, cid, title, ntype="corporate_event", key=None, user=None, at=None):
        with D.transaction(self.con):
            nid = N.create(self.con, (user or self.user)["id"], cid, None, ntype, title, "msg", key or title)
            if at:
                self.con.execute("UPDATE notifications SET created_at = ? WHERE id = ?", (at, nid))
        return nid

    # ---------------------------------------------------------------- duplicates
    def test_no_overdue_pair_in_one_run_and_follow_up_after_30_days(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        t = self.task(cid, "OB-POST-003", "once")                       # due 2026-12-12
        self.remind(dt.date(2027, 2, 6))                                 # first seen 56 days overdue
        self.remind(dt.date(2027, 2, 6))
        self.assertEqual(self.keys(t["id"]), ["overdue"])                # not "overdue" + "overdue30" together
        self.remind(dt.date(2027, 3, 1))                                 # 23 days after the first notice: still one
        self.assertEqual(self.keys(t["id"]), ["overdue"])
        self.remind(dt.date(2027, 3, 8))                                 # 30 days after it: the follow-up
        self.remind(dt.date(2027, 3, 9))
        self.assertEqual(self.keys(t["id"]), ["overdue", "overdue30"])

    def test_legacy_same_day_pair_listed_once_and_read_together(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        t = self.task(cid, "OB-POST-003", "once")
        with D.transaction(self.con):                                    # what the old reminder job wrote
            N.create(self.con, self.user["id"], cid, t["id"], "overdue", "Overdue: X", "m", f"overdue:{t['id']}:2026-12-12")
            N.create(self.con, self.user["id"], cid, t["id"], "overdue", "Still overdue: X", "m", f"overdue30:{t['id']}:2026-12-12")
        before = D.row(self.con, "SELECT COUNT(*) n FROM notifications WHERE user_id = ?", (self.user["id"],))["n"]
        out = N.listing(self.con, self.user, limit=200)
        mine = [i for i in out["items"] if i["task_id"] == t["id"]]
        self.assertEqual([i["title"] for i in mine], ["Overdue: X"])
        self.assertEqual(out["unread"], len([i for i in out["items"] if not i["read_at"]]))
        N.mark_read(self.con, self.user, [mine[0]["id"]])
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM notifications WHERE task_id = ? AND read_at IS NULL", (t["id"],))["n"], 0)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM notifications WHERE user_id = ?", (self.user["id"],))["n"], before)  # nothing deleted

    # ---------------------------------------------------------------- filters and paging
    def test_categories_and_enrichment(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        t = self.task(cid, "OB-POST-003", "once")
        self.remind(dt.date(2026, 12, 20))
        self.note(cid, "Director appointed", key="ce:abc123")
        allc = N.listing(self.con, self.user, limit=200)
        comp = N.listing(self.con, self.user, limit=200, category="compliance")
        co = N.listing(self.con, self.user, limit=200, category="company")
        self.assertEqual({i["category"] for i in comp["items"]}, {"compliance"})
        self.assertEqual([i["title"] for i in co["items"]], ["Director appointed"])
        self.assertEqual(len(comp["items"]) + len(co["items"]), len(allc["items"]))
        self.assertEqual(co["items"][0]["event_id"], "abc123")
        od = next(i for i in comp["items"] if i["task_id"] == t["id"])
        self.assertEqual((od["due_date"], od["organisation_id"]), ("2026-12-12", self.org))
        self.assertTrue(od["organisation_name"])
        self.assertEqual(allc["unread_by_category"]["company"], 1)
        with self.assertRaises(S.ValidationError):
            N.listing(self.con, self.user, category="account")

    def test_paging_has_no_gaps_or_repeats(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        for i in range(7):
            self.note(cid, f"N{i}", at="2026-12-10T10:00:00" if i < 4 else f"2026-12-1{i}T10:00:00")   # ties on created_at too
        seen, cur = [], None
        while True:
            page = N.listing(self.con, self.user, limit=3, category="company", before=cur)
            seen += [i["title"] for i in page["items"]]
            cur = page["next"]
            if not cur:
                break
        self.assertEqual(sorted(seen), [f"N{i}" for i in range(7)])
        self.assertEqual(len(seen), 7)

    def test_unread_filter_and_mark_unread_own_only(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        a = self.note(cid, "A")
        self.note(cid, "B")
        N.mark_read(self.con, self.user, [a])
        self.assertEqual([i["title"] for i in N.listing(self.con, self.user, unread_only=True, category="company")["items"]], ["B"])
        other = db_user(self.con, "other@example.com", "Other")
        N.mark_unread(self.con, other, [a])                               # someone else's id: nothing changes
        self.assertIsNotNone(D.row(self.con, "SELECT read_at FROM notifications WHERE id = ?", (a,))["read_at"])
        N.mark_unread(self.con, self.user, [a])
        self.assertIsNone(D.row(self.con, "SELECT read_at FROM notifications WHERE id = ?", (a,))["read_at"])
        with self.assertRaises(S.ValidationError):
            N.mark_unread(self.con, self.user, [])

    def test_mark_all_read_respects_filters(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        self.note(cid, "Event")
        self.remind(dt.date(2026, 12, 20))
        N.mark_read(self.con, self.user, category="company")
        out = N.listing(self.con, self.user, limit=200)
        self.assertEqual(out["unread_by_category"]["company"], 0)
        self.assertGreater(out["unread_by_category"]["compliance"], 0)

    # ---------------------------------------------------------------- organisations and isolation
    def test_organisation_filter_and_isolation(self):
        mine = self.company(inc="2026-06-15", answers=NEW, name="Mine Private Limited")
        boss = db_user(self.con, "boss@example.com", "Boss", org_name="Second Org")
        org2 = D.row(self.con, "SELECT organisation_id FROM organisation_members WHERE user_id = ?", (boss["id"],))["organisation_id"]
        theirs = ST.create_company(self.con, None, boss, {"company_name": "Theirs Private Limited", "company_type": "PRIVATE_LIMITED",
                                                          "incorporation_date": "2026-06-15"})["company"]["id"]
        self.note(mine, "In mine")
        self.note(theirs, "In theirs")                                   # addressed to me, but I am not in that organisation
        self.assertNotIn("In theirs", [i["title"] for i in N.listing(self.con, self.user, limit=200)["items"]])
        with self.assertRaises(S.ValidationError):                       # cannot ask for an organisation I don't belong to
            N.listing(self.con, self.user, org=org2)
        N.mark_read(self.con, self.user)                                 # does not leak into the other organisation either
        self.assertIsNone(D.row(self.con, "SELECT read_at FROM notifications WHERE title = 'In theirs'")["read_at"])
        # join the second organisation: now visible, and filterable by organisation
        self.con.execute("INSERT INTO organisation_members(id, organisation_id, user_id, access_role, company_scope, status, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), org2, self.user["id"], "viewer", "all", "active", D.now(), D.now()))
        out = N.listing(self.con, self.user, limit=200)
        self.assertEqual({o["id"] for o in out["organisations"]}, {self.org, org2})
        only2 = N.listing(self.con, self.user, limit=200, org=org2)
        self.assertEqual([i["title"] for i in only2["items"]], ["In theirs"])
        self.assertEqual(only2["items"][0]["organisation_name"], "Second Org")


if __name__ == "__main__":
    unittest.main()
