"""Part 16 security + integration: isolation, document access, role permissions, uploads, calendar, notifications, sample data."""
from __future__ import annotations

import os
import unittest

from helpers3 import PDF, PNG, LiveServer, UploadClient
from helpers import join

from server import calendar_svc as CAL
from server import evidence as EV


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.a = UploadClient(cls.srv.base)
        cls.a.register("a@example.com", name="Anita")
        s, b = cls.a.post("/api/sample-data/load")
        assert s == 200, b
        cls.cid = {c["key"]: c["id"] for c in b["created"]}["nexora"]
        cls.alpha = {c["key"]: c["id"] for c in b["created"]}["alpha"]
        cls.b = UploadClient(cls.srv.base)
        cls.b.register("b@example.com", name="Bala")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def tasks(self, cid=None, c=None):
        s, b = (c or self.a).get(f"/api/companies/{cid or self.cid}/tasks")
        self.assertEqual(s, 200, b)
        return b["tasks"]

    def find(self, key, cid=None):
        return next(t for t in self.tasks(cid) if t["key"] == key and t["status"] not in ("not_required",))

    # ------------------------------------------------------------ basics
    def test_dashboard_and_task_detail_have_no_internal_ids_on_main_list(self):
        s, d = self.a.get(f"/api/companies/{self.cid}/dashboard")
        self.assertEqual(s, 200)
        self.assertEqual(set(d["counts"]), {"action_required", "due_soon", "overdue", "completed"})
        att = d["attention"][0]
        self.assertTrue(att["title"] and "OB-" not in att["title"] and "DL-" not in att["title"])
        t = self.find("OB-POST-003")
        s, det = self.a.get(f"/api/companies/{self.cid}/tasks/{t['id']}")
        self.assertEqual(s, 200)
        self.assertIn("INC-20A", det["legal"]["forms"])
        self.assertTrue(det["instructions"])
        self.assertTrue(any("does not file anything" in x for x in det["instructions"]))
        self.assertEqual(det["deadline"]["steps"][0]["rule_id"], "DL-INC20A")   # inside legal details only

    def test_sample_data_is_simulated_and_marked(self):
        done = [t for t in self.tasks() if t["status"] == "completed"]
        self.assertTrue(done)
        self.assertTrue(all(t["is_simulated"] or t["completion_source"] == "sample" for t in done))
        s, docs = self.a.get(f"/api/companies/{self.cid}/evidence")
        self.assertTrue(docs["documents"] and all(d["is_sample"] for d in docs["documents"]))
        self.assertFalse(any(d["document_category"] == "filing_acknowledgement" for d in docs["documents"]))
        s, n = self.a.get("/api/notifications")
        self.assertTrue(n["items"] and all(x["is_sample"] for x in n["items"]))

    # ------------------------------------------------------------ isolation
    def test_other_user_cannot_see_or_touch_anything(self):
        t = self.find("OB-POST-003")
        s, docs = self.a.get(f"/api/companies/{self.cid}/evidence")
        eid = docs["documents"][0]["id"]
        for path in (f"/api/companies/{self.cid}/tasks", f"/api/companies/{self.cid}/dashboard", f"/api/companies/{self.cid}/tasks/{t['id']}",
                     f"/api/companies/{self.cid}/evidence/{eid}/download", f"/api/companies/{self.cid}/calendar/export.csv",
                     f"/api/companies/{self.cid}/compliance-history", f"/api/companies/{self.cid}/members"):
            s, _ = self.b.get(path, raw=True)[:2]
            self.assertEqual(s, 404, path)
        s, _ = self.b.put(f"/api/companies/{self.cid}/tasks/{t['id']}/status", {"status": "in_progress"})
        self.assertEqual(s, 404)
        s, _ = self.b.upload(f"/api/companies/{self.cid}/tasks/{t['id']}/evidence?name=x.pdf&category=other", PDF)
        self.assertEqual(s, 404)
        # a task id of another company, under one's own company, is also not found
        s, own = self.b.post("/api/companies", {"company_name": "Bala Co Private Limited", "company_type": "PRIVATE_LIMITED", "incorporation_date": "2026-01-10"})
        self.assertEqual(s, 201, own)
        s, _ = self.b.get(f"/api/companies/{own['company']['id']}/tasks/{t['id']}")
        self.assertEqual(s, 404)
        s, _ = self.b.get(f"/api/companies/{own['company']['id']}/evidence/{eid}/download", raw=True)[:2]
        self.assertEqual(s, 404)

    # ------------------------------------------------------------ uploads
    def test_upload_validation_and_download(self):
        t = self.find("OB-POST-003")
        base = f"/api/companies/{self.cid}/tasks/{t['id']}/evidence"
        s, _ = self.a.upload(base + "?name=a.pdf&category=other", PDF, csrf=False)
        self.assertEqual(s, 403)
        s, _ = self.a.upload(base + "?name=a.pdf&category=other", PDF, ctype="application/json")
        self.assertIn(s, (400, 415))
        s, b = self.a.upload(base + "?name=invoice.pdf&category=other", b"MZ\x90\x00 fake exe")
        self.assertEqual(s, 422)
        s, b = self.a.upload(base + "?name=photo.pdf&category=other", PNG)
        self.assertEqual(s, 422, b)                                   # content is PNG, name says PDF
        s, b = self.a.upload(base + "?name=big.pdf&category=other", PDF + b"0" * (EV.MAX_BYTES + 1))
        self.assertEqual(s, 413)
        s, b = self.a.upload(base + "?name=ack%20(1).pdf&category=filing_acknowledgement&description=Challan", PDF)
        self.assertEqual(s, 201, b)
        s, body, h = self.a.get(f"/api/companies/{self.cid}/evidence/{b['id']}/download", raw=True)
        self.assertEqual((s, body), (200, PDF))
        self.assertTrue(h["Content-Disposition"].startswith("attachment"))
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        s, body, h = self.a.get(f"/api/companies/{self.cid}/evidence/{b['id']}/preview", raw=True)
        self.assertTrue(h["Content-Disposition"].startswith("inline"))
        s, _ = self.a.delete(f"/api/companies/{self.cid}/evidence/{b['id']}")
        self.assertEqual(s, 200)
        s, _ = self.a.get(f"/api/companies/{self.cid}/evidence/{b['id']}/download", raw=True)[:2]
        self.assertEqual(s, 404)
        s, det = self.a.get(f"/api/companies/{self.cid}/tasks/{t['id']}")
        self.assertIn("evidence.deleted", [h["action"] for h in det["history"]])

    def test_sniffing(self):
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("[Content_Types].xml", "<x/>")
            z.writestr("word/document.xml", "<x/>")
        self.assertEqual(EV.sniff(buf.getvalue()), "docx")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("evil.sh", "rm -rf /")
        self.assertIsNone(EV.sniff(buf.getvalue()))
        self.assertEqual(EV.clean_name("../../etc/passwd"), "passwd")

    # ------------------------------------------------------------ roles
    def test_roles_and_permissions(self):
        c = UploadClient(self.srv.base)
        uid = join(self.a, c, "c@example.com", "company_director", name="Chitra")
        t = next(x for x in self.tasks(self.alpha) if x["status"] in ("not_started", "in_progress") and x["type"] != "review")
        s, _ = c.put(f"/api/companies/{self.alpha}/tasks/{t['id']}/status", {"status": "in_progress"})
        self.assertEqual(s, 403)                                      # not assigned to her
        s, _ = c.post(f"/api/companies/{self.alpha}/tasks/{t['id']}/notes", {"note": "I can help with this."})
        self.assertEqual(s, 201)
        tenant = self.a.tenant
        s, _ = c.post(f"/api/tenants/{tenant}/invitations", {"email": "b@example.com", "role": "company_director", "company_scope": "all"})
        self.assertEqual(s, 403)
        s, _ = c.put(f"/api/companies/{self.alpha}", {"employee_count": 5})
        self.assertEqual(s, 403)
        s, _ = c.put(f"/api/companies/{self.alpha}/tasks/{t['id']}/assignee", {"kind": "user", "id": uid})
        self.assertEqual(s, 403)
        s, _ = self.a.put(f"/api/companies/{self.alpha}/tasks/{t['id']}/assignee", {"kind": "user", "id": uid})
        self.assertEqual(s, 200)
        s, _ = c.put(f"/api/companies/{self.alpha}/tasks/{t['id']}/status", {"status": "in_progress"})
        self.assertEqual(s, 200)
        s, n = c.get("/api/notifications")
        self.assertTrue(any(x["notification_type"] == "task_assigned" for x in n["items"]))
        s, _ = self.a.delete(f"/api/tenants/{tenant}/users/{uid}")
        self.assertEqual(s, 200)
        s, _ = c.get(f"/api/companies/{self.alpha}/tasks")
        self.assertEqual(s, 404)

    # ------------------------------------------------------------ calendar, history, notifications, admin
    def test_calendar_and_exports(self):
        s, m = self.a.get(f"/api/companies/{self.cid}/calendar/month?year=2026&month=12")
        self.assertEqual(s, 200)
        self.assertTrue(all(e["due_date"].startswith("2026-12") for e in m["events"]))
        self.assertTrue({"red", "orange"} & {e["colour"] for e in m["events"]})
        s, y = self.a.get(f"/api/companies/{self.cid}/calendar/year?year=2027")
        self.assertEqual(len(y["months"]), 12)
        for fmt, ctype, magic in (("csv", "text/csv", "﻿Task".encode()), ("ics", "text/calendar", b"BEGIN:VCALENDAR"), ("pdf", "application/pdf", b"%PDF-")):
            s, body, h = self.a.get(f"/api/companies/{self.cid}/calendar/export.{fmt}", raw=True)
            self.assertEqual(s, 200)
            self.assertTrue(h["Content-Type"].startswith(ctype))
            self.assertTrue(body.startswith(magic), fmt)
        self.assertEqual(CAL._safe("=HYPERLINK(1)"), "'=HYPERLINK(1)")

    def test_calendar_timeline(self):
        """Timeline rows are the calendar's task records: same ids, due dates and colours. A bar (window) exists only
        where the stored deadline calculation has a trigger before the due date; nothing else gets a start date."""
        s, t = self.a.get(f"/api/companies/{self.cid}/calendar/timeline?start=2026-04-01&end=2027-03-31")
        self.assertEqual(s, 200, t)
        self.assertEqual((t["start"], t["end"]), ("2026-04-01", "2027-03-31"))
        self.assertTrue(t["events"])
        by_id = {e["id"]: e for e in self.tasks() if e["due_date"]}
        for e in t["events"]:
            self.assertEqual(e["due_date"], by_id[e["id"]]["due_date"])      # statutory due date untouched
            self.assertGreaterEqual(e["due_date"], "2026-04-01")
            w = e["window"]
            if w:
                self.assertLess(w["start"], e["due_date"])
                self.assertLessEqual(w["start"], "2027-03-31")
        self.assertTrue(any(e["window"] for e in t["events"]), "half-yearly board meetings have a statutory window")
        s, m = self.a.get(f"/api/companies/{self.cid}/calendar/month?year=2026&month=12")
        tl_dec = {e["id"]: e["colour"] for e in t["events"] if e["due_date"].startswith("2026-12")}
        self.assertEqual(tl_dec, {e["id"]: e["colour"] for e in m["events"]})   # same records, same colours
        # bad or oversized ranges fall back to safe defaults instead of failing
        s, t2 = self.a.get(f"/api/companies/{self.cid}/calendar/timeline?start=junk&end=2099-01-01")
        self.assertEqual(s, 200)
        self.assertLessEqual(t2["end"][:4], str(int(t2["start"][:4]) + 4))
        s, _ = self.b.get(f"/api/companies/{self.cid}/calendar/timeline")
        self.assertEqual(s, 404)                                              # another organisation's company

    def test_assignee_filter(self):
        s, b = self.a.get(f"/api/companies/{self.cid}/tasks?status=__none")
        opts = b["filters"]["assignees"]
        self.assertEqual(opts[0]["value"], "none")
        rows = self.tasks()
        assigned = next(r for r in rows if r["assigned_user_id"] or r["assigned_director_id"])
        key = f"user:{assigned['assigned_user_id']}" if assigned["assigned_user_id"] else f"director:{assigned['assigned_director_id']}"
        s, f = self.a.get(f"/api/companies/{self.cid}/tasks?assignee={key}")
        self.assertTrue(f["tasks"] and all(r["assignee"] == assigned["assignee"] for r in f["tasks"]))
        s, n = self.a.get(f"/api/companies/{self.cid}/tasks?assignee=none")
        self.assertTrue(all(not r["assigned_user_id"] and not r["assigned_director_id"] for r in n["tasks"]))
        self.assertLessEqual(len(f["tasks"]) + len(n["tasks"]), len(rows))
        s, x = self.a.get(f"/api/companies/{self.cid}/tasks?assignee=bogus:1")
        self.assertEqual(x["tasks"], [])
        s, body, h = self.a.get(f"/api/companies/{self.cid}/calendar/export.csv?assignee=none", raw=True)
        self.assertEqual(s, 200)

    def test_history_and_notifications_endpoints(self):
        s, h = self.a.get(f"/api/companies/{self.cid}/compliance-history")
        self.assertEqual(s, 200)
        self.assertTrue({"task.generated", "deadline.assigned"} <= {x["action"] for x in h["history"]})
        s, p = self.a.put("/api/notifications/preferences", {"reminder_days": "20,5", "due_soon_days": 14})
        self.assertEqual((s, p["reminder_days_list"], p["due_soon_days"]), (200, [20, 5], 14))
        s, r = self.a.post("/api/notifications/read", {})
        self.assertEqual((s, r["unread"]), (200, 0))

    def test_admin_job_routes_hidden_from_founders(self):
        s, _ = self.a.get("/api/admin/jobs")
        self.assertEqual(s, 404)

    def test_zz_sample_removal_deletes_files(self):
        root = os.path.join(os.path.dirname(self.srv.db), "evidence")
        self.assertTrue(os.listdir(root))
        s, _ = self.a.post("/api/sample-data/remove")
        self.assertEqual(s, 200)
        self.assertEqual([d for d in os.listdir(root) if d in (self.cid, self.alpha)], [])


if __name__ == "__main__":
    unittest.main()
