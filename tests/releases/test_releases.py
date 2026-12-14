"""Release management: versioning rules, immutability, access control, deployment registry, version source.
Runs against a live server thread with the fake OpenID provider (platform roles come from its tokens, as from Keycloak)."""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import LiveServer  # noqa: E402
from server import version as V  # noqa: E402

TODAY = dt.date.today().isoformat()


class Versioning(unittest.TestCase):
    def test_bump(self):
        self.assertEqual([V.bump("1.4.8", k) for k in ("patch", "minor", "major")], ["1.4.9", "1.5.0", "2.0.0"])
        self.assertEqual(V.bump("0.0.0", "minor"), "0.1.0")

    def test_parse(self):
        self.assertEqual(V.parse("v1.4.8"), (1, 4, 8))
        for bad in ("1.4", "1.4.8-rc1", "01.2.3", "1.2.3.4", "", None, "a.b.c"):
            with self.assertRaises(ValueError, msg=bad):
                V.parse(bad)
        self.assertGreater(V.parse("1.10.0"), V.parse("1.9.9"))          # numeric, not text, order

    def test_steps(self):
        self.assertEqual(V.kind_of_step("1.4.8", "1.4.9"), "patch")
        self.assertEqual(V.kind_of_step("1.4.8", "1.4.12"), "patch")
        self.assertEqual(V.kind_of_step("1.4.8", "1.5.0"), "minor")
        self.assertEqual(V.kind_of_step("1.4.8", "2.0.0"), "major")
        for bad in ("1.4.8", "1.4.7", "1.5.3", "2.1.0", "0.9.9"):
            self.assertIsNone(V.kind_of_step("1.4.8", bad), bad)

    def test_environment_and_build_from_deployment(self):
        i = V.load({"LOT_ENVIRONMENT": "staging", "LOT_BUILD_NUMBER": "57", "LOT_COMMIT_HASH": "ABCDEF1234567"})
        self.assertEqual((i["environment"], i["is_production"], i["commit_hash"]), ("staging", False, "abcdef1234567"))
        self.assertEqual(V.display(i), f"v{i['version']} (staging, build 57)")
        p = V.load({"LOT_ENVIRONMENT": "production"})
        self.assertEqual(V.display(p), f"v{p['version']}")
        self.assertEqual(V.load({"LOT_ENVIRONMENT": "prod; rm -rf"})["environment"], "development")
        self.assertIsNone(V.load({"LOT_COMMIT_HASH": "not-a-hash"})["commit_hash"])
        self.assertIsNone(V.load({"LOT_BUILD_NUMBER": "<script>"})["build_number"])

    def test_release_file_is_the_single_source(self):
        import json
        rel = json.load(open(V.RELEASE_FILE))
        self.assertEqual(V.CURRENT["version"], rel["version"])
        from server import releases as R
        self.assertEqual(R.HISTORY[-1][0], rel["version"], "the newest imported release must match release.json")


