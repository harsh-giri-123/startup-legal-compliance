"""HTTP API + static site. Python standard library only (http.server, sqlite3).

Security model (docs/phase2/02_api.md):
  * Session cookie (HttpOnly, SameSite=Strict, Secure behind HTTPS); only its sha256 is stored.
  * Every state-changing /api request needs the X-CSRF-Token header of the session and a JSON body.
  * Every company route resolves the company through store.company_for(): organisation membership is checked
    server-side, and a company of another organisation is indistinguishable from one that does not exist (404).
  * Applicability is computed only here. Nothing the browser sends is accepted as a result.
"""
from __future__ import annotations

import base64
import collections
import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import access as AC
from . import assessment as A
from . import auth as AU
from . import oidc as O
from . import db as D
from . import report as R
from . import sample as SAMPLE
from . import security as S
from . import store as ST
from .kb import ENGINE_VERSION, get_kb
from .questionnaire import BY_ID, CATEGORIES, present

# Wizard step 5 ("Business information"): only questions that a Phase 1 rule reads.
ONBOARDING_QUESTIONS = ["A_HOLDING", "A_SUBSIDIARY", "A_SPECIAL_TYPE", "A_DPIIT", "E_BOOKS_ELECTRONIC"]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
MAX_BODY = 256 * 1024
COOKIE = "lot_session"
LOGIN_COOKIE = "lot_oidc"          # binds an OIDC sign-in in progress to the browser that started it (10 minutes)
def _trusted_proxies():
    """LOT_TRUSTED_PROXIES: comma-separated addresses or networks of the reverse proxy (in Docker the proxy is not on
    loopback, e.g. 172.16.0.0/12). Only these may set the client address through X-Forwarded-For."""
    import ipaddress
    out = []
    for part in (os.environ.get("LOT_TRUSTED_PROXIES") or "").split(","):
        if part.strip():
            out.append(ipaddress.ip_network(part.strip(), strict=False))
    return out


_PROXIES = _trusted_proxies()


def _trusted_proxy(ip):
    if not _PROXIES:
        return False
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a in n for n in _PROXIES)


RETURN_TO_RE = re.compile(r"^/(?![/\\])[A-Za-z0-9/_.#?=&%-]{0,300}$")


class HttpError(Exception):
    def __init__(self, status, message, extra=None):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra or {}


# ---------------------------------------------------------------- rate limiting (per client IP, in memory)
class RateLimiter:
    def __init__(self, limit, window):
        self.limit, self.window, self.hits, self.lock = limit, window, collections.defaultdict(collections.deque), threading.Lock()

    def check(self, key):
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                raise HttpError(429, "Too many attempts. Please wait a few minutes and try again.")
            q.append(now)


def _inline_script_hashes():
    try:
        with open(os.path.join(SITE, "index.html"), encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return []
    return ["'sha256-" + base64.b64encode(hashlib.sha256(m.encode()).digest()).decode() + "'"
            for m in re.findall(r"<script>(.*?)</script>", src, re.S)]


# ---------------------------------------------------------------- routing
ROUTES = []


def route(method, pattern, auth=True, admin=False):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn, auth, admin))
        return fn
    return deco


ID = r"([0-9a-f]{32})"


class App:
    def __init__(self, db_path, secure_cookies=False, trust_proxy=True, login_limit=(30, 300), register_limit=(20, 3600), oidc=None,
                 sensitive_limit=(60, 300)):
        self.db_path, self.secure_cookies, self.trust_proxy = db_path, secure_cookies, trust_proxy
        self.kb = get_kb()
        D.migrate(db_path, self.kb)
        self.login_limit = RateLimiter(*login_limit)            # sign-in starts and callbacks, per IP
        self.register_limit = RateLimiter(*register_limit)      # organisation creation, per IP
        self.sensitive_limit = RateLimiter(*sensitive_limit)    # invitations, membership changes, per IP
        self.oidc_cfg = oidc if oidc is not None else O.Config.from_env()
        self.oidc = O.Provider(self.oidc_cfg) if self.oidc_cfg else None
        self.session_key = S.load_session_key(db_path)
        self.csp = ("default-src 'self'; script-src 'self' " + " ".join(_inline_script_hashes()) +
                    "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'; "
                    "base-uri 'none'; form-action 'self'; object-src 'none'")


