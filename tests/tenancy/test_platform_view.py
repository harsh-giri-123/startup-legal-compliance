"""Organisation switcher of platform administrators: read-only platform view of any active organisation.

Fixture: three organisations (Tenant A, B, C), each with the sample companies and one director whose name exists only in
that organisation; a platform administrator (platform_super_admin) who owns a fourth organisation; a platform support
account; ordinary owners. Every check goes through the HTTP API, as the browser does.
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase3"))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers3 import LiveServer, UploadClient  # noqa: E402

READ_ONLY = "platform_view_read_only"


class PlatformView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        mk = lambda: UploadClient(cls.srv.base)
        cls.owner, cls.t, cls.co, cls.marker = {}, {}, {}, {}
        for k in "ABC":
            c = mk()
            c.register(f"owner.{k.lower()}@example.com", name=f"Owner {k}")
            cls.owner[k], cls.t[k] = c, c.tenant
            c.put(f"/api/tenants/{cls.t[k]}", {"name": f"Tenant {k} Pvt Group"})
            ids = c.post("/api/sample-data/load")[1]["ids"]
            cls.co[k] = [ids["nexora"], ids["alpha"]]
            cls.marker[k] = f"Unique Director {k}{k}{k}"
            s, b = c.post(f"/api/companies/{ids['nexora']}/board", {"full_name": cls.marker[k], "appointment_date": dt.date.today().isoformat()})
            assert s in (200, 201), (s, b)
        cls.srv.idp.add_user("platform-admin.pv@example.com", "Platform Admin", roles=["platform_super_admin"])
        cls.adm = mk()
        cls.adm.register("platform-admin.pv@example.com", name="Platform Admin")
        cls.own = cls.adm.tenant
        cls.srv.idp.add_user("support.pv@example.com", "Support", roles=["platform_support"])
        cls.sup = mk()
        cls.sup.register("support.pv@example.com", name="Support")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def db(self):
        con = sqlite3.connect(self.srv.db)
        con.row_factory = sqlite3.Row
        return con

    def me(self, client, tenant=None):
        return client.get("/api/auth/me" + (f"?tenant={tenant}" if tenant else ""))[1]

    def view(self, k):
        s, b = self.adm.post(f"/api/admin/organisations/{self.t[k]}/view", {})
        self.assertEqual(s, 200, b)
        return b["tenant"]

    def directors_text(self, client, cid):
        s, b = client.get(f"/api/companies/{cid}/directors")
        self.assertEqual(s, 200, b)
        return str(b)

    # ---- the switcher list
    def test_list_is_for_platform_admins_only(self):
        s, b = self.adm.get("/api/admin/organisations")
        self.assertEqual(s, 200)
        names = {o["name"] for o in b["organisations"]}
        self.assertTrue({"Tenant A Pvt Group", "Tenant B Pvt Group", "Tenant C Pvt Group"} <= names)
        mine = next(o for o in b["organisations"] if o["id"] == self.own)
        self.assertTrue(mine["member"])
        self.assertNotIn("companies_list", str(b))                          # names and counts only
        s, b = self.adm.get("/api/admin/organisations?search=tenant%20b")
        self.assertEqual([o["name"] for o in b["organisations"]], ["Tenant B Pvt Group"])
        for c in (self.owner["A"], self.sup):                               # tenant owner, platform support
            self.assertEqual(c.get("/api/admin/organisations")[0], 404)
            self.assertIn(c.post(f"/api/admin/organisations/{self.t['B']}/view", {})[0], (403, 404))   # support: writes refused by the admin gate

    # ---- switching between three organisations never shows another organisation's records
    def test_switching_between_three_tenants_is_isolated(self):
        for k in "ABC":
            entry = self.view(k)
            self.assertEqual((entry["id"], entry["platform_view"], entry["my_role"]), (self.t[k], True, "platform_viewer"))
            me = self.me(self.adm, self.t[k])
            viewed = [t for t in me["tenants"] if t["platform_view"]]
            self.assertEqual([t["id"] for t in viewed], [self.t[k]])          # exactly one viewed organisation at a time
            s, cs = self.adm.get(f"/api/companies?tenant={self.t[k]}")
            self.assertEqual(s, 200)
            self.assertEqual({c["id"] for c in cs["companies"]}, set(self.co[k]))
            self.assertEqual({c["organisation_id"] for c in cs["companies"]}, {self.t[k]})
            text = self.directors_text(self.adm, self.co[k][0])
            self.assertIn(self.marker[k], text)
            for other in "ABC":
                if other != k:
                    self.assertNotIn(self.marker[other], text)
                    self.assertNotIn(self.co[other][0], str(cs))
            s, d = self.adm.get(f"/api/tenants/{self.t[k]}")
            self.assertEqual((s, d["platform_view"]), (200, True))
        s, cs = self.adm.get("/api/companies")                              # no organisation chosen: own memberships only
        self.assertFalse({c["id"] for c in cs["companies"]} & set(self.co["A"] + self.co["B"] + self.co["C"]))

    def test_permissions_are_read_only(self):
        e = self.view("A")
        self.assertFalse({"tenant.update", "tenant.users.manage", "company.update", "governance.manage", "documents.manage",
                          "compliance.update", "company.create"} & set(e["permissions"]))
        self.assertTrue({"company.read", "governance.read", "documents.read", "tenant.users.read", "audit_logs.read"} <= set(e["permissions"]))
        cid = self.co["A"][0]
        for method, path, body in (("POST", f"/api/companies/{cid}/board", {"full_name": "Intruder", "appointment_date": dt.date.today().isoformat()}),
                                   ("PUT", f"/api/companies/{cid}", {"company_name": "Renamed"}),
                                   ("POST", f"/api/companies/{cid}/meetings", {"meeting_type": "board", "title": "x", "meeting_date": "2026-01-01"}),
                                   ("POST", f"/api/companies/{cid}/templates/TPL-LETTER/generate", {}),
                                   ("PUT", f"/api/tenants/{self.t['A']}", {"name": "Hijacked"}),
                                   ("POST", f"/api/tenants/{self.t['A']}/invitations", {"email": "x@example.com", "role": "viewer"}),
                                   ("DELETE", f"/api/tenants/{self.t['A']}/users/{self.me(self.owner['A'])['user']['id']}", None)):
            s, b = self.adm.req(method, path, body)
            self.assertEqual((s, b.get("reason")), (403, READ_ONLY), (method, path, b))
        s, _ = self.adm.post("/api/sample-data/load", {"tenant_id": self.t["A"]})
        self.assertIn(s, (403, 404))                                         # no company creation in a viewed organisation
        text = self.directors_text(self.owner["A"], cid)
        self.assertNotIn("Intruder", text)
        self.assertEqual(self.me(self.owner["A"])["tenants"][0]["name"], "Tenant A Pvt Group")

    def test_admin_keeps_own_role_and_platform_rights(self):
        me = self.me(self.adm, self.t["B"])
        own = next(t for t in me["tenants"] if t["id"] == self.own)
        self.assertEqual((own["my_role"], own["platform_view"]), ("tenant_owner", False))   # not downgraded in their own organisation
        self.assertIn("company.create", own["permissions"])
        self.assertEqual(self.adm.get("/api/admin/companies")[0], 200)                       # platform administration still works
        self.assertEqual(self.adm.post(f"/api/admin/organisations/{self.own}/view", {})[1]["tenant"]["platform_view"], False)

    def test_switches_are_audited_in_the_viewed_organisation(self):
        self.view("C")
        ev = self.owner["C"].get(f"/api/tenants/{self.t['C']}/audit")[1]["events"]
        hit = [e for e in ev if e["action"] == "platform.view_organisation"]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["user_email"], "platform-admin.pv@example.com")
        self.assertFalse([e for e in self.owner["B"].get(f"/api/tenants/{self.t['B']}/audit")[1]["events"]
                          if e["action"] == "platform.view_organisation" and e.get("resource_id") == self.t["C"]])

    def test_ordinary_users_cannot_use_platform_view(self):
        a = self.owner["A"]
        me = self.me(a, self.t["B"])
        self.assertEqual([t["id"] for t in me["tenants"]], [self.t["A"]])   # ?tenant= of another organisation is ignored
        self.assertEqual(a.get(f"/api/companies?tenant={self.t['B']}")[0], 404)
        self.assertEqual(a.get(f"/api/companies/{self.co['B'][0]}")[0], 404)
        self.assertEqual(a.get(f"/api/tenants/{self.t['B']}")[0], 404)
        self.assertEqual(self.sup.get(f"/api/companies/{self.co['B'][0]}")[0], 404)          # platform support: no platform view

    def test_suspended_organisation_cannot_be_opened(self):
        con = self.db()
        with con:
            con.execute("UPDATE organisations SET status = 'suspended' WHERE id = ?", (self.t["C"],))
        try:
            s, b = self.adm.post(f"/api/admin/organisations/{self.t['C']}/view", {})
            self.assertEqual(s, 422)
            row = next(o for o in self.adm.get("/api/admin/organisations")[1]["organisations"] if o["id"] == self.t["C"])
            self.assertEqual((row["status"], row["can_open"]), ("suspended", False))
            self.assertFalse([t for t in self.me(self.adm, self.t["C"])["tenants"] if t["id"] == self.t["C"]])
            self.assertEqual(self.adm.get(f"/api/companies/{self.co['C'][0]}")[0], 404)
            self.assertEqual(self.adm.get(f"/api/companies?tenant={self.t['C']}")[0], 404)
        finally:
            with con:
                con.execute("UPDATE organisations SET status = 'active' WHERE id = ?", (self.t["C"],))
            con.close()
        self.assertEqual(self.adm.post(f"/api/admin/organisations/{self.t['C']}/view", {})[0], 200)
        self.assertEqual(self.adm.post("/api/admin/organisations/" + "0" * 32 + "/view", {})[0], 404)

    def test_removed_platform_role_ends_platform_view(self):
        sub = self.srv.idp.sub_for("platform-admin.pv@example.com")
        con = self.db()
        uid = con.execute("SELECT id FROM users WHERE email = 'platform-admin.pv@example.com'").fetchone()[0]
        with con:
            con.execute("UPDATE users SET platform_roles = '' WHERE id = ?", (uid,))
        try:
            self.assertEqual(self.adm.get(f"/api/companies/{self.co['A'][0]}")[0], 404)
            self.assertEqual(self.adm.get("/api/admin/organisations")[0], 404)
        finally:
            with con:
                con.execute("UPDATE users SET platform_roles = 'platform_super_admin' WHERE id = ?", (uid,))
            con.close()
        self.assertTrue(sub)


if __name__ == "__main__":
    unittest.main()
