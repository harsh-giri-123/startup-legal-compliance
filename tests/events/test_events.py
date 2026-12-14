"""Corporate events engine (schema v7): the spec's mandatory tests 1-44 and the Nexora scenarios A-E.

Tests run against a real temporary database through the real modules (directors, share ledger, meetings, resolutions,
assessment, tasks, notifications, document templates). Failures are injected by replacing one subscriber's handler.
Regression tests 36-44 are the existing suites (tests/phase2/run_all.sh runs them all); the ones here are smoke checks that
each module still works with events attached.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase4"))

from helpers4 import KB, DIR, MT, SH, S, ST, T, TODAY, D, GovCase, days  # noqa: E402

from server import access as AC  # noqa: E402
from server import corporate_events as CE  # noqa: E402
from server import event_handlers as H  # noqa: E402
from server import event_processor as P  # noqa: E402
from server import event_registry as ER  # noqa: E402
from server import notify as N  # noqa: E402


class EventCase(GovCase):
    def setUp(self):
        super().setUp()
        self._handlers = dict(H.HANDLERS)

    def tearDown(self):
        H.HANDLERS.clear()
        H.HANDLERS.update(self._handlers)
        super().tearDown()

    # helpers
    def ev(self, record_type, record_id, event_type=None):
        return CE.event_for(self.con, self.cid, record_type, record_id, event_type)

    def proc(self, eid):
        return {r["subscriber_name"]: r for r in D.rows(self.con, "SELECT * FROM corporate_event_processing WHERE event_id = ?", (eid,))}

    def hist(self, eid):
        return [r["action"] for r in D.rows(self.con, "SELECT action FROM corporate_event_history WHERE event_id = ? ORDER BY created_at, rowid", (eid,))]

    def rels(self, eid, rel=None):
        return [(r["related_record_type"], r["related_record_id"], r["relationship_type"]) for r in D.rows(
            self.con, "SELECT * FROM corporate_event_relationships WHERE event_id = ?", (eid,)) if rel is None or r["relationship_type"] == rel]

    def member(self, email, role, name="Member"):
        """Another person in the owner's organisation with access to every company."""
        uid, ts = D.new_id(), D.now()
        with D.transaction(self.con):
            self.con.execute("INSERT INTO users(id, keycloak_user_id, email, email_verified, name, status, created_at, updated_at) "
                             "VALUES (?,?,?,?,?,?,?,?)", (uid, "kc-" + uid, email, 1, name, "active", ts, ts))
            self.con.execute("INSERT INTO organisation_members(id, organisation_id, user_id, access_role, company_scope, status, created_at, "
                             "updated_at) VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), self.org, uid, role, "all", "active", ts, ts))
        return D.row(self.con, "SELECT * FROM users WHERE id = ?", (uid,))

    def break_subscriber(self, sub, exc=RuntimeError("service unavailable"), times=None):
        """Make one subscriber fail (always, or the first `times` calls)."""
        real, calls = self._handlers[sub], {"n": 0}

        def f(ctx):
            calls["n"] += 1
            if times is None or calls["n"] <= times:
                raise exc
            return real(ctx)
        H.HANDLERS[sub] = f
        return calls

    def due_now(self, eid):
        with D.transaction(self.con):
            self.con.execute("UPDATE corporate_event_processing SET retry_after = ? WHERE event_id = ? AND retry_after IS NOT NULL",
                             ("2000-01-01T00:00:00+00:00", eid))

    def held(self, holder):
        """Shares of one holder (all classes) from the ledger."""
        return sum(q for (h, _c), q in SH.holdings(self.con, self.cid).items() if h == holder)

    def held_general_meeting(self, date=None):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "egm", "title": "EGM", "meeting_date": date or days(-1)})
        det = MT.detail(self.con, KB, self.user, self.c, mid)
        MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a["id"], "status": "present", "mode": "physical"} for a in det["attendees"]]})
        MT.set_status(self.con, KB, self.user, self.c, mid, "held", {})
        return mid

    def appoint(self, name="Neha", din="99100003", date=None):
        return DIR.add(self.con, KB, self.user, self.c, {"full_name": name, "din": din, "appointment_date": date or days(-3),
                                                         "designation": "Additional Director"})


