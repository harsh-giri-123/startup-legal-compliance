"""Guided shareholding setup (server/share_setup.py): the allocation calculator, setup through the existing ledger,
proposed structures kept apart from ownership, Excel cap table reading and the dry-run transaction preview."""
from __future__ import annotations

import datetime as dt
import io
import zipfile

import unittest

from helpers4 import KB, D, DBCase, LiveServer, S, SH, UploadClient, days
from helpers import db_user  # noqa: E402  (helpers4 puts the fixtures on the path)

from server import access as AC
from server import evidence as EV
from server import share_setup as SS

INC = days(-200)


def rows(*pcts, names=None):
    names = names or ["Asha", "Ravi", "Meera", "Kabir", "Investor Fund LLP"]
    return [{"key": str(i), "name": names[i], "percent": p} for i, p in enumerate(pcts)]


class SetupCase(DBCase):
    def setUp(self):
        super().setUp()
        self.cid = self.company(inc=INC, as_of=dt.date.today())
        self.c = self.co(self.cid)
        self.con.execute("UPDATE company_shareholders SET number_of_shares = NULL WHERE company_id = ?", (self.cid,))

    def calc(self, **data):
        return SS.calculate(self.con, self.c, {"mode": "percent", "total_shares": 10000, "face_value": 10, **data})

    def setup(self, **data):
        body = {"stage": "new", "mode": "percent", "total_shares": 10000, "face_value": 10, "confirm": True, "rows": rows(50, 50), **data}
        return SS.setup(self.con, KB, self.user, self.c, body)

    def own(self, cid=None):
        return {r["name"]: r["shares"] for r in SH.cap_table(self.con, cid or self.cid)["rows"]}

    def count(self, table, cid=None):
        return D.row(self.con, f"SELECT COUNT(*) AS n FROM {table} WHERE company_id = ?", (cid or self.cid,))["n"]


class Calculator(SetupCase):
    def test_templates(self):
        for t in SS.TEMPLATES:
            if not t["split"]:
                continue
            r = self.calc(rows=rows(*t["split"]))
            self.assertTrue(r["ok"], (t["id"], r["errors"]))
            self.assertEqual([x["shares"] for x in r["rows"]], [p * 100 for p in t["split"]])
            self.assertEqual((r["total_shares"], r["total_percent"], r["nominal_capital"]), (10000, 100.0, 100000))
            self.assertFalse(r["adjustments"])

    def test_percent_to_shares_and_back(self):
        r = self.calc(rows=rows(40, 30, 30))
        self.assertEqual([x["shares"] for x in r["rows"]], [4000, 3000, 3000])
        back = SS.calculate(self.con, self.c, {"mode": "shares", "face_value": 10, "rows": [{"key": x["key"], "name": x["name"], "shares": x["shares"]} for x in r["rows"]]})
        self.assertEqual([x["percent"] for x in back["rows"]], [40.0, 30.0, 30.0])
        self.assertEqual(back["total_shares"], 10000)

    def test_share_mode_percentages(self):
        r = SS.calculate(self.con, self.c, {"mode": "shares", "face_value": 10, "rows": [{"name": "A", "shares": 1}, {"name": "B", "shares": 2}]})
        self.assertEqual([x["percent"] for x in r["rows"]], [33.33, 66.67])
        self.assertEqual([x["percent_exact"] for x in r["rows"]], ["33.3333", "66.6667"])
        self.assertFalse(r["needs_confirmation"])

    def test_rounding_is_explained_never_silent(self):
        r = self.calc(total_shares=1000, rows=rows(33.33, 33.33, 33.34))
        self.assertEqual([x["shares"] for x in r["rows"]], [333, 333, 334])          # largest remainder: 333.4 gets the spare share
        self.assertEqual(sum(x["shares"] for x in r["rows"]), 1000)
        self.assertTrue(r["needs_confirmation"])
        self.assertEqual(len(r["adjustments"]), 3)
        self.assertIn("333.3 shares", r["adjustments"][0]["explain"])
        self.assertEqual(r["suggested_total"], 10000)                                 # a total that makes every percentage exact
        exact = self.calc(total_shares=10000, rows=rows(33.33, 33.33, 33.34))
        self.assertFalse(exact["needs_confirmation"])

    def test_validation(self):
        over = self.calc(rows=rows(60, 50))
        self.assertIn("total_percent", over["errors"])
        under = self.calc(rows=rows(50, 30))
        self.assertIn("total_percent", under["errors"])
        self.assertEqual(under["unallocated_percent"], "20")
        tiny = self.calc(total_shares=100, rows=rows(99.5, 0.5))
        self.assertIn("rows[1].percent", tiny["errors"])                              # less than one share
        dup = self.calc(rows=rows(50, 50, names=["Asha", "asha "]))
        self.assertIn("rows", dup["errors"])
        bad = self.calc(rows=[{"name": "", "percent": "abc"}])
        self.assertIn("rows[0].name", bad["errors"])
        self.assertIn("rows[0].percent", bad["errors"])
        cheap = SS.calculate(self.con, self.c, {"mode": "shares", "face_value": 10, "rows": [{"name": "A", "shares": 100, "investment": 500}]})
        self.assertIn("rows[0].investment", cheap["errors"])                          # below face value
        big = self.calc(total_shares=1_000_000, rows=rows(100))
        self.assertTrue(big["warnings"])                                              # ₹1 crore issued > authorised capital

    def test_add_and_remove_rows(self):
        three = self.calc(rows=rows(40, 30, 30))
        two = self.calc(rows=[r for r in rows(40, 30, 30) if r["key"] != "2"])
        self.assertTrue(three["ok"])
        self.assertIn("total_percent", two["errors"])
        self.assertEqual(two["unallocated_percent"], "30")


