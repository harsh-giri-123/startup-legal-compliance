"""Tenant isolation, company-level access and RBAC, tested with direct API requests (never through the UI).

Fixture: 2 organisations, 4 companies, 9 users in 8 roles.
  Tenant A ("Alpha Group"): companies A1 (Nexora sample) and A2 (Alpha sample)
      ownerA (tenant_owner), adminA (tenant_admin), cmA (compliance_manager, A1 only), lpA (legal_professional, A2 only),
      empA (compliance_employee, A2 only), audA (auditor, A1 only), viewA (viewer, A1 only)
  Tenant B ("Beta Startup"): company B1 (Nexora sample), B2 (Alpha sample)
      ownerB (tenant_owner), dirB (company_director, all companies)
"""
from __future__ import annotations

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase3"))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import join  # noqa: E402
from helpers3 import PDF, LiveServer, UploadClient  # noqa: E402

from server import db as D  # noqa: E402

OK = range(200, 300)
REFUSED = {400, 403, 404, 405, 413, 415, 422}
SAMPLE_VALUES = {r"(\d{4}-\d{2})": "2025-26", r"(\d{1,6})": "1", r"(OB-[A-Z]+-\d{3})": "OB-ANN-001", r"([A-Za-z0-9-]{1,20})": "2025-26",
                 r"([a-z_]{3,20})": "approve", r"([a-z_]{3,40})": "viewer", r"(TPL-[A-Z0-9-]{3,30})": "TPL-BOARD-MINUTES"}


def concrete(pattern, first_id, other_id):
    """A real path for a route regex: the first id is the company, later ids are another tenant's or random."""
    p = pattern[1:-1]
    p = p.replace("([0-9a-f]{32})", first_id, 1).replace("([0-9a-f]{32})", other_id)
    for g, v in SAMPLE_VALUES.items():
        p = p.replace(g, v)
    p = re.sub(r"\(([^()|]+)\|[^()]*\)", r"\1", p)           # alternatives: take the first
    return p.replace("\\", "")


class Isolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        mk = lambda: UploadClient(cls.srv.base)
        cls.ownerA, cls.ownerB = mk(), mk()
        cls.ownerA.register("owner.a@example.com", name="Owner A")
        cls.ownerB.register("owner.b@example.com", name="Owner B")
        cls.tA, cls.tB = cls.ownerA.tenant, cls.ownerB.tenant
        a = cls.ownerA.post("/api/sample-data/load")[1]["ids"]
        b = cls.ownerB.post("/api/sample-data/load")[1]["ids"]
        cls.A1, cls.A2, cls.B1, cls.B2 = a["nexora"], a["alpha"], b["nexora"], b["alpha"]
        cls.u = {}
        for key, role, scope, comps in (("adminA", "tenant_admin", "all", []), ("cmA", "compliance_manager", "assigned", [cls.A1]),
                                        ("lpA", "legal_professional", "assigned", [cls.A2]), ("empA", "compliance_employee", "assigned", [cls.A2]),
                                        ("audA", "auditor", "assigned", [cls.A1]), ("viewA", "viewer", "assigned", [cls.A1])):
            c = mk()
            uid = join(cls.ownerA, c, f"{key.lower()}@example.com", role, scope=scope, companies=[{"company_id": x} for x in comps], name=key)
            setattr(cls, key, c)
            cls.u[key] = uid
        cls.dirB = mk()
        cls.u["dirB"] = join(cls.ownerB, cls.dirB, "dirb@example.com", "company_director", name="dirB")
        # a document and a report in tenant B
        cls.tB1 = cls.task(cls.ownerB, cls.B1)
        s, b = cls.ownerB.upload(f"/api/companies/{cls.B1}/tasks/{cls.tB1}/evidence?name=board.pdf&category=other", PDF)
        assert s == 201, (s, b)
        cls.evB = b["id"]

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    @staticmethod
    def task(c, cid, assigned_to=None):
        s, b = c.get(f"/api/companies/{cid}/tasks?status=open")
        assert s == 200, (s, b)
        return next(t["id"] for t in b["tasks"] if t["type"] != "review" and (assigned_to is None or t.get("assigned_user_id") == assigned_to))

    def db(self):
        return D.connect(self.srv.db)

    # ------------------------------------------------------------ mandatory: cross-tenant
    def test_tenant_a_cannot_access_tenant_b_company_on_any_route(self):
        from server.api import ROUTES
        tested = 0
        before = self.db().execute("SELECT COUNT(*) FROM audit_log WHERE organisation_id = ?", (self.tB,)).fetchone()[0]
        for method, rx, fn, auth, admin in ROUTES:
            if "/api/companies/([0-9a-f]{32})" not in rx.pattern:
                continue
            for other in (self.evB, "0" * 32):
                path = concrete(rx.pattern, self.B1, other)
                body = None if method in ("GET", "DELETE") else {}
                s, b = self.ownerA.req(method, path, body)
                self.assertIn(s, REFUSED, f"{method} {path} -> {s}")
                self.assertNotIn(b"Nexora", b if isinstance(b, bytes) else repr(b).encode(), path)
                tested += 1
        self.assertGreater(tested, 150)
        after = self.db().execute("SELECT COUNT(*) FROM audit_log WHERE organisation_id = ?", (self.tB,)).fetchone()[0]
        self.assertEqual(before, after)                                 # nothing was written in tenant B

    def test_tenant_a_cannot_retrieve_tenant_b_compliance_records(self):
        for p in (f"/api/companies/{self.B1}/tasks", f"/api/companies/{self.B1}/tasks/{self.tB1}", f"/api/companies/{self.B1}/dashboard",
                  f"/api/companies/{self.B1}/compliance", f"/api/companies/{self.B1}/compliance-history"):
            self.assertEqual(self.ownerA.get(p)[0], 404, p)
        # B's task id under A's own company: the child id is looked up inside A only
        self.assertEqual(self.ownerA.get(f"/api/companies/{self.A1}/tasks/{self.tB1}")[0], 404)
        self.assertEqual(self.ownerA.put(f"/api/companies/{self.A1}/tasks/{self.tB1}/status", {"status": "in_progress"})[0], 404)

    def test_tenant_a_cannot_access_tenant_b_documents(self):
        for p in (f"/api/companies/{self.B1}/evidence/{self.evB}/download", f"/api/companies/{self.A1}/evidence/{self.evB}/download",
                  f"/api/companies/{self.B1}/evidence/{self.evB}/preview", f"/api/companies/{self.B1}/evidence"):
            s, body, _ = self.ownerA.req("GET", p, raw=True)
            self.assertEqual(s, 404, p)
            self.assertFalse(body.startswith(b"%PDF"))
        self.assertEqual(self.ownerA.delete(f"/api/companies/{self.A1}/evidence/{self.evB}")[0], 404)
        self.assertEqual(self.ownerB.req("GET", f"/api/companies/{self.B1}/evidence/{self.evB}/download", raw=True)[0], 200)

    def test_tenant_a_cannot_retrieve_tenant_b_reports(self):
        for p in (f"/api/companies/{self.B1}/assessments/current/report.html", f"/api/companies/{self.B1}/calendar/export.pdf",
                  f"/api/companies/{self.B1}/calendar/export.csv", f"/api/companies/{self.B1}/assessments/current"):
            self.assertEqual(self.ownerA.req("GET", p, raw=True)[0], 404, p)
        self.assertEqual(self.ownerB.req("GET", f"/api/companies/{self.B1}/calendar/export.pdf", raw=True)[0], 200)

    def test_tenant_id_in_requests_cannot_reach_another_organisation(self):
        oa = self.ownerA
        for method, path, body in (("GET", f"/api/tenants/{self.tB}", None), ("PUT", f"/api/tenants/{self.tB}", {"name": "Pwned"}),
                                   ("GET", f"/api/tenants/{self.tB}/users", None), ("GET", f"/api/tenants/{self.tB}/audit", None),
                                   ("POST", f"/api/tenants/{self.tB}/invitations", {"email": "owner.a@example.com", "role": "tenant_owner"}),
                                   ("POST", f"/api/tenants/{self.tB}/companies", {"company_name": "X Private Limited", "company_type": "PRIVATE_LIMITED"}),
                                   ("PUT", f"/api/tenants/{self.tB}/users/{self.u['dirB']}", {"status": "suspended"}),
                                   ("DELETE", f"/api/tenants/{self.tB}/users/{self.u['dirB']}", None),
                                   ("GET", f"/api/tenants/{self.tB}/companies/{self.B1}/people", None),
                                   ("PUT", f"/api/tenants/{self.tB}/roles/viewer", {"permissions": {"compliance.update": True}}),
                                   ("GET", f"/api/companies?tenant={self.tB}", None), ("GET", f"/api/sample-data?tenant={self.tB}", None)):
            s, _ = oa.req(method, path, body)
            self.assertEqual(s, 404, f"{method} {path}")
        # tenant_id in a body is only a choice among the user's own organisations
        s, _ = oa.post("/api/companies", {"company_name": "Sneaky Private Limited", "company_type": "PRIVATE_LIMITED", "tenant_id": self.tB})
        self.assertEqual(s, 404)
        s, c = oa.post(f"/api/tenants/{self.tA}/companies", {"company_name": "Body Tenant Private Limited", "company_type": "PRIVATE_LIMITED",
                                                              "tenant_id": self.tB})
        self.assertIn(s, (201, 404))
        con = self.db()
        self.assertIsNone(D.row(con, "SELECT 1 FROM companies WHERE organisation_id = ? AND company_name LIKE '%Sneaky%' OR "
                                     "(organisation_id = ? AND company_name LIKE 'Body Tenant%')", (self.tB, self.tB)))
        self.assertEqual(D.row(con, "SELECT name FROM organisations WHERE id = ?", (self.tB,))["name"], "Owner B's organisation")

    def test_listings_and_search_do_not_leak(self):
        names = {c["id"] for c in self.ownerA.get("/api/companies")[1]["companies"]}
        self.assertTrue({self.A1, self.A2} <= names)
        self.assertFalse({self.B1, self.B2} & names)
        self.assertEqual([t["id"] for t in self.ownerA.get("/api/tenants")[1]["tenants"]], [self.tA])
        ev = self.ownerA.get(f"/api/tenants/{self.tA}/audit?limit=500")[1]["events"]
        self.assertTrue(ev)
        self.assertFalse(any(e["company_id"] in (self.B1, self.B2) for e in ev))
        con = self.db()
        b_users = {r["user_id"] for r in D.rows(con, "SELECT user_id FROM organisation_members WHERE organisation_id = ?", (self.tB,))}
        self.assertFalse(any(e["user_id"] in b_users for e in ev))
        n = self.ownerA.get("/api/notifications")[1]["items"]
        self.assertFalse(any(x["company_id"] in (self.B1, self.B2) for x in n))

    # ------------------------------------------------------------ mandatory: company level and roles
    def test_employee_cannot_access_unassigned_company(self):
        self.assertEqual(self.empA.get(f"/api/companies/{self.A1}")[0], 404)
        self.assertEqual(self.empA.get(f"/api/companies/{self.A1}/tasks")[0], 404)
        self.assertEqual(self.empA.get(f"/api/companies/{self.A2}")[0], 200)
        self.assertEqual({c["id"] for c in self.empA.get("/api/companies")[1]["companies"]}, {self.A2})
        self.assertEqual(self.cmA.get(f"/api/companies/{self.A2}")[0], 404)
        self.assertEqual(self.lpA.get(f"/api/companies/{self.A1}")[0], 404)

    def test_viewer_cannot_modify(self):
        v, t = self.viewA, self.task(self.ownerA, self.A1)
        for method, path, body in (("PUT", f"/api/companies/{self.A1}", {"employee_count": 3}),
                                   ("PUT", f"/api/companies/{self.A1}/tasks/{t}/status", {"status": "in_progress"}),
                                   ("POST", f"/api/companies/{self.A1}/tasks/{t}/notes", {"note": "hi"}),
                                   ("PUT", f"/api/companies/{self.A1}/tasks/{t}/assignee", {"kind": "none"}),
                                   ("DELETE", f"/api/companies/{self.A1}", None),
                                   ("POST", f"/api/tenants/{self.tA}/invitations", {"email": "v2@example.com", "role": "viewer", "company_scope": "all"}),
                                   ("POST", "/api/companies", {"company_name": "V Private Limited", "company_type": "PRIVATE_LIMITED"})):
            self.assertEqual(v.req(method, path, body)[0], 403, f"{method} {path}")
        self.assertEqual(v.upload(f"/api/companies/{self.A1}/tasks/{t}/evidence?name=x.pdf&category=other", PDF)[0], 403)
        self.assertEqual(v.get(f"/api/companies/{self.A1}/tasks")[0], 200)
        self.assertEqual(v.get(f"/api/tenants/{self.tA}/audit")[0], 403)

    def test_role_matrix(self):
        t1 = self.task(self.ownerA, self.A1)
        # compliance manager: manages tasks and company profile of A1; no user or company administration
        self.assertEqual(self.cmA.put(f"/api/companies/{self.A1}/tasks/{t1}/status", {"status": "in_progress"})[0], 200)
        self.assertEqual(self.cmA.put(f"/api/companies/{self.A1}", {"employee_count": 12})[0], 200)
        self.assertEqual(self.cmA.post(f"/api/tenants/{self.tA}/invitations", {"email": "z@example.com", "role": "viewer", "company_scope": "all"})[0], 403)
        self.assertEqual(self.cmA.post("/api/companies", {"company_name": "C Private Limited", "company_type": "PRIVATE_LIMITED"})[0], 403)
        self.assertEqual(self.cmA.get(f"/api/tenants/{self.tA}/audit")[0], 200)
        # auditor: reads everything incl. the audit log, changes nothing
        self.assertEqual(self.audA.get(f"/api/tenants/{self.tA}/audit")[0], 200)
        self.assertEqual(self.audA.put(f"/api/companies/{self.A1}/tasks/{t1}/status", {"status": "in_progress"})[0], 403)
        self.assertEqual(self.audA.req("GET", f"/api/companies/{self.A1}/calendar/export.csv", raw=True)[0], 200)
        # legal professional: edits A2, audit log limited to A2
        self.assertEqual(self.lpA.put(f"/api/companies/{self.A2}", {"employee_count": 7})[0], 200)
        ev = self.lpA.get(f"/api/tenants/{self.tA}/audit?limit=500")[1]
        self.assertEqual(ev["scope"], "companies")
        self.assertTrue(all(e["company_id"] == self.A2 for e in ev["events"]))
        # employee: only tasks assigned to them, and evidence only for those
        t2 = self.task(self.ownerA, self.A2)
        self.assertEqual(self.empA.put(f"/api/companies/{self.A2}/tasks/{t2}/status", {"status": "in_progress"})[0], 403)
        self.assertEqual(self.empA.upload(f"/api/companies/{self.A2}/tasks/{t2}/evidence?name=x.pdf&category=other", PDF)[0], 403)
        self.assertEqual(self.ownerA.put(f"/api/companies/{self.A2}/tasks/{t2}/assignee", {"kind": "user", "id": self.u["empA"]})[0], 200)
        self.assertEqual(self.empA.put(f"/api/companies/{self.A2}/tasks/{t2}/status", {"status": "in_progress"})[0], 200)
        self.assertEqual(self.empA.upload(f"/api/companies/{self.A2}/tasks/{t2}/evidence?name=x.pdf&category=other", PDF)[0], 201)
        self.assertEqual(self.empA.put(f"/api/companies/{self.A2}", {"employee_count": 9})[0], 403)
        self.assertEqual(self.empA.get(f"/api/tenants/{self.tA}/users")[0], 403)
        # someone without access to A1 cannot be assigned an A1 task
        s, _ = self.ownerA.put(f"/api/companies/{self.A1}/tasks/{t1}/assignee", {"kind": "user", "id": self.u["empA"]})
        self.assertEqual(s, 422)
        # director (tenant B): limited, no evidence upload, no profile edits
        tb = self.task(self.ownerB, self.B2)
        self.assertEqual(self.ownerB.put(f"/api/companies/{self.B2}/tasks/{tb}/assignee", {"kind": "user", "id": self.u["dirB"]})[0], 200)
        self.assertEqual(self.dirB.put(f"/api/companies/{self.B2}/tasks/{tb}/status", {"status": "in_progress"})[0], 200)
        self.assertEqual(self.dirB.upload(f"/api/companies/{self.B2}/tasks/{tb}/evidence?name=x.pdf&category=other", PDF)[0], 403)
        self.assertEqual(self.dirB.put(f"/api/companies/{self.B2}", {"employee_count": 4})[0], 403)
        # admin: manages users but not owners
        s, _ = self.adminA.put(f"/api/tenants/{self.tA}/users/{self.u['viewA']}", {"company_scope": "assigned", "role": "auditor"})
        self.assertEqual(s, 200)
        owner_id = self.ownerA.get("/api/auth/me")[1]["user"]["id"]
        self.assertEqual(self.adminA.put(f"/api/tenants/{self.tA}/users/{owner_id}", {"role": "viewer"})[0], 403)
        self.assertEqual(self.adminA.put(f"/api/tenants/{self.tA}/users/{self.u['viewA']}", {"role": "tenant_owner"})[0], 403)
        self.assertEqual(self.adminA.post(f"/api/tenants/{self.tA}/invitations", {"email": "o2@example.com", "role": "tenant_owner"})[0], 403)
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{self.u['viewA']}", {"role": "viewer"})[0], 200)

    def test_owner_protections(self):
        owner_id = self.ownerA.get("/api/auth/me")[1]["user"]["id"]
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{owner_id}", {"role": "viewer"})[0], 422)   # not yourself
        self.assertEqual(self.ownerA.delete(f"/api/tenants/{self.tA}/users/{owner_id}")[0], 422)                   # last owner
        self.assertEqual(self.adminA.delete(f"/api/tenants/{self.tA}/users/{owner_id}")[0], 403)

    def test_configurable_role_permissions(self):
        t = self.task(self.ownerA, self.A1)
        p = f"/api/companies/{self.A1}/tasks/{t}/notes"
        self.assertEqual(self.viewA.post(p, {"note": "x"})[0], 403)
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/roles/viewer", {"permissions": {"compliance.note": True}})[0], 200)
        self.assertEqual(self.viewA.post(p, {"note": "now allowed"})[0], 201)
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/roles/viewer", {"permissions": {"compliance.note": False}})[0], 200)
        self.assertEqual(self.viewA.post(p, {"note": "x"})[0], 403)
        # the change applies only to this organisation
        con = self.db()
        self.assertFalse(D.row(con, "SELECT 1 FROM tenant_role_permissions WHERE organisation_id = ?", (self.tB,)))
        # limits: owner/admin roles, platform and non-configurable permissions, and non-owners
        for role, perms, want in (("tenant_admin", {"compliance.note": False}, 422), ("viewer", {"legal_rules.manage": True}, 422),
                                  ("viewer", {"tenant.users.manage": True}, 422), ("viewer", {"platform.admin": True}, 422)):
            self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/roles/{role}", {"permissions": perms})[0], want, (role, perms))
        self.assertEqual(self.cmA.put(f"/api/tenants/{self.tA}/roles/viewer", {"permissions": {"compliance.note": True}})[0], 403)
        self.assertEqual(self.ownerA.get(f"/api/tenants/{self.tA}/roles")[0], 200)

    def test_platform_admin_routes_are_not_tenant_routes(self):
        for c in (self.ownerA, self.adminA):
            self.assertEqual(c.get("/api/admin/companies")[0], 404)
            self.assertEqual(c.put("/api/admin/templates/TPL-BOARD-MINUTES", {"decision": "approved"})[0], 404)

    # ------------------------------------------------------------ mandatory: removal is immediate
    def test_removed_or_suspended_user_loses_access_immediately(self):
        c = UploadClient(self.srv.base)
        uid = join(self.ownerA, c, "leaver@example.com", "compliance_manager", scope="all", name="Leaver")
        self.assertEqual(c.get(f"/api/companies/{self.A1}")[0], 200)
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{uid}", {"status": "suspended"})[0], 200)
        self.assertEqual(c.get(f"/api/companies/{self.A1}")[0], 404)                     # the very next request
        self.assertEqual(c.get("/api/companies")[1]["companies"], [])
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{uid}", {"status": "active"})[0], 200)
        self.assertEqual(c.get(f"/api/companies/{self.A1}")[0], 200)
        # company access revoked
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{uid}", {"company_scope": "assigned"})[0], 200)
        self.assertEqual(self.ownerA.put(f"/api/tenants/{self.tA}/users/{uid}/companies", {"companies": [{"company_id": self.A2}]})[0], 200)
        self.assertEqual(c.get(f"/api/companies/{self.A1}")[0], 404)
        self.assertEqual(c.get(f"/api/companies/{self.A2}")[0], 200)
        # removed
        self.assertEqual(self.ownerA.delete(f"/api/tenants/{self.tA}/users/{uid}")[0], 200)
        self.assertEqual(c.get(f"/api/companies/{self.A2}")[0], 404)
        self.assertEqual(c.get("/api/tenants")[1]["tenants"], [])
        con = self.db()
        self.assertFalse(D.row(con, "SELECT 1 FROM company_memberships WHERE user_id = ?", (uid,)))   # cascaded
        acts = {r["action"] for r in D.rows(con, "SELECT action FROM audit_log WHERE entity_id = ?", (uid,))}
        self.assertTrue({"member.update", "company_access.grant", "member.remove"} <= acts)

    def test_background_jobs_respect_membership(self):
        from server import notify as N
        from server import worker as W
        c = UploadClient(self.srv.base)
        uid = join(self.ownerA, c, "jobs@example.com", "compliance_manager", scope="all", name="Jobs")
        self.ownerA.delete(f"/api/tenants/{self.tA}/users/{uid}")
        con = self.db()
        before = con.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ?", (uid,)).fetchone()[0]
        W.run_jobs(self.srv.db, self.srv.srv.RequestHandlerClass.app.kb, force_sync=True)
        con = self.db()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ?", (uid,)).fetchone()[0], before)
        comp = D.row(con, "SELECT * FROM companies WHERE id = ?", (self.A1,))
        self.assertNotIn(uid, {m["id"] for m in N._members(con, comp)})
        self.assertNotIn(self.u["empA"], {m["id"] for m in N._members(con, comp)})     # not assigned to A1

    # ------------------------------------------------------------ invitations
    def test_invitations(self):
        oa = self.ownerA
        s, inv = oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "Invitee@Example.com", "role": "viewer", "company_scope": "assigned",
                                                                  "companies": [{"company_id": self.A1}]})
        self.assertEqual(s, 201, inv)
        self.assertIn("#invite=", inv["link"])                         # SMTP not configured: link handed to the inviter
        token = inv["link"].split("#invite=")[1]
        # duplicate, already-member, foreign company, no companies
        self.assertEqual(oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "invitee@example.com", "role": "viewer", "company_scope": "all"})[0], 422)
        self.assertEqual(oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "cma@example.com", "role": "viewer", "company_scope": "all"})[0], 422)
        self.assertEqual(oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "q@example.com", "role": "viewer", "companies": [{"company_id": self.B1}]})[0], 422)
        self.assertEqual(oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "q@example.com", "role": "viewer", "company_scope": "assigned"})[0], 422)
        # somebody else holding the link cannot use it
        thief = UploadClient(self.srv.base)
        thief.login("thief@example.com")
        self.assertEqual(thief.post("/api/invitations/accept", {"token": token})[0], 403)
        self.assertEqual(thief.get("/api/invitations")[1]["invitations"], [])
        # the invitee with an unverified email cannot accept yet
        inv_c = UploadClient(self.srv.base)
        inv_c.login("invitee@example.com", verified=False)
        self.assertEqual(inv_c.post("/api/invitations/accept", {"token": token})[0], 403)
        self.assertEqual(inv_c.get("/api/invitations")[1]["invitations"], [])
        # resend invalidates the old link
        iid = inv["invitation_id"]
        s, r = oa.post(f"/api/tenants/{self.tA}/invitations/{iid}/resend")
        self.assertEqual(s, 200)
        new_token = r["link"].split("#invite=")[1]
        self.srv.idp.users[self.srv.idp.sub_for("invitee@example.com")]["verified"] = True
        inv_c.login("invitee@example.com")                            # verified now (claims refreshed at sign-in)
        self.assertEqual(inv_c.post("/api/invitations/accept", {"token": token})[0], 404)
        self.assertEqual(inv_c.post("/api/invitations/accept", {"token": new_token})[0], 200)
        self.assertEqual({c["id"] for c in inv_c.get("/api/companies")[1]["companies"]}, {self.A1})
        self.assertEqual(inv_c.post("/api/invitations/accept", {"token": new_token})[0], 404)   # single use
        # cancel and expiry
        s, inv2 = oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "late@example.com", "role": "viewer", "company_scope": "all"})
        late = UploadClient(self.srv.base)
        late.login("late@example.com")
        self.assertEqual(oa.delete(f"/api/tenants/{self.tA}/invitations/{inv2['invitation_id']}")[0], 200)
        self.assertEqual(late.post(f"/api/invitations/{inv2['invitation_id']}/accept")[0], 404)
        s, inv3 = oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "late@example.com", "role": "viewer", "company_scope": "all"})
        con = self.db()
        with D.transaction(con):
            con.execute("UPDATE tenant_invitations SET expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (inv3["invitation_id"],))
        self.assertEqual(late.post(f"/api/invitations/{inv3['invitation_id']}/accept")[0], 404)
        users = oa.get(f"/api/tenants/{self.tA}/users")[1]
        self.assertEqual(next(i for i in users["invitations"] if i["id"] == inv3["invitation_id"])["status"], "expired")
        # decline
        s, inv4 = oa.post(f"/api/tenants/{self.tA}/invitations", {"email": "late@example.com", "role": "viewer", "company_scope": "all"})
        self.assertEqual(s, 201)
        self.assertEqual(late.post(f"/api/invitations/{inv4['invitation_id']}/decline")[0], 200)
        self.assertEqual(late.get("/api/tenants")[1]["tenants"], [])
        self.assertFalse(D.row(con, "SELECT 1 FROM tenant_invitations WHERE token_hash LIKE ?", (token[:10] + "%",)))   # only hashes stored

    # ------------------------------------------------------------ tenants
    def test_multiple_tenants_and_switching(self):
        c = UploadClient(self.srv.base)
        join(self.ownerA, c, "both@example.com", "viewer", scope="all", name="Both")
        join(self.ownerB, c, "both@example.com", "auditor", scope="all", name="Both")
        ts = {t["id"]: t for t in c.get("/api/tenants")[1]["tenants"]}
        self.assertEqual(set(ts), {self.tA, self.tB})
        self.assertEqual(ts[self.tB]["my_role"], "auditor")
        a = {x["id"] for x in c.get(f"/api/companies?tenant={self.tA}")[1]["companies"]}
        b = {x["id"] for x in c.get(f"/api/companies?tenant={self.tB}")[1]["companies"]}
        self.assertTrue(self.A1 in a and self.B1 in b and not a & b)
        self.assertEqual(c.get(f"/api/tenants/{self.tB}/audit")[0], 200)                # auditor in B
        self.assertEqual(c.get(f"/api/tenants/{self.tA}/audit")[0], 403)                # viewer in A
        s, _ = c.post("/api/companies", {"company_name": "Ambiguous Private Limited", "company_type": "PRIVATE_LIMITED"})
        self.assertEqual(s, 403)                                         # may create companies in neither

    def test_audit_log_is_append_only(self):
        con = self.db()
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("DELETE FROM audit_log")
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("UPDATE audit_log SET action = 'x'")
        self.assertFalse(D.row(con, "SELECT 1 FROM audit_log WHERE detail_json LIKE '%eyJ%' OR detail_json LIKE '%refresh_token%'"))
        D.audit(con, None, self.A1, "test.secret", "x", None, {"password": "hunter2", "nested": {"access_token": "abc"}, "ok": 1})
        r = D.row(con, "SELECT * FROM audit_log WHERE action = 'test.secret'")
        self.assertEqual(r["organisation_id"], self.tA)                 # tenant derived from the company
        self.assertNotIn("hunter2", r["detail_json"])
        self.assertNotIn("abc", r["detail_json"])


if __name__ == "__main__":
    unittest.main()
