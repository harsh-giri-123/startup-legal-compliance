"""Share ledger v2 and dynamic cap table: the mandatory tests of the shareholding spec (Part 17), plus migration,
permissions, reports and the HTTP API."""
from __future__ import annotations

import os
import tempfile
import threading
import unittest

from helpers4 import CE, D, KB, PDF, S, SH, ST, DBCase, LiveServer, UploadClient, days

from server import share_reports as RP

INC = days(-400)


class CapCase(DBCase):
    """A company with two founders recorded in the profile without share counts (so the ledger starts with Workflow A)."""

    def setUp(self):
        super().setUp()
        self.cid = self.company(inc=INC, as_of=None or __import__("datetime").date.today())
        self.c = self.co(self.cid)
        sh = {r["shareholder_name"]: r["id"] for r in D.rows(self.con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (self.cid,))}
        self.a, self.b = sh["Asha"], sh["Ravi"]
        self.con.execute("UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (self.cid,))
        self.cls = None

    # helpers
    def initial(self, qa=5000, qb=5000, face=10):
        r = SH.record(self.con, KB, self.user, self.c, {"transaction_type": "initial_allotment", "transaction_date": INC, "issue_price": face,
                                                        "parties": [{"shareholder_id": self.a, "role": "holder", "quantity": qa},
                                                                    {"shareholder_id": self.b, "role": "holder", "quantity": qb}]})
        self.cls = SH.default_class(self.con, self.cid)["id"]
        self.con.execute("UPDATE share_classes SET face_value = ? WHERE id = ?", (face, self.cls))
        return r

    def tx(self, ttype, parties, date=None, status="effective", **kw):
        return SH.record(self.con, KB, self.user, self.c, {"transaction_type": ttype, "transaction_date": date or days(-10), "status": status,
                                                           "parties": parties, **kw})

    def allot(self, sid, q, date=None, status="effective", **kw):
        return self.tx("allotment", [{"shareholder_id": sid, "role": "allottee", "quantity": q}], date, status, issue_method="private_placement", **kw)

    def transfer(self, frm, to, q, date=None, status="effective", **kw):
        return self.tx("transfer", [{"shareholder_id": frm, "role": "transferor", "quantity": q}, {"shareholder_id": to, "role": "transferee", "quantity": q}],
                       date, status, **kw)

    def holder(self, name):
        return SH.add_holder(self.con, self.user, self.c, {"shareholder_name": name, "holder_category": "investor"})

    def own(self, as_of=None):
        ct = SH.cap_table(self.con, self.cid, as_of)
        return {r["name"]: (r["shares"], r["percentage"]) for r in ct["rows"]}, ct["total_shares"]

    def act(self, tid, action, **data):
        return SH.transition(self.con, KB, self.user, self.c, tid, action, data)


class Workflows(CapCase):
    def test_01_initial_shareholding_setup(self):
        r = self.initial()
        self.assertEqual(r["ref"], "SH-001")
        t = D.row(self.con, "SELECT * FROM share_transactions WHERE id = ?", (r["id"],))
        self.assertEqual((t["transaction_type"], t["status"], t["effective_date"]), ("initial_allotment", "effective", INC))
        self.assertEqual(self.own(), ({"Asha": (5000, 50.0), "Ravi": (5000, 50.0)}, 10000))
        snap = SH.snapshots(self.con, self.cid)
        self.assertEqual([(s["type"], s["total_shares"], s["transaction_ref"]) for s in snap], [("initial", 10000, "SH-001")])
        with self.assertRaises(S.ValidationError):           # a second initial shareholding is never created
            self.initial()
        # new shareholders can be created as part of the setup of another company
        cid2 = self.company(inc=INC, name="Fresh Co Private Limited", as_of=__import__("datetime").date.today())
        D.rows(self.con, "UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (cid2,))
        c2 = self.co(cid2)
        SH.record(self.con, KB, self.user, c2, {"transaction_type": "initial_allotment", "transaction_date": INC,
                                                "parties": [{"new_holder": {"shareholder_name": "Founder New"}, "role": "holder", "quantity": 100}]})
        self.assertEqual([r["name"] for r in SH.cap_table(self.con, cid2)["rows"]], ["Founder New"])

    def test_initial_face_value_and_open_filter(self):
        cid2 = self.company(inc=INC, name="Face Co Private Limited", as_of=__import__("datetime").date.today())
        self.con.execute("UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (cid2,))
        c2 = self.co(cid2)
        SH.record(self.con, KB, self.user, c2, {"transaction_type": "initial_allotment", "transaction_date": INC, "face_value": 10, "issue_price": 10,
                                                "parties": [{"new_holder": {"shareholder_name": "Founder F"}, "role": "holder", "quantity": 1000}]})
        cls = SH.classes(self.con, cid2)[0]
        self.assertEqual(cls["face_value"], 10)                                         # the default class gets its face value once
        self.assertEqual(SH.cap_table(self.con, cid2)["nominal_value"], 10000)
        self.initial()
        inv = self.holder("Investor A")
        self.allot(inv, 10, status="draft")
        self.allot(inv, 20, status="approved", allow_duplicate=True)
        self.assertEqual(sorted(t["status"] for t in SH.transactions(self.con, self.cid, {"status": "open"})), ["approved", "draft"])

    def test_02_new_allotment(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, date=days(-200), issue_price=250, consideration_type="cash", consideration_amount=500000)
        own, total = self.own()
        self.assertEqual(total, 12000)
        self.assertEqual(own, {"Asha": (5000, 41.67), "Ravi": (5000, 41.67), "Investor A": (2000, 16.67)})
        t = SH.tx_detail(self.con, KB, self.user, self.c, r["id"])["transaction"]
        self.assertEqual((t["face_value"], t["issue_price"], t["premium"], t["ref"]), (10, 250, 240, "SH-002"))
        self.assertTrue(r["event"]["reassessed"])
        self.assertEqual(len(SH.snapshots(self.con, self.cid)), 2)                       # previous snapshot preserved

    def test_03_share_transfer(self):
        self.initial()
        inv = self.holder("Investor A")
        self.allot(inv, 2000, date=days(-200))
        self.transfer(self.a, inv, 1000, date=days(-100))
        own, total = self.own()
        self.assertEqual(total, 12000)                                                  # issued shares unchanged
        self.assertEqual(own, {"Asha": (4000, 33.33), "Ravi": (5000, 41.67), "Investor A": (3000, 25.0)})

    def test_04_transfer_with_insufficient_balance(self):
        self.initial()
        inv = self.holder("Investor A")
        with self.assertRaises(S.ValidationError) as cm:
            self.transfer(self.a, inv, 5001)
        self.assertIn("holds 5,000", cm.exception.errors["parties"])
        self.assertEqual(self.own()[0]["Asha"], (5000, 50.0))
        with self.assertRaises(S.ValidationError):                                    # also refused as a proposal
            self.transfer(self.a, inv, 6000, status="proposed")

    def test_05_transfer_to_a_new_shareholder(self):
        self.initial()
        r = self.tx("transfer", [{"shareholder_id": self.b, "role": "transferor", "quantity": 500},
                                 {"new_holder": {"shareholder_name": "New Angel", "holder_category": "investor"}, "role": "transferee", "quantity": 500}])
        own, _ = self.own()
        self.assertEqual(own["New Angel"], (500, 5.0))
        self.assertEqual(own["Ravi"], (4500, 45.0))
        self.assertEqual(SH.tx_detail(self.con, KB, self.user, self.c, r["id"])["transaction"]["parties"][1]["name"], "New Angel")

    def test_06_multiple_transactions_on_different_dates(self):
        self.initial()
        inv = self.holder("Investor A")
        self.allot(inv, 2000, date=days(-200))
        self.transfer(self.a, inv, 1000, date=days(-100))
        self.transfer(inv, self.b, 500, date=days(-50))
        self.assertEqual(self.own()[0], {"Asha": (4000, 33.33), "Ravi": (5500, 45.83), "Investor A": (2500, 20.83)})
        hist = SH.history(self.con, self.cid)
        self.assertEqual([h["date"] for h in hist], [INC, days(-200), days(-100), days(-50)])
        self.assertEqual([h["transactions"][0]["ref"] for h in hist], ["SH-001", "SH-002", "SH-003", "SH-004"])

    def test_07_historical_ownership_reconstruction(self):
        self.initial()
        inv = self.holder("Investor A")
        self.allot(inv, 2000, date=days(-200))
        self.transfer(self.a, inv, 1000, date=days(-100))
        self.assertEqual(self.own(days(-300)), ({"Asha": (5000, 50.0), "Ravi": (5000, 50.0)}, 10000))
        self.assertEqual(self.own(days(-150))[0]["Investor A"], (2000, 16.67))
        self.assertEqual(self.own(days(-401)), ({}, 0))                                # before the first transaction
        c = SH.compare(self.con, self.cid, days(-300), days(-150))
        rows = {r["name"]: (r["percentage_before"], r["percentage_after"], r["percentage_change"]) for r in c["rows"]}
        self.assertEqual(rows, {"Asha": (50.0, 41.67, -8.33), "Ravi": (50.0, 41.67, -8.33), "Investor A": (0.0, 16.67, 16.67)})
        self.assertEqual([t["ref"] for t in c["transactions"]], ["SH-002"])            # what caused the change
        # changing a shareholder's details never changes historical share counts
        SH.update_holder(self.con, self.user, self.c, self.a, {"shareholder_name": "Asha Rao"})
        self.assertEqual(self.own(days(-300))[0]["Asha Rao"], (5000, 50.0))

    def test_08_rejected_transaction_does_not_affect_ownership(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, status="proposed")
        with self.assertRaises(S.ValidationError):                                    # a reason is required
            self.act(r["id"], "reject")
        self.act(r["id"], "reject", reason="Round postponed")
        self.assertEqual(self.own()[1], 10000)
        t = SH.tx_detail(self.con, KB, self.user, self.c, r["id"])["transaction"]
        self.assertEqual((t["status"], t["status_reason"]), ("rejected", "Round postponed"))   # kept in the history
        with self.assertRaises(S.ValidationError):
            self.act(r["id"], "effective")

    def test_09_proposed_and_draft_transactions_do_not_affect_ownership(self):
        self.initial()
        inv = self.holder("Investor A")
        d = self.allot(inv, 2000, status="draft")
        p = self.transfer(self.a, self.b, 1000, status="proposed")
        self.assertEqual(self.own()[1], 10000)
        self.act(d["id"], "submit")
        self.act(d["id"], "approve", approval_details="Board meeting")
        self.assertEqual(self.own()[0], {"Asha": (5000, 50.0), "Ravi": (5000, 50.0)})   # approval alone changes nothing
        self.assertEqual(SH.tx_detail(self.con, KB, self.user, self.c, p["id"])["preview"]["rows"][0]["shares_change"] in (-1000, 1000), True)

    def test_10_effective_transaction_updates_the_cap_table(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, status="proposed", date=days(-20))
        self.act(r["id"], "approve")
        out = self.act(r["id"], "effective", effective_date=days(-15))
        self.assertEqual((out["status"], out["effective_date"]), ("effective", days(-15)))
        self.assertEqual(self.own()[1], 12000)
        self.assertEqual(self.own(days(-16))[1], 10000)                                # from its effective date only
        cache = D.row(self.con, "SELECT number_of_shares, shareholding_percentage FROM company_shareholders WHERE id = ?", (inv,))
        self.assertEqual(cache["number_of_shares"], 2000)                              # Phase 2 columns kept in step
        with self.assertRaises(S.ValidationError):                                    # an effective transaction can't be edited
            SH.update(self.con, KB, self.user, self.c, r["id"], {"notes": "x"})
        with self.assertRaises(S.ValidationError):
            self.act(r["id"], "cancel")

    def test_11_reversal_preserves_original_history(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, date=days(-200))
        with self.assertRaises(S.ValidationError):                                    # reason required
            self.act(r["id"], "reverse")
        out = self.act(r["id"], "reverse", reason="Entered twice by mistake")
        self.assertEqual(out["status"], "reversed")
        self.assertEqual(self.own()[1], 10000)
        txs = {t["ref"]: t for t in SH.transactions(self.con, self.cid)}
        self.assertEqual((txs["SH-002"]["status"], txs["SH-002"]["reversed_by_ref"]), ("reversed", "SH-003"))
        self.assertEqual((txs["SH-003"]["type"], txs["SH-003"]["reverses_ref"], txs["SH-003"]["status"]), ("reversal", "SH-002", "effective"))
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM share_transactions WHERE company_id = ?", (self.cid,))["n"], 3)
        self.assertIn("corporate.shares_reversed", [r["action"] for r in D.rows(self.con, "SELECT action FROM audit_log WHERE company_id = ?", (self.cid,))])
        # a reversal that would leave someone negative (shares since transferred on) is refused
        r2 = self.allot(inv, 1000, date=days(-100))
        self.transfer(inv, self.a, 1000, date=days(-50))
        with self.assertRaises(S.ValidationError):
            self.act(r2["id"], "reverse", reason="Mistake")

    def test_12_multiple_share_classes(self):
        self.initial()
        pref = SH.save_class(self.con, self.user, self.c, {"class_name": "Series A preference", "class_type": "preference", "face_value": 100,
                                                           "voting_rights": "As per terms", "liquidation_preference": "1x non-participating"})
        inv = self.holder("Investor A")
        self.allot(inv, 1000, share_class_id=pref)
        ct = SH.cap_table(self.con, self.cid)
        self.assertTrue(ct["multi_class"])
        row = next(r for r in ct["rows"] if r["name"] == "Investor A")
        self.assertEqual(row["classes"], [{"class_id": pref, "class": "Series A preference", "shares": 1000, "class_percentage": 100.0}])
        asha = next(r for r in ct["rows"] if r["name"] == "Asha")
        self.assertEqual(asha["classes"][0]["class_percentage"], 50.0)                # of equity only
        self.assertEqual(asha["percentage"], 45.45)                                    # of all issued shares, labelled as such
        self.assertIn("all issued shares", ct["denominator"])
        with self.assertRaises(S.ValidationError):                                    # transfer of a class the holder doesn't hold
            self.transfer(self.a, inv, 10, share_class_id=pref)
        with self.assertRaises(S.ValidationError):                                    # face value locked once issued
            SH.save_class(self.con, self.user, self.c, {"class_name": "Series A preference", "face_value": 50}, pref)

    def test_13_percentages_sum_within_the_denominator(self):
        self.initial(3333, 3333)
        inv = self.holder("Investor A")
        self.allot(inv, 3334)
        ct = SH.cap_table(self.con, self.cid)
        self.assertEqual(sum(r["shares"] for r in ct["rows"]), ct["total_shares"])    # exact counts are the basis
        self.assertAlmostEqual(sum(r["percentage_exact"] for r in ct["rows"]), 100.0, places=9)
        self.assertLessEqual(abs(sum(r["percentage"] for r in ct["rows"]) - 100), 0.005 * len(ct["rows"]))
        self.assertEqual([r["percentage"] for r in ct["rows"]], [33.34, 33.33, 33.33])

    def test_17_duplicate_transaction_prevention(self):
        self.initial()
        inv = self.holder("Investor A")
        a = self.allot(inv, 100, status="proposed", request_id="form-1")
        again = self.allot(inv, 100, status="proposed", request_id="form-1")             # the same form submitted twice
        self.assertEqual((again["id"], again["repeated_request"]), (a["id"], True))
        with self.assertRaises(S.ValidationError) as cm:                               # same content, different submission
            self.allot(inv, 100, status="proposed")
        self.assertIn("SH-002", cm.exception.errors["duplicate"])
        self.allot(inv, 100, status="proposed", allow_duplicate=True)                    # unless confirmed as separate
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM share_transactions WHERE company_id = ? AND transaction_type = 'allotment'",
                               (self.cid,))["n"], 2)
        with self.assertRaises(CE.Duplicate):                                          # an event is never processed twice
            with D.transaction(self.con):
                CE.process(self.con, KB, self.user, self.c, "opening_balance_recorded", "share_transaction",
                           D.row(self.con, "SELECT id FROM share_transactions WHERE ref_no = 1 AND company_id = ?", (self.cid,))["id"], INC, "x")

    def test_18_compliance_event_integration(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, date=days(-5))
        ev = CE.listing(self.con, self.c, "share_transaction", r["id"])
        self.assertEqual([e["type"] for e in ev], ["shares_allotted"])
        tasks = [t for t in self.tasks(self.cid) if t["trigger_event_id"] == r["id"]]
        self.assertTrue(tasks and all(t["period_key"].startswith("alt-") for t in tasks))
        detail = SH.tx_detail(self.con, KB, self.user, self.c, r["id"])
        self.assertEqual({t["id"] for t in detail["tasks"]}, {t["id"] for t in tasks})  # tasks linked to the transaction
        self.assertTrue(all(t["status"] != "completed" for t in tasks))               # nothing completed automatically
        tr = self.transfer(self.a, inv, 100, date=days(-2))
        self.assertTrue([t for t in self.tasks(self.cid) if t["trigger_event_id"] == tr["id"]])

    def test_validation_rules(self):
        self.initial()
        inv = self.holder("Investor A")
        bad = [({"parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 0}]}, "parties[0].quantity"),
               ({"parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 1.5}]}, "parties[0].quantity"),
               ({"parties": [{"shareholder_id": "f" * 32, "role": "allottee", "quantity": 5}]}, "parties[0].shareholder_id"),
               ({"issue_price": 5}, "issue_price"),                                    # below face value
               ({"issue_price": 20, "premium_per_share": 3}, "premium_per_share"),
               ({"transaction_date": days(-500)}, "transaction_date"),                 # before incorporation
               ({"effective_date": days(-20), "transaction_date": days(-10)}, "effective_date")]
        for extra, field in bad:
            body = {"transaction_type": "allotment", "transaction_date": days(-10), "issue_method": "rights", "status": "proposed",
                    "parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 5}], **extra}
            with self.assertRaises(S.ValidationError, msg=field) as cm:
                SH.record(self.con, KB, self.user, self.c, body)
            self.assertIn(field, cm.exception.errors)
        for t in ("buyback", "cancellation", "reversal"):
            with self.assertRaises(S.ValidationError):
                SH.record(self.con, KB, self.user, self.c, {"transaction_type": t, "transaction_date": days(-1), "parties": []})
        # authorised capital: a warning while proposed, refused when it would take effect
        self.con.execute("UPDATE companies SET authorised_share_capital = 110000 WHERE id = ?", (self.cid,))
        self.c = self.co(self.cid)
        r = self.allot(inv, 2000, status="proposed")
        self.assertTrue(any("authorised capital" in w for w in r["warnings"]))
        with self.assertRaises(S.ValidationError) as cm:
            self.act(r["id"], "effective")
        self.assertIn("authorised_capital", cm.exception.errors)

    def test_edit_and_audit_trail(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 100, status="draft")
        SH.update(self.con, KB, self.user, self.c, r["id"], {"parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 150}], "notes": "Revised"})
        self.act(r["id"], "submit")
        self.act(r["id"], "approve", approval_date=days(-1))
        self.act(r["id"], "effective")
        trail = SH.tx_detail(self.con, KB, self.user, self.c, r["id"])["audit"]
        self.assertEqual([a["action"] for a in trail], ["recorded", "edited", "submit", "approve", "shares_allotted", "effective"])
        edited = trail[1]["detail"]["changed"]
        self.assertEqual(edited["notes"], [None, "Revised"])                            # previous and new values
        self.assertTrue(all(a["by"] == "Owner" for a in trail))
        t = SH.tx_detail(self.con, KB, self.user, self.c, r["id"])["transaction"]
        self.assertEqual((t["approved_by"], t["approval_date"], t["effective_by"]), ("Owner", days(-1), "Owner"))

    def test_shareholder_profile_and_exit(self):
        self.initial()
        inv = self.holder("Investor A")
        self.allot(inv, 2000, date=days(-200))
        self.transfer(inv, self.b, 2000, date=days(-100))
        d = SH.holder_detail(self.con, self.c, inv, self.user)
        self.assertEqual((d["holder"]["status"], d["shares"], d["total_acquired"], d["total_disposed"], d["became_shareholder"]),
                         ("exited", 0, 2000, 2000, days(-200)))
        self.assertEqual([(p["date"], p["shares"]) for p in d["timeline"]], [(days(-200), 2000), (days(-100), 0)])
        self.assertEqual(len(d["transactions"]), 2)
        self.assertTrue(D.row(self.con, "SELECT 1 FROM company_shareholders WHERE id = ?", (inv,)))   # never deleted
        with self.assertRaises(S.ValidationError):                                    # Phase 2 removal refused while history exists
            ST.remove_shareholder(self.con, KB, self.user, self.cid, inv)
        self.assertEqual(SH.holder_detail(self.con, self.c, self.holder("Later"), self.user)["holder"]["status"], "no_shares")

    def test_permissions(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 100, date=days(-3))
        m = ST.register(self.con, "cm@example.com", "password12345", "Manager")
        self.con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES (?,?,?,?,?)",
                         (self.org, m["id"], "member", "compliance_manager", D.now()))
        ro = ST.register(self.con, "ro@example.com", "password12345", "Reader")
        self.con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES (?,?,?,?,?)",
                         (self.org, ro["id"], "member", "read_only", D.now()))
        from server import access as AC
        with self.assertRaises(AC.Denied):                                             # read-only: view, never change
            SH.record(self.con, KB, ro, self.c, {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                                                  "parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 1}]})
        self.assertEqual(SH.cap_table(self.con, self.cid)["total_shares"], 10100)
        with self.assertRaises(AC.Denied):                                             # reversals and manual adjustments: administrators
            SH.transition(self.con, KB, m, self.c, r["id"], "reverse", {"reason": "x"})
        with self.assertRaises(AC.Denied):
            SH.record(self.con, KB, m, self.c, {"transaction_type": "correction", "transaction_date": days(-1), "notes": "x",
                                                 "parties": [{"shareholder_id": inv, "role": "increase", "quantity": 1}]})
        p = SH.record(self.con, KB, m, self.c, {"transaction_type": "transfer", "transaction_date": days(-1), "status": "proposed",
                                                 "parties": [{"shareholder_id": self.a, "role": "transferor", "quantity": 1},
                                                             {"shareholder_id": inv, "role": "transferee", "quantity": 1}]})
        SH.transition(self.con, KB, m, self.c, p["id"], "effective", {})              # managers can make transfers effective


class Concurrency(CapCase):
    def test_14_concurrent_transactions(self):
        self.initial()
        inv = self.holder("Investor A")
        results, barrier = [], threading.Barrier(2)

        def run(target):
            con = D.connect(self.path)
            try:
                c = ST.company_for(con, self.user, self.cid)
                barrier.wait()
                SH.record(con, KB, self.user, c, {"transaction_type": "transfer", "transaction_date": days(-1), "status": "effective",
                                                   "parties": [{"shareholder_id": self.a, "role": "transferor", "quantity": 3000},
                                                               {"shareholder_id": target, "role": "transferee", "quantity": 3000}]})
                results.append("ok")
            except S.ValidationError:
                results.append("refused")
            finally:
                con.close()

        ts = [threading.Thread(target=run, args=(x,)) for x in (inv, self.b)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(30)
        self.assertEqual(sorted(results), ["ok", "refused"])                          # never both
        own = self.own()[0]
        self.assertEqual(own["Asha"][0], 2000)
        self.assertEqual(sum(s for s, _ in own.values()), 10000)


class Isolation(CapCase):
    def test_15_company_level_isolation(self):
        self.initial()
        other = self.company(inc=INC, name="Other Co Private Limited", as_of=__import__("datetime").date.today())
        oc = self.co(other)
        tid = D.row(self.con, "SELECT id FROM share_transactions WHERE company_id = ?", (self.cid,))["id"]
        for fn in (lambda: SH.tx_detail(self.con, KB, self.user, oc, tid), lambda: SH.holder_detail(self.con, oc, self.a),
                   lambda: SH.transition(self.con, KB, self.user, oc, tid, "reverse", {"reason": "x"}),
                   lambda: SH.update_holder(self.con, self.user, oc, self.a, {"email": "x@example.com"})):
            with self.assertRaises(ST.NotFound):
                fn()
        with self.assertRaises(S.ValidationError):                                    # another company's shareholder as a party
            SH.record(self.con, KB, self.user, oc, {"transaction_type": "initial_allotment", "transaction_date": INC,
                                                    "parties": [{"shareholder_id": self.a, "role": "holder", "quantity": 1}]})
        cls = SH.default_class(self.con, self.cid)["id"]
        D.rows(self.con, "UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (other,))
        with self.assertRaises(S.ValidationError):                                    # another company's share class
            SH.record(self.con, KB, self.user, oc, {"transaction_type": "initial_allotment", "transaction_date": INC, "share_class_id": cls,
                                                    "parties": [{"new_holder": {"shareholder_name": "Z"}, "role": "holder", "quantity": 1}]})
        self.assertEqual(SH.cap_table(self.con, other)["rows"], [])


class Snapshots(CapCase):
    def test_16_snapshot_reconciliation(self):
        self.initial()
        inv = self.holder("Investor A")
        r = self.allot(inv, 2000, date=days(-200))
        SH.take_snapshot(self.con, self.user, self.c, {"as_of": days(-150)})
        self.assertTrue(SH.reconcile(self.con, self.cid)["all_match"])
        self.act(r["id"], "reverse", reason="Mistake")                               # changes history from day -200
        rec = SH.reconcile(self.con, self.cid)
        self.assertFalse(rec["all_match"])
        manual = next(s for s in rec["snapshots"] if s["type"] == "manual")
        self.assertEqual(manual["differences"], [{"shareholder": "Investor A", "class": "Equity shares", "snapshot": 2000, "ledger": 0}])
        self.assertEqual([x["ref"] for x in manual["explained_by"]], ["SH-003"])
        self.assertEqual(len(SH.snapshots(self.con, self.cid)), 4)                   # snapshots are kept as written
        self.assertEqual(SH.periodic_snapshots(self.con), 1)
        self.assertEqual(SH.periodic_snapshots(self.con), 0)                         # idempotent


class Reports(CapCase):
    def test_reports(self):
        self.initial()
        inv = self.holder("=cmd|x")                                                  # spreadsheet formula text is neutralised
        self.allot(inv, 2000, date=days(-200))
        for kind in RP.REPORTS:
            title, meta, heads, rows = RP.build(self.con, self.c, kind, {"as_of": days(-1)} if kind == "historical" else {})
            self.assertTrue(rows, kind)
            csv = RP.to_csv(title, meta, heads, rows).decode("utf-8-sig")
            self.assertIn("Not a certified statutory register", csv)
            self.assertIn("Test Co Private Limited", csv)
            self.assertNotIn("\n=cmd", csv.replace(",=cmd", "\n=cmd"))
            pdf = RP.to_pdf(self.c, title, meta, heads, rows)
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertIn(b"NOT A CERTIFIED REGISTER", pdf)
        _, _, _, rows = RP.build(self.con, self.c, "cap-table", {})
        self.assertEqual(rows[-1][3], 12000)
        with self.assertRaises(S.ValidationError):
            RP.build(self.con, self.c, "historical", {})


class MigrationFromV1(unittest.TestCase):
    """A Phase 4 database with the first share-ledger layout is rebuilt into v2 with every row kept."""

    OLD = """CREATE TABLE share_transactions (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  transaction_type TEXT NOT NULL CHECK (transaction_type IN ('opening_balance','allotment','transfer','correction')),
  transaction_date TEXT NOT NULL, share_class_id TEXT NOT NULL REFERENCES share_classes(id),
  status TEXT NOT NULL CHECK (status IN ('proposed','approved','effective','withdrawn')),
  issue_method TEXT, issue_price REAL, consideration_type TEXT, consideration_amount REAL, application_money_received_on TEXT,
  instrument_executed_on TEXT, instrument_received_on TEXT, approval_details TEXT, resolution_id TEXT REFERENCES resolutions(id) ON DELETE SET NULL,
  reference TEXT, notes TEXT, is_sample INTEGER NOT NULL DEFAULT 0, created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, effective_at TEXT, effective_by TEXT REFERENCES users(id) ON DELETE SET NULL)"""

    def test_upgrade_keeps_rows_and_numbers_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "v3.db")
            D.migrate(path, KB)
            con = D.connect(path)
            u = ST.register(con, "o@example.com", "password12345", "Owner")
            org = ST.org_of(con, u["id"])
            cid = D.new_id()
            now = D.now()
            con.execute("INSERT INTO companies(id, organisation_id, created_by, company_name, company_type, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                        (cid, org, u["id"], "Old Co Private Limited", "PRIVATE_LIMITED", now, now))
            sids = []
            for n in ("A", "B"):
                sid = D.new_id()
                sids.append(sid)
                con.execute("INSERT INTO company_shareholders(id, company_id, shareholder_name, shareholder_type, status, created_at, updated_at) "
                            "VALUES (?,?,?,?,?,?,?)", (sid, cid, n, "individual", "active", now, now))
            cls = D.new_id()
            con.execute("INSERT INTO share_classes(id, company_id, class_name, face_value, is_default, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                        (cls, cid, "Equity shares", 10, 1, now, now))
            con.execute("PRAGMA foreign_keys = OFF")
            con.execute("DROP TABLE share_transactions")
            con.execute(self.OLD)
            con.execute("DELETE FROM schema_migrations WHERE version = 4")
            rows = [("t1", "opening_balance", "2026-01-01", "effective", None, "2026-01-02T00:00:00+00:00"),
                    ("t2", "allotment", "2026-03-01", "effective", 25.0, "2026-03-02T00:00:00+00:00"),
                    ("t3", "transfer", "2026-04-01", "proposed", None, "2026-04-02T00:00:00+00:00")]
            for tid, tt, d, st, price, at in rows:
                con.execute("INSERT INTO share_transactions(id, company_id, transaction_type, transaction_date, share_class_id, status, issue_price, "
                            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)", (tid, cid, tt, d, cls, st, price, at, at))
            for tid, sid, role, q in (("t1", sids[0], "holder", 100), ("t1", sids[1], "holder", 100), ("t2", sids[1], "allottee", 50),
                                      ("t3", sids[0], "transferor", 10), ("t3", sids[1], "transferee", 10)):
                con.execute("INSERT INTO share_transaction_parties(id, transaction_id, shareholder_id, party_role, quantity) VALUES (?,?,?,?,?)",
                            (D.new_id(), tid, sid, role, q))
            con.execute("INSERT INTO shareholding_snapshots(id, company_id, effective_date, transaction_id, total_shares, ownership_json, created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (D.new_id(), cid, "2026-01-01", "t1", 200, "[]", now))
            con.execute("PRAGMA foreign_keys = ON")
            con.close()
            D.migrate(path, KB)
            D.migrate(path, KB)                                                       # idempotent
            con = D.connect(path)
            try:
                got = {r["id"]: r for r in D.rows(con, "SELECT * FROM share_transactions ORDER BY ref_no")}
                self.assertEqual([(r["id"], r["ref_no"]) for r in got.values()], [("t1", 1), ("t2", 2), ("t3", 3)])
                self.assertEqual((got["t1"]["effective_date"], got["t3"]["effective_date"]), ("2026-01-01", None))
                self.assertEqual((got["t2"]["face_value"], got["t2"]["premium_per_share"]), (10, 15))
                self.assertEqual(D.row(con, "SELECT COUNT(*) n FROM share_transaction_parties")["n"], 5)
                self.assertEqual(D.row(con, "SELECT COUNT(*) n FROM shareholding_snapshots")["n"], 1)
                self.assertEqual(SH.cap_table(con, cid)["total_shares"], 250)
                self.assertEqual(max(r["version"] for r in D.rows(con, "SELECT version FROM schema_migrations")), D.SCHEMA_VERSION)
                self.assertFalse(con.execute("PRAGMA foreign_key_check").fetchall())
            finally:
                con.close()


class CapTableAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("captable@example.com")
        s, b = cls.a.post("/api/sample-data/load")
        cls.B = f"/api/companies/{b['ids']['nexora']}"
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("captable-out@example.com")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_sample_and_api(self):
        s, ct = self.a.get(self.B + "/cap-table")
        self.assertEqual(s, 200)
        self.assertEqual(sorted((r["shares"], r["percentage"]) for r in ct["rows"]), [(3000, 25.0), (4000, 33.33), (5000, 41.67)])
        s, ct = self.a.get(self.B + "/cap-table?as_of=2026-07-01")
        self.assertEqual(sorted((r["shares"], r["percentage"]) for r in ct["rows"]), [(2000, 16.67), (5000, 41.67), (5000, 41.67)])
        s, h = self.a.get(self.B + "/shareholders/history")
        self.assertEqual([x["date"] for x in h["history"]], ["2026-01-01", "2026-06-15", "2026-08-10"])
        self.assertEqual([o["percentage"] for o in h["history"][0]["ownership"]], [50.0, 50.0])
        s, c = self.a.get(self.B + "/shareholders/compare?from=2026-01-01&to=2026-06-15")
        self.assertEqual(sorted(r["percentage_change"] for r in c["rows"]), [-8.33, -8.33, 16.67])
        s, t = self.a.get(self.B + "/share-transactions?search=SH-002")
        self.assertEqual([x["type"] for x in t["transactions"]], ["allotment"])
        tx = t["transactions"][0]
        self.assertTrue(tx["resolution_id"] and tx["meeting_id"])                       # linked approvals
        s, d = self.a.get(self.B + f"/share-transactions/{tx['id']}")
        self.assertEqual(d["resolution"]["status"], "approved")
        self.assertIn("June 2026", d["meeting"]["title"])
        s, t = self.a.get(self.B + "/share-transactions?type=transfer&status=effective")
        self.assertEqual(len(t["transactions"]), 1)
        s, r = self.a.get(self.B + "/shareholders/reconcile")
        self.assertTrue(r["all_match"])
        s, body, hd = self.a.req("GET", self.B + "/shareholders/reports/cap-table.csv", raw=True)
        self.assertEqual(s, 200)
        self.assertIn("attachment", hd["Content-Disposition"])
        self.assertIn("SAMPLE DATA", body.decode("utf-8-sig"))
        s, body, _ = self.a.req("GET", self.B + "/shareholders/reports/changes.pdf?from=2026-01-01&to=2026-08-10", raw=True)
        self.assertTrue(body.startswith(b"%PDF"))
        for p in ("/cap-table", "/share-transactions", f"/share-transactions/{tx['id']}", "/shareholders/reports/cap-table.csv"):
            self.assertEqual(self.out.req("GET", self.B + p, raw=True)[0], 404, p)
        s, b = self.out.post(self.B + f"/share-transactions/{tx['id']}/reverse", {"reason": "x"})
        self.assertEqual(s, 404)


if __name__ == "__main__":
    unittest.main()
