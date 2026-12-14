"""Users and sessions on top of Keycloak (OIDC). No passwords are stored or checked here.

Sign-in creates a row in `sessions`:
  * id = sha256 of the HttpOnly cookie token (the token itself is never stored);
  * csrf_token, required as X-CSRF-Token on every state-changing request;
  * the Keycloak tokens, sealed with the session key (security.seal);
  * kc_sid and kc_sub, used by back-channel logout.

On every request the session is read and, once the access token is about to expire, refreshed at Keycloak. A refused
refresh means the user signed out, was disabled or the Keycloak session ended: the session is deleted and the request is
answered 401. User status, tenant membership and company access are read from the database on every request (never
cached in the session), so suspending or removing someone takes effect on their next request.
"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import threading
import time

from . import db as D
from . import oidc as O
from . import rbac as R
from . import security as S
from .store import Forbidden

SESSION_MAX_HOURS = 24        # hard cap; Keycloak's SSO idle/max lifespans normally end a session earlier
REFRESH_MARGIN = 30           # seconds before access-token expiry at which it is refreshed
LOGIN_STATE_MINUTES = 10

_locks: dict = {}
_locks_guard = threading.Lock()


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(microsecond=0).isoformat()


def _lock_for(sid):
    with _locks_guard:
        if len(_locks) > 10000:
            _locks.clear()
        return _locks.setdefault(sid, threading.Lock())


# ---------------------------------------------------------------- users
USER_COLS = "id, keycloak_user_id, email, email_verified, name, status, platform_roles, last_login_at, created_at"


def user_row(con, uid):
    return D.row(con, f"SELECT {USER_COLS} FROM users WHERE id = ?", (uid,))


def provision(con, claims, ip=None, login=True):
    """The local user for verified token claims. Links an existing (pre-Keycloak) account once, and only when Keycloak
    says the email is verified. Creates a user otherwise. Refreshes email, name and platform roles from the token."""
    sub = claims["sub"]
    email = (claims.get("email") or "").strip().lower()[:254]
    verified = 1 if claims.get("email_verified") is True else 0
    name = O.display_name(claims)
    roles = " ".join(O.platform_roles(claims, R.PLATFORM_ROLES))
    if not email or "@" not in email:
        raise Forbidden("Your sign-in account has no email address. Add one in your account settings, then sign in again.")
    ts = D.now()
    with D.transaction(con):
        u = D.row(con, f"SELECT {USER_COLS} FROM users WHERE keycloak_user_id = ?", (sub,))
        if not u:
            other = D.row(con, f"SELECT {USER_COLS} FROM users WHERE email = ?", (email,))
            if other and other["keycloak_user_id"]:
                raise Forbidden("This email address is already used by a different sign-in account.")
            if other:
                if not verified:
                    raise Forbidden("Verify your email address first. We sent you a link when you created your sign-in account.")
                con.execute("UPDATE users SET keycloak_user_id = ?, email_verified = 1, updated_at = ? WHERE id = ?", (sub, ts, other["id"]))
                D.audit(con, other["id"], None, "user.linked", "user", other["id"], {"via": "verified_email"}, ip)
                u = user_row(con, other["id"])
            else:
                uid = D.new_id()
                con.execute("INSERT INTO users(id, keycloak_user_id, email, email_verified, name, status, platform_roles, created_at, updated_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?)", (uid, sub, email, verified, name, "active", roles, ts, ts))
                D.audit(con, uid, None, "user.created", "user", uid, {"email_verified": bool(verified)}, ip)
                u = user_row(con, uid)
        if u["status"] != "active":
            D.audit(con, u["id"], None, "user.login_refused", "user", u["id"], {"status": u["status"]}, ip)
            raise Forbidden("Your account has been suspended. Contact your organisation's administrator.")
        new_email = u["email"]
        if email != u["email"] and not D.row(con, "SELECT 1 FROM users WHERE email = ? AND id <> ?", (email, u["id"])):
            new_email = email
        con.execute("UPDATE users SET email = ?, email_verified = ?, name = ?, platform_roles = ?, updated_at = ?"
                    + (", last_login_at = ?" if login else "") + " WHERE id = ?",
                    (new_email, verified, name, roles, ts, *((ts,) if login else ()), u["id"]))
        if roles != u["platform_roles"]:
            D.audit(con, u["id"], None, "user.platform_roles", "user", u["id"], {"from": u["platform_roles"], "to": roles}, ip)
        if login:
            D.audit(con, u["id"], None, "user.login", "user", u["id"], None, ip)
    return user_row(con, u["id"])


# ---------------------------------------------------------------- sign-in state (state, nonce, PKCE, browser binding)
def begin_login(con, return_to):
    state, nonce, binding = S.new_token(), S.new_token(), S.new_token()
    verifier, challenge = O.pkce_pair()
    ts = time.time()
    with D.transaction(con):
        con.execute("DELETE FROM oidc_login_states WHERE expires_at < ?", (D.now(),))
        con.execute("INSERT INTO oidc_login_states(id, nonce, code_verifier, binding_hash, return_to, created_at, expires_at) VALUES (?,?,?,?,?,?,?)",
                    (S.token_id(state), nonce, verifier, S.token_id(binding), return_to, _iso(ts), _iso(ts + LOGIN_STATE_MINUTES * 60)))
    return state, nonce, challenge, binding


def take_login_state(con, state, binding):
    """One-time use: the row is deleted whether or not it matches. None when unknown, expired or not this browser's."""
    if not isinstance(state, str) or not 20 <= len(state) <= 100:
        return None
    with D.transaction(con):
        st = D.row(con, "SELECT * FROM oidc_login_states WHERE id = ?", (S.token_id(state),))
        if st:
            con.execute("DELETE FROM oidc_login_states WHERE id = ?", (st["id"],))
    if not st or st["expires_at"] < D.now() or not binding:
        return None
    if not hmac.compare_digest(st["binding_hash"], S.token_id(binding)):
        return None
    return st


