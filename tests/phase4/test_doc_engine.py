"""Document generation engine: the mandatory tests of the engine specification (template management, data mapping,
document generation, review workflow, permissions and isolation), run through the HTTP API on a live test server.

Templates are platform-wide, so each test that needs one creates its own template (a template manager writes it,
a different template reviewer approves it). Documents are generated for the fictional sample company."""
from __future__ import annotations

import io
import re
import sqlite3
import unittest
import zipfile

from helpers import join
from helpers4 import LiveServer, UploadClient, days

CO = "/api/companies/{}"
ADM = "/api/admin"

BODY = """# ENGINE TEST DOCUMENT
Company: {{company.legal_name}}
CIN: {{company.cin}}
@blank
### Directors
{{#each directors}}
- {{full_name}} (DIN {{din | default:"not recorded"}})
{{/each}}
### Shareholders
{{#each shareholders}}
- HOLDER {{full_name}}: {{shares | number}} shares
{{/each}}
### Meeting
Meeting: {{meeting.title}} on {{meeting.date | date:"DD Month YYYY"}}
{{#if meeting.is_virtual}}
Mode: held by video conference.
{{else}}
Mode: held in person.
{{/if}}
{{#if inputs.note}}
Note: {{inputs.note}}
{{/if}}
Amount: {{inputs.amount | inr}} ({{inputs.amount | inr_words}})
@sig
{{signatory.full_name}}
@end
"""

CONFIG = {"records": [{"slot": "meeting"}],
          "inputs": [{"key": "amount", "label": "Amount", "type": "money", "required": True},
                     {"key": "note", "label": "Note", "type": "textarea"}],
          "required": ["company.legal_name", "meeting.title", "meeting.date", "signatory.full_name"],
          "optional": ["company.cin", "inputs.note"], "rules": [], "effects": [], "settings": {"doc_type": "other"}}

RES_BODY = """# RESOLUTION TEST
Resolution {{resolution.number | default:"(unnumbered)"}}
{{resolution.text}}
{{#unless resolution.is_approved}}
NOT YET APPROVED
{{/unless}}
"""
RES_CONFIG = {"records": [{"slot": "resolution"}], "inputs": [], "required": ["resolution.text"], "optional": ["resolution.number"],
              "rules": [], "effects": [], "settings": {}}

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def word_file(body_xml):
    """A minimal Word document as Word itself writes it: placeholders split across runs, with proofing marks between them."""
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
                               'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                       'Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{body_xml}<w:sectPr/></w:body></w:document>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


SPLIT = ('<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>{{company.</w:t></w:r><w:proofErr w:type="spellStart"/>'
         '<w:r><w:rPr><w:b/></w:rPr><w:t>legal_name}}</w:t></w:r><w:proofErr w:type="spellEnd"/>'
         '<w:r><w:rPr><w:i/></w:rPr><w:t xml:space="preserve"> stays italic</w:t></w:r></w:p>')