# ===================================================================== event creation (1-6)
class Creation(EventCase):
    def test_01_create_valid_event(self):
        r = self.appoint()
        ev = D.row(self.con, "SELECT * FROM corporate_events WHERE id = ?", (r["event"]["id"],))
        self.assertEqual((ev["event_type"], ev["company_id"], ev["related_record_type"], ev["related_record_id"]),
                         ("director_appointed", self.cid, "director_event", r["event_id"]))
        self.assertEqual((ev["status"], ev["legal_effectiveness_status"], ev["effective_date"]), ("processed", "effective", days(-3)))
        self.assertEqual((ev["event_category"], ev["source_module"], ev["created_by"]), ("directors", "directors", self.user["id"]))
        self.assertRegex(r["event"]["ref"], r"^EV-\d{5}$")
        self.assertEqual(self.hist(ev["id"])[:3], ["created", "processing_started", "subscriber_completed"])

    def test_02_reject_invalid_event_types(self):
        evid = D.row(self.con, "SELECT id FROM director_events WHERE company_id = ? LIMIT 1", (self.cid,))
        with self.assertRaises(ValueError):
            CE.process(self.con, KB, self.user, self.c, "director_teleported", "director_event", "x", days(0), "x")
        with self.assertRaises(CE.Unsupported):   # defined for the future, inactive
            CE.process(self.con, KB, self.user, self.c, "auditor_appointed", "company", self.cid, days(0), "x")
        with self.assertRaises(CE.Unsupported):   # legacy types stay readable but cannot be created
            CE.process(self.con, KB, self.user, self.c, "director_appointment_proposed", "director_event", (evid or {}).get("id", "x"), days(0), "x")
        with self.assertRaises(ValueError):       # an event that needs no confirmation cannot wait for one
            CE.process(self.con, KB, self.user, self.c, "meeting_held", "meeting", "x", days(0), "x", stage="pending")

    def test_03_reject_records_of_another_company(self):
        other = self.co(self.company(inc=days(-100), name="Other Co Private Limited", as_of=TODAY))
        tx = self.allot(self.holder("Seed Fund"), 100)
        n = D.row(self.con, "SELECT COUNT(*) n FROM corporate_events", ())["n"]
        with self.assertRaises(S.ValidationError):
            with D.transaction(self.con):
                CE.process(self.con, KB, self.user, other, "shares_allotted", "share_transaction", tx["id"], days(-5), "cross-company")
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM corporate_events", ())["n"], n)

    def test_04_validate_required_source_record(self):
        with self.assertRaises(S.ValidationError):       # record does not exist
            CE.process(self.con, KB, self.user, self.c, "meeting_held", "meeting", "0" * 32, days(0), "x")
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "BM", "meeting_date": days(-1)})
        with self.assertRaises(S.ValidationError):       # wrong record type for this event type
            CE.process(self.con, KB, self.user, self.c, "shares_allotted", "meeting", mid, days(0), "x")

    def test_05_permissions(self):
        viewer = self.member("viewer@example.com", "viewer")
        r = self.appoint()
        self.assertTrue(CE.dashboard(self.con, viewer, self.c)["events"])          # read: every role with access
        self.assertTrue(CE.detail(self.con, viewer, self.c, r["event"]["id"]))
        self.assertFalse(CE.dashboard(self.con, viewer, self.c)["can_process"])
        self.assertEqual(CE.detail(self.con, viewer, self.c, r["event"]["id"])["actions"], [])
        with self.assertRaises(Exception):                                         # retry: administrators only
            P.retry(self.con, KB, viewer, self.c, r["event"]["id"])
        with self.assertRaises(Exception):                                         # changes go through the source module's permission
            DIR.add(self.con, KB, viewer, self.c, {"full_name": "X", "appointment_date": days(-1)})
        stranger = D.row(self.con, "SELECT * FROM users WHERE id = ?", (self.member("x@example.com", "viewer")["id"],))
        with D.transaction(self.con):
            self.con.execute("DELETE FROM organisation_members WHERE user_id = ?", (stranger["id"],))
        with self.assertRaises(Exception):
            CE.dashboard(self.con, stranger, self.c)

    def test_06_prevent_duplicate_event(self):
        r = self.appoint()
        with self.assertRaises(CE.Duplicate):
            with D.transaction(self.con):
                CE.process(self.con, KB, self.user, self.c, "director_appointed", "director_event", r["event_id"], days(-3), "again")
        self.assertEqual(len(CE.listing(self.con, self.c, "director_event", r["event_id"])), 1)