# ---------------------------------------------------------------- sessions
def _seal_tokens(key, tokens):
    return S.seal(key, json.dumps({"access": tokens.get("access_token"), "refresh": tokens.get("refresh_token"),
                                   "id": tokens.get("id_token")}).encode())


def _tokens(key, sess):
    raw = S.unseal(key, sess.get("tokens_sealed"))
    return json.loads(raw) if raw else None


def _expiry(tokens, created_ts):
    now = time.time()
    rex = tokens.get("refresh_expires_in")
    end = now + (rex if isinstance(rex, (int, float)) and rex > 0 else SESSION_MAX_HOURS * 3600)
    return _iso(min(end, created_ts + SESSION_MAX_HOURS * 3600))


def start_session(con, key, user, tokens, id_claims, access_claims, ua, ip):
    token, csrf = S.new_token(), S.new_token()
    now = time.time()
    with D.transaction(con):
        con.execute("DELETE FROM sessions WHERE expires_at < ?", (D.now(),))
        con.execute("INSERT INTO sessions(id, user_id, csrf_token, created_at, expires_at, last_seen_at, user_agent, ip, auth_kind, kc_sid, "
                    "kc_sub, tokens_sealed, access_expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (S.token_id(token), user["id"], csrf, _iso(now), _expiry(tokens, now), _iso(now), (ua or "")[:200], ip, "oidc",
                     id_claims.get("sid") or access_claims.get("sid"), access_claims["sub"], _seal_tokens(key, tokens),
                     _iso(access_claims["exp"])))
    return token, csrf


def _drop(con, sid, uid, reason, ip=None):
    with D.transaction(con):
        con.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        D.audit(con, uid, None, "session.ended", "session", None, {"reason": reason}, ip)


