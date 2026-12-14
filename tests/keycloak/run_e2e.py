"""End-to-end check against a REAL Keycloak (not the fake provider): registration with e-mail verification, password
sign-in, refresh, logout, admin disable, admin-forced logout (back-channel), bearer token, platform role, invitation.

Needs: Keycloak with deploy/keycloak/legalops-realm.json imported, an SMTP sink (tests/support/smtp_sink.py) used by both
Keycloak and this app, and a free port for the app. See docs/tenancy/05_local_development.md.

    KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=... LEGALOPS_CLIENT_SECRET=... MAIL_DIR=/tmp/mail \
        python3 tests/keycloak/run_e2e.py
"""
from __future__ import annotations

import glob
import html
import http.cookiejar
import json
import os
import quopri
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

KC = os.environ.get("KC_URL", "http://127.0.0.1:8081").rstrip("/")
REALM = os.environ.get("KC_REALM", "legalops")
APP_PORT = int(os.environ.get("APP_PORT", "4190"))
APP = f"http://127.0.0.1:{APP_PORT}"
SECRET = os.environ["LEGALOPS_CLIENT_SECRET"]
MAIL = os.environ.get("MAIL_DIR", "mail")
PASSWORD = "Correct-Horse-Battery-42"
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""), flush=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


class LoopbackPolicy(http.cookiejar.DefaultCookiePolicy):
    """Browsers treat http://localhost and 127.0.0.1 as secure contexts and send Secure cookies there; so does this one."""

    def return_ok_secure(self, cookie, request):
        host = urllib.parse.urlsplit(request.get_full_url()).hostname
        return host in ("127.0.0.1", "localhost") or super().return_ok_secure(cookie, request)


