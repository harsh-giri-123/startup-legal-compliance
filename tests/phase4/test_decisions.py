"""Guided resolutions, company decisions and meeting sources (docs/phase4/11_decisions_resolutions.md)."""
from __future__ import annotations

import unittest

from helpers4 import KB, MT, D, GovCase, LiveServer, PDF, S, ST, UploadClient, days
from helpers import db_user  # noqa: E402  (helpers4 puts the fixtures on the path)

from server import access as AC
from server import decisions as DEC
from server import evidence as EV
from server import resolution_templates as RT


class Base(GovCase):
    def setUp(self):
        super().setUp()
        self.dirs = {d["full_name"]: d["id"] for d in D.rows(self.con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (self.cid,))}

    def draft(self, tid, **kw):
        return RT.draft(self.con, self.c, {"template_id": tid, **kw})

    def create_res(self, tid, rtype=None, meeting_id=None, **values):
        d = self.draft(tid, resolution_type=rtype, meeting_id=meeting_id, values=values)
        self.assertTrue(d["ok"], d["errors"])
        return MT.create_resolution(self.con, KB, self.user, self.c, {"template_id": tid, "subject": d["subject"], "resolution_type": d["resolution_type"],
                                                                     "meeting_id": d["meeting_id"], "title": d["title"], "content": d["content"]})

    def viewer(self):
        ro = db_user(self.con, "ro@example.com", "Reader")
        self.con.execute("INSERT INTO organisation_members(id, organisation_id, user_id, access_role, company_scope, status, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (D.new_id(), self.org, ro["id"], "viewer", "all", "active", D.now(), D.now()))
        return ro


class Templates(Base):
    def test_catalogue(self):
        cat = RT.catalogue(self.con, self.c)
        self.assertEqual(set(cat["kinds"]), {"board", "shareholder", "circular", "general", "custom"})
        self.assertEqual({t["category"] for t in cat["templates"]}, {"management", "finance", "shareholding", "governance", "operations", "general"})
        for t in cat["templates"]:
            self.assertEqual(t["review_status"], "not_reviewed")
            self.assertTrue(set(t["types"]) <= set(MT.GR.RESOLUTION_SUBJECTS[RT.BY_ID[t["id"]]["subject"]]["types"]) or t["id"] == "custom" or t["decision_only"], t["id"])
        self.assertIn("not been reviewed", cat["review_note"])
        self.assertEqual([d["name"] for d in cat["context"]["directors"]], ["Asha", "Ravi"])

    def test_director_appointment_prefills_from_records(self):
        d = self.draft("director_appointment", values={"person_id": self.dirs["Asha"]})
        self.assertTrue(d["ok"], d["errors"])
        self.assertIn("Asha (DIN: 99100001)", d["content"])
        self.assertIn("Additional Director", d["content"])                 # default
        self.assertEqual(d["placeholders"], [])                             # appointment date came from the record
        self.assertEqual(d["identification"]["company"], self.c["company_name"])
        self.assertIn("meeting not yet linked", d["identification"]["meeting"])
        new = self.draft("director_appointment", values={"person": "Kiran Rao"})
        self.assertIn("[Their DIN]", new["content"])
        self.assertEqual({p["key"] for p in new["placeholders"]}, {"din", "effective_date"})
        self.assertFalse(next(c for c in new["checks"] if c["key"] == "person_din")["ok"])

    def test_types_and_meetings(self):
        self.assertIn("resolution_type", self.draft("bank_account", resolution_type="special")["errors"])
        sp = self.draft("increase_authorised_capital", resolution_type="special", values={"new_capital": "2500000"})
        self.assertIn("by way of special resolution", sp["content"])
        self.assertIn("₹25,00,000", sp["content"])
        self.assertEqual([RT._money(x) for x in (10, 1500, 150000, 12345678.5)], ["₹10", "₹1,500", "₹1,50,000", "₹1,23,45,678.50"])
        mid = self.held_board_meeting()
        d = self.draft("bank_account", meeting_id=mid, values={"bank": "HDFC Bank", "signatories_ids": [self.dirs["Asha"], self.dirs["Ravi"]]})
        self.assertIn("Board of Directors held on", d["identification"]["meeting"])
        self.assertIn("signed singly by Asha, Ravi", d["content"])
        self.assertIn("meeting_id", self.draft("bank_account", meeting_id="0" * 32)["errors"])

    def test_custom_resolution_chooses_its_subject(self):
        d = self.draft("custom", resolution_type="special", subject="change_name", values={"title": "Change of name", "text": "RESOLVED THAT the name be changed."})
        self.assertTrue(d["ok"], d["errors"])
        self.assertEqual(d["subject"], "change_name")
        self.assertEqual(self.draft("custom", resolution_type="special", values={"title": "X", "text": "Y"})["subject"], "other_special")
        self.assertEqual(self.draft("custom", resolution_type="board", values={"title": "X", "text": "Y"})["subject"], "general")
        bad = self.draft("custom", resolution_type="board", subject="change_name", values={"title": "X", "text": "Y"})
        self.assertFalse(bad["ok"])
        self.assertIn("subject", bad["errors"])
        self.assertIn("change_name", RT.catalogue(self.con, self.c)["subjects"])

    def test_company_record_prefills_fields(self):
        f = {x["key"]: x for x in next(t for t in RT.catalogue(self.con, self.c)["templates"] if t["id"] == "increase_authorised_capital")["fields"]}
        if self.c.get("authorised_share_capital"):
            self.assertEqual(f["current_capital"]["prefilled"], "the company record")
        self.assertNotIn("prefilled", f["new_capital"])

    def test_decision_only_and_unknown(self):
        for t in ("general_decision", "nope"):
            with self.assertRaises(S.ValidationError):
                self.draft(t)


class Resolutions(Base):
    def test_board_resolution_from_template_with_edits(self):
        mid = self.held_board_meeting()
        rid = self.create_res("bank_account", meeting_id=mid, bank="ICICI Bank", signatories="Asha")
        r = D.row(self.con, "SELECT * FROM resolutions WHERE id = ?", (rid,))
        self.assertEqual((r["template_id"], r["template_version"], r["subject"], r["status"]), ("bank_account", RT.VERSION, "bank_account", "draft"))
        det = MT.update_resolution(self.con, KB, self.user, self.c, rid, {"content": r["content"] + "\n\nEdited by hand."})
        self.assertIn("Edited by hand.", det["resolution"]["content"])
        self.assertEqual(det["people"]["edited"]["by"], self.user["name"])
        self.assertEqual(det["template"]["review_status"], "not_reviewed")

    def test_shareholder_and_circular(self):
        egm = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "egm", "title": "EGM", "meeting_date": days(10)})
        rid = self.create_res("increase_authorised_capital", "ordinary", egm, new_capital="3000000")
        self.assertEqual(D.row(self.con, "SELECT resolution_type FROM resolutions WHERE id = ?", (rid,))["resolution_type"], "ordinary")
        with self.assertRaises(S.ValidationError):     # a board resolution can't sit on a general meeting (existing rule)
            self.create_res("bank_account", "board", egm, bank="X", signatories="Asha")
        cid = self.create_res("bank_account", "circular", None, bank="Axis Bank", signatories="Ravi")
        self.assertIn("Resolution by circulation", self.draft("bank_account", resolution_type="circular")["identification"]["meeting"])
        self.assertEqual(MT.resolution_detail(self.con, KB, self.user, self.c, cid)["resolution"]["type"], "circular")

    def test_lifecycle_stages_and_filing_separate(self):
        mid = self.held_board_meeting()
        rid = self.create_res("custom", "board", mid, title="Adopt a travel policy", text="RESOLVED THAT the travel policy be adopted.")
        stage = lambda: MT.resolution_detail(self.con, KB, self.user, self.c, rid)
        self.assertEqual(stage()["resolution"]["stage_label"], "Draft")
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "review", {})
        d = stage()
        self.assertEqual((d["resolution"]["status"], d["resolution"]["stage_label"]), ("draft", "Awaiting review"))
        self.assertTrue(d["people"]["review_requested"]["by"])
        with self.assertRaises(S.ValidationError):
            MT.resolution_action(self.con, KB, self.user, self.c, rid, "review", {})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "submit", {})
        self.assertEqual(stage()["resolution"]["stage_label"], "Ready for approval")
        meeting_date = D.row(self.con, "SELECT meeting_date FROM meetings WHERE id = ?", (mid,))["meeting_date"]
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": meeting_date})
        d = stage()
        self.assertEqual(d["resolution"]["stage_label"], "Approved")
        steps = {s["key"]: s["state"] for s in d["process"]["steps"]}
        self.assertEqual((steps["approval"], steps["execution"], steps["complete"]), ("done", "current", "todo"))
        self.assertEqual(steps["filing"], "none")                    # general business: the compliance engine created no filing task
        self.assertTrue(d["people"]["approval_recorded"]["by"])
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "execute", {})
        self.assertEqual(stage()["resolution"]["stage_label"], "Completed")

    def test_filing_task_not_marked_done_by_approval(self):
        egm = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "egm", "title": "EGM", "meeting_date": days(-1)})
        det = MT.detail(self.con, KB, self.user, self.c, egm)
        MT.attendance(self.con, KB, self.user, self.c, egm, {"attendees": [{"id": a["id"], "status": "present", "mode": "physical"} for a in det["attendees"]]})
        MT.set_status(self.con, KB, self.user, self.c, egm, "held", {})
        rid = self.create_res("increase_authorised_capital", "special", egm, new_capital="3000000")
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-1)})
        d = MT.resolution_detail(self.con, KB, self.user, self.c, rid)
        steps = {s["key"]: s["state"] for s in d["process"]["steps"]}
        if d["tasks"]:
            self.assertEqual(steps["filing"], "current")             # open filing tasks keep the process open
            self.assertTrue(all(t["status"] != "completed" for t in d["tasks"]))
        self.assertNotEqual(steps["complete"], "done")

    def test_multiple_resolutions_one_meeting_and_existing_data(self):
        mid = self.held_board_meeting()
        old = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "general", "title": "Old style", "meeting_id": mid})
        a = self.create_res("bank_account", "board", mid, bank="A", signatories="Asha")
        b = self.create_res("custom", "board", mid, title="Second", text="RESOLVED THAT x.")
        det = MT.detail(self.con, KB, self.user, self.c, mid)
        self.assertEqual({r["id"] for r in det["resolutions"]}, {old, a, b})
        o = MT.resolution_detail(self.con, KB, self.user, self.c, old)
        self.assertIsNone(o["template"]); self.assertIsNone(o["decision"]); self.assertEqual(o["resolution"]["stage_label"], "Draft")

    def test_permissions_and_isolation(self):
        ro = self.viewer()
        with self.assertRaises(AC.Denied):
            MT.create_resolution(self.con, KB, ro, self.c, {"resolution_type": "board", "subject": "general", "title": "x"})
        with self.assertRaises(AC.Denied):
            DEC.create(self.con, ro, self.c, {"title": "x"})
        did = DEC.create(self.con, self.user, self.c, {"title": "Hire a CFO"})
        with self.assertRaises(AC.Denied):
            DEC.convert(self.con, KB, ro, self.c, did, {"resolution_type": "board"})
        with self.assertRaises(AC.Denied):
            MT.resolution_action(self.con, KB, ro, self.c, self.create_res("custom", "board", None, title="t", text="x"), "review", {})
        with self.assertRaises(AC.Denied):
            DEC.sources(self.con, ro, self.c)
        other = self.co(self.company(inc=days(-100), name="Other Co Private Limited"))
        with self.assertRaises(ST.NotFound):
            DEC.detail(self.con, self.user, other, did)
        with self.assertRaises(S.ValidationError):
            MT.create_resolution(self.con, KB, self.user, other, {"resolution_type": "board", "subject": "general", "title": "x", "decision_id": did})
        self.assertEqual(DEC.listing(self.con, other), [])


