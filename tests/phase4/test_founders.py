"""Founder Ownership Setup (Stage 1): proposed founder ownership, kept apart from the share ledger until converted.
The numbered tests map to the 15 required tests of the spec (section 10)."""
from __future__ import annotations

import datetime as dt
import unittest

from helpers4 import D, KB, S, SH, ST, DBCase, LiveServer, UploadClient, days
from helpers import db_user  # noqa: E402  (path set by helpers4)

from server import access as AC
from server import founders as FO

INC = days(-30)


def F(name, pct=0, role=None, **kw):
    return {"full_name": name, "founder_type": "individual", "founder_role": role, "ownership_percentage": pct, **kw}


class FounderCase(DBCase):
    def setUp(self):
        super().setUp()
        self.cid = self.company(inc=INC, as_of=dt.date.today())
        self.c = self.co(self.cid)
        # profile shareholders without share counts: the ledger has not started
        self.con.execute("UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (self.cid,))

    def save(self, founders, status="draft", c=None, **kw):
        return FO.save(self.con, self.user, c or self.c, {"founders": founders, "status": status, **kw})

    def plan(self, c=None):
        return FO.get(self.con, self.user, c or self.c)["plan"]

    def ledger_state(self, cid=None):
        cid = cid or self.cid
        q = lambda sql: [tuple(r.values()) for r in D.rows(self.con, sql, (cid,))]
        return (q("SELECT id, shareholder_name, number_of_shares, shareholding_percentage, status FROM company_shareholders WHERE company_id = ? ORDER BY id"),
                q("SELECT id, status FROM share_transactions WHERE company_id = ?"), q("SELECT id FROM shareholding_snapshots WHERE company_id = ?"),
                q("SELECT id, face_value FROM share_classes WHERE company_id = ?"), SH.cap_table(self.con, cid)["rows"])

    def convert(self, total=10000, face=10, date=INC, **kw):
        return FO.convert(self.con, KB, self.user, self.c, {"allotment_date": date, "face_value": face, "total_shares": total, "confirm": True, **kw})


class Setups(FounderCase):
    def test_01_solo_founder(self):
        p = self.save([F("Harsh Giri", 100, "ceo")], "proposed", template="solo")["plan"]
        self.assertEqual((p["status"], p["template"], p["total_percentage"], p["unallocated_percentage"]), ("proposed", "solo", 100.0, 0.0))
        self.assertEqual([(f["full_name"], f["role_label"], f["ownership_percentage"]) for f in p["founders"]], [("Harsh Giri", "CEO", 100.0)])
        self.assertEqual(p["label"], "Proposed Founder Ownership")

    def test_02_two_founders(self):
        p = self.save([F("A", 50, "ceo"), F("B", 50, "cto")], "proposed", template="two")["plan"]
        self.assertEqual([f["ownership_percentage"] for f in p["founders"]], [50.0, 50.0])
        self.assertTrue(p["complete"])

    def test_03_three_founders(self):
        p = self.save([F("A", 40), F("B", 30), F("C", 30)], "proposed", template="three")["plan"]
        self.assertEqual([f["ownership_percentage"] for f in p["founders"]], [40.0, 30.0, 30.0])

    def test_04_four_founders(self):
        p = self.save([F("A", 40), F("B", 30), F("C", 20), F("D", 10)], "proposed", template="four")["plan"]
        self.assertEqual([f["ownership_percentage"] for f in p["founders"]], [40.0, 30.0, 20.0, 10.0])
        tpl = {t["key"]: t["split"] for t in FO.get(self.con, self.user, self.c)["templates"]}
        self.assertEqual(tpl, {"solo": [100], "two": [50, 50], "three": [40, 30, 30], "four": [40, 30, 20, 10], "custom": []})

    def test_05_custom_allocation(self):
        p = self.save([F("A", 62.5), F("B", 25.25), F("C", 12.25)], "proposed", template="custom")["plan"]
        self.assertEqual([f["ownership_percentage"] for f in p["founders"]], [62.5, 25.25, 12.25])
        self.assertEqual(p["total_percentage"], 100.0)
        with self.assertRaises(S.ValidationError) as e:                     # at most two decimals
            self.save([F("A", 50.125), F("B", 49.875)])
        self.assertIn("founders[0].ownership_percentage", e.exception.errors)

    def test_06_equal_distribution_totals_exactly(self):
        # what "Distribute equally" produces for three founders (33.34 / 33.33 / 33.33) is accepted as exactly 100%
        p = self.save([F("A", 33.34), F("B", 33.33), F("C", 33.33)], "proposed")["plan"]
        self.assertEqual((p["total_percentage"], p["complete"]), (100.0, True))

    def test_07_removing_a_founder_leaves_the_rest_unchanged(self):
        p = self.save([F("A", 40), F("B", 30), F("C", 30)], "proposed")["plan"]
        ids = {f["full_name"]: f["id"] for f in p["founders"]}
        keep = [{**f, "id": ids[f["full_name"]]} for f in (F("A", 40), F("C", 30))]
        p = self.save(keep, "draft")["plan"]                                    # no silent redistribution
        self.assertEqual([(f["full_name"], f["ownership_percentage"]) for f in p["founders"]], [("A", 40.0), ("C", 30.0)])
        self.assertEqual((p["status"], p["unallocated_percentage"]), ("draft", 30.0))
        self.assertEqual([f["id"] for f in p["founders"]], [ids["A"], ids["C"]])  # identities kept
        with self.assertRaises(S.ValidationError):                              # can't be proposed with 30% unallocated
            self.save(keep, "proposed")
        with self.assertRaises(S.ValidationError) as e:
            self.save([], "draft")
        self.assertIn("founders", e.exception.errors)

    def test_08_adding_founders_after_setup(self):
        self.save([F("A", 50), F("B", 50)], "proposed")
        p = self.save([F("A", 40), F("B", 40), F("New", 20, "coo", email="new@example.com")], "proposed")["plan"]
        self.assertEqual([(f["full_name"], f["ownership_percentage"]) for f in p["founders"]], [("A", 40.0), ("B", 40.0), ("New", 20.0)])
        self.assertEqual(p["founders"][2]["email"], "new@example.com")
        self.assertEqual(p["version"], 1)                                       # same plan, updated
        with self.assertRaises(S.ValidationError) as e:
            self.save([F(f"P{i}", 10) for i in range(9)])
        self.assertIn("founders", e.exception.errors)

    def test_09_allocation_above_100_is_refused(self):
        for status in ("draft", "proposed"):
            with self.assertRaises(S.ValidationError) as e:
                self.save([F("A", 60), F("B", 50)], status)
            self.assertIn("110", e.exception.errors["total"])
        with self.assertRaises(S.ValidationError):
            self.save([F("A", 101)])
        self.assertIsNone(self.plan())                                          # nothing was stored

    def test_10_allocation_below_100(self):
        p = self.save([F("A", 50), F("B", 30)], "draft")["plan"]                # a draft may be incomplete
        self.assertEqual((p["unallocated_percentage"], p["complete"]), (20.0, False))
        with self.assertRaises(S.ValidationError) as e:
            self.save([F("A", 50), F("B", 30)], "proposed")
        self.assertIn("20", e.exception.errors["total"])
        with self.assertRaises(S.ValidationError) as e:                        # every founder needs a share
            self.save([F("A", 100), F("B", 0)], "proposed")
        self.assertIn("founders", e.exception.errors)

    def test_11_save_and_reopen_draft(self):
        self.save([F("A", 70, "ceo", phone="+91 98765 43210"), F("B", 0, "cto")], "draft", template="custom", step=3)
        self.con.close()
        self.con = D.connect(self.path)                                         # a new connection: what was committed
        g = FO.get(self.con, self.user, self.co(self.cid))
        p = g["plan"]
        self.assertEqual((p["status"], p["step"], p["template"]), ("draft", 3, "custom"))
        self.assertEqual([(f["full_name"], f["founder_role"], f["ownership_percentage"], f["phone"]) for f in p["founders"]],
                         [("A", "ceo", 70.0, "+91 98765 43210"), ("B", "cto", 0.0, None)])
        self.assertIsNone(g["prefill"])

    def test_12_update_proposed_ownership(self):
        p = self.save([F("A", 50), F("B", 50)], "proposed")["plan"]
        same = [{**F(f["full_name"], f["ownership_percentage"]), "id": f["id"]} for f in p["founders"]]
        p2 = self.save(same, "draft", step=2)["plan"]                           # stepping through without changes keeps it proposed
        self.assertEqual((p2["status"], p2["updated_at"]), ("proposed", p["updated_at"]))
        p3 = self.save([{**same[0], "ownership_percentage": 60}, {**same[1], "ownership_percentage": 40}], "draft")["plan"]
        self.assertEqual(p3["status"], "draft")                                 # changed but not re-saved: a draft again
        p4 = self.save([{**same[0], "ownership_percentage": 60}, {**same[1], "ownership_percentage": 40}], "proposed")["plan"]
        self.assertEqual(([f["ownership_percentage"] for f in p4["founders"]], p4["status"]), ([60.0, 40.0], "proposed"))
        acts = [r["action"] for r in D.rows(self.con, "SELECT action FROM audit_log WHERE company_id = ? AND entity = 'founder_ownership_plan'", (self.cid,))]
        self.assertEqual(acts.count("founder_ownership.saved"), 3)

    def test_validation_and_prefill(self):
        g = FO.get(self.con, self.user, self.c)
        self.assertIsNone(g["plan"])
        self.assertEqual(sorted((x["full_name"], x["ownership_percentage"]) for x in g["prefill"]), [("Asha", 50.0), ("Ravi", 50.0)])
        self.assertTrue(all(x["shareholder_id"] for x in g["prefill"]))         # linked to the existing records
        with self.assertRaises(S.ValidationError) as e:
            self.save([F("A", 50), F("a", 50)])
        self.assertIn("founders[1].full_name", e.exception.errors)
        with self.assertRaises(S.ValidationError) as e:
            self.save([F("A", 100, email="not-an-email", founder_type="robot")])
        self.assertEqual(set(e.exception.errors), {"founders[0].email", "founders[0].founder_type"})


class Isolation(FounderCase):
    def test_13_company_level_isolation(self):
        other = self.company(inc=INC, name="Other Co Private Limited", as_of=dt.date.today())
        oc = self.co(other)
        self.save([F("A", 100)], "proposed")
        self.assertIsNone(self.plan(oc))                                        # another company sees nothing
        oh = D.row(self.con, "SELECT id FROM company_shareholders WHERE company_id = ?", (other,))["id"]
        with self.assertRaises(S.ValidationError) as e:                         # nor can its shareholder records be linked
            self.save([F("A", 100, shareholder_id=oh)])
        self.assertIn("founders[0].shareholder_id", e.exception.errors)
        # a user from another organisation can't load the company at all
        stranger = db_user(self.con, "stranger@example.com", "Stranger")
        with self.assertRaises(ST.NotFound):
            ST.company_for(self.con, stranger, self.cid)

    def test_viewer_can_read_not_write(self):
        self.save([F("A", 100)], "proposed")
        orig = AC.can
        AC.can = lambda con, user, company, perm: perm != "governance.manage" and orig(con, user, company, perm)
        try:
            self.assertFalse(FO.get(self.con, self.user, self.c)["can_manage"])
            with self.assertRaises(AC.Denied):
                self.save([F("A", 100)], "proposed")
            with self.assertRaises(AC.Denied):
                self.convert()
        finally:
            AC.can = orig


class Conversion(FounderCase):
    def test_14_conversion_into_shareholding(self):
        p = self.save([{**F("Asha", 60, "ceo"), "shareholder_id": FO._prefill(self.con, self.cid)[0]["shareholder_id"]},
                       F("Ravi", 30, "cto"), F("Meera Iyer", 10, "coo", email="meera@example.com")], "proposed")["plan"]
        self.assertTrue(FO.get(self.con, self.user, self.c)["conversion"]["available"])
        pv = FO.preview(self.con, self.user, self.c, {"allotment_date": INC, "face_value": 10, "total_shares": 10000})
        self.assertEqual([(r["full_name"], r["shares"], r["resulting_percentage"]) for r in pv["rows"]],
                         [("Asha", 6000, 60.0), ("Ravi", 3000, 30.0), ("Meera Iyer", 1000, 10.0)])
        self.assertEqual(pv["nominal_capital"], 100000)
        self.assertEqual(SH.cap_table(self.con, self.cid)["rows"], [])          # a preview changes nothing
        # review and correction: the user moves one share; totals must still match
        with self.assertRaises(S.ValidationError) as e:
            self.convert(shares={p["founders"][0]["id"]: 6001})
        self.assertIn("shares", e.exception.errors)
        pv = FO.preview(self.con, self.user, self.c, {"allotment_date": INC, "face_value": 10, "total_shares": 10000, "shares": {p["founders"][0]["id"]: 6001}})
        self.assertIn("10,001", pv["shares_error"])                           # the preview reports it beside the table
        with self.assertRaises(S.ValidationError) as e:                         # explicit confirmation is required
            FO.convert(self.con, KB, self.user, self.c, {"allotment_date": INC, "face_value": 10, "total_shares": 10000})
        self.assertIn("confirm", e.exception.errors)
        holders_before = D.rows(self.con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ?", (self.cid,))
        r = self.convert(shares={p["founders"][0]["id"]: 5999, p["founders"][2]["id"]: 1001})
        self.assertEqual(r["transaction"]["ref"], "SH-001")
        t = D.row(self.con, "SELECT * FROM share_transactions WHERE id = ?", (r["transaction"]["id"],))
        self.assertEqual((t["transaction_type"], t["status"], t["transaction_date"], t["face_value"]), ("initial_allotment", "effective", INC, 10))
        ct = {x["name"]: (x["shares"], x["percentage"]) for x in SH.cap_table(self.con, self.cid)["rows"]}
        self.assertEqual(ct, {"Asha": (5999, 59.99), "Ravi": (3000, 30.0), "Meera Iyer": (1001, 10.01)})
        holders = D.rows(self.con, "SELECT id, shareholder_name, holder_category, email FROM company_shareholders WHERE company_id = ?", (self.cid,))
        self.assertEqual(len(holders), len(holders_before) + 1)                 # Asha and Ravi reused, only Meera created
        meera = next(h for h in holders if h["shareholder_name"] == "Meera Iyer")
        self.assertEqual((meera["holder_category"], meera["email"]), ("founder", "meera@example.com"))
        # the proposal is preserved, marked converted and linked
        p2 = self.plan()
        self.assertEqual((p2["status"], p2["transaction"]["ref"]), ("converted", "SH-001"))
        self.assertEqual([f["ownership_percentage"] for f in p2["founders"]], [60.0, 30.0, 10.0])
        self.assertTrue(all(f["shareholder_id"] for f in p2["founders"]))
        self.assertEqual(p2["conversion"]["total_shares"], 10000)
        self.assertEqual(SH.snapshots(self.con, self.cid)[0]["type"], "initial")  # the ledger's own effect: snapshot, event
        with self.assertRaises(S.ValidationError):                              # a record now: no edits, no second conversion
            self.save([F("Asha", 100)], "proposed")
        with self.assertRaises(S.ValidationError):
            self.convert()
        self.assertFalse(FO.get(self.con, self.user, self.c)["conversion"]["available"])

    def test_conversion_preconditions(self):
        self.save([F("Asha", 50), F("Ravi", 50)], "draft")
        st = FO.get(self.con, self.user, self.c)["conversion"]
        self.assertFalse(st["available"])
        self.assertIn("Save your proposed founder ownership first.", st["reasons"])
        self.save([F("Asha", 50), F("Ravi", 50)], "proposed")
        # not incorporated yet
        self.con.execute("UPDATE companies SET incorporation_date = NULL WHERE id = ?", (self.cid,))
        c = self.co(self.cid)
        st = FO.get(self.con, self.user, c)["conversion"]
        self.assertFalse(st["available"])
        self.assertTrue(any("isn't incorporated" in x for x in st["reasons"]))
        with self.assertRaises(S.ValidationError):
            FO.convert(self.con, KB, self.user, c, {"allotment_date": INC, "face_value": 10, "total_shares": 100, "confirm": True})
        self.con.execute("UPDATE companies SET incorporation_date = ? WHERE id = ?", (INC, self.cid))
        # dates, face value and authorised capital (1,500,000 in the fixture)
        for bad, key in (({"date": days(-400)}, "allotment_date"), ({"date": days(5)}, "allotment_date"), ({"face": 0}, "face_value"),
                         ({"total": 0}, "total_shares"), ({"total": 1}, "total_shares"), ({"total": 200000, "face": 10}, "authorised_capital")):
            with self.assertRaises(S.ValidationError, msg=key) as e:
                self.convert(**{"total": bad.get("total", 10000), "face": bad.get("face", 10), "date": bad.get("date", INC)})
            self.assertIn(key, e.exception.errors)
        self.assertEqual(SH.cap_table(self.con, self.cid)["rows"], [])
        self.assertIsNone(D.row(self.con, "SELECT 1 FROM founder_ownership_plans WHERE status = 'converted'"))
        # share counts already in the profile: the existing opening-shareholding path is the right one
        self.con.execute("UPDATE company_shareholders SET number_of_shares = 500 WHERE company_id = ?", (self.cid,))
        st = FO.get(self.con, self.user, self.c)["conversion"]
        self.assertTrue(any("already lists share counts" in x for x in st["reasons"]))

    def test_conversion_refused_when_ledger_already_started(self):
        self.save([F("Asha", 50), F("Ravi", 50)], "proposed")
        sh = FO._prefill(self.con, self.cid)
        SH.record(self.con, KB, self.user, self.c, {"transaction_type": "initial_allotment", "transaction_date": INC, "face_value": 10,
                                                    "parties": [{"shareholder_id": sh[0]["shareholder_id"], "role": "holder", "quantity": 100}]})
        st = FO.get(self.con, self.user, self.c)["conversion"]
        self.assertTrue(any("already been recorded" in x for x in st["reasons"]))
        with self.assertRaises(S.ValidationError):
            self.convert()

    def test_split_largest_remainder(self):
        self.assertEqual(FO._split(100, [3334, 3333, 3333]), [34, 33, 33])
        self.assertEqual(FO._split(7, [5000, 5000]), [4, 3])
        self.assertEqual(sum(FO._split(999_999, [4000, 3000, 2000, 1000])), 999_999)


class NoLedgerEffect(FounderCase):
    def test_15_proposed_ownership_never_changes_the_cap_table(self):
        before = self.ledger_state()
        a = D.row(self.con, "SELECT id FROM applicability_assessments WHERE company_id = ? ORDER BY rowid DESC LIMIT 1", (self.cid,))
        self.save([F("Asha", 10), F("Ravi", 20), F("Zed", 30)], "draft")
        self.save([F("Asha", 90), F("Ravi", 5), F("Zed", 5)], "proposed")
        self.save([F("Asha", 70), F("Ravi", 30)], "proposed")
        FO.preview(self.con, self.user, self.c, {"allotment_date": INC, "face_value": 10, "total_shares": 1000})
        self.assertEqual(self.ledger_state(), before)                           # holders, ledger, snapshots, classes, cap table
        self.assertEqual(D.row(self.con, "SELECT id FROM applicability_assessments WHERE company_id = ? ORDER BY rowid DESC LIMIT 1", (self.cid,)), a)
        self.assertIsNone(D.row(self.con, "SELECT 1 FROM corporate_events WHERE company_id = ? AND event_type LIKE '%share%'", (self.cid,)))
        self.assertFalse(SH.dashboard(self.con, KB, self.user, self.c)["started"])


class FounderAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("founders@example.com")
        s, b = cls.a.post("/api/companies", {"company_name": "Nexora Technologies Private Limited", "company_type": "PRIVATE_LIMITED",
                                             "incorporation_date": days(-20), "authorised_share_capital": 1_000_000})
        assert s == 201, (s, b)
        cls.B = f"/api/companies/{b['company']['id']}"
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("founders-out@example.com")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_api_flow(self):
        s, g = self.a.get(self.B + "/founder-ownership")
        self.assertEqual((s, g["plan"], g["can_manage"], g["company"]["incorporated"]), (200, None, True, True))
        s, b = self.a.put(self.B + "/founder-ownership", {"status": "proposed", "founders": [F("Harsh Giri", 50, "ceo"), F("Founder B", 30, "cto")]})
        self.assertEqual(s, 422)
        self.assertIn("total", b["fields"])
        s, g = self.a.put(self.B + "/founder-ownership", {"status": "proposed", "template": "three",
                                                          "founders": [F("Harsh Giri", 50, "ceo"), F("Founder B", 30, "cto"), F("Founder C", 20, "coo")]})
        self.assertEqual((s, g["plan"]["status"], g["conversion"]["available"]), (200, "proposed", True))
        s, pv = self.a.post(self.B + "/founder-ownership/conversion-preview", {"allotment_date": days(-20), "face_value": 10, "total_shares": 10000})
        self.assertEqual((s, [r["shares"] for r in pv["rows"]]), (200, [5000, 3000, 2000]))
        s, ct = self.a.get(self.B + "/cap-table")
        self.assertEqual(ct["rows"], [])
        for m, p, body in (("GET", "/founder-ownership", None), ("PUT", "/founder-ownership", {"founders": [F("X", 1)]}),
                           ("POST", "/founder-ownership/conversion-preview", {}), ("POST", "/founder-ownership/convert", {})):
            self.assertEqual(self.out.req(m, self.B + p, body)[0], 404, p)      # another organisation: not found
        s, r = self.a.post(self.B + "/founder-ownership/convert", {"allotment_date": days(-20), "face_value": 10, "total_shares": 10000, "confirm": True,
                                                                   "request_id": "x"})
        self.assertEqual((s, r["transaction"]["ref"]), (201, "SH-001"))
        s, ct = self.a.get(self.B + "/cap-table")
        self.assertEqual(sorted((x["name"], x["shares"]) for x in ct["rows"]), [("Founder B", 3000), ("Founder C", 2000), ("Harsh Giri", 5000)])
        s, g = self.a.get(self.B + "/founder-ownership")
        self.assertEqual((g["plan"]["status"], g["plan"]["transaction"]["ref"]), ("converted", "SH-001"))


if __name__ == "__main__":
    unittest.main()