def text_of(preview):
    return "\n".join(" ".join(str(x) for x in (b if isinstance(b, (list, tuple)) else [b])) for b in preview)


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.mgr = UploadClient(cls.srv.base)
        cls.srv.idp.add_user("tplmgr@example.com", "Template Manager", roles=["platform_template_manager"])
        cls.mgr.register("tplmgr@example.com", name="Template Manager")
        cls.rev = UploadClient(cls.srv.base)
        cls.srv.idp.add_user("tplrev@example.com", "Template Reviewer", roles=["platform_template_reviewer"])
        cls.rev.register("tplrev@example.com", name="Template Reviewer")
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("founder-eng@example.com")
        s, b = cls.a.post("/api/sample-data/load")
        assert s == 200, (s, b)
        cls.cid, cls.alpha = b["ids"]["nexora"], b["ids"]["alpha"]
        cls.B = CO.format(cls.cid)
        cls.viewer = UploadClient(cls.srv.base)
        join(cls.a, cls.viewer, "viewer-eng@example.com", "viewer")
        cls.director = UploadClient(cls.srv.base)
        join(cls.a, cls.director, "director-eng@example.com", "company_director")
        cls.cm = UploadClient(cls.srv.base)
        join(cls.a, cls.cm, "cm-eng@example.com", "compliance_manager")
        cls.out = UploadClient(cls.srv.base)
        cls.out.register("outsider-eng@example.com")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    # ---- helpers
    def make(self, body=BODY, config=CONFIG, category="general", name=None):
        Engine.n += 1
        s, b = self.mgr.post(ADM + "/templates", {"name": name or f"Engine test {Engine.n}", "category": category,
                                                  "description": "A test template (not legal wording).", "source_text": body, "config": config})
        self.assertEqual(s, 201, b)
        return b["template_id"], b["version_id"]

    def submit(self, vid):
        s, b = self.mgr.post(f"{ADM}/template-versions/{vid}/submit", {})
        self.assertEqual((s, b.get("status")), (200, "under_review"), b)

    def approve(self, vid):
        s, b = self.rev.post(f"{ADM}/template-versions/{vid}/approve", {"reviewer_name": "Test Reviewer (test only)",
                                                                       "legal_reference_status": "not_applicable", "comments": "Test approval"})
        self.assertEqual((s, b.get("status")), (200, "approved"), b)

    def ready(self, body=BODY, config=CONFIG, approve=True):
        tid, vid = self.make(body, config)
        self.submit(vid)
        if approve:
            self.approve(vid)
        return tid, vid

    def meeting(self, part, base=None):
        return next(m for m in self.a.get((base or self.B) + "/meetings")[1]["meetings"] if part in m["title"])

    def gen(self, tid, client=None, meeting="August", inputs=None, base=None, **extra):
        body = {"records": {"meeting": self.meeting(meeting)["id"]}, "inputs": inputs if inputs is not None else {"amount": 150000}, **extra}
        return (client or self.a).post((base or self.B) + f"/templates/{tid}/generate", body)

    def text(self, gid):
        s, d = self.a.get(self.B + f"/generated/{gid}")
        self.assertEqual(s, 200, d)
        return text_of(d["preview"]), d

    def docx(self, doc_id):
        s, data, _ = self.a.req("GET", self.B + f"/evidence/{doc_id}/download", raw=True)
        self.assertEqual(s, 200)
        return data

    def db(self):
        con = sqlite3.connect(self.srv.db)
        con.row_factory = sqlite3.Row
        return con

    # ================================================================ template management
    def test_01_create_template(self):
        tid, vid = self.make()
        s, d = self.mgr.get(f"{ADM}/templates/{tid}")
        self.assertEqual(s, 200)
        self.assertEqual([v["status"] for v in d["versions"]], ["draft"])
        self.assertEqual(d["versions"][0]["version"], "1.0")
        self.assertEqual([h["action"] for h in d["history"]], ["created"])
        s, b = self.mgr.post(ADM + "/templates", {"name": "", "category": "nonsense"})
        self.assertEqual(s, 422)
        self.assertTrue({"name", "category", "description"} <= set(b["fields"]))

    def test_02_upload_docx_template(self):
        tid, vid = self.make()
        s, b = self.mgr.upload(f"{ADM}/template-versions/{vid}/file?name=letter.docx", word_file(SPLIT))
        self.assertEqual(s, 200, b)
        self.assertEqual(b["source_kind"], "docx")
        s, data, _ = self.mgr.req("GET", f"{ADM}/template-versions/{vid}/file", raw=True)
        self.assertEqual((s, data), (200, word_file(SPLIT)))

    def test_03_rejects_unsafe_word_files(self):
        tid, vid = self.make()
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(word_file(SPLIT))) as src, zipfile.ZipFile(buf, "w") as z:
            for n in src.namelist():
                z.writestr(n, src.read(n))
            z.writestr("word/vbaProject.bin", b"macro")
        for data, name in ((buf.getvalue(), "m.docx"), (word_file(SPLIT), "m.docm"), (b"%PDF-1.4 not word", "x.docx"),
                           (b"<!DOCTYPE x [<!ENTITY e 'x'>]>", "x.docx")):
            s, b = self.mgr.upload(f"{ADM}/template-versions/{vid}/file?name={name}", data)
            self.assertEqual(s, 422, name)

    def test_04_validate_placeholders(self):
        tid, vid = self.make()
        s, r = self.mgr.post(f"{ADM}/template-versions/{vid}/validate", {})
        self.assertEqual(s, 200)
        self.assertTrue(r["ok"], r["errors"])
        s, _ = self.mgr.put(f"{ADM}/template-versions/{vid}", {"source_text": BODY + "Unknown: {{company.no_such_field}}\n"})
        self.assertEqual(s, 200)
        r = self.mgr.post(f"{ADM}/template-versions/{vid}/validate", {})[1]
        self.assertFalse(r["ok"])
        self.assertTrue(any("company.no_such_field" in e for e in r["errors"]), r["errors"])

    def test_05_invalid_syntax_cannot_be_submitted(self):
        tid, vid = self.make(BODY.replace("{{/if}}\n{{#if inputs.note}}", "{{#if inputs.note}}"))
        r = self.mgr.post(f"{ADM}/template-versions/{vid}/validate", {})[1]
        self.assertFalse(r["ok"])
        s, b = self.mgr.post(f"{ADM}/template-versions/{vid}/submit", {})
        self.assertEqual(s, 422)
        self.assertIn("validation", b["fields"])
        self.assertEqual(self.mgr.get(f"{ADM}/template-versions/{vid}")[1]["status"], "draft")
        tid, vid = self.make("Hello {{company.legal_name | nosuchfilter}}\n", {**CONFIG, "records": []})
        self.assertFalse(self.mgr.post(f"{ADM}/template-versions/{vid}/validate", {})[1]["ok"])

    def test_06_new_version_and_previous_versions_kept(self):
        tid, v1 = self.ready()
        s, b = self.mgr.post(f"{ADM}/templates/{tid}/versions", {"change_summary": "Second version"})
        self.assertEqual((s, b["version"]), (201, "1.1"))
        v2 = b["version_id"]
        self.assertEqual(self.mgr.post(f"{ADM}/templates/{tid}/versions", {})[0], 422)        # one draft at a time
        self.mgr.put(f"{ADM}/template-versions/{v2}", {"source_text": BODY.replace("ENGINE TEST DOCUMENT", "ENGINE TEST DOCUMENT V2")})
        s, g1 = self.gen(tid)
        self.assertEqual(s, 201, g1)
        self.submit(v2)
        self.approve(v2)
        d = self.mgr.get(f"{ADM}/templates/{tid}")[1]
        self.assertEqual({v["version"]: v["status"] for v in d["versions"]}, {"1.0": "deprecated", "1.1": "approved"})
        s, g2 = self.gen(tid)
        self.assertIn("V2", self.text(g2["id"])[0])
        t1, d1 = self.text(g1["id"])
        self.assertNotIn("V2", t1)                                             # the earlier document keeps its version
        self.assertEqual(d1["document"]["version"], "1.0")
        self.assertEqual(self.text(g2["id"])[1]["document"]["version"], "1.1")

    def test_07_approval_needs_reviewer_and_references(self):
        tid, vid = self.make()
        self.submit(vid)
        s, b = self.rev.post(f"{ADM}/template-versions/{vid}/approve", {})
        self.assertEqual(s, 422)
        self.assertTrue({"reviewer_name", "legal_reference_status"} <= set(b["fields"]))
        self.approve(vid)
        h = self.mgr.get(f"{ADM}/templates/{tid}")[1]["history"][0]
        self.assertEqual((h["action"], h["reviewer_name"], h["legal_reference_status"]), ("approved", "Test Reviewer (test only)", "not_applicable"))
        self.assertEqual(h["version_number"], "1.0")
        self.assertTrue(h["at"])

    def test_08_unapproved_templates_cannot_make_standard_documents(self):
        tid, vid = self.make()
        s, b = self.gen(tid)
        self.assertIn(s, (404, 422))                                           # a draft template is not offered at all
        self.submit(vid)
        s, b = self.gen(tid)
        self.assertEqual((s, b["mode"]), (201, "draft"))                       # under review: watermarked draft only
        self.assertIn(b"NOT LEGALLY REVIEWED", self.docx(b["documents"]["pdf"]))
        s, b = self.gen(tid, mode="standard")
        self.assertTrue(s == 422 or b.get("mode") == "draft", b)

    def test_09_locked_versions_are_immutable(self):
        tid, vid = self.ready()
        s, b = self.mgr.put(f"{ADM}/template-versions/{vid}", {"source_text": "changed"})
        self.assertEqual(s, 422)
        self.assertEqual(self.mgr.upload(f"{ADM}/template-versions/{vid}/file?name=a.docx", word_file(SPLIT))[0], 422)
        con = self.db()
        with self.assertRaises(sqlite3.DatabaseError):
            con.execute("UPDATE document_template_versions SET source_text = 'x' WHERE id = ?", (vid,))
        with self.assertRaises(sqlite3.DatabaseError):
            con.execute("DELETE FROM document_template_versions WHERE id = ?", (vid,))
        con.close()

    def test_10_no_self_approval_and_roles(self):
        tid, vid = self.make()
        self.submit(vid)
        self.assertEqual(self.mgr.post(f"{ADM}/template-versions/{vid}/approve", {"reviewer_name": "Me", "legal_reference_status": "not_applicable"})[0], 403)
        both = UploadClient(self.srv.base)
        self.srv.idp.add_user("superadm-eng@example.com", "Super", roles=["platform_super_admin"])
        both.register("superadm-eng@example.com")
        tid2, vid2 = (lambda r: (r["template_id"], r["version_id"]))(both.post(ADM + "/templates", {
            "name": "Self review test", "category": "general", "description": "x", "source_text": "Hello {{company.legal_name}}\n"})[1])
        self.assertEqual(both.post(f"{ADM}/template-versions/{vid2}/submit", {})[0], 200)
        s, b = both.post(f"{ADM}/template-versions/{vid2}/approve", {"reviewer_name": "Me", "legal_reference_status": "not_applicable"})
        self.assertEqual(s, 403)                                               # created and submitted it: someone else must review
        self.assertEqual(self.rev.post(ADM + "/templates", {"name": "x", "category": "general", "description": "x"})[0], 403)   # reviewers do not author
        for c in (self.a, self.viewer, self.out):
            self.assertEqual(c.get(ADM + "/templates")[0], 404)
            self.assertEqual(c.post(f"{ADM}/template-versions/{vid}/approve", {"reviewer_name": "x", "legal_reference_status": "verified"})[0], 404)

    def test_11_request_changes_and_reject_template(self):
        tid, vid = self.make()
        self.submit(vid)
        self.assertEqual(self.rev.post(f"{ADM}/template-versions/{vid}/request_changes", {})[0], 422)        # comments needed
        s, b = self.rev.post(f"{ADM}/template-versions/{vid}/request_changes", {"comments": "Tighten the wording"})
        self.assertEqual((s, b["status"]), (200, "draft"))
        self.submit(vid)
        s, b = self.rev.post(f"{ADM}/template-versions/{vid}/reject", {"comments": "Not needed"})
        self.assertEqual((s, b["status"]), (200, "archived"))
        acts = [h["action"] for h in self.mgr.get(f"{ADM}/templates/{tid}")[1]["history"]]
        self.assertEqual(acts, ["rejected", "submitted", "changes_requested", "submitted", "created"])

    def test_12_preview_uses_fictional_data(self):
        tid, vid = self.make()
        s, p = self.mgr.get(f"{ADM}/template-versions/{vid}/preview")
        self.assertEqual(s, 200, p)
        t = text_of(p["blocks"])
        self.assertNotIn("{{", t)
        self.assertIn("SAMPLE", p["banner"].upper())
        s, pdf, _ = self.mgr.req("GET", f"{ADM}/template-versions/{vid}/preview?format=pdf", raw=True)
        self.assertTrue(pdf.startswith(b"%PDF"))
        s, data, _ = self.mgr.req("GET", f"{ADM}/template-versions/{vid}/preview?format=docx", raw=True)
        self.assertTrue(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))

    # ================================================================ data mapping
    def test_20_company_director_shareholder_meeting_mapping(self):
        tid, _ = self.ready()
        s, g = self.gen(tid, inputs={"amount": 150000, "note": "First note"})
        self.assertEqual(s, 201, g)
        t, d = self.text(g["id"])
        prof = self.a.get(self.B)[1]["company"]
        self.assertIn(f"Company: {prof['company_name']}", t)
        if prof.get("cin"):
            self.assertIn(prof["cin"], t)
        dirs = [x for x in self.a.get(self.B + "/directors")[1]["directors"] if not x.get("cessation_date")]
        self.assertTrue(dirs)
        for x in dirs:
            self.assertIn(x["name"], t)
        con = self.db()
        holders = [r["shareholder_name"] for r in con.execute("SELECT shareholder_name FROM company_shareholders WHERE company_id = ? AND number_of_shares > 0",
                                                               (self.cid,))]
        con.close()
        self.assertEqual(t.count("HOLDER "), len(holders))                     # repeating section: one line per holder
        for h in holders:
            self.assertIn(h, t)
        m = self.meeting("August")
        self.assertIn(f"Meeting: {m['title']}", t)
        self.assertIn("Amount: ₹1,50,000", t)
        self.assertIn("Rupees One Lakh Fifty Thousand", t)
        self.assertIn("Note: First note", t)
        recs = {r["key"]: r for r in d["records"]}
        self.assertEqual(recs["meeting"]["id"], m["id"])
        self.assertIn("signatory", recs)                                       # defaults to the chair / a director

    def test_21_resolution_mapping(self):
        tid, _ = self.ready(RES_BODY, RES_CONFIG)
        res = self.a.get(self.B + "/meetings")[1]["resolutions"]
        appr = next(r for r in res if r["status"] == "approved")
        s, g = self.a.post(self.B + f"/templates/{tid}/generate", {"records": {"resolution": appr["id"]}})
        self.assertEqual(s, 201, g)
        t = self.text(g["id"])[0]
        self.assertTrue(appr["content"])
        self.assertIn(appr["content"].splitlines()[0].strip()[:40], t)
        self.assertNotIn("NOT YET APPROVED", t)

    def test_22_missing_required_data_blocks_generation(self):
        tid, _ = self.ready()
        s, b = self.a.post(self.B + f"/templates/{tid}/generate", {"inputs": {}})
        self.assertEqual(s, 422)
        self.assertTrue({"record.meeting", "inputs.amount"} <= set(b["fields"]), b["fields"])
        s, pf = self.a.post(self.B + f"/templates/{tid}/check", {"records": {"meeting": self.meeting("August")["id"]}, "inputs": {}})
        self.assertEqual(s, 200)
        self.assertIn("inputs.amount", pf["problems"])
        before = len(self.a.get(self.B + "/generated")[1]["documents"])
        self.gen(tid, inputs={})
        self.assertEqual(len(self.a.get(self.B + "/generated")[1]["documents"]), before)   # nothing stored

    def test_23_optional_and_conditional_sections(self):
        tid, _ = self.ready()
        s, g = self.gen(tid, inputs={"amount": 10})
        t = self.text(g["id"])[0]
        self.assertNotIn("Note:", t)                                           # optional input left out: the paragraph disappears
        self.assertNotIn("{{", t)
        m = self.meeting("August")
        self.assertIn("Mode: held by video conference." if m.get("is_virtual") or m.get("mode") == "virtual" else "Mode: held in person.", t)
        self.assertEqual(sum(x in t for x in ("Mode: held by video conference.", "Mode: held in person.")), 1)

    def test_24_records_of_another_company_are_refused(self):
        tid, _ = self.ready()
        alpha = CO.format(self.alpha)
        s, b = self.a.post(alpha + f"/templates/{tid}/generate", {"records": {"meeting": self.meeting("August")["id"]}, "inputs": {"amount": 1}})
        self.assertEqual(s, 422)
        self.assertIn("record.meeting", b["fields"])
        s, pf = self.a.get(alpha + f"/templates/{tid}")
        self.assertNotIn(self.meeting("August")["id"], [c["id"] for c in pf["records"][0]["choices"]])

    # ================================================================ document generation
    def test_30_docx_and_pdf_from_the_same_content(self):
        tid, _ = self.ready()
        s, g = self.gen(tid)
        self.assertEqual((s, g["mode"]), (201, "standard"))
        z = zipfile.ZipFile(io.BytesIO(self.docx(g["documents"]["docx"])))
        xml = z.read("word/document.xml").decode()
        self.assertIn("ENGINE TEST DOCUMENT", xml)
        self.assertNotIn("{{", xml)
        self.assertIn("FICTIONAL DEMO DOCUMENT", z.read("word/header1.xml").decode())
        pdf = self.docx(g["documents"]["pdf"])
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"ENGINE TEST DOCUMENT", pdf)
        self.assertIn(b"FICTIONAL DEMO DOCUMENT", pdf)
        self.assertIn(b"Page 1 of", pdf)

    def test_31_word_formatting_is_preserved(self):
        tid, vid = self.make(config={**CONFIG, "records": [], "inputs": [], "required": [], "optional": []})
        self.assertEqual(self.mgr.upload(f"{ADM}/template-versions/{vid}/file?name=fmt.docx", word_file(SPLIT))[0], 200)
        self.submit(vid)
        self.approve(vid)
        s, g = self.a.post(self.B + f"/templates/{tid}/generate", {})
        self.assertEqual(s, 201, g)
        xml = zipfile.ZipFile(io.BytesIO(self.docx(g["documents"]["docx"]))).read("word/document.xml").decode()
        name = self.a.get(self.B)[1]["company"]["company_name"]
        bold = re.search(r"<w:r><w:rPr><w:b ?/></w:rPr><w:t[^>]*>([^<]*)</w:t></w:r>", xml)
        self.assertIsNotNone(bold, xml)
        self.assertEqual(bold.group(1), name.replace("&", "&amp;"))           # the split placeholder keeps its bold formatting
        self.assertRegex(xml, r"<w:i ?/></w:rPr><w:t[^>]*> stays italic</w:t>")

    def test_32_render_errors_are_reported(self):
        tid, vid = self.make("{{#each directors}}\n- {{full_name}}\n")      # unclosed repeating section
        r = self.mgr.post(f"{ADM}/template-versions/{vid}/validate", {})[1]
        self.assertFalse(r["ok"])
        self.assertTrue(any("each" in e.lower() for e in r["errors"]), r["errors"])
        s, b = self.mgr.get(f"{ADM}/template-versions/{vid}/preview")
        self.assertEqual(s, 422)

    def test_33_generation_record_and_reproduction(self):
        tid, vid = self.ready()
        s, g = self.gen(tid, inputs={"amount": 2500, "note": "Kept"})
        con = self.db()
        row = con.execute("SELECT * FROM generated_documents WHERE id = ?", (g["id"],)).fetchone()
        self.assertEqual((row["template_id"], row["template_version_id"], row["template_version_label"], row["mode"]), (tid, vid, "1.0", "standard"))
        self.assertTrue(row["context_sha256"])
        keys = {r["input_key"]: r for r in con.execute("SELECT * FROM generated_document_inputs WHERE generated_id = ?", (g["id"],))}
        con.close()
        self.assertEqual(keys["meeting"]["source_record_id"], self.meeting("August")["id"])
        self.assertEqual((keys["inputs.amount"]["is_manually_entered"], keys["inputs.note"]["input_value"]), (1, '"Kept"'))
        self.assertTrue(keys["company.legal_name"]["value_sha256"])
        s, r = self.a.post(self.B + f"/generated/{g['id']}/reproduce", {})
        self.assertEqual(s, 200)
        self.assertEqual((r["supported"], r["identical"], r["changed_fields"]), (True, True, []))

    # ================================================================ review workflow
    def test_40_submit_request_changes_approve(self):
        tid, _ = self.ready()
        gid = self.gen(tid)[1]["id"]
        self.assertEqual(self.a.post(self.B + f"/generated/{gid}/approve", {})[0], 422)   # not under review yet
        self.assertEqual(self.a.post(self.B + f"/generated/{gid}/submit", {})[1]["review_status"], "under_review")
        self.assertEqual(self.director.post(self.B + f"/generated/{gid}/request_changes", {})[0], 422)
        s, b = self.director.post(self.B + f"/generated/{gid}/request_changes", {"comments": "Correct the amount"})
        self.assertEqual((s, b["review_status"]), (200, "changes_requested"))
        self.a.post(self.B + f"/generated/{gid}/submit", {})
        s, b = self.director.post(self.B + f"/generated/{gid}/approve", {"comments": "Fine"})
        self.assertEqual((s, b["review_status"]), (200, "approved"))
        d = self.text(gid)[1]
        self.assertEqual([r["action"] for r in d["reviews"]], ["approve", "submit", "request_changes", "submit", "generated"])
        s, b = self.a.post(self.B + f"/generated/{gid}/sign", {"signed_on": days(0), "signed_by_names": "A, B"})
        self.assertEqual(s, 422)                                               # a fictional sample document is never recorded as signed
        self.assertNotIn("sign", d["actions"])

    def test_41_reject(self):
        tid, _ = self.ready()
        gid = self.gen(tid)[1]["id"]
        self.a.post(self.B + f"/generated/{gid}/submit", {})
        self.assertEqual(self.a.post(self.B + f"/generated/{gid}/reject", {"comments": "Wrong meeting"})[1]["review_status"], "rejected")
        self.assertEqual(self.a.post(self.B + f"/generated/{gid}/approve", {})[0], 422)

    def test_42_saved_in_the_repository(self):
        tid, _ = self.ready()
        g = self.gen(tid)[1]
        docs = {d["id"]: d for d in self.a.get(self.B + "/documents")[1]["documents"]}
        self.assertIn(g["documents"]["docx"], docs)
        self.assertIn(g["documents"]["pdf"], docs)
        det = self.a.get(self.B + f"/documents/{g['documents']['docx']}")[1]
        flat = str(det)
        self.assertIn("general", flat)                                         # repository category of the template
        self.assertIn(self.meeting("August")["id"], flat)                      # linked to the meeting it was made from

    def test_43_regenerate_and_edited_upload_keep_versions(self):
        tid, _ = self.ready()
        g = self.gen(tid, inputs={"amount": 100})[1]
        s, g2 = self.a.post(self.B + f"/generated/{g['id']}/regenerate", {"inputs": {"amount": 200}})
        self.assertEqual((s, g2["version_no"]), (201, 2))
        self.assertIn("₹200", self.text(g2["id"])[0])
        self.assertEqual(self.a.post(self.B + f"/generated/{g['id']}/regenerate", {})[0], 422)   # superseded
        listed = [x["id"] for x in self.a.get(self.B + "/generated")[1]["documents"]]
        self.assertIn(g2["id"], listed)
        self.assertNotIn(g["id"], listed)
        d = self.text(g2["id"])[1]
        self.assertEqual([v["version_no"] for v in d["versions"]], [2, 1])
        doc = self.a.get(self.B + f"/documents/{g2['documents']['docx']}")[1]
        self.assertGreaterEqual(len(doc.get("versions") or []), 2)
        edited = word_file('<w:p><w:r><w:t>Edited by hand in Word</w:t></w:r></w:p>')
        s, b = self.a.upload(self.B + f"/generated/{g2['id']}/edited?name=edited.docx", edited)
        self.assertEqual((s, b["review_status"]), (200, "draft"), b)
        t, d = self.text(g2["id"])
        self.assertIn("Edited by hand in Word", t)
        self.assertTrue(d["document"]["edited"])
        self.assertFalse(self.a.post(self.B + f"/generated/{g2['id']}/reproduce", {})[1]["supported"])
        self.assertEqual(len(self.a.get(self.B + f"/documents/{b['documents']['docx']}")[1].get("versions") or []), 3)

    # ================================================================ permissions and isolation
    def test_50_viewer_is_read_only(self):
        tid, _ = self.ready()
        gid = self.gen(tid)[1]["id"]
        self.assertEqual(self.viewer.get(self.B + "/generated")[0], 200)
        self.assertEqual(self.viewer.get(self.B + f"/generated/{gid}")[1]["actions"], [])
        self.assertEqual(self.gen(tid, client=self.viewer)[0], 403)
        for act in ("submit", "approve", "archive", "regenerate"):
            self.assertEqual(self.viewer.post(self.B + f"/generated/{gid}/{act}", {"comments": "x"})[0], 403, act)
        self.assertEqual(self.viewer.upload(self.B + f"/generated/{gid}/edited?name=e.docx", word_file(SPLIT))[0], 403)

    def test_51_director_reviews_but_does_not_generate(self):
        tid, _ = self.ready()
        self.assertEqual(self.gen(tid, client=self.director)[0], 403)
        gid = self.gen(tid)[1]["id"]
        self.a.post(self.B + f"/generated/{gid}/submit", {})
        self.assertEqual(self.director.post(self.B + f"/generated/{gid}/approve", {})[0], 200)

    def test_52_compliance_manager_generates_but_cannot_approve(self):
        tid, _ = self.ready()
        s, g = self.gen(tid, client=self.cm)
        self.assertEqual(s, 201, g)
        self.assertEqual(self.cm.post(self.B + f"/generated/{g['id']}/submit", {})[0], 200)
        self.assertEqual(self.cm.post(self.B + f"/generated/{g['id']}/approve", {})[0], 403)
        self.assertEqual(self.cm.get(ADM + "/templates")[0], 404)              # company roles never manage templates

    def test_53_other_organisations_see_nothing(self):
        tid, _ = self.ready()
        g = self.gen(tid)[1]
        for path in ("/generated", f"/generated/{g['id']}", "/templates", f"/templates/{tid}", f"/evidence/{g['documents']['docx']}/download"):
            self.assertEqual(self.out.req("GET", self.B + path, raw=True)[0], 404, path)
        for act in ("submit", "regenerate", "reproduce"):
            self.assertEqual(self.out.post(self.B + f"/generated/{g['id']}/{act}", {})[0], 404, act)
        alpha = CO.format(self.alpha)
        self.assertEqual(self.a.get(alpha + f"/generated/{g['id']}")[0], 404)  # another company of the same organisation
        self.assertNotIn(g["id"], [x["id"] for x in self.a.get(alpha + "/generated")[1]["documents"]])

    def test_54_deprecated_template_needs_an_exceptional_reason(self):
        tid, vid = self.ready()
        self.assertEqual(self.mgr.post(f"{ADM}/template-versions/{vid}/deprecate", {"comments": "Old"})[0], 200)
        s, b = self.gen(tid)
        self.assertEqual(s, 422)
        s, b = self.gen(tid, client=self.cm, version_id=vid, exceptional_reason="Needed for a correction")
        self.assertEqual(s, 403)                                               # only owners / administrators may use it
        s, b = self.gen(tid, version_id=vid)
        self.assertEqual(s, 422)
        self.assertTrue({"exceptional_reason", "version_id"} & set(b["fields"]), b)
        s, b = self.gen(tid, version_id=vid, exceptional_reason="Needed for a correction")
        self.assertEqual((s, b["mode"]), (201, "exceptional"))


if __name__ == "__main__":
    unittest.main()