def _refresh(con, provider, key, sess, ip):
    with _lock_for(sess["id"]):
        s = D.row(con, "SELECT * FROM sessions WHERE id = ?", (sess["id"],))
        if not s:
            return None
        if s["access_expires_at"] and s["access_expires_at"] > _iso(time.time() + REFRESH_MARGIN):
            return s                                  # another request refreshed it meanwhile
        toks = _tokens(key, s)
        if not toks or not toks.get("refresh"):
            _drop(con, s["id"], s["user_id"], "unreadable", ip)
            return None
        try:
            new = provider.refresh(toks["refresh"])
        except O.InvalidGrant:
            _drop(con, s["id"], s["user_id"], "keycloak_session_ended", ip)
            return None
        try:
            ac = provider.validate_access(new["access_token"])
            if new.get("id_token"):
                provider.validate_id(new["id_token"])
        except O.TokenInvalid:
            _drop(con, s["id"], s["user_id"], "invalid_refreshed_token", ip)
            return None
        if ac["sub"] != s["kc_sub"]:
            _drop(con, s["id"], s["user_id"], "subject_changed", ip)
            return None
        new.setdefault("id_token", toks.get("id"))
        new.setdefault("refresh_token", toks["refresh"])
        created = dt.datetime.fromisoformat(s["created_at"]).timestamp()
        try:
            provision(con, ac, ip, login=False)      # platform roles, email, name; refuses suspended users
        except Forbidden:
            _drop(con, s["id"], s["user_id"], "user_suspended", ip)
            raise
        with D.transaction(con):
            con.execute("UPDATE sessions SET tokens_sealed = ?, access_expires_at = ?, expires_at = ?, last_seen_at = ? WHERE id = ?",
                        (_seal_tokens(key, new), _iso(ac["exp"]), _expiry(new, created), D.now(), s["id"]))
        return D.row(con, "SELECT * FROM sessions WHERE id = ?", (s["id"],))


def resolve_cookie(con, provider, key, cookie_token, ip=None):
    """(user, session) for a session cookie, or (None, None). Raises Forbidden for a suspended user and
    oidc.OIDCError when Keycloak cannot be reached for a needed refresh."""
    if not cookie_token:
        return None, None
    s = D.row(con, "SELECT * FROM sessions WHERE id = ?", (S.token_id(cookie_token),))
    if not s:
        return None, None
    if s["expires_at"] < D.now() or s["auth_kind"] != "oidc" or not s["tokens_sealed"] or provider is None:
        _drop(con, s["id"], s["user_id"], "expired", ip)
        return None, None
    if not s["access_expires_at"] or s["access_expires_at"] <= _iso(time.time() + REFRESH_MARGIN):
        s = _refresh(con, provider, key, s, ip)
        if not s:
            return None, None
    u = user_row(con, s["user_id"])
    if not u:
        return None, None
    if u["status"] != "active":
        _drop(con, s["id"], u["id"], "user_suspended", ip)
        raise Forbidden("Your account has been suspended. Contact your organisation's administrator.")
    return u, s


def resolve_bearer(con, provider, token, ip=None):
    """User for an `Authorization: Bearer` access token (API clients). Raises oidc.TokenInvalid / Forbidden."""
    claims = provider.validate_access(token)
    u = D.row(con, f"SELECT {USER_COLS} FROM users WHERE keycloak_user_id = ?", (claims["sub"],))
    if u and u["status"] == "active" and " ".join(O.platform_roles(claims, R.PLATFORM_ROLES)) == u["platform_roles"]:
        return u
    return provision(con, claims, ip, login=False)


def end_session(con, provider, key, cookie_token, ip=None):
    """Deletes the session and ends the Keycloak session server-side. Returns the ID token (logout hint) or None."""
    if not cookie_token:
        return None
    s = D.row(con, "SELECT * FROM sessions WHERE id = ?", (S.token_id(cookie_token),))
    if not s:
        return None
    toks = _tokens(key, s) or {}
    with D.transaction(con):
        con.execute("DELETE FROM sessions WHERE id = ?", (s["id"],))
        D.audit(con, s["user_id"], None, "user.logout", "user", s["user_id"], None, ip)
    if provider is not None and toks.get("refresh"):
        provider.logout_session(toks["refresh"])
    return toks.get("id")


def backchannel_logout(con, provider, logout_token, ip=None):
    c = provider.validate_logout(logout_token)
    with D.transaction(con):
        if c.get("sid"):
            victims = D.rows(con, "SELECT id, user_id FROM sessions WHERE kc_sid = ?", (c["sid"],))
        else:
            victims = D.rows(con, "SELECT id, user_id FROM sessions WHERE kc_sub = ?", (c["sub"],))
        for v in victims:
            con.execute("DELETE FROM sessions WHERE id = ?", (v["id"],))
        uid = victims[0]["user_id"] if victims else None
        D.audit(con, uid, None, "session.backchannel_logout", "session", None, {"sessions": len(victims)}, ip)
    return len(victims)


def end_all_sessions(con, user_id):
    con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