class Decisions(Base):
    def test_general_decision_is_not_approval(self):
        did = DEC.create(self.con, self.user, self.c, {"title": "Move to a bigger office", "description": "Agreed on a call", "status": "agreed",
                                                         "participants": ["Asha", "Ravi"], "date_discussed": days(-1)})
        d = DEC.detail(self.con, self.user, self.c, did)["decision"]
        self.assertEqual((d["ref"], d["status"], d["participants"]), ("DEC-001", "agreed", ["Asha", "Ravi"]))
        self.assertIn("not a formal approval", d["status_help"])
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) AS n FROM resolutions WHERE company_id = ?", (self.cid,))["n"], 0)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) AS n FROM corporate_events WHERE company_id = ? AND event_type LIKE 'resolution%'", (self.cid,))["n"], 0)
        with self.assertRaises(S.ValidationError):
            DEC.create(self.con, self.user, self.c, {"title": "x", "status": "converted"})
        with self.assertRaises(S.ValidationError):
            DEC.create(self.con, self.user, self.c, {"title": "x", "date_discussed": days(5)})

    def test_convert_to_one_or_more_resolutions(self):
        mid = self.held_board_meeting()
        did = DEC.create(self.con, self.user, self.c, {"title": "Open an HDFC account", "category": "finance", "template_id": "bank_account",
                                                         "meeting_id": mid, "status": "requires_approval"})
        d = self.draft("bank_account", meeting_id=mid, values={"bank": "HDFC Bank", "signatories": "Asha"})
        rid = DEC.convert(self.con, KB, self.user, self.c, did, {"template_id": "bank_account", "resolution_type": "board", "title": d["title"], "content": d["content"]})
        r = D.row(self.con, "SELECT * FROM resolutions WHERE id = ?", (rid,))
        self.assertEqual((r["decision_id"], r["meeting_id"], r["status"], r["subject"]), (did, mid, "draft", "bank_account"))
        det = DEC.detail(self.con, self.user, self.c, did)
        self.assertEqual(det["decision"]["status"], "converted")
        rid2 = DEC.convert(self.con, KB, self.user, self.c, did, {"resolution_type": "board", "title": "Signatory limits"})
        self.assertEqual({x["id"] for x in DEC.detail(self.con, self.user, self.c, did)["decision"]["resolutions"]}, {rid, rid2})
        self.assertEqual(MT.resolution_detail(self.con, KB, self.user, self.c, rid)["decision"]["ref"], "DEC-001")
        with self.assertRaises(S.ValidationError):                    # converted can't go back to "agreed"
            DEC.update(self.con, self.user, self.c, did, {"status": "agreed"})
        DEC.update(self.con, self.user, self.c, did, {"status": "completed"})
        dn = DEC.create(self.con, self.user, self.c, {"title": "Dropped", "status": "not_proceeding"})
        with self.assertRaises(S.ValidationError):
            DEC.convert(self.con, KB, self.user, self.c, dn, {"resolution_type": "board"})

    def test_documents_history_and_overview(self):
        did = DEC.create(self.con, self.user, self.c, {"title": "Adopt ESOP plan", "status": "under_discussion"})
        e = {}
        kind, nm = EV.validate_file(PDF, "notes.pdf", e)
        doc = EV.store(self.con, self.path, self.user["id"], self.c, PDF, kind, nm, "other", None, title="Call notes")
        DEC.attach_document(self.con, self.user, self.c, did, doc)
        det = DEC.detail(self.con, self.user, self.c, did)
        self.assertEqual([x["name"] for x in det["documents"]], ["Call notes"])
        self.assertEqual([h["action"] for h in det["history"]], ["decision.created", "decision.document_linked"])
        other = self.co(self.company(inc=days(-100), name="Other Co Private Limited"))
        with self.assertRaises(S.ValidationError):
            DEC.attach_document(self.con, self.user, other, DEC.create(self.con, self.user, other, {"title": "o"}), doc)
        ov = DEC.overview(self.con, KB, self.user, self.c)
        self.assertFalse(ov["empty"])
        self.assertEqual((ov["counts"]["decisions"], ov["counts"]["total"]), (1, 0))
        self.assertTrue(any("DEC-001" in a["text"] for a in ov["activity"]))
        self.assertTrue(DEC.overview(self.con, KB, self.user, other)["counts"]["decisions"] == 1)

    def test_overview_counts(self):
        self.assertTrue(DEC.overview(self.con, KB, self.user, self.c)["empty"])
        mid = self.held_board_meeting()
        a = self.create_res("custom", "board", mid, title="A", text="x")
        b = self.create_res("custom", "board", mid, title="B", text="x")
        self.create_res("custom", "board", mid, title="C", text="x")
        MT.resolution_action(self.con, KB, self.user, self.c, a, "submit", {})
        md = D.row(self.con, "SELECT meeting_date FROM meetings WHERE id = ?", (mid,))["meeting_date"]
        MT.resolution_action(self.con, KB, self.user, self.c, b, "approve", {"approval_date": md})
        k = DEC.overview(self.con, KB, self.user, self.c)["counts"]
        self.assertEqual((k["total"], k["drafts"], k["awaiting_approval"], k["approved"]), (3, 1, 1, 1))