class Api(unittest.TestCase):
    def setUp(self):
        self.srv = LiveServer()
        self.srv.idp.add_user("admin@example.com", "Admin", roles=["platform_super_admin"])
        self.srv.idp.add_user("support@example.com", "Support", roles=["platform_support"])
        self.adm, self.sup, self.usr = self.srv.client(), self.srv.client(), self.srv.client()
        self.adm.login("admin@example.com", "Admin")
        self.sup.login("support@example.com", "Support")
        self.usr.register("owner@example.com")          # owner of their own organisation: every organisation permission
        self.current = V.CURRENT["version"]

    def tearDown(self):
        self.srv.close()

    def db(self):
        con = sqlite3.connect(self.srv.db, isolation_level=None)     # autocommit: a refused statement leaves no open transaction
        self.addCleanup(con.close)
        return con

    def new(self, kind="patch", **over):
        body = {"release_type": kind, "release_name": "Test release", "release_date": TODAY, "summary": "Test.",
                "notes": {"bug_fix": ["Fixed a thing."], "breaking": ["None"]}, **over}
        return self.adm.post("/api/admin/releases", body)

    # ---------------------------------------------------------------- every user: read-only version information
    def test_about_and_history_for_every_user(self):
        s, a = self.usr.get("/api/version")
        self.assertEqual(s, 200)
        self.assertEqual(a["version"], self.current)
        self.assertEqual(a["application"], "Legally on Track")
        self.assertEqual(a["release"]["version"], self.current)
        self.assertTrue(a["release"]["notes"]["feature"])
        s, h = self.usr.get("/api/releases")
        vs = [r["version"] for r in h["releases"]]
        self.assertEqual(vs[0], self.current)
        self.assertEqual(vs, sorted(vs, key=V.parse, reverse=True))           # newest first, numerically
        self.assertNotIn("created_by", h["releases"][0])                       # people's names are for administrators only
        self.assertEqual(self.srv.client().get("/api/version")[0], 401)        # not without signing in

    def test_regular_users_and_organisation_owners_cannot_administer(self):
        for method, path, body in (("GET", "/api/admin/releases", None), ("POST", "/api/admin/releases", {"release_type": "patch"}),
                                   ("GET", "/api/admin/deployments", None), ("POST", "/api/admin/deployments", {"target": "X"})):
            s, _ = self.usr.req(method, path, body)
            self.assertEqual(s, 404, (method, path))                            # the admin area does not exist for them

    def test_support_reads_but_cannot_write(self):
        self.assertEqual(self.sup.get("/api/admin/releases")[0], 200)
        self.assertEqual(self.sup.get("/api/admin/deployments")[0], 200)
        s, _ = self.sup.post("/api/admin/releases", {"release_type": "patch", "release_name": "x", "release_date": TODAY})
        self.assertEqual(s, 403)
        s, _ = self.sup.post("/api/admin/deployments", {"target": "Server Alpha", "environment": "production", "version": self.current, "deployed_at": TODAY})
        self.assertEqual(s, 403)

    # ---------------------------------------------------------------- sequencing
    def test_suggested_versions(self):
        s, d = self.adm.get("/api/admin/releases")
        self.assertEqual(d["current"], self.current)
        self.assertEqual(d["next"], {k: V.bump(self.current, k) for k in ("major", "minor", "patch")})
        self.assertTrue(d["running_published"])

    def test_create_edit_publish(self):
        s, r = self.new("patch")
        self.assertEqual((s, r["version"], r["status"], r["version_source"]), (201, V.bump(self.current, "patch"), "draft", "suggested"))
        self.assertNotIn(r["version"], [x["version"] for x in self.usr.get("/api/releases")[1]["releases"]])   # drafts are not public
        s, e = self.new("minor")
        self.assertEqual(s, 422)                                               # one draft at a time
        s, r = self.adm.put(f"/api/admin/releases/{r['id']}", {"release_type": "minor", "release_name": "Bigger", "release_date": TODAY,
                                                               "notes": {"feature": "- One\n- Two\n"}})
        self.assertEqual((s, r["version"], r["notes"]["feature"]), (200, V.bump(self.current, "minor"), ["One", "Two"]))
        self.assertEqual(r["notes"]["breaking"], [])
        s, e = self.adm.post(f"/api/admin/releases/{r['id']}/publish", {})
        self.assertEqual(s, 422)                                               # must confirm
        s, p = self.adm.post(f"/api/admin/releases/{r['id']}/publish", {"confirm": True})
        self.assertEqual((s, p["status"], p["published_by"]), (200, "published", "Admin"))
        self.assertEqual(self.usr.get("/api/releases")[1]["releases"][0]["version"], r["version"])
        self.assertEqual(self.adm.get("/api/admin/releases")[1]["next"]["patch"], V.bump(r["version"], "patch"))

    def test_manual_versions_are_validated(self):
        cur = self.current
        ma, mi, pa = V.parse(cur)
        s, e = self.new("patch", version=f"{ma}.{mi}.{pa + 5}")
        self.assertEqual((s, list(e["fields"])), (422, ["manual_reason"]))      # allowed, but only with a reason
        cases = {f"{ma}.{mi}.{pa}": "already exists", f"{ma}.{max(mi - 1, 0)}.9": "only go up", f"{ma}.{mi + 1}.3": "not a minor step",
                 "1.2": "MAJOR.MINOR.PATCH"}
        for ver, msg in cases.items():
            kind = "minor" if "minor" in msg else "patch"
            s, e = self.new(kind, version=ver, manual_reason="testing")
            self.assertEqual(s, 422, ver)
            self.assertIn(msg, e["fields"]["version"], ver)
        s, r = self.new("patch", version=f"{ma}.{mi}.{pa + 5}", manual_reason="Hotfix numbering agreed with the customer")
        self.assertEqual((s, r["version_source"]), (201, "manual"))

    def test_publish_rules(self):
        _, r = self.new("patch", release_date=(dt.date.today() + dt.timedelta(days=3)).isoformat())
        s, e = self.adm.post(f"/api/admin/releases/{r['id']}/publish", {"confirm": True})
        self.assertEqual(s, 422)
        self.assertIn("release_date", e["fields"])                            # not before its date
        self.adm.put(f"/api/admin/releases/{r['id']}", {"release_type": "patch", "release_name": "x", "release_date": TODAY})
        s, e = self.adm.post(f"/api/admin/releases/{r['id']}/publish", {"confirm": True})
        self.assertEqual(s, 422)
        self.assertIn("notes", e["fields"])                                    # something to say

    # ---------------------------------------------------------------- immutability
    def test_published_releases_cannot_change(self):
        _, r = self.new("patch")
        self.adm.post(f"/api/admin/releases/{r['id']}/publish", {"confirm": True})
        s, _ = self.adm.put(f"/api/admin/releases/{r['id']}", {"release_type": "patch", "release_name": "Changed", "release_date": TODAY})
        self.assertEqual(s, 422)
        s, _ = self.adm.delete(f"/api/admin/releases/{r['id']}")
        self.assertEqual(s, 422)
        s, a = self.adm.post(f"/api/admin/releases/{r['id']}/amendments", {"note": "Also fixed the export.", "reason": "Missing from the notes"})
        self.assertEqual((s, a["name"], len(a["amendments"])), (201, "Test release", 1))
        pub = next(x for x in self.usr.get("/api/releases")[1]["releases"] if x["version"] == r["version"])
        self.assertEqual(pub["amendments"][0]["note"], "Also fixed the export.")
        con = self.db()                                                        # and the database refuses it too
        for sql in ("UPDATE app_releases SET release_name = 'x' WHERE id = ?", "DELETE FROM app_releases WHERE id = ?",
                    "DELETE FROM app_release_notes WHERE release_id = ?", "UPDATE app_release_amendments SET note = 'x' WHERE release_id = ?"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql):
                con.execute(sql, (r["id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO app_release_notes(id, release_id, category, position, text) VALUES ('x', ?, 'feature', 9, 'sneaky')", (r["id"],))

    def test_drafts_can_be_discarded_published_history_stays(self):
        _, r = self.new("patch")
        self.assertEqual(self.adm.delete(f"/api/admin/releases/{r['id']}")[0], 200)
        self.assertEqual(self.adm.get(f"/api/admin/releases/{r['id']}")[0], 404)
        n = self.db().execute("SELECT COUNT(*) FROM app_releases WHERE status = 'published'").fetchone()[0]
        self.assertEqual(n, len(self.usr.get("/api/releases")[1]["releases"]))
        audit = [a[0] for a in self.db().execute("SELECT action FROM audit_log WHERE entity = 'release'")]
        self.assertEqual(audit, ["release.create", "release.discard"])

    # ---------------------------------------------------------------- deployment registry
    def dep(self, **over):
        body = {"target": "Server Alpha", "environment": "production", "version": self.current, "deployed_at": TODAY, **over}
        return self.adm.post("/api/admin/deployments", body)

    def test_deployments_per_server(self):
        s, a = self.dep()
        self.assertEqual((s, a["ref"], a["status"], a["previous_version"], a["source"]), (201, "DEP-001", "active", None, "manual"))
        s, b = self.dep(target="Server Beta", environment="staging")
        self.assertEqual((s, b["ref"]), (201, "DEP-002"))
        _, r = self.new("patch")
        s, e = self.dep(version=r["version"])
        self.assertEqual(s, 422)                                               # drafts never go to production
        s, c = self.dep(target="Server Beta", environment="staging", version=r["version"])
        self.assertEqual((s, c["previous_version"]), (201, self.current))     # but may go to staging
        self.adm.post(f"/api/admin/releases/{r['id']}/publish", {"confirm": True})
        s, d = self.dep(version=r["version"])
        self.assertEqual((s, d["previous_version"]), (201, self.current))
        reg = self.adm.get("/api/admin/deployments")[1]
        cur = {(x["target"], x["environment"]): (x["ref"], x["version"]) for x in reg["current"]}
        self.assertEqual(cur, {("Server Alpha", "production"): ("DEP-004", r["version"]), ("Server Beta", "staging"): ("DEP-003", r["version"])})
        old = self.adm.get(f"/api/admin/deployments/{a['id']}")[1]
        self.assertEqual((old["status"], old["history"][0]["reason"]), ("superseded", "Superseded by DEP-004"))

    def test_no_addresses_in_the_registry(self):
        for target in ("10.0.0.5", "law.213-199-50-59.sslip.io", "https://x.example", "root@host", "[2001:db8::1]"):
            s, e = self.dep(target=target)
            self.assertEqual(s, 422, target)
        s, e = self.dep(notes="Deployed to 192.168.1.10 by ssh")
        self.assertEqual((s, list(e["fields"])), (422, ["notes"]))

    def test_corrections_keep_history(self):
        _, a = self.dep()
        s, e = self.adm.put(f"/api/admin/deployments/{a['id']}", {"status": "rolled_back"})
        self.assertEqual(s, 422)                                               # a reason is required
        s, c = self.adm.put(f"/api/admin/deployments/{a['id']}", {"status": "rolled_back", "commit_hash": "ABCDEF1", "reason": "Rolled back after login errors"})
        self.assertEqual((s, c["status"], c["commit_hash"]), (200, "rolled_back", "abcdef1"))
        self.assertEqual(c["history"][-1]["changes"]["status"], ["active", "rolled_back"])
        con = self.db()
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("DELETE FROM app_deployments WHERE id = ?", (a["id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("DELETE FROM app_deployment_changes")

    def test_bearer_records_are_marked_api(self):
        tok = self.srv.idp.access_token("admin@example.com")
        s, d = self.srv.client().req("POST", "/api/admin/deployments", {"target": "Server Alpha", "environment": "production", "version": self.current,
                                                               "deployed_at": TODAY}, headers={"Authorization": "Bearer " + tok}, csrf=False)
        self.assertEqual((s, d["source"]), (201, "api"))


if __name__ == "__main__":
    unittest.main()