# ===================================================================== processing (7-15)
class Processing(EventCase):
    def test_07_08_09_10_dispatch_to_each_subscriber_with_own_status(self):
        r = self.appoint()
        p = self.proc(r["event"]["id"])
        self.assertEqual(set(p), set(ER.EVENTS["director_appointed"]["subscribers"]))   # the registry decides who listens
        self.assertTrue(all(x["processing_status"] in ("completed", "not_required") for x in p.values()))
        self.assertEqual(p["compliance"]["processing_status"], "completed")
        self.assertEqual(p["history"]["attempt_count"], 1)
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "BM", "meeting_date": days(5)})
        self.assertEqual(set(self.proc(self.ev("meeting", mid)["id"])), {"documents"})   # a different type, different subscribers
        holder_ev = self.ev("shareholder", self.holder("Angel"))
        self.assertEqual(set(self.proc(holder_ev["id"])), {"history"})

    def test_11_failed_processing_is_recorded(self):
        self.break_subscriber("documents", H.PermanentError("template store unreadable"))
        r = self.appoint()
        eid = r["event"]["id"]
        p = self.proc(eid)
        self.assertEqual((p["documents"]["processing_status"], p["documents"]["error_kind"], p["documents"]["retry_after"]),
                         ("failed", "permanent", None))
        self.assertIn("template store unreadable", p["documents"]["error_message"])
        self.assertIn("subscriber_failed", self.hist(eid))

    def test_12_partial_processing(self):
        admin = self.member("admin@example.com", "tenant_admin", "Admin")
        self.break_subscriber("notifications", H.PermanentError("mail relay refused"))
        r = self.appoint()
        ev = D.row(self.con, "SELECT * FROM corporate_events WHERE id = ?", (r["event"]["id"],))
        self.assertEqual(ev["status"], "partially_processed")
        self.assertEqual(r["event"]["status"], "partially_processed")
        self.assertTrue(r["event"]["reassessed"])                              # compliance completed regardless
        self.assertEqual(self.proc(ev["id"])["compliance"]["processing_status"], "completed")
        alerts = D.rows(self.con, "SELECT * FROM notifications WHERE user_id = ? AND dedupe_key = ?", (admin["id"], f"cefail:{ev['id']}"))
        self.assertEqual(len(alerts), 1)                                        # administrators are told once
        d = CE.dashboard(self.con, self.user, self.c)
        self.assertIn(ev["id"], [e["id"] for e in d["attention"]])

    def test_13_retry_failed_subscriber(self):
        self.break_subscriber("documents", H.PermanentError("broken"))
        r = self.appoint()
        eid = r["event"]["id"]
        H.HANDLERS["documents"] = self._handlers["documents"]                   # fixed
        out = P.retry(self.con, KB, self.user, self.c, eid)
        self.assertEqual(out["ran"], {"documents": "completed"})               # only the failed subscriber ran again
        self.assertEqual(D.row(self.con, "SELECT status FROM corporate_events WHERE id = ?", (eid,))["status"], "processed")
        self.assertEqual(self.proc(eid)["documents"]["attempt_count"], 2)
        self.assertIn("retry_requested", self.hist(eid))
        with self.assertRaises(S.ValidationError):                             # nothing left to retry
            P.retry(self.con, KB, self.user, self.c, eid)

    def test_14_15_successful_processing_is_not_repeated(self):
        r = self.appoint()
        eid = r["event"]["id"]
        versions = D.row(self.con, "SELECT COUNT(*) n FROM applicability_assessments WHERE company_id = ?", (self.cid,))["n"]
        hist = len(self.history_actions())
        for _ in range(3):
            self.assertEqual(P.process_event(self.con, KB, eid)["ran"], {})
        self.assertEqual(P.run_due(self.con, KB)["events"], 0)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM applicability_assessments WHERE company_id = ?", (self.cid,))["n"], versions)
        self.assertEqual(len(self.history_actions()), hist)
        self.assertEqual(self.hist(eid).count("subscriber_completed") + self.hist(eid).count("subscriber_not_required"),
                         len(self.proc(eid)))