class Commit(SetupCase):
    def test_newly_incorporated_creates_one_initial_allotment(self):
        before = self.count("company_shareholders")
        r = self.setup(rows=rows(60, 40), request_id="req-1")
        t = D.row(self.con, "SELECT * FROM share_transactions WHERE id = ?", (r["id"],))
        self.assertEqual((t["transaction_type"], t["status"], t["transaction_date"], t["face_value"]), ("initial_allotment", "effective", INC, 10))
        self.assertEqual(self.own(), {"Asha": 6000, "Ravi": 4000})
        self.assertEqual(self.count("company_shareholders"), before)                  # Asha and Ravi reused, not duplicated
        again = self.setup(rows=rows(60, 40), request_id="req-1")                     # same form twice: one transaction
        self.assertTrue(again["repeated_request"])
        self.assertEqual(self.count("share_transactions"), 1)
        with self.assertRaises(S.ValidationError):                                    # a second starting shareholding is refused
            self.setup(rows=rows(50, 50), request_id="req-2")
        self.assertEqual(self.own(), {"Asha": 6000, "Ravi": 4000})

    def test_new_names_become_shareholders(self):
        self.setup(rows=rows(40, 30, 20, 10), request_id="r")
        self.assertEqual(self.own(), {"Asha": 4000, "Ravi": 3000, "Meera": 2000, "Kabir": 1000})

    def test_rounding_needs_confirmation(self):
        with self.assertRaises(S.ValidationError) as cm:
            self.setup(total_shares=1000, rows=rows(33.33, 33.33, 33.34))
        self.assertIn("confirm_rounding", cm.exception.errors)
        self.assertEqual(self.count("share_transactions"), 0)
        self.setup(total_shares=1000, rows=rows(33.33, 33.33, 33.34), confirm_rounding=True)
        self.assertEqual(self.own(), {"Asha": 333, "Ravi": 333, "Meera": 334})

    def test_refusals(self):
        for bad in ({"confirm": False}, {"rows": rows(50, 30)}, {"stage": "planning"}):
            with self.assertRaises(S.ValidationError):
                self.setup(**bad)
        self.assertEqual(self.count("share_transactions"), 0)
        self.con.execute("UPDATE companies SET incorporation_date = NULL WHERE id = ?", (self.cid,))
        with self.assertRaises(S.ValidationError) as cm:
            SS.setup(self.con, KB, self.user, self.co(self.cid), {"stage": "new", "confirm": True, "rows": rows(100)})
        self.assertIn("transaction_date", cm.exception.errors)

    def test_existing_company_migration_uses_opening_balance(self):
        self.con.execute("UPDATE company_shareholders SET number_of_shares = 7000 WHERE company_id = ? AND shareholder_name = 'Asha'", (self.cid,))
        self.con.execute("UPDATE company_shareholders SET number_of_shares = 3000 WHERE company_id = ? AND shareholder_name = 'Ravi'", (self.cid,))
        ctx = SS.context(self.con, self.user, self.c)
        self.assertTrue(ctx["profile_holdings"])
        with self.assertRaises(S.ValidationError):                                    # never an initial allotment on top of existing holdings
            self.setup(rows=rows(70, 30))
        r = SS.setup(self.con, KB, self.user, self.c, {"stage": "existing", "mode": "shares", "face_value": 10, "confirm": True,
                                                         "transaction_date": days(-30),
                                                         "rows": [{"name": "Asha", "shares": 7000}, {"name": "Ravi", "shares": 2500}, {"name": "Angel One", "shares": 500}]})
        self.assertEqual(r["type"], "opening_balance")
        self.assertEqual(self.own(), {"Asha": 7000, "Ravi": 2500, "Angel One": 500})
        self.assertEqual(self.count("share_transactions"), 1)

    def test_history_preserved(self):
        self.setup(rows=rows(50, 50))
        inv = SH.add_holder(self.con, self.user, self.c, {"shareholder_name": "Investor"})
        SH.record(self.con, KB, self.user, self.c, {"transaction_type": "allotment", "transaction_date": days(-5), "status": "effective",
                                                    "issue_method": "private_placement", "parties": [{"shareholder_id": inv, "role": "allottee", "quantity": 2000}]})
        before = D.rows(self.con, "SELECT * FROM share_transactions WHERE company_id = ? ORDER BY ref_no", (self.cid,))
        with self.assertRaises(S.ValidationError):
            self.setup(rows=rows(100), request_id="later")
        self.assertEqual(D.rows(self.con, "SELECT * FROM share_transactions WHERE company_id = ? ORDER BY ref_no", (self.cid,)), before)
        self.assertEqual(SH.cap_table(self.con, self.cid, as_of=days(-10))["total_shares"], 10000)   # earlier ownership still reconstructs

    def test_permissions_and_isolation(self):
        ro = db_user(self.con, "ro@example.com", "Reader")
        self.con.execute("INSERT INTO organisation_members(id, organisation_id, user_id, access_role, company_scope, status, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), self.org, ro["id"], "viewer", "all", "active", D.now(), D.now()))
        with self.assertRaises(AC.Denied):
            SS.setup(self.con, KB, ro, self.c, {"stage": "new", "confirm": True, "rows": rows(100)})
        with self.assertRaises(AC.Denied):
            SS.save_plan(self.con, ro, self.c, {"rows": rows(100)})
        p = SS.save_plan(self.con, self.user, self.c, {"rows": rows(100)})
        other = self.co(self.company(inc=INC, name="Other Co Private Limited", as_of=dt.date.today()))
        from server.store import NotFound
        with self.assertRaises(NotFound):
            SS.discard_plan(self.con, self.user, other, p["id"])
        self.assertEqual(SS.plans(self.con, other), [])


class Plans(SetupCase):
    def test_proposed_structure_never_affects_ownership(self):
        p = SS.save_plan(self.con, self.user, self.c, {"name": "Seed split", "rows": rows(40, 30, 20), "total_shares": 10000})
        self.assertEqual(p["status"], "proposed")
        self.assertEqual(p["unallocated_percent"], "10")                              # a proposal may leave ownership open
        self.assertEqual(self.count("share_transactions"), 0)
        self.assertEqual(SH.cap_table(self.con, self.cid)["rows"], [])
        self.assertFalse(SH.has_ledger(self.con, self.cid))
        self.assertEqual([x["name"] for x in SS.plans(self.con, self.c)], ["Seed split"])
        upd = SS.save_plan(self.con, self.user, self.c, {"name": "Seed split", "rows": rows(40, 30, 30)}, p["id"])
        self.assertEqual([r["shares"] for r in upd["rows"]], [4000, 3000, 3000])

    def test_conversion_after_incorporation(self):
        p = SS.save_plan(self.con, self.user, self.c, {"rows": rows(70, 30)})
        r = self.setup(rows=rows(70, 30), plan_id=p["id"])
        plan = D.row(self.con, "SELECT * FROM share_plans WHERE id = ?", (p["id"],))
        self.assertEqual((plan["status"], plan["converted_transaction_id"]), ("converted", r["id"]))
        self.assertEqual(SS.plans(self.con, self.c), [])
        with self.assertRaises(S.ValidationError):
            SS.save_plan(self.con, self.user, self.c, {"rows": rows(100)}, p["id"])

    def test_discard(self):
        p = SS.save_plan(self.con, self.user, self.c, {"rows": rows(100)})
        SS.discard_plan(self.con, self.user, self.c, p["id"])
        self.assertEqual(SS.plans(self.con, self.c), [])
        self.assertEqual([x["status"] for x in SS.plans(self.con, self.c, include_closed=True)], ["discarded"])


def xlsx(cells, shared=True):
    """A minimal .xlsx with one sheet. cells: {(row, col): value}."""
    strings, rows_xml = [], {}
    for (r, c), v in sorted(cells.items()):
        ref = "".join(chr(64 + c)) + str(r)
        if isinstance(v, str):
            strings.append(v)
            cell = f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
        else:
            cell = f'<c r="{ref}"><v>{v}</v></c>'
        rows_xml.setdefault(r, []).append(cell)
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             + "".join(f'<row r="{r}">{"".join(cs)}</row>' for r, cs in sorted(rows_xml.items())) + "</sheetData></worksheet>")
    sst = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Cap table" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    ct = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", sst)
    return buf.getvalue()