class Browser:
    """Cookie jar + manual redirects, like a browser that we can inspect at every hop."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar(LoopbackPolicy())
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)
        self.csrf = None

    def open(self, url, data=None, method=None, headers=None):
        if isinstance(data, dict):
            data = urllib.parse.urlencode(data).encode()
            headers = {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}
        r = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        try:
            with self.op.open(r, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8", "replace"), dict(resp.headers)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            e.close()
            return e.code, body, dict(e.headers)

    def follow(self, url, data=None, max_hops=10):
        """Follows redirects (GET) and returns the final (status, body, headers, url)."""
        s, b, h = self.open(url, data)
        while s in (301, 302, 303) and max_hops:
            url = urllib.parse.urljoin(url, h["Location"])
            s, b, h = self.open(url)
            max_hops -= 1
        return s, b, h, url

    def api(self, method, path, body=None, bearer=None):
        h = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        if bearer:
            h["Authorization"] = "Bearer " + bearer
        elif method != "GET" and self.csrf:
            h["X-CSRF-Token"] = self.csrf
        s, b, _ = self.open(APP + path, data, method, h)
        try:
            return s, json.loads(b or "null")
        except ValueError:
            return s, b

    def me(self):
        s, m = self.api("GET", "/api/auth/me")
        self.csrf = (m or {}).get("csrf")
        return m


def form_action(page, form_id):
    m = re.search(r'<form[^>]*id="' + form_id + r'"[^>]*action="([^"]+)"', page) or re.search(r'<form[^>]*action="([^"]+)"[^>]*id="' + form_id + '"', page)
    return html.unescape(m.group(1)) if m else None


def last_mail_link(to, pattern, since):
    for _ in range(40):
        for f in sorted(glob.glob(os.path.join(MAIL, "*.eml")), reverse=True):
            if os.path.getmtime(f) < since:
                continue
            raw = open(f, encoding="utf-8").read()
            if to.lower() not in raw.lower():
                continue
            text = quopri.decodestring(raw.encode()).decode("utf-8", "replace")
            m = re.search(pattern, text)
            if m:
                return html.unescape(m.group(0))
        time.sleep(0.5)
    return None


def admin_token():
    d = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli", "username": os.environ.get("KC_ADMIN_USER", "admin"),
                                "password": os.environ["KC_ADMIN_PASSWORD"]}).encode()
    with urllib.request.urlopen(KC + "/realms/master/protocol/openid-connect/token", d, timeout=20) as r:
        return json.loads(r.read())["access_token"]


def admin(method, path, body=None):
    r = urllib.request.Request(f"{KC}/admin/realms/{REALM}{path}", data=json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"Authorization": "Bearer " + admin_token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            t = resp.read()
            return resp.status, json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def register(b, email, first="Test", last="User"):
    since = time.time() - 1
    s, page, _, url = b.follow(APP + "/api/auth/login?register=1")
    act = form_action(page, "kc-register-form")
    check(f"registration page served by Keycloak ({email})", s == 200 and act, url)
    fields = {"email": email, "firstName": first, "lastName": last}
    if 'name="password"' in page:
        fields.update({"password": PASSWORD, "password-confirm": PASSWORD})
    s, page, h, url = b.follow(act, fields)
    check("Keycloak asks for e-mail verification after registration", "verify" in page.lower() or "email" in page.lower(), url)
    link = last_mail_link(email, r"https?://[^\s\"<>]+action-token[^\s\"<>]+", since)
    check("verification e-mail received", link)
    s, page, h, url = b.follow(link)
    return required_actions(b, s, page, url)


def required_actions(b, s, page, url):
    """Completes Keycloak pages that ask for something after a step: set a password, confirm a link."""
    for _ in range(4):
        if "/api/auth/callback" in url or s != 200:
            break
        if 'name="password-new"' in page:
            act = re.search(r'<form[^>]*action="([^"]+)"', page)
            s, page, h, url = b.follow(html.unescape(act.group(1)), {"password-new": PASSWORD, "password-confirm": PASSWORD})
            continue
        m = re.search(r'href="([^"]+)"[^>]*>\s*(?:&raquo;|»)?\s*(?:Click here|Back to Application)', page)
        if m:
            s, page, h, url = b.follow(urllib.parse.urljoin(url, html.unescape(m.group(1))))
            continue
        break
    return s, page, url


def login(b, email, password=PASSWORD):
    s, page, _, url = b.follow(APP + "/api/auth/login")
    act = form_action(page, "kc-form-login")
    if not act:                                          # already signed in at Keycloak (SSO): straight back to the app
        return s, page, url
    s, page, h, url = b.follow(act, {"username": email, "password": password, "credentialId": ""})
    return s, page, url


def totp(secret, at=None, step=30, digits=6):
    """RFC 6238 code (HMAC-SHA1, Keycloak's default OTP policy)."""
    import hashlib
    import hmac
    import struct
    key = secret.encode()          # Keycloak's hidden totpSecret is the raw key (the base32 form is only displayed)
    h = hmac.new(key, struct.pack(">Q", int((at or time.time()) // step)), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def expire_access(db, email):
    from server import db as D
    con = D.connect(db)
    with D.transaction(con):
        con.execute("UPDATE sessions SET access_expires_at = '2000-01-01T00:00:00+00:00' WHERE user_id = (SELECT id FROM users WHERE email = ?)", (email,))
    con.close()


def main():
    from server import oidc as O
    from server.api import make_server
    os.environ.update({"LOT_SMTP_HOST": "127.0.0.1", "LOT_SMTP_PORT": os.environ.get("SMTP_PORT", "2525"), "LOT_SMTP_TLS": "none",
                       "LOT_SMTP_FROM": "app@legalops.local", "LOT_APP_URL": APP})
    tmp = tempfile.TemporaryDirectory()
    db = os.path.join(tmp.name, "e2e.db")
    cfg = O.Config(f"{KC}/realms/{REALM}", "legalops-web", SECRET, APP)
    srv = make_server(db, "127.0.0.1", APP_PORT, oidc=cfg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    stamp = str(int(time.time()))
    owner_email, member_email = f"owner{stamp}@example.com", f"member{stamp}@example.com"

    # ---- discovery and configuration
    p = O.Provider(cfg)
    d = p.discovery()
    check("discovery: issuer matches", d["issuer"] == cfg.issuer)
    check("discovery: PKCE S256 supported", "S256" in d.get("code_challenge_methods_supported", []))

    # ---- registration + e-mail verification → signed in
    owner = Browser()
    s, page, url = register(owner, owner_email, "Olivia", "Owner")
    check("registration completes at the app callback", "/api/auth/callback" in url and s == 200, f"{s} {url}")
    m = owner.me()
    check("signed in after registration", m and m.get("user") and m["user"]["email"] == owner_email, str(m)[:200])
    check("email_verified from Keycloak", m and m["user"]["email_verified"] is True)
    s, t = owner.api("POST", "/api/tenants", {"name": "E2E Organisation"})
    check("organisation created", s == 201, str(t)[:200])
    tid = t["id"]
    s, c = owner.api("POST", "/api/companies", {"company_name": "E2E Private Limited", "company_type": "PRIVATE_LIMITED"})
    check("company created", s == 201, str(c)[:200])

    # ---- the stored session holds sealed real tokens; the access token works as a bearer token
    from server import auth as AU
    from server import db as D
    from server import security as S
    con = D.connect(db)
    sess = D.row(con, "SELECT * FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (owner_email,))
    toks = AU._tokens(S.load_session_key(db), sess)
    claims = p.validate_access(toks["access"])
    check("access token: audience legalops-api", "legalops-api" in (claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]))
    check("access token: RS256 signature verified with realm JWKS", claims["iss"] == cfg.issuer)
    api = Browser()
    s, r = api.api("GET", "/api/tenants", bearer=toks["access"])
    check("bearer token accepted by the API", s == 200 and r["tenants"][0]["id"] == tid, str(r)[:200])
    s, r = api.api("GET", "/api/tenants", bearer=toks["access"][:-4] + "AAAA")
    check("tampered bearer token refused", s == 401)

    # ---- refresh against Keycloak
    expire_access(db, owner_email)
    s, _ = owner.api("GET", "/api/companies")
    check("token refresh at Keycloak", s == 200)

    # ---- invalid login
    bad = Browser()
    s, page, url = login(bad, owner_email, "wrong-password-123")
    check("wrong password stays at Keycloak with an error", "/api/auth/callback" not in url and ("invalid" in page.lower()), url)
    check("no app session after a failed login", (bad.me() or {}).get("user") is None)

    # ---- logout (server-side Keycloak logout + browser end-session)
    s, r = owner.api("POST", "/api/auth/logout", {})
    check("logout returns the Keycloak end-session URL", s == 200 and r["logout_url"].startswith(d["end_session_endpoint"]))
    s, page, h, url = owner.follow(r["logout_url"])
    check("end-session redirects back to the app", url.startswith(APP), url)
    check("signed out of the app", (owner.me() or {}).get("user") is None)
    s, page, url = login(owner, owner_email)
    check("Keycloak session ended too (password asked again → signed in)", (owner.me() or {}).get("user"), url)

    # ---- platform role from a realm role (group membership)
    uid = admin("GET", f"/users?email={urllib.parse.quote(owner_email)}&exact=true")[1][0]["id"]
    gid = next(g["id"] for g in admin("GET", "/groups")[1] if g["name"] == "platform-admins")
    check("added to platform-admins group", admin("PUT", f"/users/{uid}/groups/{gid}")[0] == 204)
    s, _ = owner.api("GET", "/api/admin/companies")
    check("platform role not yet in this session's token", s == 404)
    expire_access(db, owner_email)
    s, _ = owner.api("GET", "/api/admin/companies")
    check("platform role applied at the next token refresh", s == 200, s)
    admin("DELETE", f"/users/{uid}/groups/{gid}")

    # ---- multi-factor authentication: an admin requires TOTP, the user enrols, later sign-ins ask for the code
    check("admin requires OTP enrolment", admin("PUT", f"/users/{uid}", {"requiredActions": ["CONFIGURE_TOTP"]})[0] == 204)
    owner.api("POST", "/api/auth/logout", {})
    mfa = Browser()
    s, page, _, url = mfa.follow(APP + "/api/auth/login")
    s, page, h, url = mfa.follow(form_action(page, "kc-form-login"), {"username": owner_email, "password": PASSWORD, "credentialId": ""})
    sec = re.search(r'name="totpSecret"[^>]*value="([^"]+)"', page) or re.search(r'value="([^"]+)"[^>]*name="totpSecret"', page)
    check("Keycloak asks to set up an authenticator app", sec, url)
    if sec:
        act = re.search(r'<form[^>]*id="kc-totp-settings-form"[^>]*action="([^"]+)"', page) or re.search(r'<form[^>]*action="([^"]+)"', page)
        s, page, h, url = mfa.follow(html.unescape(act.group(1)), {"totp": totp(sec.group(1)), "totpSecret": sec.group(1), "userLabel": "e2e"})
        check("OTP enrolment completes the sign-in", "/api/auth/callback" in url and (mfa.me() or {}).get("user"), url)
        mfa.api("POST", "/api/auth/logout", {})
        b2 = Browser()
        s, page, _, url = b2.follow(APP + "/api/auth/login")
        s, page, h, url = b2.follow(form_action(page, "kc-form-login"), {"username": owner_email, "password": PASSWORD, "credentialId": ""})
        check("password alone is not enough once OTP is set up", 'name="otp"' in page and "/api/auth/callback" not in url, url)
        act = re.search(r'<form[^>]*id="kc-otp-login-form"[^>]*action="([^"]+)"', page)
        s, p2, h, u2 = b2.follow(html.unescape(act.group(1)), {"otp": "000000" if totp(sec.group(1)) != "000000" else "111111"})
        check("wrong OTP refused", "/api/auth/callback" not in u2)
        act = re.search(r'<form[^>]*id="kc-otp-login-form"[^>]*action="([^"]+)"', p2)
        time.sleep(31 - time.time() % 30)        # Keycloak refuses a code already used in this 30 s window (replay protection)
        s, page, h, url = b2.follow(html.unescape(act.group(1)), {"otp": totp(sec.group(1))})
        check("correct OTP signs in", "/api/auth/callback" in url and (b2.me() or {}).get("user"), url)
        owner = b2

    # ---- invitation to a second, new user
    s, inv = owner.api("POST", f"/api/tenants/{tid}/invitations", {"email": member_email, "role": "viewer", "company_scope": "all"})
    check("invitation created and e-mailed", s == 201 and inv.get("email_sent") is True, str(inv)[:200])
    link = last_mail_link(member_email, re.escape(APP) + r"/#invite=[A-Za-z0-9_-]+", time.time() - 30)
    check("invitation e-mail contains the link", link)
    member = Browser()
    register(member, member_email, "Mia", "Member")
    member.me()
    s, r = member.api("POST", "/api/invitations/accept", {"token": link.split("#invite=")[1]})
    check("invitee accepts after verified registration", s == 200, str(r)[:200])
    s, r = member.api("GET", "/api/companies")
    check("invitee sees the organisation's company", s == 200 and len(r["companies"]) == 1)
    s, _ = member.api("PUT", f"/api/companies/{r['companies'][0]['id']}", {"employee_count": 4})
    check("viewer cannot modify", s == 403)

    # ---- admin-forced logout → back-channel logout reaches the app immediately
    muid = admin("GET", f"/users?email={urllib.parse.quote(member_email)}&exact=true")[1][0]["id"]
    check("Keycloak admin logs the member out", admin("POST", f"/users/{muid}/logout")[0] == 204)
    time.sleep(1.0)
    s, _ = member.api("GET", "/api/companies")
    check("back-channel logout ended the app session immediately", s == 401, s)

    # ---- disabled account
    login(member, member_email)
    check("member signed in again", (member.me() or {}).get("user"))
    check("Keycloak admin disables the member", admin("PUT", f"/users/{muid}", {"enabled": False})[0] == 204)
    time.sleep(1.0)
    expire_access(db, member_email)
    s, _ = member.api("GET", "/api/companies")
    check("disabled account loses access", s == 401, s)
    s, page, url = login(Browser(), member_email)
    check("disabled account cannot sign in", "/api/auth/callback" not in url, url)

    srv.shutdown()
    srv.server_close()
    tmp.cleanup()
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