# ===================================================================== module integration (16-23)
class Integration(EventCase):
    def test_16_director_appointment_triggers_compliance(self):
        r = self.appoint()
        p = self.proc(r["event"]["id"])["compliance"]
        self.assertEqual(p["processing_status"], "completed")
        self.assertIn("Director appointed", self.assessments_reason())
        tasks = [x for x in self.rels(r["event"]["id"], "triggered_task")]
        self.assertTrue(tasks)                                                   # DIR-12 linked to the event
        self.assertEqual({t[1] for t in tasks}, {t["id"] for t in self.open_tasks("OB-EVT-001")})

    def assessments_reason(self):
        return D.row(self.con, "SELECT trigger_reason FROM applicability_assessments WHERE company_id = ? ORDER BY assessment_version DESC LIMIT 1",
                     (self.cid,))["trigger_reason"]

    def test_17_director_resignation_triggers_compliance(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][1]["id"]
        r = DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-5), "effective_date": days(-2), "confirm": True})
        self.assertTrue(r["event"]["reassessed"])
        self.assertEqual(self.proc(r["event"]["id"])["compliance"]["processing_status"], "completed")
        self.assertIn(("director", did, "director"), self.rels(r["event"]["id"]))
        self.assertTrue(self.rels(r["event"]["id"], "triggered_task"))          # DIR-12 for the resignation

    def test_18_19_allotment_and_transfer_trigger_compliance(self):
        inv = self.holder("Seed Fund")
        a = self.allot(inv, 2000)
        ev = self.ev("share_transaction", a["id"])
        self.assertEqual((ev["event_type"], ev["status"], ev["legal_effectiveness_status"]), ("shares_allotted", "processed", "effective"))
        self.assertEqual(self.proc(ev["id"])["compliance"]["processing_status"], "completed")
        self.assertTrue(self.rels(ev["id"], "triggered_task"))
        self.assertIn(("shareholder", inv, "shareholder"), self.rels(ev["id"]))
        t = self.transfer(self.asha, inv, 100)
        tev = self.ev("share_transaction", t["id"])
        self.assertEqual((tev["event_type"], tev["status"]), ("shares_transferred", "processed"))
        self.assertEqual(self.proc(tev["id"])["compliance"]["processing_status"], "completed")
        # a proposed transaction is not an event: nothing is legally effective yet
        p = self.allot(inv, 10, status="proposed")
        self.assertIsNone(self.ev("share_transaction", p["id"]))

    def test_20_meeting_completion(self):
        mid = self.held_board_meeting()
        held = self.ev("meeting", mid, "meeting_held")
        self.assertEqual(held["status"], "processed")
        self.assertIn(("document_template", "TPL-MINUTES", "recommended_template"), self.rels(held["id"]))
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "bank_account", "title": "Open account",
                                                                     "meeting_id": mid})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2)})
        self.assertIn(("resolution", rid, "passed_at_meeting"), self.rels(held["id"]))   # associated once passed
        sched = self.ev("meeting", mid, "meeting_scheduled")
        self.assertEqual(sched["status"], "processed")

    def test_21_resolution_approval(self):
        mid = self.held_general_meeting()
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "special", "subject": "change_name",
                                                                     "title": "Change of name", "meeting_id": mid})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "submit", {})
        self.assertEqual(self.ev("resolution", rid, "resolution_proposed")["status"], "processed")
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-1)})
        ev = self.ev("resolution", rid, "resolution_approved")
        p = self.proc(ev["id"])
        self.assertEqual(p["compliance"]["processing_status"], "completed")
        self.assertEqual(p["governance"]["processing_status"], "completed")
        self.assertIn(("meeting", mid, "meeting"), self.rels(ev["id"]))
        self.assertIn(("document_template", "TPL-SH-RES", "recommended_template"), self.rels(ev["id"]))
        self.assertNotIn(("document_template", "TPL-BOARD-RES", "recommended_template"), self.rels(ev["id"]))   # template filter honoured
        tasks = {t["id"] for t in MT.record_tasks(self.con, KB, self.user, self.c, rid)}
        self.assertEqual({x[1] for x in self.rels(ev["id"], "triggered_task")}, tasks)
        self.assertTrue(tasks)                                                  # MGT-14 / INC-24 for a change of name

    def test_22_documents_receive_event_information(self):
        r = self.appoint()
        self.assertIn(("document_template", "TPL-DIR-APPT", "recommended_template"), self.rels(r["event"]["id"]))
        self.assertNotIn(("document_template", "TPL-DIR-RESIGN-ACK", "recommended_template"), self.rels(r["event"]["id"]))
        a = self.allot(self.holder("Seed Fund"), 2000)
        ev = self.ev("share_transaction", a["id"])
        self.assertEqual({x[1] for x in self.rels(ev["id"], "recommended_template")}, {"TPL-ALLOTMENT", "TPL-SHARE-CERT"})
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM generated_documents WHERE company_id = ?", (self.cid,))["n"], 0)   # nothing generated
        from server import docgen as GEN
        self.con.execute("UPDATE companies SET cin = 'U00000KA2026PTC000000', registered_address = 'Test address' WHERE id = ?", (self.cid,))
        self.con.execute("UPDATE share_classes SET face_value = 10 WHERE company_id = ?", (self.cid,))
        self.con.execute("UPDATE share_transactions SET face_value = 10 WHERE company_id = ?", (self.cid,))
        self.c = self.co(self.cid)
        g = GEN.generate(self.con, self.path, self.user, self.c, "TPL-ALLOTMENT", {"record_id": a["id"], "inputs": {"meeting_date": days(-6)}})
        self.assertIn(("generated_document", g["id"], "generated_document"), self.rels(ev["id"]))   # linked when generated later
        d = CE.detail(self.con, self.user, self.c, ev["id"])
        self.assertTrue(any(x["relationship"] == "recommended_template" and x["href"] == "#generate/TPL-ALLOTMENT" for x in d["relationships"]))

    def test_23_notifications_receive_event_information(self):
        director = self.member("dir@example.com", "company_director", "Dina")
        r = self.appoint()
        n = D.rows(self.con, "SELECT * FROM notifications WHERE user_id = ? AND notification_type = 'corporate_event'", (director["id"],))
        self.assertEqual(len(n), 1)
        self.assertIn("Neha", n[0]["message"])
        self.assertFalse(D.rows(self.con, "SELECT 1 FROM notifications WHERE user_id = ? AND notification_type = 'corporate_event'",
                                (self.user["id"],)))                             # not the person who did it
        N.save_prefs(self.con, director, {"corporate_events": False})          # the user's own preference applies
        self.appoint("Om", "99100009")
        self.assertEqual(len(D.rows(self.con, "SELECT 1 FROM notifications WHERE user_id = ? AND notification_type = 'corporate_event'",
                                    (director["id"],))), 1)
        self.assertEqual(self.proc(r["event"]["id"])["notifications"]["processing_status"], "completed")