class ExcelReading(SetupCase):
    def store(self, data, name="captable.xlsx"):
        e = {}
        kind, nm = EV.validate_file(data, name, e)
        self.assertFalse(e, e)
        return EV.store(self.con, self.path, self.user["id"], self.c, data, kind, nm, "register_extract", None, title="Cap table", repo_category="shareholder")

    def test_reads_names_and_shares_with_cell_references(self):
        doc = self.store(xlsx({(1, 1): "Face value", (1, 2): 10, (3, 1): "Shareholder", (3, 2): "No. of shares", (3, 3): "Holding %",
                               (4, 1): "Asha", (4, 2): 6000, (4, 3): 60, (5, 1): "Acme Ventures Pvt Ltd", (5, 2): 3000, (5, 3): 30,
                               (6, 1): "Ravi", (6, 2): "about 1000", (6, 3): 10, (7, 1): "Total", (7, 2): 10000}))
        r = SS.read_table(self.con, self.path, self.user, self.c, doc)
        self.assertTrue(r["readable"])
        self.assertEqual([(x["name"], x["shares"]) for x in r["rows"]], [("Asha", 6000), ("Acme Ventures Pvt Ltd", 3000), ("Ravi", None)])
        self.assertEqual(r["rows"][0]["source"], {"name": "A4", "shares": "B4", "percent": "C4"})
        self.assertEqual(r["rows"][1]["type"], "company")
        self.assertEqual(r["rows"][0]["issues"], [])
        self.assertTrue(r["rows"][2]["issues"])                                       # uncertain: flagged, not guessed
        self.assertEqual(r["face_value"], {"value": 10.0, "cell": "B1"})
        self.assertIn("B7", r["total_mismatch"])
        self.assertEqual(self.count("share_transactions"), 0)                         # reading never records anything

    def test_unreadable_files_are_not_pretended(self):
        pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
        r = SS.read_table(self.con, self.path, self.user, self.c, self.store(pdf, "moa.pdf"))
        self.assertFalse(r["readable"])
        self.assertEqual(r["rows"], [])
        self.assertIn("can't be read automatically", r["message"])
        r = SS.read_table(self.con, self.path, self.user, self.c, self.store(xlsx({(1, 1): "Notes", (2, 1): "nothing here"})))
        self.assertFalse(r["readable"])


