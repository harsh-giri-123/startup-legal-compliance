"""Corporate events over HTTP: permissions are enforced by the server (never only by the page), companies and tenants are
isolated, the platform monitoring routes are closed to tenant users. Uses the sample data (Nexora Technologies)."""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase3"))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import join  # noqa: E402
from helpers3 import LiveServer, UploadClient  # noqa: E402

from server import db as D  # noqa: E402


class EventsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        mk = lambda: UploadClient(cls.srv.base)
        cls.owner, cls.other = mk(), mk()
        cls.owner.register("owner.ev@example.com", name="Owner")
        cls.other.register("other.ev@example.com", name="Other")
        cls.A = cls.owner.post("/api/sample-data/load")[1]["ids"]["nexora"]
        cls.B = cls.other.post("/api/sample-data/load")[1]["ids"]["nexora"]
        cls.viewer, cls.admin = mk(), mk()
        join(cls.owner, cls.viewer, "viewer.ev@example.com", "viewer", scope="all", name="Viewer")
        join(cls.owner, cls.admin, "admin.ev@example.com", "tenant_admin", scope="all", name="Admin")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def first_event(self, client, cid, **q):
        s, b = client.get(f"/api/companies/{cid}/events" + ("?" + "&".join(f"{k}={v}" for k, v in q.items()) if q else ""))
        self.assertEqual(s, 200, b)
        return b

    def test_dashboard_and_detail(self):
        d = self.first_event(self.owner, self.A)
        self.assertGreater(d["counts"]["total"], 0)                              # the sample data recorded events
        self.assertTrue(all(e["sample"] for e in d["events"]))
        self.assertTrue(d["can_process"])
        ev = d["events"][0]
        s, det = self.owner.get(f"/api/companies/{self.A}/events/{ev['id']}")
        self.assertEqual(s, 200)
        self.assertEqual(det["event"]["ref"], ev["ref"])
        self.assertTrue(det["history"] and det["processing"] is not None and det["relationships"])
        f = self.first_event(self.owner, self.A, category="directors")
        self.assertTrue(f["events"] and all(e["category"] == "directors" for e in f["events"]))
        s, types = self.owner.get("/api/event-types")
        self.assertEqual(s, 200)
        self.assertIn("director_appointed", [t["event_type"] for t in types["types"]])

    def test_roles(self):
        ev = self.first_event(self.owner, self.A)["events"][0]
        d = self.first_event(self.viewer, self.A)
        self.assertFalse(d["can_process"])
        s, det = self.viewer.get(f"/api/companies/{self.A}/events/{ev['id']}")
        self.assertEqual((s, det["actions"], det["can_retry"]), (200, [], False))
        self.assertEqual(self.viewer.post(f"/api/companies/{self.A}/events/{ev['id']}/retry", {})[0], 403)
        self.assertEqual(self.viewer.post(f"/api/companies/{self.A}/events/{ev['id']}/source/cancel", {"reason": "x"})[0], 403)
        self.assertEqual(self.admin.post(f"/api/companies/{self.A}/events/{ev['id']}/retry", {})[0], 422)   # allowed; nothing failed

    def test_isolation(self):
        evB = self.first_event(self.other, self.B)["events"][0]
        for path in (f"/api/companies/{self.B}/events", f"/api/companies/{self.B}/events/{evB['id']}",
                     f"/api/companies/{self.A}/events/{evB['id']}"):
            s, b = self.owner.get(path)
            self.assertEqual(s, 404, path)
            self.assertNotIn(evB["summary"], repr(b))
        for path in (f"/api/companies/{self.A}/events/{evB['id']}/retry", f"/api/companies/{self.A}/events/{evB['id']}/source/cancel"):
            self.assertEqual(self.owner.post(path, {})[0], 404, path)

    def test_platform_routes_closed_to_tenants(self):
        for c in (self.owner, self.admin, self.viewer):
            self.assertEqual(c.get("/api/admin/events")[0], 404)
        con = D.connect(self.srv.db)
        try:
            sid = D.row(con, "SELECT id FROM corporate_event_subscribers LIMIT 1", ())["id"]
        finally:
            con.close()
        self.assertEqual(self.owner.post(f"/api/admin/event-subscribers/{sid}", {"enabled": False})[0], 404)


if __name__ == "__main__":
    unittest.main()