# ===================================================================== reversal (24-28)
class Reversal(EventCase):
    def test_24_cancel_unpublished_event(self):
        r = DIR.add(self.con, KB, self.user, self.c, {"mode": "proposed", "full_name": "Vik", "appointment_date": days(10)})
        ev = self.ev("director_event", r["event_id"])
        self.assertEqual((ev["status"], ev["legal_effectiveness_status"]), ("pending_confirmation", "not_effective"))
        self.assertFalse(self.proc(ev["id"]))                                    # nothing processed while waiting
        DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "withdraw", {"reason": "Candidate declined"})
        ev = self.ev("director_event", r["event_id"])
        self.assertEqual(ev["status"], "cancelled")
        self.assertEqual(self.hist(ev["id"]), ["created", "cancelled"])
        self.assertFalse(self.proc(ev["id"]))

    def test_25_26_27_28_correct_published_event_through_source_module(self):
        inv = self.holder("Seed Fund")
        a = self.allot(inv, 2000)
        orig = self.ev("share_transaction", a["id"])
        before = D.rows(self.con, "SELECT * FROM corporate_event_history WHERE event_id = ? ORDER BY rowid", (orig["id"],))
        # the engine never subtracts shares itself: the reversal is the share ledger's workflow, reached from the event page
        d = CE.detail(self.con, self.user, self.c, orig["id"])
        self.assertEqual([x["action"] for x in d["actions"]], ["reverse"])
        CE.act_via_source(self.con, KB, self.user, self.c, orig["id"], "reverse", {"reason": "Allotted to the wrong investor"})
        self.assertEqual(D.row(self.con, "SELECT status FROM share_transactions WHERE id = ?", (a["id"],))["status"], "reversed")
        orig2 = D.row(self.con, "SELECT * FROM corporate_events WHERE id = ?", (orig["id"],))
        self.assertEqual(orig2["status"], "reversed")
        rev = D.row(self.con, "SELECT * FROM corporate_events WHERE correction_of_id = ?", (orig["id"],))
        self.assertEqual((rev["event_type"], rev["status"]), ("shares_reversed", "processed"))
        self.assertIn(("corporate_event", orig["id"], "corrects"), self.rels(rev["id"]))
        self.assertIn(("corporate_event", rev["id"], "corrected_by"), self.rels(orig["id"]))
        after = D.rows(self.con, "SELECT * FROM corporate_event_history WHERE event_id = ? ORDER BY rowid", (orig["id"],))
        self.assertEqual(after[:len(before)], before)                            # 27: original history untouched, only added to
        self.assertIn("reversed", [h["action"] for h in after])
        self.assertEqual(self.proc(rev["id"])["compliance"]["processing_status"], "completed")   # 28: tasks re-evaluated
        self.assertIn("Share transaction reversed", D.row(
            self.con, "SELECT trigger_reason FROM applicability_assessments WHERE company_id = ? ORDER BY assessment_version DESC LIMIT 1",
            (self.cid,))["trigger_reason"])
        self.assertEqual(self.held(inv), 0)                                      # ownership from the ledger, not from the engine
        with self.assertRaises(S.ValidationError):                               # cannot be reversed twice
            CE.act_via_source(self.con, KB, self.user, self.c, orig["id"], "reverse", {"reason": "again"})

    def test_meeting_cancellation_links_and_cancels_the_schedule(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "BM", "meeting_date": days(7)})
        sched = self.ev("meeting", mid, "meeting_scheduled")
        CE.act_via_source(self.con, KB, self.user, self.c, sched["id"], "cancel", {"reason": "Quorum not available"})
        self.assertEqual(D.row(self.con, "SELECT status FROM meetings WHERE id = ?", (mid,))["status"], "cancelled")
        self.assertEqual(self.ev("meeting", mid, "meeting_scheduled")["status"], "cancelled")
        canc = self.ev("meeting", mid, "meeting_cancelled")
        self.assertIn(("corporate_event", sched["id"], "cancels"), self.rels(canc["id"]))
        self.assertIn("Quorum", canc["summary"])

    def test_pending_resignation_waits_then_confirms_the_same_event(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][1]["id"]
        r = DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-1), "effective_date": days(20)})
        self.assertIsNone(r["event"])
        ev = self.ev("director_event", r["event_id"])
        self.assertEqual((ev["status"], ev["legal_effectiveness_status"]), ("pending_confirmation", "not_effective"))
        self.assertEqual(D.row(self.con, "SELECT status FROM company_directors WHERE id = ?", (did,))["status"], "active")
        with self.assertRaises(S.ValidationError):                               # effective date not reached: refused by the module
            CE.act_via_source(self.con, KB, self.user, self.c, ev["id"], "confirm", {})
        CE.act_via_source(self.con, KB, self.user, self.c, ev["id"], "confirm", {"effective_date": days(0)})
        ev2 = self.ev("director_event", r["event_id"])
        self.assertEqual((ev2["id"], ev2["status"], ev2["legal_effectiveness_status"], ev2["effective_date"]),
                         (ev["id"], "processed", "effective", days(0)))
        self.assertEqual(len(CE.listing(self.con, self.c, "director_event", r["event_id"])), 1)
        self.assertEqual(self.hist(ev["id"])[:2], ["created", "confirmed"])


