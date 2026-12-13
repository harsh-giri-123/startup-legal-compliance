"""Integration tests against a real server thread and a temporary SQLite database:
auth, company CRUD, validation, multi-company isolation, CSRF, questionnaire, assessment, reassessment, history,
report, sample data, admin access and database integrity."""
from __future__ import annotations

import sqlite3
import unittest

from helpers import LiveServer
from server import db as D

NEXORA_LIKE = {
    "company_name": "Test Labs Private Limited", "company_type": "PRIVATE_LIMITED", "incorporation_date": "2026-06-15",
    "registered_state": "Karnataka", "pin_code": "560001", "paid_up_share_capital": 100000, "authorised_share_capital": 100000,
    "employee_count": 3, "external_investment": "no",
    "directors": [{"full_name": "One", "din": "99000001", "appointment_date": "2026-06-15", "is_resident_director": True},
                  {"full_name": "Two", "din": "99000002", "appointment_date": "2026-06-15", "is_resident_director": True}],
    "shareholders": [{"shareholder_name": "One", "shareholding_percentage": 50, "number_of_shares": 5000},
                     {"shareholder_name": "Two", "shareholding_percentage": 50, "number_of_shares": 5000}],
    "financials": [{"financial_year": "2026-27", "data_status": "no_revenue", "paid_up_capital": 100000, "reserves_and_surplus": 0,
                    "max_bank_borrowings": 0, "bank_borrowings": 0, "deposits": 0}],
}
ANSWERS = {"A_HOLDING": "no", "A_SUBSIDIARY": "no", "A_SPECIAL_TYPE": "none", "A_RO_IN_SPICE": "yes", "A_DPIIT": "no",
           "B_NEW_SHARES": ["none"], "B_TRANSFER": "no", "B_AUTH_CAPITAL": "no", "B_REDUCE": ["none"], "B_FOREIGN": "no",
           "C_OTHER_MONEY": "no", "C_MSME_DUES": "no", "C_MONEY_RECEIVED": "no", "C_LOAN_GIVEN": "no", "C_CHARGE": "no",
           "D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "no", "D_FIRST_AGM_HELD": "no",
           "D_MEETINGS": "yes", "D_RO_CHANGE": "none", "D_DIRECTOR_APPOINTED": "no", "D_DIRECTOR_RESIGNED": "no",
           "D_AUDITOR_CHANGE": "none", "D_RESOLUTIONS": ["none"], "D_RELATED_PARTY": "no", "D_SBO": "no",
           "D_MAJOR_EVENTS": ["none"], "E_BOOKS_ELECTRONIC": "yes"}


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def setUp(self):
        self.n = getattr(type(self), "_n", 0) + 1
        type(self)._n = self.n

    def user(self, tag=""):
        c = self.srv.client()
        c.register(f"user{self.n}{tag}@example.com")
        return c

    def company(self, c, **over):
        s, b = c.post("/api/companies", {**NEXORA_LIKE, **over})
        self.assertEqual(s, 201, b)
        return b["company"]["id"]

    def complete(self, c, cid, answers=ANSWERS):
        s, b = c.put(f"/api/companies/{cid}/questionnaire", {"answers": answers})
        self.assertEqual(s, 200, b)
        s, b = c.post(f"/api/companies/{cid}/assessments")
        self.assertEqual(s, 200, b)
        return b

    def db(self):
        con = D.connect(self.srv.db)
        self.addCleanup(con.close)
        return con

    # ------------------------------------------------------------ auth
    def test_health_and_static(self):
        c = self.srv.client()
        s, b = c.get("/api/health")
        self.assertEqual((s, b["mode"]), (200, "account"))
        s, body, h = c.get("/", raw=True)
        self.assertEqual(s, 200)
        self.assertIn(b"<html", body)
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        for p in ("/../server/db.py", "/%2e%2e/server/db.py", "/.git/config", "/kb.json/../../README.md"):
            self.assertEqual(c.get(p, raw=True)[0], 404, p)

    def test_register_login_logout(self):
        c = self.srv.client()
        s, b = c.post("/api/auth/register", {"email": "short@example.com", "password": "short", "name": "x"})
        self.assertEqual(s, 422)
        self.assertIn("password", b["fields"])
        c.register(f"auth{self.n}@example.com")
        self.assertEqual(c.get("/api/auth/me")[1]["user"]["email"], f"auth{self.n}@example.com")
        s, b = c.post("/api/auth/register", {"email": f"auth{self.n}@example.com", "password": "another long pw", "name": "x"})
        self.assertEqual(s, 422)
        self.assertEqual(c.post("/api/auth/logout")[0], 200)
        self.assertEqual(c.get("/api/companies")[0], 401)
        d = self.srv.client()
        self.assertEqual(d.post("/api/auth/login", {"email": f"auth{self.n}@example.com", "password": "wrong password"})[0], 403)
        s, b = d.post("/api/auth/login", {"email": f"AUTH{self.n}@example.com", "password": "correct horse battery"})
        self.assertEqual(s, 200, b)
        con = self.db()
        self.assertIsNone(D.row(con, "SELECT 1 FROM users WHERE password_hash LIKE '%correct horse%'"))
        self.assertTrue(D.row(con, "SELECT password_hash FROM users WHERE email = ?", (f"auth{self.n}@example.com",))["password_hash"].startswith("scrypt$"))

    def test_csrf_and_origin_required(self):
        c = self.user()
        s, _ = c.post("/api/companies", NEXORA_LIKE, csrf=False)
        self.assertEqual(s, 403)
        s, _ = c.post("/api/companies", NEXORA_LIKE, headers={"Origin": "https://evil.example"})
        self.assertEqual(s, 403)
        s, _ = c.req("POST", "/api/companies", None, headers={"Content-Type": "text/plain", "Content-Length": "2"})
        self.assertIn(s, (400, 415))

    # ------------------------------------------------------------ companies
    def test_create_and_manage_multiple_companies(self):
        c = self.user()
        a = self.company(c)
        b = self.company(c, company_name="Second Co Private Limited", incorporation_date="2023-04-10")
        s, body = c.get("/api/companies")
        self.assertEqual({x["id"] for x in body["companies"]}, {a, b})
        s, p = c.get(f"/api/companies/{a}")
        self.assertEqual(len(p["directors"]), 2)
        self.assertEqual(p["ownership"]["total"], 100)
        self.assertTrue(p["ownership"]["complete"])
        s, p = c.put(f"/api/companies/{a}", {"registered_city": "Bengaluru"})
        self.assertEqual(p["profile"]["company"]["registered_city"], "Bengaluru")
        s, p = c.get(f"/api/companies/{b}")
        self.assertIsNone(p["company"]["registered_city"])                      # independent companies

    def test_validation(self):
        c = self.user()
        bad = {**NEXORA_LIKE, "company_type": "OPC", "cin": "nope", "pin_code": "012345", "paid_up_share_capital": 200000,
               "incorporation_date": "2999-01-01",
               "directors": [{"full_name": "", "din": "123"}],
               "shareholders": [{"shareholder_name": "x", "shareholding_percentage": 70}, {"shareholder_name": "y", "shareholding_percentage": 40}],
               "financials": [{"financial_year": "2025-27", "data_status": "actual"}]}
        s, b = c.post("/api/companies", bad)
        self.assertEqual(s, 422)
        for f in ("company_type", "cin", "pin_code", "paid_up_share_capital", "incorporation_date", "directors[0].full_name",
                  "directors[0].din", "shareholders", "financials[0].financial_year"):
            self.assertIn(f, b["fields"], f)
        self.assertIn("One Person Company", b["fields"]["company_type"])
        s, b = c.post("/api/companies", {**NEXORA_LIKE, "company_name": "<script>alert(1)</script>\x00Co"})
        self.assertEqual(s, 201)
        self.assertNotIn("\x00", b["company"]["company_name"])                   # control chars stripped; output is escaped client-side

    def test_incomplete_ownership_allowed(self):
        c = self.user()
        cid = self.company(c, shareholders=[{"shareholder_name": "One", "shareholding_percentage": 60}])
        s, p = c.get(f"/api/companies/{cid}")
        self.assertFalse(p["ownership"]["complete"])
        self.assertIn("60", p["ownership"]["message"])
        s, b = c.post(f"/api/companies/{cid}/shareholders", {"shareholder_name": "Too much", "shareholding_percentage": 50})
        self.assertEqual(s, 422)
        q = c.get(f"/api/companies/{cid}/questionnaire")[1]
        self.assertIn("A_CORP_SHAREHOLDER", [x["id"] for x in q["questions"]])   # asked only because ownership is incomplete

    # ------------------------------------------------------------ isolation / access control
    def test_isolation_between_users(self):
        a, b = self.user("a"), self.user("b")
        cid = self.company(a)
        self.complete(a, cid)
        did = a.get(f"/api/companies/{cid}")[1]["directors"][0]["id"]
        for method, path, body in [
            ("GET", f"/api/companies/{cid}", None), ("PUT", f"/api/companies/{cid}", {"registered_city": "X"}),
            ("DELETE", f"/api/companies/{cid}", None), ("GET", f"/api/companies/{cid}/questionnaire", None),
            ("PUT", f"/api/companies/{cid}/questionnaire", {"answers": {"A_HOLDING": "yes"}}),
            ("POST", f"/api/companies/{cid}/assessments", {}), ("GET", f"/api/companies/{cid}/assessments/current", None),
            ("GET", f"/api/companies/{cid}/assessments/1", None), ("GET", f"/api/companies/{cid}/assessments/current/report.html", None),
            ("GET", f"/api/companies/{cid}/history", None), ("PUT", f"/api/companies/{cid}/directors/{did}", {"full_name": "Hijack"}),
            ("DELETE", f"/api/companies/{cid}/directors/{did}", None), ("POST", f"/api/companies/{cid}/directors", {"full_name": "X"}),
            ("PUT", f"/api/companies/{cid}/financials/2026-27", {"data_status": "unavailable"}),
            ("PUT", f"/api/companies/{cid}/compliance", {"obligation_id": "OB-POST-001", "cycle_key": "once", "completed_on": "2026-07-01"}),
            ("GET", "/api/admin/companies", None)]:
            s, _ = b.req(method, path, body)
            self.assertEqual(s, 404, (method, path))
        self.assertNotIn(cid, [x["id"] for x in b.get("/api/companies")[1]["companies"]])
        s, p = a.get(f"/api/companies/{cid}")
        self.assertEqual(p["directors"][0]["full_name"], "One")                  # untouched
        anon = self.srv.client()
        self.assertEqual(anon.get(f"/api/companies/{cid}")[0], 401)

    def test_cross_company_child_ids(self):
        c = self.user()
        a, b = self.company(c), self.company(c, company_name="Other Private Limited")
        did_b = c.get(f"/api/companies/{b}")[1]["directors"][0]["id"]
        s, _ = c.put(f"/api/companies/{a}/directors/{did_b}", {"full_name": "Moved"})
        self.assertEqual(s, 404)                                                  # a director id must belong to the company in the path

    # ------------------------------------------------------------ questionnaire + assessment
    def test_questionnaire_progress_and_not_sure(self):
        c = self.user()
        cid = self.company(c)
        q = c.get(f"/api/companies/{cid}/questionnaire")[1]
        self.assertEqual(q["answered"], 0)
        self.assertTrue(all(x["why"] for x in q["questions"]))
        self.assertFalse(any("fact" in x or "feeds" in x for x in q["questions"]))   # no internals sent to founders
        s, b = c.put(f"/api/companies/{cid}/questionnaire", {"answers": {"C_MSME_DUES": "unknown", "A_HOLDING": "no"}})
        self.assertEqual(b["questionnaire"]["answered"], 2)
        self.assertIsNotNone(b["questionnaire"]["last_updated"])
        s, b = c.put(f"/api/companies/{cid}/questionnaire", {"answers": {"A_HOLDING": "maybe"}})
        self.assertEqual(s, 422)
        s, b = c.put(f"/api/companies/{cid}/questionnaire", {"answers": {"B_NEW_SHARES": ["none", "ALLOTMENT_RIGHTS"]}})
        self.assertEqual(s, 422)
        res = c.post(f"/api/companies/{cid}/assessments")[1]
        self.assertEqual(res["version"], 1)
        view = c.get(f"/api/companies/{cid}/assessments/current")[1]
        msme = next(i for i in view["items"] if i["key"] == "OB-ANN-013")
        self.assertEqual(msme["status"], "INFORMATION_REQUIRED")
        self.assertIsNone(next(i for i in view["items"])["obligation_id"])        # internal IDs hidden from founders

    def test_frontend_results_are_ignored(self):
        c = self.user()
        cid = self.company(c)
        c.put(f"/api/companies/{cid}/questionnaire", {"answers": {"C_MSME_DUES": "unknown"}})
        s, b = c.post(f"/api/companies/{cid}/assessments")
        s, b = c.req("POST", f"/api/companies/{cid}/assessments", {"results": {"OB-ANN-013": "NOT_APPLICABLE"}, "summary": {}})
        view = c.get(f"/api/companies/{cid}/assessments/current")[1]
        self.assertEqual(next(i for i in view["items"] if i["key"] == "OB-ANN-013")["status"], "INFORMATION_REQUIRED")

    def test_full_flow_reassessment_and_history(self):
        c = self.user()
        cid = self.company(c)
        first = self.complete(c, cid)
        self.assertEqual(first["version"], 1)
        counts = first["summary"]["counts"]
        self.assertEqual(sum(counts.values()), 65)
        self.assertEqual(counts["INFORMATION_REQUIRED"], 0)
        # identical inputs: no new version
        again = c.post(f"/api/companies/{cid}/assessments/refresh")[1]
        self.assertFalse(again["created"])
        # a profile change triggers reassessment automatically
        s, b = c.put(f"/api/companies/{cid}/financials/2026-27", {"data_status": "actual", "turnover": 5_000_000, "other_income": 0,
                                                                   "paid_up_capital": 100000, "reserves_and_surplus": 0,
                                                                   "max_bank_borrowings": 0})
        self.assertEqual(s, 200, b)
        # a director resigns -> s.168 process becomes applicable
        did = b["profile"]["directors"][1]["id"]
        s, b = c.put(f"/api/companies/{cid}/directors/{did}", {"full_name": "Two", "din": "99000002", "status": "resigned",
                                                                "cessation_date": "2026-11-30", "appointment_date": "2026-06-15"})
        self.assertEqual(s, 200, b)
        ra = b["reassessment"]
        self.assertTrue(ra["created"])
        changed = {x["obligation_id"]: (x["from"], x["to"]) for x in ra["changes"]}
        self.assertEqual(changed["OB-EVT-002"], ("CONDITIONAL", "APPLICABLE"))
        hist = c.get(f"/api/companies/{cid}/history")[1]
        self.assertGreaterEqual(len(hist["versions"]), 2)
        self.assertTrue(any(h["key"] == "OB-EVT-002" and h["to"] == "APPLICABLE" for h in hist["changes"]))
        # older versions remain readable and unchanged
        v1 = c.get(f"/api/companies/{cid}/assessments/1")[1]
        self.assertEqual(next(i for i in v1["items"] if i["key"] == "OB-EVT-002")["status"], "CONDITIONAL")
        con = self.db()
        n1 = D.row(con, "SELECT COUNT(*) AS n FROM company_obligations o JOIN applicability_assessments a ON a.id = o.assessment_id "
                        "WHERE a.company_id = ? AND a.assessment_version = 1", (cid,))["n"]
        self.assertEqual(n1, 65)

    def test_compliance_records_survive_status_change(self):
        c = self.user()
        cid = self.company(c)
        self.complete(c, cid, {**ANSWERS, "C_MSME_DUES": "yes"})
        s, b = c.put(f"/api/companies/{cid}/compliance", {"obligation_id": "OB-ANN-013", "cycle_key": "2026-10-31", "completed_on": "2026-10-20"})
        self.assertEqual(s, 200, b)
        s, b = c.put(f"/api/companies/{cid}/questionnaire", {"answers": {"C_MSME_DUES": "no"}})
        self.assertTrue(b["reassessment"]["created"])
        recs = c.get(f"/api/companies/{cid}/compliance")[1]["records"]
        self.assertIn("OB-ANN-013", [r["obligation_id"] for r in recs])
        hist = c.get(f"/api/companies/{cid}/history")[1]
        h = next(x for x in hist["changes"] if x["key"] == "OB-ANN-013")
        self.assertEqual((h["from"], h["to"]), ("APPLICABLE", "NOT_APPLICABLE"))
        self.assertEqual(h["note"], "Your compliance records for this requirement are kept.")

    def test_questionnaire_compliance_answers_create_records(self):
        c = self.user()
        cid = self.company(c)
        self.complete(c, cid)
        recs = {(r["obligation_id"], r["cycle_key"]) for r in c.get(f"/api/companies/{cid}/compliance")[1]["records"]}
        self.assertIn(("OB-POST-001", "once"), recs)
        self.assertNotIn(("OB-POST-003", "once"), recs)       # answered "no"

    def test_report_download(self):
        c = self.user()
        cid = self.company(c, company_name="Report & <Co> Private Limited")
        self.complete(c, cid)
        s, body, h = c.get(f"/api/companies/{cid}/assessments/current/report.html", raw=True)
        self.assertEqual(s, 200)
        self.assertIn("attachment", h["Content-Disposition"])
        text = body.decode()
        self.assertIn("This assessment is based on the information provided by your company and the legal rules currently "
                      "available in the system. Requirements requiring additional information or professional interpretation "
                      "have been identified separately. This assessment is not a substitute for professional legal advice.", text)
        self.assertIn("Report &amp; &lt;Co&gt;", text)
        self.assertNotIn("<Co>", text)
        self.assertNotIn("OB-", text)                                            # no internal IDs

    # ------------------------------------------------------------ sample data
    def test_sample_data(self):
        c = self.user()
        own = self.company(c)
        s, b = c.post("/api/sample-data/load")
        self.assertEqual(s, 200, b)
        self.assertEqual(sorted(x["key"] for x in b["created"]), ["alpha", "nexora"])
        for x in b["created"]:
            self.assertEqual(sum(x["summary"].values()), 65)
        self.assertEqual(c.post("/api/sample-data/load")[1]["created"], [])       # idempotent
        names = [x["company_name"] for x in c.get("/api/companies")[1]["companies"]]
        self.assertEqual(len(names), 3)
        alpha = b["ids"]["alpha"]
        view = c.get(f"/api/companies/{alpha}/assessments/current")[1]
        st = {i["key"]: i["status"] for i in view["items"]}
        self.assertEqual(st["OB-ANN-015"], "INFORMATION_REQUIRED")               # net worth / profit not in the sample spec
        self.assertEqual(st["OB-POST-007"], "APPLICABLE")                        # a fund holds shares
        other = self.user("other")
        self.assertEqual(other.get(f"/api/companies/{alpha}")[0], 404)
        self.assertEqual(other.post("/api/sample-data/remove")[1]["removed"], 0)  # cannot remove someone else's samples
        s, b = c.post("/api/sample-data/remove")
        self.assertEqual(b["removed"], 2)
        ids = [x["id"] for x in c.get("/api/companies")[1]["companies"]]
        self.assertEqual(ids, [own])                                             # real data untouched
        con = self.db()
        self.assertIsNone(D.row(con, "SELECT 1 FROM company_obligations WHERE company_id = ?", (alpha,)))

    # ------------------------------------------------------------ admin
    def test_admin_access(self):
        c = self.user("adm")
        cid = self.company(c)
        self.complete(c, cid)
        self.assertEqual(c.get("/api/admin/companies")[0], 404)
        con = self.db()
        with D.transaction(con):
            con.execute("UPDATE users SET role = 'admin' WHERE email = ?", (f"user{self.n}adm@example.com",))
        s, b = c.get("/api/admin/companies")
        self.assertEqual(s, 200)
        s, b = c.get(f"/api/admin/companies/{cid}")
        self.assertIn("facts", b)
        self.assertIn("provenance", b)
        s, t = c.get(f"/api/admin/companies/{cid}/trace/OB-ANN-001")
        self.assertEqual(s, 200)
        node = t["trace"]["nodes"][1]
        self.assertEqual(node["condition"], "is_small_company()")
        self.assertTrue(node["inputs"])                                          # company input -> rule condition
        self.assertIn("thresholds", node)
        s, r = c.post("/api/admin/rule-test", {"obligation_id": "OB-ANN-014", "facts": {"entity_type": "PRIVATE_LIMITED",
                                                                                       "turnover_prev_fy": 2_000_000_000,
                                                                                       "max_bank_borrowings_prev_fy": 0}})
        self.assertEqual((s, r["phase2_status"]), (200, "APPLICABLE"))
        s, q = c.get("/api/admin/review-queue")
        self.assertEqual(s, 200)
        self.assertTrue(q["unverified_thresholds"])
        self.assertIsNotNone(D.row(con, "SELECT 1 FROM audit_log WHERE action = 'admin.view_trace'"))

    # ------------------------------------------------------------ integrity
    def test_database_integrity(self):
        c = self.user()
        cid = self.company(c)
        self.complete(c, cid)
        c.post("/api/sample-data/load")
        con = self.db()
        con.isolation_level = None
        self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        # one result per obligation per completed version; at most one draft per company
        bad = con.execute("SELECT a.id FROM applicability_assessments a WHERE a.assessment_status = 'completed' AND "
                          "(SELECT COUNT(*) FROM company_obligations o WHERE o.assessment_id = a.id) != 65").fetchall()
        self.assertEqual(bad, [])
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO company_obligations(id, company_id, assessment_id, legal_obligation_id, assessment_version, "
                        "applicability_status, applicability_reason, raw_outcome, evaluated_at, legal_review_status, research_status) "
                        "VALUES ('x', ?, (SELECT id FROM applicability_assessments WHERE company_id = ? LIMIT 1), 'OB-FAKE-999', 1, "
                        "'APPLICABLE', 'r', 'APPLIES', 't', 'x', 'x')", (cid, cid))
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("UPDATE company_obligations SET applicability_status = 'MAYBE' WHERE company_id = ?", (cid,))
        kb_rows = con.execute("SELECT COUNT(*) FROM kb_obligation_keys").fetchone()[0]
        self.assertEqual(kb_rows, 65)
        self.assertGreater(con.execute("SELECT COUNT(*) FROM audit_log WHERE company_id = ?", (cid,)).fetchone()[0], 0)


class RateLimits(unittest.TestCase):
    def test_login_rate_limit_and_lockout(self):
        srv = LiveServer(login_limit=(3, 300), register_limit=(2, 3600))
        try:
            c = srv.client()
            c.register("rl@example.com")
            srv.client().register("rl2@example.com")
            s, _ = srv.client().post("/api/auth/register", {"email": "rl3@example.com", "password": "long enough pw", "name": "x"})
            self.assertEqual(s, 429)
            codes = [srv.client().post("/api/auth/login", {"email": "rl@example.com", "password": "bad password!"})[0] for _ in range(4)]
            self.assertEqual(codes, [403, 403, 403, 429])
        finally:
            srv.close()

    def test_account_lockout_after_repeated_failures(self):
        srv = LiveServer()
        try:
            srv.client().register("lock@example.com")
            for _ in range(8):
                srv.client().post("/api/auth/login", {"email": "lock@example.com", "password": "bad password!"})
            s, b = srv.client().post("/api/auth/login", {"email": "lock@example.com", "password": "correct horse battery"})
            self.assertEqual(s, 429)                       # locked even with the right password, for 15 minutes
        finally:
            srv.close()


if __name__ == "__main__":
    unittest.main()
