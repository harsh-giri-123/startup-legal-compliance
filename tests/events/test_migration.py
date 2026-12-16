"""Schema v7 -> v8 upgrade (the events engine; v7 = release management): corporate_events keeps every row (numbered, status mapped, history added), notifications gain the
'corporate_event' type without losing rows, preferences gain a column, the engine's tables appear. Idempotent."""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase4"))

from helpers4 import KB, D, GovCase, days  # noqa: E402

V6_EVENTS = """CREATE TABLE corporate_events (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE, event_type TEXT NOT NULL,
  event_date TEXT NOT NULL, event_status TEXT NOT NULL DEFAULT 'processed' CHECK (event_status IN ('processed','reversed')),
  related_record_type TEXT NOT NULL, related_record_id TEXT NOT NULL, summary TEXT NOT NULL, payload_json TEXT, outcome_json TEXT,
  dedupe_key TEXT NOT NULL, is_sample INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by TEXT REFERENCES users(id) ON DELETE SET NULL, created_at TEXT NOT NULL, UNIQUE (company_id, dedupe_key))"""


class Upgrade(GovCase):
    def make_v6(self):
        """Turn this (v8) database back into the pre-events layout (v7), with three events recorded the v6 way."""
        con = self.con
        con.execute("PRAGMA foreign_keys = OFF")
        for t in ("corporate_event_processing", "corporate_event_history", "corporate_event_relationships", "corporate_event_subscribers",
                  "corporate_events"):
            con.execute(f"DROP TABLE {t}")
        con.execute(V6_EVENTS)
        ts = D.now()
        rows = [("a" * 32, "director_appointed", days(-30), "processed", "director_event", "x1", "Neha appointed", ts),
                ("b" * 32, "shares_allotted", days(-20), "reversed", "share_transaction", "x2", "SH-002 allotment", ts),
                ("c" * 32, "director_appointment_proposed", days(-10), "processed", "director_event", "x3", "Vik proposed", ts)]
        for i, (eid, et, date, st, rt, rid, summ, at) in enumerate(rows):
            con.execute("INSERT INTO corporate_events(id, company_id, event_type, event_date, event_status, related_record_type, related_record_id, "
                        "summary, outcome_json, dedupe_key, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, self.cid, et, date, st, rt, rid, summ, '{"reassessed": true}', f"{et}:{rid}", self.user["id"], f"{at}{i}"))
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'notifications'").fetchone()[0]
        con.execute("ALTER TABLE notifications RENAME TO n7")
        con.execute(sql.replace(",'corporate_event'", ""))
        con.execute("INSERT INTO notifications SELECT * FROM n7 WHERE notification_type != 'corporate_event'")
        con.execute("DROP TABLE n7")
        con.execute("ALTER TABLE notification_preferences DROP COLUMN corporate_events")
        con.execute("DELETE FROM schema_migrations WHERE version = 8")
        con.execute("PRAGMA foreign_keys = ON")

    def test_upgrade_keeps_everything(self):
        self.make_v6()
        n_notif = D.row(self.con, "SELECT COUNT(*) n FROM notifications", ())["n"]
        self.con.close()
        D.migrate(self.path, KB)
        D.migrate(self.path, KB)                                                 # a second start changes nothing
        self.con = con = D.connect(self.path)
        evs = D.rows(con, "SELECT * FROM corporate_events ORDER BY ref_no")
        self.assertEqual([(e["ref_no"], e["event_type"], e["status"]) for e in evs],
                         [(1, "director_appointed", "processed"), (2, "shares_allotted", "reversed"), (3, "director_appointment_proposed", "processed")])
        self.assertEqual([e["legal_effectiveness_status"] for e in evs], ["effective", "effective", "not_applicable"])
        self.assertEqual((evs[0]["event_category"], evs[0]["source_module"], evs[0]["summary"]), ("directors", "directors", "Neha appointed"))
        self.assertEqual(D.row(con, "SELECT COUNT(*) n FROM corporate_event_history WHERE action = 'migrated'", ())["n"], 3)
        self.assertEqual(D.row(con, "SELECT COUNT(*) n FROM notifications", ())["n"], n_notif)
        self.assertIn("'corporate_event'", con.execute("SELECT sql FROM sqlite_master WHERE name = 'notifications'").fetchone()[0])
        self.assertIn("corporate_events", [r[1] for r in con.execute("PRAGMA table_info(notification_preferences)")])
        self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(D.row(con, "SELECT MAX(version) v FROM schema_migrations", ())["v"], D.SCHEMA_VERSION)
        from server import corporate_events as CE
        self.c = self.co(self.cid)
        self.assertEqual([e["label"] for e in CE.listing(con, self.c)][-1], "Director appointed")   # legacy rows still display
        # and the engine works on the upgraded database: the next event is EV-00004
        from server import directors as DIR
        r = DIR.add(con, KB, self.user, self.c, {"full_name": "Om", "din": "99100009", "appointment_date": days(-1)})
        self.assertEqual((r["event"]["ref"], r["event"]["status"]), ("EV-00004", "processed"))


if __name__ == "__main__":
    unittest.main()