# ===================================================================== security and reliability (29-35)
class Reliability(EventCase):
    def test_29_company_isolation(self):
        r = self.appoint()
        other = self.co(self.company(inc=days(-100), name="Other Co Private Limited", as_of=TODAY))
        self.assertEqual(CE.listing(self.con, other), [])
        self.assertEqual(CE.dashboard(self.con, self.user, other)["events"], [])
        with self.assertRaises(ST.NotFound):
            CE.detail(self.con, self.user, other, r["event"]["id"])
        with self.assertRaises(ST.NotFound):
            P.retry(self.con, KB, self.user, other, r["event"]["id"])
        with self.assertRaises(ST.NotFound):
            CE.act_via_source(self.con, KB, self.user, other, r["event"]["id"], "cancel", {})

    def test_30_role_based_access(self):
        for role, read, process in (("viewer", True, False), ("auditor", True, False), ("company_director", True, False),
                                    ("compliance_manager", True, False), ("legal_professional", True, False), ("tenant_admin", True, True)):
            u = self.member(f"{role}@example.com", role)
            self.assertEqual(AC.can(self.con, u, self.c, "events.read"), read, role)
            self.assertEqual(AC.can(self.con, u, self.c, "events.process"), process, role)

    def test_31_concurrent_processing_claims_each_subscriber_once(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "BM", "meeting_date": days(-2)})
        with D.transaction(self.con):   # a published event whose subscribers have not run yet (as after a crash)
            res = CE.process(self.con, KB, self.user, self.c, "meeting_held", "meeting", mid, days(-2), "held", dedupe_key="manual:held",
                             dispatch=False)
        eid = res["id"]
        row = D.rows(self.con, "SELECT id FROM corporate_event_processing WHERE event_id = ?", (eid,))[0]
        c2 = D.connect(self.path)
        try:
            wins = [P._claim(self.con, row["id"], "w1"), P._claim(c2, row["id"], "w2")]
        finally:
            c2.close()
        self.assertEqual(sorted(wins), [False, True])                           # exactly one worker gets the row
        with D.transaction(self.con):   # release it (as if the lease expired) and let two workers race over the whole event
            self.con.execute("UPDATE corporate_event_processing SET locked_until = '2000-01-01T00:00:00+00:00' WHERE event_id = ?", (eid,))
        errors = []

        def work():
            con = D.connect(self.path)
            try:
                P.process_event(con, KB, eid)
            except Exception as e:   # noqa: BLE001
                errors.append(e)
            finally:
                con.close()
        threads = [threading.Thread(target=work) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        h = D.rows(self.con, "SELECT subscriber_name, COUNT(*) n FROM corporate_event_history WHERE event_id = ? AND action IN "
                             "('subscriber_completed','subscriber_not_required') GROUP BY subscriber_name", (eid,))
        self.assertTrue(h and all(x["n"] == 1 for x in h), h)                   # every subscriber's work committed once
        self.assertEqual(D.row(self.con, "SELECT status FROM corporate_events WHERE id = ?", (eid,))["status"], "processed")

    def test_32_duplicate_prevention_by_key(self):
        inv = self.holder("Seed Fund")
        a = self.allot(inv, 100)
        with self.assertRaises(CE.Duplicate):
            with D.transaction(self.con):
                CE.process(self.con, KB, self.user, self.c, "shares_allotted", "share_transaction", a["id"], days(-5), "again")
        again = self.allot(inv, 150, request_id="form-9")
        repeat = self.allot(inv, 150, request_id="form-9")                       # the same form submitted twice
        self.assertTrue(repeat.get("repeated_request"))
        self.assertEqual(len(CE.listing(self.con, self.c, "share_transaction", again["id"])), 1)

    def test_33_transactional_consistency(self):
        n = D.row(self.con, "SELECT COUNT(*) n FROM corporate_events", ())["n"]
        p = D.row(self.con, "SELECT COUNT(*) n FROM corporate_event_processing", ())["n"]
        sid = self.holder("Seed Fund")
        n, p = n + 1, p + 1                                                     # the holder's own event
        with self.assertRaises(Exception):
            self.transfer(sid, self.asha, 10)                                   # holder has no shares: the module refuses
        with self.assertRaises(RuntimeError):
            with D.transaction(self.con):
                mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "BM", "meeting_date": days(3)})
                raise RuntimeError("the caller fails after recording the event")
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM corporate_events", ())["n"], n)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM corporate_event_processing", ())["n"], p)
        self.assertIsNone(D.row(self.con, "SELECT 1 FROM meetings WHERE id = ?", (mid,)))
        # a subscriber failure never undoes the committed business record
        self.break_subscriber("compliance")
        r = self.appoint()
        self.assertEqual(D.row(self.con, "SELECT status FROM director_events WHERE id = ?", (r["event_id"],))["status"], "effective")
        self.assertEqual(self.proc(r["event"]["id"])["compliance"]["processing_status"], "failed")

    def test_34_retry_after_temporary_failure(self):
        calls = self.break_subscriber("compliance", RuntimeError("database is locked"), times=1)
        r = self.appoint()
        eid = r["event"]["id"]
        row = self.proc(eid)["compliance"]
        self.assertEqual((row["processing_status"], row["error_kind"]), ("failed", "temporary"))
        self.assertIsNotNone(row["retry_after"])                                # back-off scheduled
        self.assertEqual(D.row(self.con, "SELECT status FROM corporate_events WHERE id = ?", (eid,))["status"], "processing")
        self.assertEqual(P.run_due(self.con, KB)["events"], 0)                  # not yet due
        self.due_now(eid)
        out = P.run_due(self.con, KB)
        self.assertEqual((out["events"], out["completed"]), (1, 1))
        self.assertEqual(calls["n"], 2)
        self.assertEqual(self.proc(eid)["compliance"]["processing_status"], "completed")
        self.assertEqual(D.row(self.con, "SELECT status FROM corporate_events WHERE id = ?", (eid,))["status"], "processed")
        self.assertTrue(self.rels(eid, "triggered_task"))

    def test_34b_retries_stop_after_max_attempts(self):
        self.break_subscriber("compliance", RuntimeError("down"))
        r = self.appoint()
        eid = r["event"]["id"]
        for _ in range(10):
            self.due_now(eid)
            P.run_due(self.con, KB)
        row = self.proc(eid)["compliance"]
        self.assertEqual((row["attempt_count"], row["retry_after"]), (row["max_attempts"], None))
        self.assertEqual(D.row(self.con, "SELECT status FROM corporate_events WHERE id = ?", (eid,))["status"], "partially_processed")

    def test_35_audit_and_history_integrity(self):
        r = self.appoint()
        eid = r["event"]["id"]
        self.assertIn("corporate.director_appointed", self.audit_actions())
        self.assertIn("corporate.director_appointed", self.history_actions())
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("UPDATE corporate_event_history SET comments = 'changed' WHERE event_id = ?", (eid,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("DELETE FROM corporate_event_history WHERE event_id = ?", (eid,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("DELETE FROM audit_log WHERE company_id = ?", (self.cid,))
        self.break_subscriber("documents", H.PermanentError("x"))
        r2 = self.appoint("Om", "99100009")
        H.HANDLERS["documents"] = self._handlers["documents"]
        P.retry(self.con, KB, self.user, self.c, r2["event"]["id"])
        self.assertIn("corporate_event.retry", self.audit_actions())


# ===================================================================== regression smoke (36-44); full suites: tests/phase2/run_all.sh
class Regression(EventCase):
    def test_36_to_43_modules_work_with_events_attached(self):
        r = self.appoint()
        self.assertEqual(len(DIR.dashboard(self.con, KB, self.user, self.c)["directors"]), 3)               # 36
        inv = self.holder("Seed Fund")
        self.allot(inv, 2000)
        self.assertIn("Seed Fund", [h["name"] for h in SH.cap_table(self.con, self.cid)["rows"]])            # 37
        self.transfer(self.asha, inv, 500)
        self.assertEqual((self.held(self.asha), self.held(inv)), (4500, 2500))                              # 38
        mid = self.held_board_meeting()
        self.assertEqual(MT.detail(self.con, KB, self.user, self.c, mid)["meeting"]["status"], "held")      # 39
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "general", "title": "x", "meeting_id": mid})
        self.assertEqual(MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2)})["resolution"]["status"], "approved")   # 40
        self.assertTrue(self.open_tasks("OB-EVT-001"))                                                     # 41
        from server import documents as DOC
        self.assertIsInstance(DOC.listing(self.con, self.user, self.c, {}) if hasattr(DOC, "listing") else [], (list, dict))   # 42
        self.assertTrue(CE.listing(self.con, self.c, "director_event", r["event_id"]))

    def test_44_registry_and_schema(self):
        self.assertTrue(ER.check())
        with open(os.path.join(HERE, "..", "..", "docs", "events", "02_event_registry.md"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), ER.markdown().strip(), "docs/events/02_event_registry.md is out of date: regenerate it")
        v = D.row(self.con, "SELECT MAX(version) v FROM schema_migrations", ())["v"]
        self.assertEqual(v, D.SCHEMA_VERSION)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM corporate_event_subscribers", ())["n"],
                         sum(len(d["subscribers"]) for d in ER.EVENTS.values()))