class Sources(Base):
    def test_sources(self):
        mid = self.held_board_meeting()
        s = DEC.add_source(self.con, self.user, self.c, {"source_type": "meeting_notes", "meeting_id": mid, "participants": ["Asha"]})
        self.assertEqual((s["processing_status"], s["type_label"]), ("not_processed", "Meeting notes"))
        with self.assertRaises(S.ValidationError):
            DEC.add_source(self.con, self.user, self.c, {"source_type": "zoom"})               # not connected yet
        with self.assertRaises(S.ValidationError):
            DEC.add_source(self.con, self.user, self.c, {"source_type": "uploaded_transcript"})  # needs the document
        did = DEC.create(self.con, self.user, self.c, {"title": "From notes", "source_id": s["id"], "source_excerpt": "We agreed to open the account.",
                                                         "source_locator": "line 12"})
        det = DEC.detail(self.con, self.user, self.c, did)
        self.assertEqual((det["source"]["id"], det["decision"]["source_excerpt"], det["decision"]["origin"]), (s["id"], "We agreed to open the account.", "manual"))
        self.assertEqual([x["id"] for x in DEC.sources(self.con, self.user, self.c, mid)], [s["id"]])


class API(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("res@example.com")
        s, c = cls.a.post("/api/companies", {"company_name": "Res Co Private Limited", "company_type": "PRIVATE_LIMITED", "incorporation_date": days(-30)})
        cls.B = f"/api/companies/{c['company']['id']}"
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("res-out@example.com")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_flow(self):
        s, ov = self.a.get(self.B + "/resolutions/overview")
        self.assertEqual((s, ov["empty"]), (200, True))
        s, cat = self.a.get(self.B + "/resolutions/templates")
        self.assertEqual(s, 200)
        s, d = self.a.post(self.B + "/resolutions/draft", {"template_id": "custom", "resolution_type": "circular", "values": {"title": "T", "text": "RESOLVED THAT y."}})
        self.assertEqual((s, d["title"]), (200, "T"))
        s, dec = self.a.post(self.B + "/decisions", {"title": "Hire an accountant", "status": "agreed"})
        self.assertEqual(s, 201, dec)
        did = dec["decision"]["id"]
        s, r = self.a.post(self.B + f"/decisions/{did}/convert", {"resolution_type": "circular", "title": d["title"], "content": d["content"], "template_id": "custom"})
        self.assertEqual(s, 201, r)
        rid = r["resolution"]["id"]
        s, r = self.a.post(self.B + f"/resolutions/{rid}/review", {})
        self.assertEqual((s, r["resolution"]["stage_label"]), (200, "Awaiting review"))
        s, ov = self.a.get(self.B + "/resolutions/overview")
        self.assertEqual((ov["counts"]["total"], ov["counts"]["drafts"], ov["counts"]["decisions"]), (1, 1, 1))
        for m, p in (("GET", "/resolutions/overview"), ("GET", "/resolutions/templates"), ("GET", f"/decisions/{did}"), ("GET", "/meeting-sources"),
                     ("POST", "/decisions")):
            self.assertEqual(self.out.req(m, self.B + p, {"title": "x"} if m == "POST" else None, raw=True)[0], 404, p)
