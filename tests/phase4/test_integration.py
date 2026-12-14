"""Phase 4 Part 12: integration tests, audit history, sample data and the upgrade of a Phase 3 database."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from helpers import db_user
from helpers4 import CE, D, DIR, DOC, KB, MT, PDF, S, SH, TODAY, TPL, GovCase, days

from server import docgen as GEN
from server import evidence as EV
from server import sample as SAMPLE
from server import store as ST


class Integration(GovCase):
    def assessments(self):
        return D.rows(self.con, "SELECT assessment_version, trigger, trigger_reason FROM applicability_assessments "
                                "WHERE company_id = ? AND assessment_status = 'completed' ORDER BY assessment_version", (self.cid,))

    def held_general_meeting(self, kind="egm"):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": kind, "title": "Extraordinary general meeting", "meeting_date": days(-1)})
        det = MT.detail(self.con, KB, self.user, self.c, mid)
        MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a["id"], "status": "present", "mode": "physical"} for a in det["attendees"]]})
        MT.set_status(self.con, KB, self.user, self.c, mid, "held", {})
        return mid

    # 1
    def test_1_director_appointment_triggers_compliance_evaluation(self):
        before = len(self.assessments())
        r = DIR.add(self.con, KB, self.user, self.c, {"full_name": "Neha", "din": "99100003", "appointment_date": days(-3)})
        runs = self.assessments()
        self.assertEqual(len(runs), before + 1)
        self.assertEqual(runs[-1]["trigger"], "profile_update")
        self.assertIn("Director appointed", runs[-1]["trigger_reason"])
        t = self.open_tasks("OB-EVT-001")
        self.assertTrue(t)
        self.assertGreaterEqual(r["event"]["tasks_created"], len(t))
        # a proposed appointment is not a legal event yet: no reassessment, no task
        DIR.add(self.con, KB, self.user, self.c, {"full_name": "Kiran", "mode": "proposed", "appointment_date": days(10)})
        self.assertEqual(len(self.assessments()), before + 1)

    # 2
    def test_2_resignation_updates_the_register(self):
        did = next(d["id"] for d in DIR.dashboard(self.con, KB, self.user, self.c)["directors"] if d["name"] == "Ravi")
        DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-4), "effective_date": days(-2), "reason": "Personal", "confirm": True})
        d = DIR.dashboard(self.con, KB, self.user, self.c)
        self.assertEqual(d["counts"]["active"], 1)
        self.assertEqual([x["name"] for x in d["directors"] if x["status"] == "active"], ["Asha"])
        self.assertIn("Ravi", [x["name"] for x in d["directors"] if x["status"] == "resigned"])
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM company_directors WHERE company_id = ?", (self.cid,))["n"], 2)   # never deleted
        self.assertLess(d["counts"]["active"], d["min_directors"])            # below the verified minimum (TH-MIN-DIR): flagged in the UI

    # 3 + 4
    def test_3_4_allotment_updates_ownership_and_triggers_reassessment(self):
        before = len(self.assessments())
        sid = self.holder("Seed Fund")
        tx = self.allot(sid, 2500)
        reg = SH.register(self.con, self.cid)
        own = {r["name"]: (r["shares"], r["percentage"]) for r in reg["rows"]}
        self.assertEqual(own["Seed Fund"], (2500, 20.0))
        self.assertEqual(own["Asha"], (5000, 40.0))
        self.assertEqual(len(self.assessments()), before + 1)
        self.assertIn("Shares allotted", self.assessments()[-1]["trigger_reason"])
        tasks = [t for t in self.tasks(self.cid) if t["trigger_event_id"] == tx["id"]]
        self.assertTrue(tasks)                                               # return of allotment, from the KB rule for private placement
        self.assertTrue(all(t["period_key"].startswith("alt-") for t in tasks))
        self.assertTrue(all(t["status"] not in ("completed",) for t in tasks))   # nothing is marked done automatically

    # 5
    def test_5_meeting_resolution_generates_tasks(self):
        egm = self.held_general_meeting()
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "special", "subject": "change_name", "title": "Change of name",
                                                                     "content": "RESOLVED THAT...", "meeting_id": egm})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "submit", {})
        self.assertFalse([t for t in self.tasks(self.cid) if t["trigger_event_id"] == rid])          # a draft resolution creates nothing
        d = MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-1)})
        self.assertTrue(d["tasks"])
        oids = sorted({t["legal_obligation_id"] for t in self.tasks(self.cid) if t["trigger_event_id"] == rid})
        self.assertEqual(oids, ["OB-EVT-011", "OB-EVT-012"])
        self.assertTrue(all(t["period_key"].startswith("res-") for t in self.tasks(self.cid) if t["trigger_event_id"] == rid))

    # 6
    def test_6_documents_are_associated_with_records(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][0]["id"]
        doc = DOC.upload(self.con, self.path, self.user, self.c, PDF, "consent.pdf",
                         {"doc_type": "director_consent", "links": [{"type": "director", "id": did}]})
        self.assertEqual(doc["document"]["links"][0]["id"], did)
        self.assertIn(doc["document"]["id"], [x["id"] for x in DIR.profile(self.con, KB, self.user, self.c, did)["documents"]])
        self.con.execute("UPDATE companies SET cin = 'U00000KA2026PTC000000', registered_address = 'Test address' WHERE id = ?", (self.cid,))
        self.c = self.co(self.cid)
        mid = self.held_board_meeting()
        g = GEN.generate(self.con, self.path, self.user, self.c, "TPL-AGENDA", {"record_id": mid})
        md = MT.detail(self.con, KB, self.user, self.c, mid)
        self.assertTrue({g["documents"]["docx"], g["documents"]["pdf"]} <= {x["id"] for x in md["documents"]})
        lst = DOC.listing(self.con, self.user, self.c, {"record_type": "meeting", "record_id": mid})
        self.assertEqual({x["id"] for x in lst["documents"]} >= {g["documents"]["pdf"]}, True)
        sid = self.holder("Angel")
        tx = self.allot(sid, 100)
        DOC.link(self.con, self.user, self.c, doc["document"]["id"], {"type": "share_transaction", "id": tx["id"]})
        self.assertIn(doc["document"]["id"], [x["id"] for x in SH.holder_detail(self.con, self.c, sid)["documents"]])

    # 7
    def test_7_all_activities_appear_in_the_audit_history(self):
        r = DIR.add(self.con, KB, self.user, self.c, {"full_name": "Neha", "din": "99100003", "appointment_date": days(-3)})
        DIR.update(self.con, KB, self.user, self.c, r["director_id"], {"email": "neha@example.com"})
        DIR.resign(self.con, KB, self.user, self.c, r["director_id"], {"submission_date": days(-2), "effective_date": days(-1), "confirm": True})
        sid = self.holder("Seed Fund")
        self.allot(sid, 1000)
        self.transfer(self.asha, sid, 500)
        mid = self.held_board_meeting()
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "general", "title": "Note", "meeting_id": mid})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2)})
        MT.minutes(self.con, KB, self.user, self.c, mid, "generate", {})
        MT.minutes(self.con, KB, self.user, self.c, mid, "submit", {})
        MT.minutes(self.con, KB, self.user, self.c, mid, "approve", {})
        DOC.upload(self.con, self.path, self.user, self.c, PDF, "a.pdf", {"doc_type": "other"})
        with self.assertRaises(S.ValidationError) as cm:                     # company details the document needs are never left blank
            GEN.generate(self.con, self.path, self.user, self.c, "TPL-MINUTES", {"record_id": mid})
        self.assertEqual(set(cm.exception.errors), {"company.cin", "company.registered_office"})
        self.con.execute("UPDATE companies SET cin = 'U00000KA2026PTC000000', registered_address = 'Test address' WHERE id = ?", (self.cid,))
        self.c = self.co(self.cid)                                           # corrected in the company record, never typed into the document
        GEN.generate(self.con, self.path, self.user, self.c, "TPL-MINUTES", {"record_id": mid})
        audit = set(self.audit_actions())
        for a in ("corporate.director_appointed", "director.updated", "corporate.director_resigned", "shareholder.added",
                  "corporate.shares_allotted", "corporate.shares_transferred", "meeting.created", "meeting.attendance",
                  "corporate.meeting_held", "resolution.created", "corporate.resolution_approved", "corporate.minutes_finalised",
                  "document.upload", "document.generated"):
            self.assertIn(a, audit)
        hist = set(self.history_actions())                                   # founder-facing compliance history
        for a in ("corporate.director_appointed", "corporate.director_resigned", "corporate.shares_allotted", "corporate.shares_transferred",
                  "corporate.meeting_held", "corporate.resolution_approved"):
            self.assertIn(a, hist)
        ev = CE.listing(self.con, self.c)
        self.assertTrue({"director_appointed", "director_resigned", "shares_allotted", "shares_transferred", "meeting_held",
                         "resolution_approved", "minutes_finalised"} <= {e["type"] for e in ev})

    def test_events_are_not_processed_twice(self):
        sid = self.holder("Seed Fund")
        tx = self.allot(sid, 100)
        with self.assertRaises(CE.Duplicate):
            with D.transaction(self.con):
                CE.process(self.con, KB, self.user, self.c, "shares_allotted", "share_transaction", tx["id"], days(-5), "again")

    def test_failed_action_rolls_back_everything(self):
        sid = self.holder("Seed Fund")                                       # (records its own "shareholder added" event)
        n = D.row(self.con, "SELECT COUNT(*) n FROM corporate_events WHERE company_id = ?", (self.cid,))["n"]
        with self.assertRaises(Exception):
            self.transfer(sid, self.asha, 10)                                # holder has no shares
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM corporate_events WHERE company_id = ?", (self.cid,))["n"], n)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM share_transactions WHERE company_id = ? AND transaction_type = 'transfer'",
                               (self.cid,))["n"], 0)

    def test_companies_are_isolated(self):
        other = self.company(inc=days(-100), name="Other Co Private Limited", as_of=TODAY)
        oc = self.co(other)
        mid = self.held_board_meeting()
        with self.assertRaises(ST.NotFound):
            MT.detail(self.con, KB, self.user, oc, mid)
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][0]["id"]
        with self.assertRaises(ST.NotFound):
            DIR.profile(self.con, KB, self.user, oc, did)
        self.assertEqual(SH.dashboard(self.con, KB, self.user, oc)["ledger"], False)
        self.assertEqual(CE.listing(self.con, oc), [])


class SampleData(unittest.TestCase):
    def setUp(self):
        from helpers4 import KB as kb
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.db")
        D.migrate(self.path, kb)
        self.con = D.connect(self.path)
        self.user = db_user(self.con, "owner@example.com", "Owner")
        self.org = D.row(self.con, "SELECT organisation_id FROM organisation_members WHERE user_id = ?", (self.user["id"],))["organisation_id"]
        SAMPLE.load(self.con, kb, self.user["id"], self.org, db_path=self.path)
        self.cid = SAMPLE.status(self.con, self.org)["ids"]["nexora"]
        self.c = ST.company_for(self.con, self.user, self.cid)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_nexora_governance_sample(self):
        reg = SH.register(self.con, self.cid)
        self.assertEqual(sorted((r["shares"], r["percentage"]) for r in reg["rows"] if r["shares"]), [(3000, 25.0), (4000, 33.33), (5000, 41.67)])
        m = MT.dashboard(self.con, KB, self.user, self.c)
        self.assertEqual(sorted(x["status"] for x in m["meetings"]), ["held", "held", "scheduled"])
        res = D.rows(self.con, "SELECT status FROM resolutions WHERE company_id = ?", (self.cid,))
        self.assertIn("approved", [r["status"] for r in res])
        self.assertIn("draft", [r["status"] for r in res])
        docs = D.rows(self.con, "SELECT * FROM evidence WHERE company_id = ? AND deleted_at IS NULL", (self.cid,))
        self.assertTrue(docs and all(d["is_sample"] == 1 for d in docs))
        self.assertTrue(all("sample" in (d["title"] or d["file_name"]).lower() or d["source"] == "sample" for d in docs))
        # no fictional MCA acknowledgement: director events are effective but not filed
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM director_events WHERE company_id = ? AND status = 'filed'", (self.cid,))["n"], 0)

    def test_remove_and_reload(self):
        SAMPLE.remove(self.con, self.user["id"], self.org, db_path=self.path)
        for t in ("share_transactions", "meetings", "resolutions", "corporate_events", "evidence", "director_events"):
            self.assertEqual(D.row(self.con, f"SELECT COUNT(*) n FROM {t}")["n"], 0, t)
        SAMPLE.load(self.con, KB, self.user["id"], self.org, db_path=self.path)
        cid = SAMPLE.status(self.con, self.org)["ids"]["nexora"]
        c = ST.company_for(self.con, self.user, cid)
        self.assertEqual(sorted(r["shares"] for r in SH.register(self.con, cid)["rows"] if r["shares"]), [3000, 4000, 5000])


class UpgradeFromPhase3(unittest.TestCase):
    """A database created by the Phase 3 release keeps every row when Phase 4 migrates it."""

    def test_existing_evidence_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "old.db")
            con = sqlite3.connect(path)
            for f in (D.SCHEMA, D.SCHEMA_P3):
                with open(f, encoding="utf-8") as fh:
                    con.executescript(fh.read())
            now = "2026-11-01T00:00:00+00:00"
            con.execute("ALTER TABLE organisation_members ADD COLUMN access_role TEXT")
            con.execute("INSERT INTO users(id, email, name, password_hash, created_at, updated_at) VALUES ('u1','a@example.com','A','x',?,?)", (now, now))
            con.execute("INSERT INTO organisations(id, name, created_at) VALUES ('o1','Org',?)", (now,))
            con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES ('o1','u1','owner','administrator',?)", (now,))
            con.execute("INSERT INTO companies(id, organisation_id, created_by, company_name, company_type, created_at, updated_at) "
                        "VALUES ('c1','o1','u1','Old Co Private Limited','PRIVATE_LIMITED',?,?)", (now, now))
            con.execute("INSERT INTO kb_obligation_keys(obligation_id, category, product_status, kb_version, synced_at) "
                        "VALUES ('OB-ANN-001','annual','active','1',?)", (now,))
            con.execute("INSERT INTO compliance_tasks(id, company_id, legal_obligation_id, applicability_status, period_key, task_title, task_category, "
                        "task_type, authority, deadline_state, kb_version, generated_at, created_at, updated_at) "
                        "VALUES ('t1','c1','OB-ANN-001','applicable','2026','Task','annual','recurring','authoritative','computed','1',?,?,?)", (now, now, now))
            # an unrelated old row with a dangling reference must not block the evidence upgrade
            con.execute("INSERT INTO compliance_tasks(id, company_id, legal_obligation_id, applicability_status, period_key, task_title, task_category, "
                        "task_type, authority, deadline_state, kb_version, generated_at, created_at, updated_at) "
                        "VALUES ('t2','c1','OB-GONE-999','applicable','2026','Old','annual','recurring','authoritative','computed','1',?,?,?)", (now, now, now))
            for eid, rep, deleted in (("e1", None, now), ("e2", "e1", None)):
                con.execute("INSERT INTO evidence(id, company_id, task_id, file_name, file_type, file_size, sha256, storage_reference, document_category, "
                            "uploaded_at, replaces_id, deleted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (eid, "c1", "t1", eid + ".pdf", "pdf", 10, "0" * 64, "c1/" + eid, "other", now, rep, deleted))
            con.commit()
            con.close()

            D.migrate(path, KB)
            D.migrate(path, KB)                                              # idempotent
            con = D.connect(path)
            try:
                ev = {r["id"]: r for r in D.rows(con, "SELECT * FROM evidence ORDER BY id")}
                self.assertEqual(set(ev), {"e1", "e2"})
                self.assertEqual((ev["e1"]["task_id"], ev["e1"]["root_id"], ev["e1"]["version_no"], ev["e1"]["source"]), ("t1", "e1", 1, "upload"))
                self.assertEqual((ev["e2"]["root_id"], ev["e2"]["version_no"]), ("e1", 2))
                self.assertEqual(D.row(con, "SELECT COUNT(*) n FROM compliance_tasks")["n"], 2)
                self.assertEqual(max(r["version"] for r in D.rows(con, "SELECT version FROM schema_migrations")), D.SCHEMA_VERSION)
                cols = {r["name"] for r in con.execute("PRAGMA table_info(company_directors)")}
                self.assertTrue({"din_status", "kyc_status"} <= cols)
                self.assertFalse(con.execute("PRAGMA foreign_key_check('evidence')").fetchall())
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