class Preview(SetupCase):
    def test_preview_writes_nothing(self):
        self.setup(rows=rows(50, 50))
        n_tx, n_sh = self.count("share_transactions"), self.count("company_shareholders")
        audit = D.row(self.con, "SELECT COUNT(*) AS n FROM audit_log")["n"]
        p = SS.preview(self.con, KB, self.user, self.c, {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "private_placement",
                                                         "parties": [{"new_holder": {"shareholder_name": "New Angel"}, "role": "allottee", "quantity": 2500}]})
        after = {r["name"]: (r["shares_before"], r["shares_after"]) for r in p["rows"]}
        self.assertEqual(after["New Angel"], (0, 2500))
        self.assertEqual(after["Asha"], (5000, 5000))
        self.assertEqual((p["total_before"], p["total_after"]), (10000, 12500))
        self.assertEqual((self.count("share_transactions"), self.count("company_shareholders")), (n_tx, n_sh))
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) AS n FROM audit_log")["n"], audit)

    def test_preview_reports_problems(self):
        self.setup(rows=rows(50, 50))
        ids = {r["name"]: r["id"] for r in SH.cap_table(self.con, self.cid)["rows"]}
        with self.assertRaises(S.ValidationError):                                    # contextual validation before recording
            SS.preview(self.con, KB, self.user, self.c, {"transaction_type": "transfer", "transaction_date": days(-1),
                                                         "parties": [{"shareholder_id": ids["Asha"], "role": "transferor", "quantity": 9000},
                                                                     {"shareholder_id": ids["Ravi"], "role": "transferee", "quantity": 9000}]})
        with self.assertRaises(S.ValidationError):
            SS.preview(self.con, KB, self.user, self.c, {"transaction_type": "buyback"})


class SetupAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("setup@example.com")
        s, c = cls.a.post("/api/companies", {"company_name": "Setup Co Private Limited", "company_type": "PRIVATE_LIMITED", "incorporation_date": days(-20)})
        cls.B = f"/api/companies/{c['company']['id']}"
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("setup-out@example.com")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_flow(self):
        s, ctx = self.a.get(self.B + "/shareholders/setup")
        self.assertEqual(s, 200)
        self.assertFalse(ctx["started"])
        self.assertTrue(ctx["can_manage"])
        self.assertEqual([t["id"] for t in ctx["templates"]], ["solo", "two", "three", "four", "investor", "custom"])
        body = {"mode": "percent", "total_shares": 10000, "face_value": 10, "rows": rows(50, 50)}
        s, calc = self.a.post(self.B + "/shareholders/setup/calculate", body)
        self.assertEqual((s, [r["shares"] for r in calc["rows"]]), (200, [5000, 5000]))
        s, plan = self.a.post(self.B + "/shareholders/plans", {**body, "name": "Draft"})
        self.assertIn(s, (200, 201), plan)
        self.assertEqual(plan["status"], "proposed")
        s, ct = self.a.get(self.B + "/cap-table")
        self.assertEqual(ct["rows"], [])
        s, r = self.a.post(self.B + "/shareholders/setup", {**body, "stage": "new", "confirm": True, "plan_id": plan["id"], "request_id": "x1"})
        self.assertIn(s, (200, 201), r)
        s, ct = self.a.get(self.B + "/cap-table")
        self.assertEqual(sorted(r["shares"] for r in ct["rows"]), [5000, 5000])
        self.assertEqual(sum(r["nominal"] for r in ct["rows"]), 100000)
        s, ctx = self.a.get(self.B + "/shareholders/setup")
        self.assertTrue(ctx["started"])
        ids = [r["id"] for r in ct["rows"]]
        s, pv = self.a.post(self.B + "/share-transactions/preview", {"transaction_type": "transfer", "transaction_date": days(-1),
                            "parties": [{"shareholder_id": ids[0], "role": "transferor", "quantity": 1000}, {"shareholder_id": ids[1], "role": "transferee", "quantity": 1000}]})
        self.assertEqual(s, 200, pv)
        self.assertEqual(sorted(r["shares_after"] for r in pv["rows"]), [4000, 6000])
        s, ct2 = self.a.get(self.B + "/cap-table")
        self.assertEqual(ct2["rows"], ct["rows"])
        for m, p in (("GET", "/shareholders/setup"), ("POST", "/shareholders/setup/calculate"), ("GET", "/shareholders/plans"), ("POST", "/share-transactions/preview")):
            self.assertEqual(self.out.req(m, self.B + p, body if m == "POST" else None, raw=True)[0], 404, p)