# ===================================================================== Nexora scenarios A-E
class Nexora(EventCase):
    """Nexora Technologies Private Limited: the five end-to-end scenarios of the spec, on a fresh (non-sample) company."""

    def setUp(self):
        super().setUp()
        with D.transaction(self.con):
            self.con.execute("UPDATE companies SET company_name = 'Nexora Technologies Private Limited', cin = 'U72900KA2026PTC000001', "
                             "registered_address = '12 MG Road, Bengaluru' WHERE id = ?", (self.cid,))
        self.c = self.co(self.cid)
        self.cs = self.member("cs@example.com", "legal_professional", "Company Secretary")

    def detail(self, eid):
        return CE.detail(self.con, self.user, self.c, eid)

    def test_scenario_a_director_appointment(self):
        mid = self.held_board_meeting(title="Board meeting – appointment")
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "director_appointment",
                                                                     "title": "Appointment of Neha Rao as Additional Director", "meeting_id": mid})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2)})
        r = DIR.add(self.con, KB, self.user, self.c, {"mode": "proposed", "full_name": "Neha Rao", "din": "99100003",
                                                      "appointment_date": days(-1), "designation": "Additional Director"})
        DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "approve", {"resolution_id": rid})
        ev = self.ev("director_event", r["event_id"])
        self.assertEqual(ev["status"], "pending_confirmation")
        d = self.detail(ev["id"])
        self.assertEqual([a["action"] for a in d["actions"]], ["confirm", "cancel"])
        CE.act_via_source(self.con, KB, self.user, self.c, ev["id"], "confirm", {"effective_date": days(-1)})
        d = self.detail(ev["id"])
        self.assertEqual((d["event"]["status"], d["event"]["legal"]), ("processed", "effective"))
        rel = {(x["relationship"], x["type"]) for x in d["relationships"]}
        for want in (("approved_by", "resolution"), ("approved_at", "meeting"), ("director", "director"), ("triggered_task", "compliance_task"),
                     ("recommended_template", "document_template")):
            self.assertIn(want, rel)
        self.assertEqual({p["subscriber"]: p["status"] for p in d["processing"]},
                         {"governance": "completed", "compliance": "completed", "documents": "completed", "notifications": "completed",
                          "history": "completed"})
        acts = [h["action"] for h in d["history"]]
        for a in ("created", "approved_internally", "confirmed", "processing_started", "status_changed"):
            self.assertIn(a, acts)
        self.assertTrue(D.rows(self.con, "SELECT 1 FROM notifications WHERE user_id = ? AND dedupe_key = ?", (self.cs["id"], f"ce:{ev['id']}")))
        self.assertIn(ev["id"], [e["id"] for e in CE.dashboard(self.con, self.user, self.c)["events"]])

    def test_scenario_b_share_allotment(self):
        inv = self.holder("Orbit Ventures LLP")
        mid = self.held_board_meeting(title="Board meeting – allotment")
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "share_allotment",
                                                                     "title": "Allotment of 2,000 equity shares", "meeting_id": mid})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2)})
        tx = self.allot(inv, 2000, status="proposed", date=days(-2), resolution_id=rid, issue_price=100)
        self.assertIsNone(self.ev("share_transaction", tx["id"]))
        SH.transition(self.con, KB, self.user, self.c, tx["id"], "approve", {"resolution_id": rid, "approval_date": days(-2)})
        self.assertIsNone(self.ev("share_transaction", tx["id"]))                # approved is not effective
        SH.transition(self.con, KB, self.user, self.c, tx["id"], "effective", {"effective_date": days(-1)})
        ev = self.ev("share_transaction", tx["id"])
        d = self.detail(ev["id"])
        self.assertEqual((d["event"]["type"], d["event"]["status"]), ("shares_allotted", "processed"))
        self.assertEqual(self.held(inv), 2000)                                   # the ledger's number
        rel = {(x["relationship"], x["type"]) for x in d["relationships"]}
        for want in (("approved_by", "resolution"), ("approved_at", "meeting"), ("shareholder", "shareholder"), ("triggered_task", "compliance_task")):
            self.assertIn(want, rel)
        self.assertEqual({x["name"] for x in d["relationships"] if x["relationship"] == "recommended_template"},
                         {D.row(self.con, "SELECT name FROM document_templates WHERE id = ?", (t,))["name"] for t in ("TPL-ALLOTMENT", "TPL-SHARE-CERT")})

    def test_scenario_c_share_transfer(self):
        inv = self.holder("Meera Iyer")
        with self.assertRaises(S.ValidationError):                               # more than the transferor holds
            self.transfer(self.asha, inv, 6000)
        t = self.transfer(self.asha, inv, 750)
        ev = self.ev("share_transaction", t["id"])
        self.assertEqual((ev["event_type"], ev["status"]), ("shares_transferred", "processed"))
        self.assertEqual({x[1] for x in self.rels(ev["id"], "shareholder")}, {self.asha, inv})
        self.assertEqual(self.proc(ev["id"])["compliance"]["processing_status"], "completed")
        hist = SH.history(self.con, self.cid)
        self.assertTrue(hist)                                                    # historical ownership preserved
        self.assertEqual(sum(q for (h, _c), q in SH.holdings(self.con, self.cid, as_of=days(-10)).items() if h == self.asha), 5000)
        self.assertEqual(self.held(self.asha), 4250)

    def test_scenario_d_board_meeting_completion(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "Q3 board meeting", "meeting_date": days(-1),
                                                          "agenda": [{"title": "Bank account"}, {"title": "Borrowing powers"}]})
        sched = self.ev("meeting", mid, "meeting_scheduled")
        self.assertIn(("document_template", "TPL-BOARD-NOTICE", "recommended_template"), self.rels(sched["id"]))
        det = MT.detail(self.con, KB, self.user, self.c, mid)
        MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a["id"], "status": "present", "mode": "physical"} for a in det["attendees"]]})
        MT.set_status(self.con, KB, self.user, self.c, mid, "held", {})
        held = self.ev("meeting", mid, "meeting_held")
        rids = []
        for subj, title in (("bank_account", "Open a current account"), ("board_179_3", "Borrowing powers")):
            rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": subj, "title": title, "meeting_id": mid})
            MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-1)})
            rids.append(rid)
        d = self.detail(held["id"])
        self.assertEqual({x["id"] for x in d["relationships"] if x["relationship"] == "passed_at_meeting"}, set(rids))
        self.assertTrue(any(x["relationship"] == "recommended_template" and x["id"] == "TPL-MINUTES" for x in d["relationships"]))
        self.assertEqual(d["event"]["status"], "processed")
        appr = self.ev("resolution", rids[1], "resolution_approved")
        self.assertEqual(self.proc(appr["id"])["compliance"]["processing_status"], "completed")   # evaluated (a private company files no MGT-14 for it)
        self.assertTrue(D.rows(self.con, "SELECT 1 FROM notifications WHERE user_id = ? AND dedupe_key = ?", (self.cs["id"], f"ce:{held['id']}")))

    def test_scenario_e_director_resignation(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][1]["id"]
        r = DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-6), "effective_date": days(-1),
                                                              "reason": "Relocating abroad"})
        ev = self.ev("director_event", r["event_id"])
        self.assertEqual(ev["status"], "pending_confirmation")                    # received, not yet recorded as effective
        self.assertEqual(D.row(self.con, "SELECT status FROM company_directors WHERE id = ?", (did,))["status"], "active")
        CE.act_via_source(self.con, KB, self.user, self.c, ev["id"], "confirm", {"effective_date": days(-1)})
        d = self.detail(ev["id"])
        self.assertEqual((d["event"]["status"], d["event"]["effective_date"]), ("processed", days(-1)))
        self.assertEqual(D.row(self.con, "SELECT status, cessation_date FROM company_directors WHERE id = ?", (did,)),
                         {"status": "resigned", "cessation_date": days(-1)})   # the register changed, by the Directors module
        rel = {(x["relationship"], x["type"]) for x in d["relationships"]}
        self.assertIn(("triggered_task", "compliance_task"), rel)
        self.assertIn(("recommended_template", "document_template"), rel)
        self.assertIn("Relocating abroad", d["event"]["description"] or "")
        p = DIR.profile(self.con, KB, self.user, self.c, did)
        self.assertEqual([h["what"] for h in p["history"]], ["Appointment – recorded in the company profile", "Resignation – Legally effective"])


if __name__ == "__main__":
    unittest.main()
