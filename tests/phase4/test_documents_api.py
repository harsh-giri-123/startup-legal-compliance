"""Phase 4 Part 12: documents, generator, templates, permissions and isolation (through the HTTP API)."""
from __future__ import annotations

import datetime as dt
import io
import unittest
import zipfile

from helpers4 import PDF, PNG, LiveServer, UploadClient, days

ROUTE_CO = "/api/companies/{}"


class DocsAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("owner4@example.com")
        s, b = cls.a.post("/api/sample-data/load")
        assert s == 200, (s, b)
        cls.cid = b["ids"]["nexora"]
        cls.alpha = b["ids"]["alpha"]
        cls.B = ROUTE_CO.format(cls.cid)
        # a read-only member of the same workspace, and an outsider
        cls.ro = UploadClient(cls.srv.base)
        cls.ro.register("readonly4@example.com")
        s, b = cls.a.post(cls.B + "/members", {"email": "readonly4@example.com", "access_role": "read_only"})
        assert s in (200, 201), (s, b)
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("outsider4@example.com")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def meeting(self, title_part):
        s, d = self.a.get(self.B + "/meetings")
        return next(m for m in d["meetings"] if title_part in m["title"])

    # ---- repository
    def test_upload_link_search_download(self):
        dirs = self.a.get(self.B + "/directors")[1]["directors"]
        s, b = self.a.upload(self.B + f"/documents?name=consent.pdf&doc_type=director_consent&title=Consent%20letter&link_type=director&link_id={dirs[0]['id']}", PDF)
        self.assertEqual(s, 201, b)
        doc = b["document"]
        self.assertEqual((doc["category"], doc["links"][0]["name"]), ("director", dirs[0]["name"]))
        s, lst = self.a.get(self.B + "/documents?search=Consent%20letter")
        self.assertEqual([x["name"] for x in lst["documents"]], ["Consent letter"])
        s, lst = self.a.get(self.B + "/documents?category=incorporation")
        self.assertTrue(lst["documents"] and all(x["category"] == "incorporation" for x in lst["documents"]))
        s, lst = self.a.get(self.B + f"/documents?record_type=director&record_id={dirs[0]['id']}")
        self.assertIn(doc["id"], [x["id"] for x in lst["documents"]])
        s, lst = self.a.get(self.B + f"/documents?date_from={days(1)}")
        self.assertEqual(lst["documents"], [])
        s, body, h = self.a.req("GET", self.B + f"/evidence/{doc['id']}/download", raw=True)
        self.assertEqual((s, body), (200, PDF))
        self.assertIn("attachment", h["Content-Disposition"])
        prof = self.a.get(self.B + f"/directors/{dirs[0]['id']}")[1]
        self.assertIn(doc["id"], [x["id"] for x in prof["documents"]])     # shown on the director's profile

    def test_versions_are_kept(self):
        s, b = self.a.upload(self.B + "/documents?name=policy.pdf&doc_type=other&title=Policy", PDF)
        v1 = b["document"]["id"]
        s, b = self.a.upload(self.B + f"/documents?name=policy-v2.pdf&replaces={v1}", PDF + b"%v2")
        self.assertEqual(s, 201, b)
        self.assertEqual(b["document"]["version"], 2)
        self.assertEqual([v["version"] for v in b["versions"]], [2, 1])
        s, lst = self.a.get(self.B + "/documents?search=Policy")
        self.assertEqual([x["version"] for x in lst["documents"]], [2])       # list shows the current version
        s, body, _ = self.a.req("GET", self.B + f"/evidence/{v1}/download", raw=True)
        self.assertEqual((s, body), (200, PDF))                                # previous version still downloadable
        s, b = self.a.upload(self.B + f"/documents?name=policy-v3.pdf&replaces={v1}", PDF)
        self.assertEqual(s, 422)                                               # only the current version can be replaced

    def test_file_validation(self):
        s, b = self.a.upload(self.B + "/documents?name=run.exe&doc_type=other", b"MZ\x90\x00" + b"\x00" * 50)
        self.assertEqual(s, 422)
        s, b = self.a.upload(self.B + "/documents?name=photo.pdf&doc_type=other", PNG)
        self.assertEqual(s, 422)
        s, b = self.a.upload(self.B + "/documents?name=a.pdf&doc_type=other&link_type=meeting&link_id=" + "f" * 32, PDF)
        self.assertEqual(s, 422)

    # ---- generator
    def test_generate_docx_and_pdf(self):
        s, b = self.a.post(self.B + "/templates/TPL-AUDITOR-APPT/generate", {"values": {"appointment_type": "first", "meeting_date": days(-1),
                                                                                         "auditor_name": "Example & Co (sample)", "firm_registration_number": "000000S",
                                                                                         "consent_received": "no"}})
        self.assertEqual(s, 201, b)
        self.assertEqual(b["template_status"], "under_review")
        self.assertTrue(any("not been approved" in w for w in b["warnings"]))
        self.assertTrue(any("consent" in w.lower() for w in b["warnings"]))
        s, docx, _ = self.a.req("GET", self.B + f"/evidence/{b['documents']['docx']}/download", raw=True)
        z = zipfile.ZipFile(io.BytesIO(docx))
        xml = z.read("word/document.xml").decode()
        self.assertIn("section 139(6)", xml)
        self.assertIn("Example &amp; Co (sample)", xml)
        self.assertIn("NOT LEGALLY REVIEWED", z.read("word/header1.xml").decode())
        self.assertIn("NUMPAGES", z.read("word/footer1.xml").decode())
        self.assertIn("U62011KA2026PTC900001", z.read("word/header1.xml").decode())   # CIN auto-filled
        s, pdf, _ = self.a.req("GET", self.B + f"/evidence/{b['documents']['pdf']}/download", raw=True)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"DRAFT - NOT LEGALLY REVIEWED", pdf)
        self.assertIn(b"Page 1 of", pdf)
        gen = self.a.get(self.B + "/templates")[1]["generated"]
        self.assertEqual(gen[0]["review_status"], "draft")
        s, g = self.a.put(self.B + f"/generated/{b['id']}", {"review_status": "professionally_reviewed"})
        self.assertEqual(g["review_status"], "professionally_reviewed")

    def test_required_fields_are_never_omitted(self):
        s, b = self.a.post(self.B + "/templates/TPL-AUDITOR-APPT/generate", {"values": {"appointment_type": "first"}})
        self.assertEqual(s, 422)
        self.assertTrue({"auditor_name", "firm_registration_number", "meeting_date", "consent_received"} <= set(b["fields"]))
        up = self.meeting("Q4 review")
        s, b = self.a.get(self.B + f"/templates/TPL-BOARD-NOTICE?record_id={up['id']}")
        vc = next(f for f in b["fields"] if f["key"] == "vc_details")
        self.assertTrue(vc["required"])                                        # conditional: video meeting
        s, b = self.a.post(self.B + "/templates/TPL-BOARD-NOTICE/generate", {"record_id": up["id"], "values": {}})
        self.assertEqual(s, 422)
        self.assertIn("vc_details", b["fields"])
        s, b = self.a.post(self.B + "/templates/TPL-BOARD-NOTICE/generate", {"record_id": up["id"], "values": {"vc_details": "Link by email"}})
        self.assertEqual(s, 201, b)
        self.assertEqual(self.a.get(self.B + f"/meetings/{up['id']}")[1]["meeting"]["notice_status"], "prepared")   # prepared, not "sent"

    def test_every_template_generates_from_sample_records(self):
        s, reg = self.a.get(self.B + "/templates")
        self.assertEqual(len(reg["templates"]), 11)
        for t in reg["templates"]:
            self.assertTrue(t["provisions"] and all(p["source_id"].startswith("SRC-") for p in t["provisions"]), t["id"])
            self.assertIn(t["status"], ("under_review", "approved", "draft", "deprecated"))
        made = set()
        for t in reg["templates"]:
            s, pf = self.a.get(self.B + f"/templates/{t['id']}")
            for rec in (pf["records"] or [None]):
                rid = rec["id"] if rec else None
                s, pf2 = self.a.get(self.B + f"/templates/{t['id']}" + (f"?record_id={rid}" if rid else ""))
                vals = {}
                for f in pf2["fields"]:
                    if f["required"] and f["value"] in (None, ""):
                        vals[f["key"]] = {"date": days(-1), "number": 1, "select": (f.get("options") or [{}])[0].get("value"),
                                          "party": (rec or {}).get("parties", [{}])[0].get("id")}.get(f["type"], "Test value")
                if t["id"] == "TPL-SHARE-CERT":
                    p = rec["parties"][0]
                    vals.update(holder_id=p["id"], distinctive_from=1, distinctive_to=p["quantity"])
                s, b = self.a.post(self.B + f"/templates/{t['id']}/generate", {"record_id": rid, "values": vals})
                if s == 201:
                    made.add(t["id"])
                    break
        self.assertEqual(made, set(t["id"] for t in reg["templates"]) - {"TPL-ALLOTMENT", "TPL-DIR-RESIGN-ACK", "TPL-SH-RES"})   # no sample allotment, resignation or shareholder resolution

    def test_template_review_status(self):
        s, _ = self.a.get("/api/admin/templates")
        self.assertEqual(s, 404)                                               # founders cannot review templates
        s, _ = self.a.put("/api/admin/templates/TPL-AGENDA", {"status": "approved", "reviewer_name": "x"})
        self.assertEqual(s, 404)

    # ---- permissions and isolation
    def test_read_only_role(self):
        s, d = self.ro.get(self.B + "/directors")
        self.assertEqual(s, 200)
        self.assertFalse(d["can_manage"])
        self.assertEqual(self.ro.get(self.B + "/documents")[0], 200)
        dl = self.a.get(self.B + "/documents")[1]["documents"][0]["id"]
        self.assertEqual(self.ro.req("GET", self.B + f"/evidence/{dl}/download", raw=True)[0], 200)
        for method, path, body in (("POST", "/board", {"full_name": "X", "appointment_date": days(-1)}),
                                   ("POST", "/share-register/holders", {"shareholder_name": "X"}),
                                   ("POST", "/meetings", {"meeting_type": "board", "title": "x", "meeting_date": days(3)}),
                                   ("POST", "/resolutions", {"resolution_type": "board", "subject": "general", "title": "x"}),
                                   ("PUT", "/governance", {"articles_board_quorum": "statutory"}),
                                   ("POST", "/templates/TPL-AGENDA/generate", {"record_id": self.meeting("Q4")["id"]})):
            s, b = self.ro.req(method, self.B + path, body)
            self.assertEqual(s, 403, (path, s, b))
        s, b = self.ro.upload(self.B + "/documents?name=a.pdf&doc_type=other", PDF)
        self.assertEqual(s, 403)

    def test_other_organisation_cannot_see_anything(self):
        doc = self.a.get(self.B + "/documents")[1]["documents"][0]["id"]
        for path in ("/directors", "/shareholders", "/meetings", "/documents", "/templates", f"/evidence/{doc}/download", "/corporate-events"):
            s = self.out.req("GET", self.B + path, raw=True)[0]
            self.assertEqual(s, 404, path)
        s, b = self.out.post(self.B + "/board", {"full_name": "X", "appointment_date": days(-1)})
        self.assertEqual(s, 404)

    def test_records_of_one_company_cannot_be_used_in_another(self):
        alpha = ROUTE_CO.format(self.alpha)
        m = self.meeting("October")
        self.assertEqual(self.a.get(alpha + f"/meetings/{m['id']}")[0], 404)
        s, b = self.a.post(alpha + "/templates/TPL-MINUTES/generate", {"record_id": m["id"]})
        self.assertEqual(s, 422)
        sh = self.a.get(self.B + "/shareholders")[1]["contacts"][0]["id"]
        s, b = self.a.post(alpha + "/share-transactions", {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                                                           "parties": [{"shareholder_id": sh, "role": "allottee", "quantity": 1}]})
        self.assertEqual(s, 422)
        doc = self.a.get(self.B + "/documents")[1]["documents"][0]["id"]
        self.assertEqual(self.a.req("GET", alpha + f"/evidence/{doc}/download", raw=True)[0], 404)


