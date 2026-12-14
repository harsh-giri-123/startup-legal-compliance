"""A small OpenID Connect provider that behaves like a Keycloak realm, for tests (standard library only).

It signs real RS256 tokens with a freshly generated 2048-bit RSA key, publishes discovery and JWKS documents,
implements the authorization-code flow with PKCE (S256), refresh tokens, end-session (browser redirect and the
server-side refresh-token logout), and can mint arbitrary tokens for negative tests. Token claims follow Keycloak's
layout: typ, azp, sid, realm_access.roles, aud ["legalops-api", "account"].

Not for production use: there are no passwords; a test chooses the user with the extra `login_as` parameter.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT_ID, CLIENT_SECRET, API_AUDIENCE = "legalops-web", "test-client-secret-0123456789", "legalops-api"


# ---------------------------------------------------------------- RSA key generation and signing
def _is_probable_prime(n, rounds=40):
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits):
    while True:
        c = secrets.randbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_probable_prime(c):
            return c


class RSAKey:
    def __init__(self, bits=2048, e=65537):
        while True:
            p, q = _prime(bits // 2), _prime(bits // 2)
            phi = (p - 1) * (q - 1)
            if p != q and phi % e and (p * q).bit_length() == bits:
                break
        self.n, self.e, self.d = p * q, e, pow(e, -1, phi)
        self.kid = secrets.token_hex(8)

    def jwk(self):
        b = lambda i: base64.urlsafe_b64encode(i.to_bytes((i.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()
        return {"kid": self.kid, "kty": "RSA", "alg": "RS256", "use": "sig", "n": b(self.n), "e": b(self.e)}

    def sign(self, msg: bytes) -> bytes:
        k = (self.n.bit_length() + 7) // 8
        t = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(msg).digest()
        em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
        return pow(int.from_bytes(em, "big"), self.d, self.n).to_bytes(k, "big")


_KEYS = {}


def shared_key(name="main"):
    """Key generation takes a second or two, so each process makes each named key once."""
    if name not in _KEYS:
        _KEYS[name] = RSAKey()
    return _KEYS[name]


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt(claims, key, alg="RS256", kid=None, header_extra=None):
    h = {"alg": alg, "typ": "JWT", "kid": kid or key.kid, **(header_extra or {})}
    si = b64(json.dumps(h).encode()) + "." + b64(json.dumps(claims).encode())
    sig = key.sign(si.encode()) if alg == "RS256" else b""
    return si + "." + b64(sig)


# ---------------------------------------------------------------- the provider
class FakeIdP:
    def __init__(self, access_ttl=300, port=0, interactive=False, public_base=None):
        self.key = shared_key()
        self.interactive = interactive     # dev mode: an email picker instead of login_as, and /dev/next for scripted browsers
        self.next_login = None
        self.access_ttl = access_ttl
        self.users, self.sessions, self.codes, self.refresh = {}, {}, {}, {}
        self.lock = threading.Lock()
        self.logouts = []
        idp = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body=b"", ctype="application/json", headers=()):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                idp._get(self)

            def do_POST(self):
                idp._post(self)

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.srv.daemon_threads = True
        self.base = public_base or f"http://127.0.0.1:{self.srv.server_address[1]}"   # public_base: behind a proxy
        self.issuer = self.base + "/realms/test"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    # -- test controls
    def add_user(self, email, name="User", verified=True, roles=(), sub=None):
        sub = sub or secrets.token_hex(16)
        self.users[sub] = {"email": email, "name": name, "verified": verified, "roles": list(roles), "enabled": True}
        return sub

    def sub_for(self, email):
        return next(s for s, u in self.users.items() if u["email"] == email)

    def disable(self, sub):
        self.users[sub]["enabled"] = False

    def end_sessions(self, sub):
        for sid, s in self.sessions.items():
            if s["sub"] == sub:
                s["active"] = False

    def config(self, app_url="http://127.0.0.1", **kw):
        from server.oidc import Config
        return Config(self.issuer, CLIENT_ID, CLIENT_SECRET, app_url, API_AUDIENCE, **kw)

    # -- tokens
    def access_claims(self, _sub, _sid, **over):
        sub, sid = _sub, _sid
        u, now = self.users[sub], int(time.time())
        c = {"exp": now + self.access_ttl, "iat": now, "jti": secrets.token_hex(8), "iss": self.issuer, "aud": [API_AUDIENCE, "account"],
             "sub": sub, "typ": "Bearer", "azp": CLIENT_ID, "sid": sid, "realm_access": {"roles": ["default-roles-test", *u["roles"]]},
             "scope": "openid email profile", "email_verified": u["verified"], "name": u["name"], "preferred_username": u["email"],
             "email": u["email"]}
        c.update(over)
        return c

    def id_claims(self, _sub, _sid, nonce=None, **over):
        sub, sid = _sub, _sid
        u, now = self.users[sub], int(time.time())
        c = {"exp": now + self.access_ttl, "iat": now, "jti": secrets.token_hex(8), "iss": self.issuer, "aud": CLIENT_ID, "sub": sub,
             "typ": "ID", "azp": CLIENT_ID, "sid": sid, "email_verified": u["verified"], "name": u["name"], "email": u["email"]}
        if nonce:
            c["nonce"] = nonce
        c.update(over)
        return c

    def token(self, claims, **kw):
        return jwt(claims, self.key, **kw)

    def access_token(self, email, **over):
        """A valid bearer token for an API client (a new Keycloak session)."""
        sub = self.sub_for(email)
        sid = secrets.token_hex(8)
        self.sessions[sid] = {"sub": sub, "active": True}
        return self.token(self.access_claims(sub, sid, **over))

    def logout_token(self, sid=None, sub=None, **over):
        c = {"iss": self.issuer, "aud": CLIENT_ID, "iat": int(time.time()), "jti": secrets.token_hex(8),
             "events": {"http://schemas.openid.net/event/backchannel-logout": {}}, "typ": "Logout"}
        if sid:
            c["sid"] = sid
        if sub:
            c["sub"] = sub
        c.update(over)
        return self.token(c)

    def _issue(self, sub, sid, nonce=None):
        rt = secrets.token_urlsafe(24)
        self.refresh[rt] = sid
        return {"access_token": self.token(self.access_claims(sub, sid)), "id_token": self.token(self.id_claims(sub, sid, nonce)),
                "refresh_token": rt, "expires_in": self.access_ttl, "refresh_expires_in": 1800, "token_type": "Bearer"}

    # -- HTTP
    def _get(self, h):
        u = urllib.parse.urlsplit(h.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        p = u.path.replace("/realms/test", "", 1)
        if p == "/.well-known/openid-configuration":
            oc = self.issuer + "/protocol/openid-connect"
            return h._send(200, {"issuer": self.issuer, "authorization_endpoint": oc + "/auth", "token_endpoint": oc + "/token",
                                 "jwks_uri": oc + "/certs", "end_session_endpoint": oc + "/logout", "userinfo_endpoint": oc + "/userinfo",
                                 "code_challenge_methods_supported": ["S256"]})
        if p == "/protocol/openid-connect/certs":
            return h._send(200, {"keys": [self.key.jwk()]})
        if p in ("/protocol/openid-connect/auth", "/protocol/openid-connect/registrations"):
            ok = (q.get("client_id") == CLIENT_ID and q.get("response_type") == "code" and q.get("code_challenge_method") == "S256"
                  and q.get("code_challenge") and q.get("state") and q.get("nonce") and "openid" in q.get("scope", "").split()
                  and q.get("redirect_uri", "").startswith("http://127.0.0.1:") and q["redirect_uri"].endswith("/api/auth/callback"))
            if not ok:
                return h._send(400, {"error": "invalid_request"})
            if q.get("deny"):
                loc = q["redirect_uri"] + "?" + urllib.parse.urlencode({"error": "access_denied", "state": q["state"]})
                return h._send(302, headers=(("Location", loc),))
            sub = q.get("login_as")
            if self.interactive and not sub:
                email = (q.get("login_email") or q.get("login_hint") or "").strip().lower()
                if not email and self.next_login:
                    email, self.next_login = self.next_login, None
                if not email:
                    return h._send(200, self._picker(q).encode(), "text/html; charset=utf-8")
                sub = next((s for s, u in self.users.items() if u["email"] == email), None) or self.add_user(
                    email, email.split("@")[0].replace(".", " ").title(), roles=_dev_roles(email))
            if sub not in self.users or not self.users[sub]["enabled"]:
                return h._send(400, {"error": "login_required"})
            sid = secrets.token_hex(8)
            code = secrets.token_urlsafe(24)
            with self.lock:
                self.sessions[sid] = {"sub": sub, "active": True}
                self.codes[code] = {"sub": sub, "sid": sid, "nonce": q["nonce"], "challenge": q["code_challenge"], "redirect_uri": q["redirect_uri"],
                                    "registration": p.endswith("registrations")}
            loc = q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"], "session_state": sid})
            return h._send(302, headers=(("Location", loc),))
        if self.interactive and h.path.startswith("/dev/next?"):
            # scripted browser tests: the next authorization request signs in as this email (created if new)
            dq = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
            email = dq.get("email", "").strip().lower()
            sub = next((s for s, u in self.users.items() if u["email"] == email), None) or self.add_user(email, dq.get("name") or "User")
            self.users[sub].update(verified=dq.get("verified", "1") == "1", roles=[r for r in dq.get("roles", "").split(",") if r], enabled=True)
            if "name" in dq:
                self.users[sub]["name"] = dq["name"]
            self.next_login = email
            return h._send(200, {"sub": sub}, headers=(("Access-Control-Allow-Origin", "*"),))
        if p == "/protocol/openid-connect/logout":
            return h._send(302, headers=(("Location", q.get("post_logout_redirect_uri", "/")),))
        h._send(404, {"error": "not_found"})

    def _picker(self, q):
        from html import escape
        hidden = "".join(f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k, v in q.items() if k != "login_email")
        known = "".join(f'<option value="{escape(u["email"])}">' for u in self.users.values())
        return ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Development sign-in</title></head><body style="font:16px system-ui;max-width:28em;margin:3em auto">'
                '<h1>Development sign-in</h1><p>This stands in for Keycloak on a developer machine. There are no passwords: any email signs in, '
                'and a new email creates a verified user.</p><form method="get"><label>Email <input name="login_email" type="email" required list="known" autofocus>'
                f'</label><datalist id="known">{known}</datalist>{hidden} <button>Sign in</button></form></body></html>')

    def _client_ok(self, h):
        a = h.headers.get("Authorization", "")
        if not a.startswith("Basic "):
            return False
        cid, _, sec = base64.b64decode(a[6:]).decode().partition(":")
        return urllib.parse.unquote(cid) == CLIENT_ID and urllib.parse.unquote(sec) == CLIENT_SECRET

    def _post(self, h):
        p = urllib.parse.urlsplit(h.path).path.replace("/realms/test", "", 1)
        n = int(h.headers.get("Content-Length") or 0)
        f = {k: v[0] for k, v in urllib.parse.parse_qs(h.rfile.read(n).decode()).items()}
        if not self._client_ok(h):
            return h._send(401, {"error": "unauthorized_client"})
        if p == "/protocol/openid-connect/token":
            with self.lock:
                if f.get("grant_type") == "authorization_code":
                    c = self.codes.pop(f.get("code"), None)
                    if not c or c["redirect_uri"] != f.get("redirect_uri"):
                        return h._send(400, {"error": "invalid_grant"})
                    if b64(hashlib.sha256((f.get("code_verifier") or "").encode()).digest()) != c["challenge"]:
                        return h._send(400, {"error": "invalid_grant", "error_description": "PKCE verification failed"})
                    return h._send(200, self._issue(c["sub"], c["sid"], c["nonce"]))
                if f.get("grant_type") == "refresh_token":
                    sid = self.refresh.pop(f.get("refresh_token"), None)
                    s = self.sessions.get(sid)
                    if not s or not s["active"] or not self.users[s["sub"]]["enabled"]:
                        return h._send(400, {"error": "invalid_grant"})
                    return h._send(200, self._issue(s["sub"], sid))
            return h._send(400, {"error": "unsupported_grant_type"})
        if p == "/protocol/openid-connect/logout":
            sid = self.refresh.get(f.get("refresh_token"))
            if sid in self.sessions:
                self.sessions[sid]["active"] = False
                self.logouts.append(sid)
            return h._send(204)
        h._send(404, {"error": "not_found"})


def _dev_roles(email):
    """Development sign-in only: the email prefix chooses a platform realm role (platform-admin…, platform-support…,
    template-manager…, template-reviewer…); everyone else has none."""
    for prefix, role in (("platform-admin", "platform_super_admin"), ("platform-support", "platform_support"), ("template-manager", "platform_template_manager"),
                         ("template-reviewer", "platform_template_reviewer")):
        if email.startswith(prefix):
            return [role]
    return []


def main(argv=None):
    """python3 -m tests.support.fake_idp --port 8090: a development identity provider (never in production)."""
    import argparse
    a = argparse.ArgumentParser(prog="python3 -m tests.support.fake_idp")
    a.add_argument("--port", type=int, default=8090)
    a.add_argument("--public-base", help="the URL browsers use when it sits behind a proxy, e.g. http://127.0.0.1:4180")
    a.add_argument("--admin", action="append", default=[], help="email that gets platform_super_admin")
    args = a.parse_args(argv)
    idp = FakeIdP(port=args.port, interactive=True, access_ttl=300, public_base=args.public_base)
    for e in args.admin:
        idp.add_user(e.lower(), "Platform admin", roles=["platform_super_admin"])
    print(f"LOT_OIDC_ISSUER={idp.issuer}\nLOT_OIDC_CLIENT_SECRET={CLIENT_SECRET}\nLOT_OIDC_ALLOW_HTTP=1", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