class Handler(BaseHTTPRequestHandler):
    server_version = "LegalOps"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    app: App = None

    # ------------------------------------------------------------ request framing
    # Behind a reverse proxy one keep-alive connection carries requests from many people. A request body that is not
    # read (an early 401/403/404/413/415, a GET with a body) would be parsed as the NEXT request on that connection,
    # letting someone smuggle a request whose response is delivered to another user. So: chunked bodies are refused,
    # and any response sent before the whole body was read closes the connection.
    def parse_request(self):
        self._body_read = False
        if not super().parse_request():
            return False
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self.json(411, {"error": "Send the request with a Content-Length."})
            return False
        return True

    def _unread_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return True
        return n != 0 and not self._body_read

    def _read(self, n):
        data = self.rfile.read(n)
        self._body_read = len(data) == n
        return data

    def log_message(self, fmt, *args):   # keep stdout readable under pm2; no query strings / bodies logged
        if os.environ.get("LOT_ACCESS_LOG"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------ helpers
    @property
    def ip(self):
        ip = self.client_address[0]
        if self.app.trust_proxy and (ip in ("127.0.0.1", "::1") or _trusted_proxy(ip)):
            fwd = self.headers.get("X-Forwarded-For")
            if fwd:
                ip = fwd.split(",")[-1].strip()[:45]
        return ip

    def _security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", self.app.csp)
        if self.app.secure_cookies:
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def send(self, status, body: bytes, ctype, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if getattr(self, "_body_read", True) is False and self._unread_body():
            self.send_header("Connection", "close")          # also sets close_connection: unread bytes never become a request
        self._security_headers()
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, obj, extra_headers=()):
        self.send(status, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8",
                  (("Cache-Control", "no-store"),) + tuple(extra_headers))

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise HttpError(413, "Request too large.")
        if n == 0:
            self._body_read = True
            return {}
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise HttpError(415, "Send JSON.")
        try:
            data = json.loads(self._read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise HttpError(400, "Malformed JSON.") from None
        if not isinstance(data, dict):
            raise HttpError(400, "Expected a JSON object.")
        return data

    def raw_form(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise HttpError(413, "Request too large.")
        if not (self.headers.get("Content-Type") or "").startswith("application/x-www-form-urlencoded"):
            raise HttpError(415, "Send a form.")
        return self._read(n)

    def raw_body(self, limit):
        """Binary upload body (evidence). Size is checked before reading."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise HttpError(400, "Bad Content-Length.") from None
        if n > limit:
            if n <= 4 * limit:   # drain so the client receives the answer instead of a broken connection
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
                self._body_read = left == 0
            else:
                self.close_connection = True
            raise HttpError(413, f"Files can be up to {limit // (1024 * 1024)} MB.")
        if n <= 0:
            raise S.ValidationError({"file": "The file is empty."})
        if not (self.headers.get("Content-Type") or "").startswith("application/octet-stream"):
            raise HttpError(415, "Send the file as application/octet-stream.")
        return self._read(n)

    def cookie_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and re.fullmatch(r"[A-Za-z0-9_-]{20,100}", v):
                return v
        return None

    def set_cookie(self, token, max_age, name=COOKIE, path="/", same_site="Strict"):
        attrs = f"{name}={token}; Path={path}; HttpOnly; SameSite={same_site}; Max-Age={max_age}"
        if self.app.secure_cookies or (self.headers.get("X-Forwarded-Proto") == "https"):
            attrs += "; Secure"
        return ("Set-Cookie", attrs)

    def cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name and re.fullmatch(r"[A-Za-z0-9_-]{20,100}", v):
                return v
        return None

    def bearer(self):
        a = self.headers.get("Authorization") or ""
        return a[7:].strip() if a[:7].lower() == "bearer " else None

    def redirect(self, url, extra_headers=()):
        self.send(302, b"", "text/plain; charset=utf-8", (("Location", url), ("Cache-Control", "no-store")) + tuple(extra_headers))

    def html_page(self, status, title, message, go=None, extra_headers=()):
        """Minimal server-rendered page for the sign-in callback (no scripts: the CSP stays strict)."""
        import html
        meta = f'<meta http-equiv="refresh" content="0;url={html.escape(go)}">' if go else ""
        body = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{meta}<title>{html.escape(title)}</title>'
                '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
                '<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem">'
                f'<h1 style="font-size:1.3rem">{html.escape(title)}</h1><p>{html.escape(message)}</p>'
                + (f'<p><a href="{html.escape(go)}">Continue</a></p>' if go else
                   '<p><a href="/api/auth/login">Try signing in again</a> · <a href="/">Home</a></p>') + '</body></html>').encode()
        self.send(status, body, "text/html; charset=utf-8", (("Cache-Control", "no-store"),) + tuple(extra_headers))

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != (self.headers.get("X-Forwarded-Host") or self.headers.get("Host")):
            raise HttpError(403, "Cross-origin request refused.")

    # ------------------------------------------------------------ dispatch
    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    def dispatch(self, method):
        url = urlsplit(self.path)
        if not url.path.startswith("/api/"):
            if method != "GET":
                return self.json(405, {"error": "Method not allowed."})
            return self.static(url.path)
        con = None
        try:
            for m, rx, fn, auth, admin in ROUTES:
                mt = rx.match(url.path)
                if not mt or m != method:
                    continue
                con = D.connect(self.app.db_path)
                ctx = {"con": con, "kb": self.app.kb, "query": parse_qs(url.query), "ip": self.ip, "user": None, "session": None}
                if method != "GET":
                    self.check_origin()
                user, sess, kind = self.authenticate(con, required=auth)
                ctx["user"], ctx["session"], ctx["auth_kind"] = user, sess, kind
                if auth:
                    if not user:
                        raise HttpError(401, "Please sign in.", {"reason": "signed_out"})
                    # cookie sessions need the CSRF header; bearer tokens are not sent automatically by browsers
                    if kind == "cookie" and method != "GET" and not _same(self.headers.get("X-CSRF-Token"), sess["csrf_token"]):
                        raise HttpError(403, "Your session has expired. Refresh the page and try again.")
                    if admin:
                        roles = set(user["platform_roles"].split())
                        if admin == "templates":     # template library: managers, reviewers, super admins (support: read-only)
                            from . import rbac as R
                            if not roles & (R.TEMPLATE_MANAGERS | R.TEMPLATE_REVIEWERS | {"platform_support"}):
                                raise HttpError(404, "Not found.")
                            if method != "GET" and not roles & (R.TEMPLATE_MANAGERS | R.TEMPLATE_REVIEWERS):
                                raise HttpError(403, "Platform support accounts have read-only access.")
                        else:
                            if not roles & {"platform_super_admin", "platform_support"}:
                                raise HttpError(404, "Not found.")
                            if method != "GET" and "platform_super_admin" not in roles:
                                raise HttpError(403, "Platform support accounts have read-only access.")
                    if method != "GET" and not admin:
                        _platform_view_guard(con, user, url.path)
                ctx["body"] = self.body() if method in ("POST", "PUT") and not getattr(fn, "raw", False) else {}
                return fn(self, ctx, *mt.groups())
            known = any(rx.match(url.path) for _, rx, *_ in ROUTES)
            raise HttpError(405 if known else 404, "Method not allowed." if known else "Not found.")
        except HttpError as e:
            self.json(e.status, {"error": e.message, **e.extra})
        except S.ValidationError as e:
            self.json(422, {"error": "Please check the highlighted fields.", "fields": e.errors})
        except ST.NotFound:
            self.json(404, {"error": "Not found."})
        except AC.Denied as e:
            self.json(403, {"error": str(e), "reason": "forbidden"})
        except O.OIDCError as e:
            print(f"OIDC: {e}", flush=True)
            self.json(503, {"error": "The sign-in service is not reachable right now. Please try again in a minute."})
        except ST.Forbidden as e:
            self.json(403 if "attempts" not in str(e) else 429, {"error": str(e) or "Not allowed."})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True   # the browser went away (page closed or navigated); nothing to answer
        except Exception:   # noqa: BLE001
            traceback.print_exc()
            self.json(500, {"error": "Something went wrong on our side. Nothing was saved."})
        finally:
            if con is not None:
                con.close()

    def authenticate(self, con, required=True):
        """(user, session, kind). A Bearer header wins over the cookie and is the only credential then looked at."""
        b = self.bearer()
        if b:
            if self.app.oidc is None:
                raise HttpError(401, "Sign-in is not configured on this server.")
            try:
                return AU.resolve_bearer(con, self.app.oidc, b, self.ip), None, "bearer"
            except O.TokenInvalid:
                raise HttpError(401, "Invalid or expired access token.", {"reason": "invalid_token"},
                                ) from None
        user, sess = AU.resolve_cookie(con, self.app.oidc, self.app.session_key, self.cookie_token(), self.ip)
        return user, sess, ("cookie" if user else None)

    # ------------------------------------------------------------ static files
    def static(self, path):
        rel = path.lstrip("/") or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        if any(part.startswith(".") for part in rel.split("/")) or "\\" in rel or "\x00" in rel:
            return self.send(404, b"Not found", "text/plain")
        full = os.path.realpath(os.path.join(SITE, rel))
        if not full.startswith(os.path.realpath(SITE) + os.sep) or not os.path.isfile(full):
            return self.send(404, b"Not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self.send(200, data, ctype, (("Cache-Control", "no-cache"),))


# ---------------------------------------------------------------- helpers for handlers
_SCOPED = re.compile(r"^/api/(companies|tenants)/([A-Za-z0-9_-]{1,64})(?:/|$)")


def _platform_view_guard(con, user, path):
    """Platform view is read-only: a platform administrator who reaches an organisation only through platform view
    (not as a member) cannot change anything in it. Checked centrally, before the handler and the body are read,
    for every company- or organisation-scoped write. Platform administration routes (admin=...) are not affected."""
    m = _SCOPED.match(path)
    if not m:
        return
    kind, rid = m.groups()
    if kind == "tenants":
        org = rid
    else:
        r = D.row(con, "SELECT organisation_id FROM companies WHERE id = ?", (rid,))
        org = r["organisation_id"] if r else None
    if org and AC.is_platform_view(con, user["id"], org):
        raise HttpError(403, "You are viewing this organisation as a platform administrator. Platform view is read-only.",
                        {"reason": "platform_view_read_only"})


def _same(a, b):
    import hmac
    return isinstance(a, str) and isinstance(b, str) and hmac.compare_digest(a.encode(), b.encode())


def _pub_user(u):
    roles = u["platform_roles"].split()
    return {"id": u["id"], "email": u["email"], "name": u["name"], "email_verified": bool(u["email_verified"]),
            "platform_roles": roles, "role": "admin" if roles else "member"}


def _audit_admin(ctx, action, company_id=None, detail=None):
    with D.transaction(ctx["con"]):
        D.audit(ctx["con"], ctx["user"]["id"], company_id, action, "admin", None, detail, ctx["ip"])


def _assessment_out(res):
    a = res["assessment"]
    if not a:
        return {"created": False, "assessment": None, "changes": []}
    return {"created": res["created"], "version": a["assessment_version"], "summary": D.jload(a["summary_json"]),
            "changes": res["changes"]}


# ---------------------------------------------------------------- public + auth
@route("GET", "/api/health", auth=False)
def health(h, ctx):
    h.json(200, {"ok": True, "mode": "account", "kb_version": ctx["kb"].version, "engine": ENGINE_VERSION,
                 "obligations": len(ctx["kb"].obligations)})


def _oidc(h):
    if h.app.oidc is None:
        raise HttpError(503, "Sign-in is not configured on this server. The administrator needs to set LOT_OIDC_ISSUER.")
    return h.app.oidc


@route("GET", "/api/auth/config", auth=False)
def auth_config(h, ctx):
    p = h.app.oidc
    links = {k: os.environ.get(f"LOT_{k.upper()}_URL") for k in ("terms", "privacy", "cookies", "disclaimer")}
    h.json(200, {"configured": bool(p), "registration": bool(p and p.cfg.registration),
                 "email_hint": os.environ.get("LOT_AUTH_EMAIL_HINT", "1") == "1",
                 "account_url": p.account_url() if p else None, "reset_url": p.reset_url() if p else None,
                 "links": {k: v for k, v in links.items() if v and RETURN_TO_RE.match(v) or (v or "").startswith("https://")}})


@route("GET", "/api/auth/login", auth=False)
def auth_login(h, ctx):
    """Starts the Authorization Code + PKCE flow: 302 to Keycloak (its sign-in or registration page)."""
    h.app.login_limit.check(ctx["ip"])
    p = _oidc(h)
    ret = (ctx["query"].get("return_to", ["/"])[0] or "/")
    ret = ret if RETURN_TO_RE.match(ret) else "/"
    register = ctx["query"].get("register", ["0"])[0] == "1" and p.cfg.registration
    hint = (ctx["query"].get("login_hint", [""])[0] or "").strip()
    hint = hint if len(hint) <= 254 and re.fullmatch(S.EMAIL_RE, hint) else None
    state, nonce, challenge, binding = AU.begin_login(ctx["con"], ret)
    url = p.authorization_url(state, nonce, challenge, register=register, login_hint=hint)
    h.redirect(url, (h.set_cookie(binding, AU.LOGIN_STATE_MINUTES * 60, LOGIN_COOKIE, "/api/auth/", "Lax"),))


def _auth_error(code):
    """Where a failed sign-in sends the browser: the sign-in page, which shows a plain message for the code (no details)."""
    return f"/?auth_error={code}#home"


@route("GET", "/api/auth/callback", auth=False)
def auth_callback(h, ctx):
    h.app.login_limit.check(ctx["ip"])
    p = _oidc(h)
    q = {k: (v[0] if v else None) for k, v in ctx["query"].items()}
    clear = h.set_cookie("", 0, LOGIN_COOKIE, "/api/auth/", "Lax")
    st = AU.take_login_state(ctx["con"], q.get("state"), h.cookie(LOGIN_COOKIE))
    if not st:
        return h.html_page(400, "Sign-in could not be completed", "This sign-in link has expired or was opened in a different "
                           "browser. Please start again.", _auth_error("expired"), extra_headers=(clear,))
    if q.get("error"):
        msg = "Sign-in was cancelled." if q["error"] == "access_denied" else "The sign-in service reported a problem."
        return h.html_page(400, "Not signed in", msg, _auth_error("cancelled" if q["error"] == "access_denied" else "provider"), extra_headers=(clear,))
    code = q.get("code")
    if not code or len(code) > 4096:
        return h.html_page(400, "Sign-in could not be completed", "The sign-in response was incomplete.", _auth_error("failed"), extra_headers=(clear,))
    try:
        tokens = p.exchange_code(code, st["code_verifier"])
        idc = p.validate_id(tokens.get("id_token"), st["nonce"])
        acc = p.validate_access(tokens["access_token"])
        if idc["sub"] != acc["sub"]:
            raise O.TokenInvalid("subject mismatch")
    except (O.InvalidGrant, O.TokenInvalid) as e:
        with D.transaction(ctx["con"]):
            D.audit(ctx["con"], None, None, "user.login_failed", "oidc", None, {"reason": str(e) or type(e).__name__}, ctx["ip"])
        return h.html_page(400, "Sign-in could not be completed", "The sign-in response could not be verified. Please start again.",
                           _auth_error("failed"), extra_headers=(clear,))
    try:
        user = AU.provision(ctx["con"], {**idc, **acc}, ctx["ip"])
    except ST.Forbidden as e:
        return h.html_page(403, "Not signed in", str(e), _auth_error("refused"), extra_headers=(clear,))
    token, _csrf = AU.start_session(ctx["con"], h.app.session_key, user, tokens, idc, acc, h.headers.get("User-Agent"), ctx["ip"])
    # A small same-site page instead of a 302: the SameSite=Strict session cookie is then sent on the next navigation.
    h.html_page(200, "Signed in", "Taking you to the app...", st["return_to"] or "/",
                (clear, h.set_cookie(token, AU.SESSION_MAX_HOURS * 3600)))


@route("POST", "/api/auth/logout")
def logout(h, ctx):
    if ctx["auth_kind"] != "cookie":
        raise HttpError(400, "Bearer tokens are ended at the identity provider, not here.")
    id_token = AU.end_session(ctx["con"], h.app.oidc, h.app.session_key, h.cookie_token(), ctx["ip"])
    url = h.app.oidc.end_session_url(id_token) if h.app.oidc else "/"
    h.json(200, {"ok": True, "logout_url": url}, (h.set_cookie("", 0),))


@route("POST", "/api/auth/backchannel-logout", auth=False)
def backchannel_logout(h, ctx):
    """OpenID Connect Back-Channel Logout: Keycloak calls this when a user's session ends there (sign-out elsewhere,
    admin action, account disabled). Every application session tied to that Keycloak session is deleted."""
    from urllib.parse import parse_qs as _pq
    p = _oidc(h)
    try:
        form = _pq(h.raw_form(16384).decode("ascii"))
        n = AU.backchannel_logout(ctx["con"], p, (form.get("logout_token") or [""])[0], ctx["ip"])
    except (O.TokenInvalid, UnicodeDecodeError, ValueError):
        return h.json(400, {"error": "invalid_request"})
    h.json(200, {"sessions_ended": n})


backchannel_logout.raw = True


@route("GET", "/api/auth/me", auth=False)
def me(h, ctx):
    u = ctx["user"]
    if not u:
        return h.json(200, {"user": None, "configured": bool(h.app.oidc)})
    from . import tenancy as TN
    h.json(200, {"user": _pub_user(u), "csrf": ctx["session"]["csrf_token"] if ctx["session"] else None,
                 "session_expires_at": ctx["session"]["expires_at"] if ctx["session"] else None,
                 "account_url": h.app.oidc.account_url() if h.app.oidc else None,
                 "tenants": TN.my_tenants(ctx["con"], u) + TN.viewed_tenant(ctx["con"], u, ctx["query"].get("tenant", [None])[0], ctx["ip"]),
                 "invitations": TN.my_invitations(ctx["con"], u)})


@route("GET", "/api/meta/onboarding")
def meta(h, ctx):
    from .facts import fy_label
    cur = fy_label(ST.today())
    s = int(cur[:4])
    h.json(200, {"company_types": ST.COMPANY_TYPES, "states": ST.STATES, "industries": ST.INDUSTRIES,
                 "designations": ST.DESIGNATIONS, "shareholder_types": ST.SH_TYPES,
                 "financial_years": [f"{y}-{(y + 1) % 100:02d}" for y in range(s, s - 6, -1)],
                 "data_status": [{"value": "no_revenue", "label": "No revenue yet"},
                                 {"value": "actual", "label": "Revenue generated (final figures)"},
                                 {"value": "estimate", "label": "Revenue generated (estimate)"},
                                 {"value": "unavailable", "label": "Financial information unavailable"}],
                 "onboarding_questions": [present(BY_ID[q], {"fy_start": ST.today()}) for q in ONBOARDING_QUESTIONS],
                 "categories": CATEGORIES, "statuses": [{"value": s_, "label": A.STATUS_LABEL[s_]} for s_ in A.STATUSES]})


# ---------------------------------------------------------------- companies
@route("GET", "/api/companies")
def companies(h, ctx):
    tid = (ctx["query"].get("tenant", [None])[0] or None)
    if tid and not AC.org_access(ctx["con"], ctx["user"]["id"], tid):
        raise ST.NotFound()
    h.json(200, {"companies": ST.list_companies(ctx["con"], ctx["user"], tid)})


@route("POST", "/api/companies")
def company_create(h, ctx):
    h.json(201, ST.create_company(ctx["con"], ctx["kb"], ctx["user"], ctx["body"], ctx["ip"]))


@route("GET", f"/api/companies/{ID}")
def company_get(h, ctx, cid):
    h.json(200, ST.get_profile(ctx["con"], ctx["user"], cid))


@route("PUT", f"/api/companies/{ID}")
def company_update(h, ctx, cid):
    h.json(200, ST.update_company(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], ctx["ip"]))


@route("DELETE", f"/api/companies/{ID}")
def company_archive(h, ctx, cid):
    c = ST.company_for(ctx["con"], ctx["user"], cid)
    AC.require(ctx["con"], ctx["user"], c, "company.delete")
    with D.transaction(ctx["con"]):
        ctx["con"].execute("UPDATE companies SET company_status = 'archived', updated_at = ? WHERE id = ?", (D.now(), cid))
        D.audit(ctx["con"], ctx["user"]["id"], cid, "company.archive", "company", cid, {"name": c["company_name"]}, ctx["ip"])
    h.json(200, {"ok": True})


@route("POST", f"/api/companies/{ID}/directors")
def director_add(h, ctx, cid):
    h.json(201, ST.save_director(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], None, ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/directors/{ID}")
def director_edit(h, ctx, cid, did):
    h.json(200, ST.save_director(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], did, ctx["ip"]))


@route("DELETE", f"/api/companies/{ID}/directors/{ID}")
def director_remove(h, ctx, cid, did):
    h.json(200, ST.remove_director(ctx["con"], ctx["kb"], ctx["user"], cid, did, ctx["ip"]))


@route("POST", f"/api/companies/{ID}/shareholders")
def sh_add(h, ctx, cid):
    h.json(201, ST.save_shareholder(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], None, ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/shareholders/{ID}")
def sh_edit(h, ctx, cid, sid):
    h.json(200, ST.save_shareholder(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], sid, ctx["ip"]))


@route("DELETE", f"/api/companies/{ID}/shareholders/{ID}")
def sh_remove(h, ctx, cid, sid):
    h.json(200, ST.remove_shareholder(ctx["con"], ctx["kb"], ctx["user"], cid, sid, ctx["ip"]))


@route("PUT", f"/api/companies/{ID}/financials/(\\d{{4}}-\\d{{2}})")
def fin_put(h, ctx, cid, fy):
    h.json(200, ST.save_financial(ctx["con"], ctx["kb"], ctx["user"], cid, {**ctx["body"], "financial_year": fy}, ctx["ip"]))


@route("DELETE", f"/api/companies/{ID}/financials/(\\d{{4}}-\\d{{2}})")
def fin_del(h, ctx, cid, fy):
    h.json(200, ST.delete_financial(ctx["con"], ctx["kb"], ctx["user"], cid, fy, ctx["ip"]))


# ---------------------------------------------------------------- questionnaire + assessments
@route("GET", f"/api/companies/{ID}/questionnaire")
def q_get(h, ctx, cid):
    h.json(200, ST.questionnaire(ctx["con"], ctx["user"], cid))


@route("PUT", f"/api/companies/{ID}/questionnaire")
def q_put(h, ctx, cid):
    h.json(200, ST.save_answers(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"].get("answers"), ctx["ip"]))


@route("POST", f"/api/companies/{ID}/assessments")
def a_complete(h, ctx, cid):
    h.json(200, _assessment_out(ST.complete_assessment(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["ip"])))


@route("POST", f"/api/companies/{ID}/assessments/refresh")
def a_refresh(h, ctx, cid):
    h.json(200, _assessment_out(ST.refresh_assessment(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["ip"])))


@route("GET", f"/api/companies/{ID}/assessments/current")
def a_current(h, ctx, cid):
    h.json(200, ST.assessment_view(ctx["con"], ctx["kb"], ctx["user"], cid))


@route("GET", f"/api/companies/{ID}/assessments/(\\d{{1,6}})")
def a_version(h, ctx, cid, v):
    h.json(200, ST.assessment_view(ctx["con"], ctx["kb"], ctx["user"], cid, int(v)))


@route("GET", f"/api/companies/{ID}/assessments/(current|\\d{{1,6}})/report.html")
def a_report(h, ctx, cid, v):
    view = ST.assessment_view(ctx["con"], ctx["kb"], ctx["user"], cid, None if v == "current" else int(v))
    name = re.sub(r"[^A-Za-z0-9]+", "-", view["company"]["name"]).strip("-")[:60] or "company"
    h.send(200, R.render(view).encode(), "text/html; charset=utf-8",
           (("Content-Disposition", f'attachment; filename="{name}-assessment-v{view["assessment"]["version"]}.html"'),
            ("Cache-Control", "no-store")))


@route("GET", f"/api/companies/{ID}/history")
def a_history(h, ctx, cid):
    h.json(200, ST.history(ctx["con"], ctx["kb"], ctx["user"], cid))


@route("GET", f"/api/companies/{ID}/compliance")
def c_get(h, ctx, cid):
    h.json(200, {"records": ST.compliance(ctx["con"], ctx["user"], cid)})


@route("PUT", f"/api/companies/{ID}/compliance")
def c_put(h, ctx, cid):
    h.json(200, {"records": ST.set_compliance(ctx["con"], ctx["kb"], ctx["user"], cid, ctx["body"], ctx["ip"])})


@route("DELETE", f"/api/companies/{ID}/compliance/(OB-[A-Z]+-\\d{{3}})/([A-Za-z0-9-]{{1,20}})")
def c_del(h, ctx, cid, oid, cycle):
    h.json(200, {"records": ST.clear_compliance(ctx["con"], ctx["user"], cid, oid, cycle, ctx["ip"])})


# ---------------------------------------------------------------- sample data
def _sample_tenant(ctx):
    """Sample companies are created and removed only in an organisation where the user may create companies."""
    tid = ctx["query"].get("tenant", [None])[0] or ctx["body"].get("tenant_id")
    return ST.tenant_for_create(ctx["con"], ctx["user"], tid)


@route("GET", "/api/sample-data")
def sd_status(h, ctx):
    h.json(200, SAMPLE.status(ctx["con"], _sample_tenant(ctx)))


@route("POST", "/api/sample-data/load")
def sd_load(h, ctx):
    h.json(200, SAMPLE.load(ctx["con"], ctx["kb"], ctx["user"]["id"], _sample_tenant(ctx), ip=ctx["ip"], db_path=h.app.db_path))


@route("POST", "/api/sample-data/remove")
def sd_remove(h, ctx):
    h.json(200, SAMPLE.remove(ctx["con"], ctx["user"]["id"], _sample_tenant(ctx), ctx["ip"], db_path=h.app.db_path))


# ---------------------------------------------------------------- administration (role admin; every read is audited)
@route("GET", "/api/admin/companies", admin=True)
def adm_companies(h, ctx):
    con = ctx["con"]
    cs = D.rows(con, "SELECT c.id, c.company_name, c.is_sample, c.company_status, c.incorporation_date, c.created_at, u.email AS owner "
                     "FROM companies c JOIN users u ON u.id = c.created_by ORDER BY c.created_at DESC LIMIT 500")
    for c in cs:
        a = A.latest_completed(con, c["id"])
        c["assessment"] = {"version": a["assessment_version"], "completed_at": a["completed_at"],
                           "counts": D.jload(a["summary_json"])["counts"]} if a else None
    _audit_admin(ctx, "admin.list_companies")
    h.json(200, {"companies": cs})


@route("GET", f"/api/admin/companies/{ID}", admin=True)
def adm_company(h, ctx, cid):
    con = ctx["con"]
    v = ctx["query"].get("version", [None])[0]
    try:
        view = ST.assessment_view(con, ctx["kb"], ctx["user"], cid, int(v) if v and v.isdigit() else None, admin=True)
    except ST.NotFound:
        view = None
    c = D.row(con, "SELECT * FROM companies WHERE id = ?", (cid,))
    if not c:
        raise ST.NotFound()
    a = D.row(con, "SELECT * FROM applicability_assessments WHERE id = ?", (view["assessment"]["id"],)) if view else None
    versions = D.rows(con, "SELECT assessment_version, assessment_status, trigger, trigger_reason, completed_at, as_of_date, kb_version "
                           "FROM applicability_assessments WHERE company_id = ? ORDER BY assessment_version DESC", (cid,))
    _audit_admin(ctx, "admin.view_company", cid)
    h.json(200, {"company": c, "view": view, "versions": versions,
                 "facts": D.jload(a["facts_json"]) if a else None, "provenance": D.jload(a["provenance_json"]) if a else None,
                 "responses": A.responses(con, a["id"]) if a else {}})


@route("GET", f"/api/admin/companies/{ID}/trace/(OB-[A-Z]+-\\d{{3}})", admin=True)
def adm_trace(h, ctx, cid, oid):
    con = ctx["con"]
    v = ctx["query"].get("version", [None])[0]
    if v and v.isdigit():
        a = D.row(con, "SELECT * FROM applicability_assessments WHERE company_id = ? AND assessment_version = ?", (cid, int(v)))
    else:
        a = A.latest_completed(con, cid)
    if not a:
        raise ST.NotFound()
    log = D.row(con, "SELECT * FROM rule_execution_log WHERE assessment_id = ? AND legal_obligation_id = ?", (a["id"], oid))
    ob = D.row(con, "SELECT * FROM company_obligations WHERE assessment_id = ? AND legal_obligation_id = ?", (a["id"], oid))
    if not log:
        raise ST.NotFound()
    o = ctx["kb"].by_id[oid]
    _audit_admin(ctx, "admin.view_trace", cid, {"obligation": oid, "version": a["assessment_version"]})
    h.json(200, {"obligation": {"id": oid, "title": o["obligation_name"], "legal_review_status": o["legal_review_status"],
                                "research_status": o["research_status"], "sections": o.get("sections"), "rules": o.get("rules")},
                 "version": a["assessment_version"], "result": ob, "trace": D.jload(log["trace_json"]),
                 "evaluations": log["evaluations"], "duration_us": log["duration_us"]})


@route("GET", "/api/admin/rule-logs", admin=True)
def adm_logs(h, ctx):
    con = ctx["con"]
    q = ctx["query"]
    oid = (q.get("obligation", [None])[0] or "")[:20]
    args, where = [], ""
    if oid:
        where, args = "WHERE l.legal_obligation_id = ?", [oid]
    rows = D.rows(con, f"SELECT l.legal_obligation_id, l.evaluations, l.duration_us, l.created_at, a.assessment_version, c.company_name, c.id AS company_id, "
                       f"o.applicability_status FROM rule_execution_log l JOIN applicability_assessments a ON a.id = l.assessment_id "
                       f"JOIN companies c ON c.id = a.company_id JOIN company_obligations o ON o.assessment_id = l.assessment_id "
                       f"AND o.legal_obligation_id = l.legal_obligation_id {where} ORDER BY l.created_at DESC LIMIT 300", args)
    _audit_admin(ctx, "admin.rule_logs", None, {"obligation": oid or None})
    h.json(200, {"logs": rows})


@route("GET", "/api/admin/review-queue", admin=True)
def adm_queue(h, ctx):
    """Latest assessment of each active company: missing information and unverified conditions, aggregated by rule."""
    con = ctx["con"]
    rows = D.rows(con, "SELECT o.legal_obligation_id, o.applicability_status, o.missing_information, o.applicability_reason, c.company_name, c.id AS company_id "
                       "FROM company_obligations o JOIN companies c ON c.id = o.company_id "
                       "WHERE o.assessment_id IN (SELECT a.id FROM applicability_assessments a WHERE a.assessment_status = 'completed' AND "
                       "a.assessment_version = (SELECT MAX(b.assessment_version) FROM applicability_assessments b WHERE b.company_id = a.company_id "
                       "AND b.assessment_status = 'completed')) AND o.applicability_status IN ('INFORMATION_REQUIRED','PROFESSIONAL_REVIEW_REQUIRED')")
    agg = {}
    for r in rows:
        k = (r["legal_obligation_id"], r["applicability_status"])
        x = agg.setdefault(k, {"obligation_id": k[0], "title": ctx["kb"].title(k[0]), "status": k[1], "companies": 0, "missing": collections.Counter(),
                               "reason": r["applicability_reason"]})
        x["companies"] += 1
        for m in D.jload(r["missing_information"]) or []:
            x["missing"][m["label"]] += 1
    unverified = [{"id": t["threshold_id"], "version": t["version"], "value": t["value"], "unit": t.get("unit"),
                   "status": t["verification_status"]} for t in ctx["kb"].thresholds if not t["verification_status"].startswith("Verified")]
    _audit_admin(ctx, "admin.review_queue")
    h.json(200, {"items": [{**v, "missing": dict(v["missing"])} for v in sorted(agg.values(), key=lambda v: (-v["companies"], v["obligation_id"]))],
                 "unverified_thresholds": unverified})


@route("POST", "/api/admin/rule-test", admin=True)
def adm_rule_test(h, ctx):
    """Evaluates one rule against an ad-hoc fact set. Nothing is stored except the audit entry."""
    b = ctx["body"]
    kb = ctx["kb"]
    oid = b.get("obligation_id")
    if oid not in kb.by_id:
        raise S.ValidationError({"obligation_id": "Unknown obligation."})
    e = {}
    as_of = S.clean_date(b.get("as_of") or ST.today().isoformat(), "as_of", e, not_after=dt.date(2100, 1, 1))
    facts = b.get("facts") or {}
    events = b.get("events") or []
    if not isinstance(facts, dict) or len(facts) > 80 or not isinstance(events, list) or len(events) > 40:
        e["facts"] = "facts must be an object and events a list."
    if e:
        raise S.ValidationError(e)
    allowed_events = set(kb.all_tree_events()) | {"INCORPORATED"}
    profile = {k: v for k, v in facts.items() if isinstance(k, str) and isinstance(v, (str, int, float, bool, type(None)))}
    profile["events"] = [x for x in events if x in allowed_events]
    o = kb.by_id[oid]
    r = kb.engine().evaluate(o, profile, dt.date.fromisoformat(as_of))

    class _B:   # minimal stand-in for FactBuilder for classify()
        inc = dt.date.fromisoformat(profile["incorporation_date"]) if isinstance(profile.get("incorporation_date"), str) else None
    cls = A.classify(kb, o, r, _B)
    _audit_admin(ctx, "admin.rule_test", None, {"obligation": oid})
    h.json(200, {"engine": r, "phase2_status": cls["status"], "reason": cls["reason"],
                 "tree": [{"index": i, "role": A.node_role(n), "condition": A.render(n["if"]) if "if" in n else "ELSE",
                           "then": n.get("then", n.get("else")), "note": n.get("variant") or n.get("reason") or ""}
                          for i, n in enumerate(o["decision_tree"])],
                 "facts_referenced": sorted(kb.deps[oid]["facts"]), "events_referenced": sorted(kb.deps[oid]["events"])})


# ---------------------------------------------------------------- organisation switcher (platform administrators)
def _platform_admin(ctx):
    """The organisation switcher is for platform administrators only (platform support has no platform view)."""
    from . import rbac as RB
    if not set(ctx["user"]["platform_roles"].split()) & RB.PLATFORM_VIEW_ROLES:
        raise ST.NotFound()


@route("GET", "/api/admin/organisations", admin=True)
def admin_orgs(h, ctx):
    _platform_admin(ctx)
    from . import tenancy as TN
    h.json(200, TN.all_organisations(ctx["con"], ctx["user"], (ctx["query"].get("search", [""])[0] or "")[:100]))


@route("POST", f"/api/admin/organisations/{ID}/view", admin=True)
def admin_org_view(h, ctx, oid):
    _platform_admin(ctx)
    from . import tenancy as TN
    h.json(200, TN.start_view(ctx["con"], ctx["user"], oid, ctx["ip"]))


@route("GET", "/api/admin/audit", admin=True)
def adm_audit(h, ctx):
    cid = (ctx["query"].get("company", [None])[0] or "")[:32]
    rows = D.rows(ctx["con"], "SELECT a.*, u.email FROM audit_log a LEFT JOIN users u ON u.id = a.user_id "
                              + ("WHERE a.company_id = ? " if cid else "") + "ORDER BY a.at DESC LIMIT 300", (cid,) if cid else ())
    h.json(200, {"audit": rows})


def make_server(db_path, host="127.0.0.1", port=4180, secure_cookies=False, worker=False, worker_interval=900, oidc=None, **limits):
    app = App(db_path, secure_cookies=secure_cookies, oidc=oidc, **limits)
    handler = type("BoundHandler", (Handler,), {"app": app})
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    srv.worker = None
    if worker:   # scheduled jobs (reminders, daily re-checks, e-mail) run in the server process, independent of browsers
        from .worker import Worker
        srv.worker = Worker(db_path, app.kb, worker_interval)
        srv.worker.start()
    return srv


from . import api_p3  # noqa: E402,F401  (registers the Phase 3 routes)
from . import api_p4  # noqa: E402,F401  (registers the Phase 4 routes)
from . import api_events  # noqa: E402,F401  (corporate events engine)
from . import api_tenants  # noqa: E402,F401  (organisations, users, invitations, company access, roles, audit)
from . import api_releases  # noqa: E402,F401  (version information, release management, deployment registry)