class TemplateApproval(unittest.TestCase):
    """A platform administrator records a qualified review; only then is a template presented as ready."""

    def setUp(self):
        self.srv = LiveServer()
        self.adm = UploadClient(self.srv.base)
        self.adm.register("admin4@example.com")
        from server import db as D
        con = D.connect(self.srv.db)
        con.execute("UPDATE users SET role = 'admin' WHERE email = 'admin4@example.com'")
        con.close()
        s, b = self.adm.post("/api/sample-data/load")
        self.B = ROUTE_CO.format(b["ids"]["nexora"])

    def tearDown(self):
        self.srv.close()

    def test_approval_flow(self):
        s, b = self.adm.put("/api/admin/templates/TPL-AGENDA", {"status": "approved"})
        self.assertEqual(s, 422)                                               # reviewer must be named
        s, b = self.adm.put("/api/admin/templates/TPL-AGENDA", {"status": "approved", "reviewer_name": "Test Reviewer, ACS (test only)"})
        self.assertEqual((s, b["status"], b["ready"]), (200, "approved", True))
        reg = {t["id"]: t for t in self.adm.get(self.B + "/templates")[1]["templates"]}
        self.assertTrue(reg["TPL-AGENDA"]["ready"])
        self.assertFalse(reg["TPL-MINUTES"]["ready"])
        m = next(x for x in self.adm.get(self.B + "/meetings")[1]["meetings"] if "Q4" in x["title"])
        s, g = self.adm.post(self.B + "/templates/TPL-AGENDA/generate", {"record_id": m["id"]})
        self.assertEqual(s, 201, g)
        self.assertFalse(any("not been approved" in w for w in g["warnings"]))
        s, pdf, _ = self.adm.req("GET", self.B + f"/evidence/{g['documents']['pdf']}/download", raw=True)
        self.assertIn(b"SUBJECT TO PROFESSIONAL REVIEW", pdf)                 # generated documents are always drafts
        self.assertNotIn(b"NOT LEGALLY REVIEWED", pdf)
        s, b = self.adm.put("/api/admin/templates/TPL-AGENDA", {"status": "deprecated", "notes": "Superseded"})
        s, g = self.adm.post(self.B + "/templates/TPL-AGENDA/generate", {"record_id": m["id"]})
        self.assertEqual(s, 422)
        hist = next(t for t in self.adm.get("/api/admin/templates")[1]["templates"] if t["id"] == "TPL-AGENDA")["history"]
        self.assertEqual([h["review_status"] for h in hist], ["deprecated", "approved"])


if __name__ == "__main__":
    unittest.main()
