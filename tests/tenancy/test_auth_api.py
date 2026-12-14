"""Authentication through Keycloak (fake realm): sign-in flow, sessions, refresh, logout, bearer tokens, linking."""
from __future__ import annotations

import os
import sys
import time
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import LiveServer  # noqa: E402

from server import db as D  # noqa: E402

PAST = "2000-01-01T00:00:00+00:00"


class Auth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        cls.idp = cls.srv.idp
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def setUp(self):
        Auth.n += 1
        self.email = f"auth{self.n}@example.com"

    def db(self):
        return D.connect(self.srv.db)

    def start(self, c, sub):
        s, _, h = c.req("GET", "/api/auth/login", raw=True)
        self.assertEqual(s, 302)
        s, _, h2 = c.req("GET", h["Location"] + "&" + urllib.parse.urlencode({"login_as": sub}), raw=True)
        return h2["Location"]

    def expire_access(self, email):
        con = self.db()
        with D.transaction(con):
            con.execute("UPDATE sessions SET access_expires_at = ? WHERE user_id = (SELECT id FROM users WHERE email = ?)", (PAST, email))
        con.close()

    # ------------------------------------------------------------ sign-in
    def test_valid_login_creates_user_without_password(self):
        c = self.srv.client()
        me = c.login(self.email, "Valid User")
        self.assertEqual(me["user"]["email"], self.email)
        self.assertTrue(me["user"]["email_verified"])
        con = self.db()
        u = D.row(con, "SELECT * FROM users WHERE email = ?", (self.email,))
        self.assertEqual(u["keycloak_user_id"], self.idp.sub_for(self.email))
        s = D.row(con, "SELECT * FROM sessions WHERE user_id = ?", (u["id"],))
        self.assertTrue(s["tokens_sealed"].startswith("v1."))
        self.assertNotIn("eyJ", s["tokens_sealed"])                    # no readable JWT in the database
        self.assertTrue(D.row(con, "SELECT 1 FROM audit_log WHERE action = 'user.login' AND user_id = ?", (u["id"],)))
        # cookie attributes
        _, _, h = c.req("GET", "/api/auth/login", raw=True)
        self.assertIn("HttpOnly", h["Set-Cookie"])
        self.assertIn("SameSite=Lax", h["Set-Cookie"])

    def test_callback_requires_same_browser_and_single_use_state(self):
        sub = self.idp.add_user(self.email)
        c = self.srv.client()
        cb = self.start(c, sub)
        other = self.srv.client()                                      # an attacker sending the victim a callback link
        s, body, _ = other.req("GET", cb, raw=True)
        self.assertEqual(s, 400)
        self.assertIsNone(other.get("/api/auth/me")[1]["user"])
        s, _, _ = c.req("GET", cb, raw=True)                           # the state was consumed by the failed attempt
        self.assertEqual(s, 400)
        cb = self.start(c, sub)
        self.assertEqual(c.req("GET", cb, raw=True)[0], 200)
        self.assertEqual(c.req("GET", cb, raw=True)[0], 400)           # replay

    def test_invalid_login_and_cancel(self):
        c = self.srv.client()
        s, _, h = c.req("GET", "/api/auth/login", raw=True)
        s, _, h2 = c.req("GET", h["Location"] + "&deny=1", raw=True)   # the user cancels at Keycloak
        s, body, _ = c.req("GET", h2["Location"], raw=True)
        self.assertEqual(s, 400)
        self.assertIn(b"cancelled", body)
        s, _, h = c.req("GET", "/api/auth/login", raw=True)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h["Location"]).query))
        s, body, _ = c.req("GET", f"/api/auth/callback?state={q['state']}&code=forged-code", raw=True)
        self.assertEqual(s, 400)                                       # Keycloak refuses an unknown code
        self.assertIsNone(c.get("/api/auth/me")[1]["user"])

    def test_return_to_is_local_only(self):
        c = self.srv.client()
        for bad in ("https://evil.example/", "//evil.example/x", "/\\evil.example"):
            s, _, h = c.req("GET", "/api/auth/login?return_to=" + urllib.parse.quote(bad), raw=True)
            con = self.db()
            st = D.rows(con, "SELECT return_to FROM oidc_login_states ORDER BY rowid DESC LIMIT 1")
            self.assertEqual(st[0]["return_to"], "/", bad)

    def test_login_hint_is_passed_only_when_it_is_an_email(self):
        c = self.srv.client()
        for hint, sent in (("a.person@example.com", True), ("not an email", False), ("x@y.z\r\nLocation: evil", False), ("a" * 250 + "@example.com", False)):
            s, _, h = c.req("GET", "/api/auth/login?login_hint=" + urllib.parse.quote(hint), raw=True)
            self.assertEqual(s, 302)
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(h["Location"]).query)
            self.assertEqual(q.get("login_hint") == [hint], sent, hint)
            if not sent:
                self.assertNotIn("login_hint", q)

    def test_unauthorized_api_access(self):
        c = self.srv.client()
        for p in ("/api/companies", "/api/tenants", "/api/notifications"):
            s, b = c.get(p)
            self.assertEqual(s, 401, p)
            self.assertEqual(b["reason"], "signed_out")
        self.assertEqual(c.req("GET", "/api/companies", headers={"Cookie": "lot_session=" + "A" * 43})[0], 401)

    # ------------------------------------------------------------ refresh, expiry, disabled accounts
    def test_token_refresh(self):
        c = self.srv.client()
        c.login(self.email)
        self.expire_access(self.email)
        s, _ = c.get("/api/companies")
        self.assertEqual(s, 200)                                       # refreshed transparently
        con = self.db()
        a = D.row(con, "SELECT access_expires_at FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (self.email,))
        self.assertGreater(a["access_expires_at"], D.now())

    def test_expired_session_and_disabled_account(self):
        c = self.srv.client()
        c.login(self.email)
        self.idp.disable(self.idp.sub_for(self.email))                 # disabled in Keycloak
        self.assertEqual(c.get("/api/companies")[0], 200)              # until the access token needs refreshing...
        self.expire_access(self.email)
        self.assertEqual(c.get("/api/companies")[0], 401)              # ...then Keycloak refuses and the session is gone
        con = self.db()
        self.assertIsNone(D.row(con, "SELECT 1 FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (self.email,)))
        self.assertTrue(D.row(con, "SELECT 1 FROM audit_log WHERE action = 'session.ended' AND detail_json LIKE '%keycloak_session_ended%'"))
        d = self.srv.client()
        with self.assertRaises(AssertionError):
            d.login(self.email)                                        # cannot sign in again while disabled
        c2 = self.srv.client()
        c2.login(f"x{self.email}")
        con = self.db()
        with D.transaction(con):
            con.execute("UPDATE sessions SET expires_at = ? WHERE user_id = (SELECT id FROM users WHERE email = ?)", (PAST, f"x{self.email}"))
        self.assertEqual(c2.get("/api/companies")[0], 401)             # past the session's hard expiry

    def test_suspended_account_loses_access_immediately(self):
        c = self.srv.client()
        c.login(self.email)
        con = self.db()
        with D.transaction(con):
            con.execute("UPDATE users SET status = 'suspended' WHERE email = ?", (self.email,))
        self.assertEqual(c.get("/api/companies")[0], 403)
        self.assertEqual(c.get("/api/companies")[0], 401)              # and the session was ended

    # ------------------------------------------------------------ logout
    def test_logout(self):
        c = self.srv.client()
        c.login(self.email)
        self.assertEqual(c.post("/api/auth/logout", csrf=False)[0], 403)   # CSRF header required
        s, b = c.post("/api/auth/logout")
        self.assertEqual(s, 200)
        self.assertTrue(self.idp.logouts)                              # Keycloak session ended server-side
        self.assertIn("post_logout_redirect_uri=", b["logout_url"])
        self.assertEqual(c.get("/api/companies")[0], 401)

    def test_backchannel_logout(self):
        c = self.srv.client()
        c.login(self.email)
        con = self.db()
        sid = D.row(con, "SELECT kc_sid FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (self.email,))["kc_sid"]
        self.assertTrue(sid)
        bad = self.srv.client().req("POST", "/api/auth/backchannel-logout", None,
                                    headers={"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
        self.assertEqual(bad[0], 400)
        import urllib.request
        forged = self.idp.logout_token(sid=sid, iss="https://evil.example")
        for tok, want in ((forged, 400), (self.idp.logout_token(sid=sid), 200)):
            r = urllib.request.Request(self.srv.base + "/api/auth/backchannel-logout", data=urllib.parse.urlencode({"logout_token": tok}).encode(),
                                       method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"})
            try:
                status = urllib.request.urlopen(r).status
            except urllib.error.HTTPError as e:
                status = e.code
            self.assertEqual(status, want)
        self.assertEqual(c.get("/api/companies")[0], 401)

    # ------------------------------------------------------------ bearer tokens
    def test_bearer_tokens(self):
        c = self.srv.client()
        c.register(self.email)
        api = self.srv.client()
        tok = self.idp.access_token(self.email)
        s, b = api.get("/api/tenants", headers={"Authorization": "Bearer " + tok})
        self.assertEqual(s, 200)
        self.assertEqual(len(b["tenants"]), 1)
        s, b = api.post("/api/companies", {"company_name": "Bearer Co Private Limited", "company_type": "PRIVATE_LIMITED"},
                        headers={"Authorization": "Bearer " + tok})
        self.assertEqual(s, 201, b)                                    # no CSRF header needed: not a cookie
        for t in (self.idp.access_token(self.email, exp=int(time.time()) - 300), self.idp.access_token(self.email, aud="account"),
                  tok[:-3] + "AAA", "garbage"):
            s, b = api.get("/api/tenants", headers={"Authorization": "Bearer " + t})
            self.assertEqual(s, 401, t[:20])
            self.assertEqual(b["reason"], "invalid_token")
        # a bearer header is never combined with a cookie session
        self.assertEqual(c.get("/api/tenants", headers={"Authorization": "Bearer garbage"})[0], 401)

    # ------------------------------------------------------------ linking existing (pre-Keycloak) accounts
    def test_linking_requires_verified_email(self):
        con = self.db()
        ts = D.now()
        with D.transaction(con):
            for e in (self.email, "u" + self.email):
                con.execute("INSERT INTO users(id, email, name, created_at, updated_at) VALUES (?,?,?,?,?)", (D.new_id(), e, "Old", ts, ts))
        c = self.srv.client()
        c.login(self.email)
        self.assertEqual(D.row(con, "SELECT keycloak_user_id FROM users WHERE email = ?", (self.email,))["keycloak_user_id"], self.idp.sub_for(self.email))
        d = self.srv.client()
        with self.assertRaises(AssertionError):
            d.login("u" + self.email, verified=False)                  # not verified at Keycloak: not linked, not signed in
        self.assertIsNone(D.row(con, "SELECT keycloak_user_id FROM users WHERE email = ?", ("u" + self.email,))["keycloak_user_id"])
        # a second Keycloak identity with an email already linked to someone else is refused
        self.idp.add_user(self.email, "Impostor", sub="impostor-" + str(self.n))
        e = self.srv.client()
        s, _, h = e.req("GET", "/api/auth/login", raw=True)
        s, _, h2 = e.req("GET", h["Location"] + "&login_as=impostor-" + str(self.n), raw=True)
        s, body, _ = e.req("GET", h2["Location"], raw=True)
        self.assertEqual(s, 403)
        self.assertIn(b"different sign-in account", body)


class NotConfigured(unittest.TestCase):
    def test_server_without_oidc_serves_site_but_not_sign_in(self):
        from server.api import make_server
        import tempfile
        import threading
        d = tempfile.TemporaryDirectory()
        os.environ.pop("LOT_OIDC_ISSUER", None)
        srv = make_server(os.path.join(d.name, "x.db"), "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            from helpers import Client
            c = Client(f"http://127.0.0.1:{srv.server_address[1]}")
            self.assertEqual(c.get("/api/health")[0], 200)
            self.assertEqual(c.get("/api/auth/config")[1]["configured"], False)
            self.assertEqual(c.req("GET", "/api/auth/login", raw=True)[0], 503)
            self.assertEqual(c.get("/api/companies")[0], 401)
        finally:
            srv.shutdown()
            srv.server_close()
            d.cleanup()


if __name__ == "__main__":
    unittest.main()
