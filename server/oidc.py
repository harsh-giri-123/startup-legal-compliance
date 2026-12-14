"""OpenID Connect client for Keycloak (server side, confidential client). Python standard library only.

The backend is the OIDC client (a "backend for frontend"). The browser only ever holds the application's HttpOnly
session cookie; Keycloak tokens stay on the server (sealed in the sessions table, see security.seal).

  * Authorization Code flow with PKCE (S256), state bound to the browser by a short-lived cookie, nonce in the ID token.
  * JWT validation: RS256 only, key from the realm JWKS (by kid, refetched on rotation), RSA keys of at least 2048 bits,
    PKCS#1 v1.5 verification by exact comparison of the whole encoded block, then issuer, audience, authorised party,
    token type, expiry and not-before (60 s leeway), and the nonce for ID tokens.
  * Refresh-token grant, RP-initiated logout URL, back-channel logout token validation.

Configuration (environment, see docs/tenancy/02_keycloak_configuration.md):
  LOT_OIDC_ISSUER            https://auth.example.com/realms/legalops   (must equal the "iss" claim exactly)
  LOT_OIDC_CLIENT_ID         legalops-web
  LOT_OIDC_CLIENT_SECRET     or LOT_OIDC_CLIENT_SECRET_FILE
  LOT_OIDC_API_AUDIENCE      legalops-api (access tokens must carry it in "aud")
  LOT_OIDC_INTERNAL_URL      optional, e.g. http://keycloak:8080 - origin used for server-to-server calls
                             (token, JWKS, discovery) when the public origin is not reachable from the app container
  LOT_OIDC_ALLOWED_AZP       optional, extra clients whose access tokens are accepted as bearer tokens (comma separated)
  LOT_APP_URL                public URL of this app, e.g. https://law.example.com (redirect and post-logout URIs)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LEEWAY = 60
JWKS_TTL = 600
DISCOVERY_TTL = 3600
TIMEOUT = 10
MIN_RSA_BITS = 2048
BACKCHANNEL_EVENT = "http://schemas.openid.net/event/backchannel-logout"
# DigestInfo prefix for SHA-256 (RFC 8017 §9.2 note 1)
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class OIDCError(Exception):
    """The identity provider could not be reached or answered unexpectedly (HTTP 503 to the client)."""


class TokenInvalid(Exception):
    """A token failed validation (HTTP 401). The message is safe to log but is not shown to users in detail."""


class InvalidGrant(Exception):
    """Keycloak refused a code or refresh token: the session at Keycloak is over (user signed out, disabled, expired)."""


# ---------------------------------------------------------------- encoding helpers
def b64url_decode(s: str) -> bytes:
    if not isinstance(s, str) or not s or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in s):
        raise TokenInvalid("bad base64url")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def pkce_pair():
    import secrets
    verifier = secrets.token_urlsafe(48)        # 64 characters, within RFC 7636's 43-128
    return verifier, b64url(hashlib.sha256(verifier.encode()).digest())


# ---------------------------------------------------------------- RSA (verification only)
def rsa_verify_sha256(n: int, e: int, message: bytes, signature: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256. Recomputes the full expected encoded message and compares every byte,
    so there is no parsing of attacker-controlled padding (no Bleichenbacher-style signature forgery)."""
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_PREFIX + hashlib.sha256(message).digest()
    if k < len(t) + 11:
        return False
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, expected)


def jwk_to_rsa(jwk: dict):
    if jwk.get("kty") != "RSA":
        raise TokenInvalid("key is not RSA")
    if jwk.get("use") not in (None, "sig"):
        raise TokenInvalid("key is not a signing key")
    n = int.from_bytes(b64url_decode(jwk.get("n", "")), "big")
    e = int.from_bytes(b64url_decode(jwk.get("e", "")), "big")
    if n.bit_length() < MIN_RSA_BITS:
        raise TokenInvalid("RSA key too short")
    if e < 3 or e % 2 == 0:
        raise TokenInvalid("bad RSA exponent")
    return n, e


# ---------------------------------------------------------------- configuration
def _read_secret(name):
    v = os.environ.get(name)
    if v:
        return v.strip()
    path = os.environ.get(name + "_FILE")
    if path:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    return None


def _http_ok(url, allow_http):
    u = urllib.parse.urlsplit(url or "")
    if u.scheme == "https":
        return True
    return u.scheme == "http" and (allow_http or u.hostname in ("localhost", "127.0.0.1", "::1"))


class Config:
    def __init__(self, issuer, client_id, client_secret, app_url, api_audience="legalops-api", internal_url=None,
                 allowed_azp=(), allow_http=False, registration=True):
        self.issuer = (issuer or "").rstrip("/")
        self.client_id, self.client_secret = client_id, client_secret
        self.app_url = (app_url or "").rstrip("/")
        self.api_audience = api_audience
        self.internal_url = (internal_url or "").rstrip("/") or None
        self.allowed_azp = {client_id, *[a for a in allowed_azp if a]}
        self.registration = registration
        problems = []
        if not _http_ok(self.issuer, allow_http):
            problems.append("LOT_OIDC_ISSUER must be an https URL")
        if not client_id or not client_secret:
            problems.append("LOT_OIDC_CLIENT_ID and LOT_OIDC_CLIENT_SECRET are required")
        if not _http_ok(self.app_url, allow_http):
            problems.append("LOT_APP_URL must be the public https URL of this app")
        if self.internal_url and not _http_ok(self.internal_url, True):
            problems.append("LOT_OIDC_INTERNAL_URL must be an http(s) origin")
        if problems:
            raise ValueError("; ".join(problems))

    @classmethod
    def from_env(cls):
        """None when sign-in is not configured (the server still serves the site and the legal database)."""
        issuer = os.environ.get("LOT_OIDC_ISSUER")
        if not issuer:
            return None
        return cls(issuer, os.environ.get("LOT_OIDC_CLIENT_ID", "legalops-web"), _read_secret("LOT_OIDC_CLIENT_SECRET"),
                   os.environ.get("LOT_APP_URL"), os.environ.get("LOT_OIDC_API_AUDIENCE", "legalops-api"),
                   os.environ.get("LOT_OIDC_INTERNAL_URL"), (os.environ.get("LOT_OIDC_ALLOWED_AZP") or "").split(","),
                   os.environ.get("LOT_OIDC_ALLOW_HTTP") == "1", os.environ.get("LOT_OIDC_REGISTRATION", "1") == "1")

    @property
    def redirect_uri(self):
        return self.app_url + "/api/auth/callback"


# ---------------------------------------------------------------- provider
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


class Provider:
    """Discovery document and JWKS cache for one realm. Thread safe."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._disc, self._disc_at = None, 0.0
        self._keys, self._keys_at, self._keys_miss_at = {}, 0.0, 0.0

    # -- transport
    def _backchannel(self, url):
        """Server-to-server URL: same path, internal origin when configured."""
        if not self.cfg.internal_url:
            return url
        u, i = urllib.parse.urlsplit(url), urllib.parse.urlsplit(self.cfg.internal_url)
        return urllib.parse.urlunsplit((i.scheme, i.netloc, u.path, u.query, ""))

    def _get_json(self, url):
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with _opener.open(req, timeout=TIMEOUT) as r:
                return json.loads(r.read(1_000_000).decode())
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise OIDCError(f"identity provider request failed: {type(e).__name__}") from None

    def _post_form(self, url, form):
        data = urllib.parse.urlencode(form).encode()
        cred = base64.b64encode(f"{urllib.parse.quote(self.cfg.client_id, safe='')}:"
                                f"{urllib.parse.quote(self.cfg.client_secret, safe='')}".encode()).decode()
        req = urllib.request.Request(self._backchannel(url), data=data, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
                                              "Authorization": "Basic " + cred})
        try:
            with _opener.open(req, timeout=TIMEOUT) as r:
                return r.status, json.loads(r.read(1_000_000).decode() or "{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read(100_000).decode() or "{}")
            except ValueError:
                body = {}
            finally:
                e.close()
            return e.code, body
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise OIDCError(f"identity provider request failed: {type(e).__name__}") from None

    # -- metadata
    def discovery(self):
        with self._lock:
            if self._disc and time.monotonic() - self._disc_at < DISCOVERY_TTL:
                return self._disc
        d = self._get_json(self._backchannel(self.cfg.issuer + "/.well-known/openid-configuration"))
        if d.get("issuer") != self.cfg.issuer:
            raise OIDCError("discovery issuer does not match LOT_OIDC_ISSUER")
        for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not isinstance(d.get(k), str):
                raise OIDCError(f"discovery document has no {k}")
        with self._lock:
            self._disc, self._disc_at = d, time.monotonic()
        return d

    def _load_keys(self):
        jwks = self._get_json(self._backchannel(self.discovery()["jwks_uri"]))
        keys = {}
        for k in jwks.get("keys", []) if isinstance(jwks, dict) else []:
            if not isinstance(k, dict) or k.get("alg") not in (None, "RS256") or not k.get("kid"):
                continue
            try:
                keys[k["kid"]] = jwk_to_rsa(k)
            except TokenInvalid:
                continue
        with self._lock:
            self._keys, self._keys_at = keys, time.monotonic()

    def key(self, kid):
        with self._lock:
            fresh = time.monotonic() - self._keys_at < JWKS_TTL
            k = self._keys.get(kid)
            may_refetch = time.monotonic() - self._keys_miss_at > 30
        if k and fresh:
            return k
        if not fresh or (not k and may_refetch):   # expired cache, or an unknown kid (key rotation), at most every 30 s
            with self._lock:
                self._keys_miss_at = time.monotonic() if not k else self._keys_miss_at
            self._load_keys()
            with self._lock:
                k = self._keys.get(kid)
        if not k:
            raise TokenInvalid("unknown signing key")
        return k

    # -- JWT
    def decode(self, token):
        """Verifies the signature and returns (header, claims). Claim checks are done by the callers below."""
        if not isinstance(token, str) or token.count(".") != 2 or len(token) > 16384:
            raise TokenInvalid("malformed token")
        h64, p64, s64 = token.split(".")
        try:
            header = json.loads(b64url_decode(h64))
            claims = json.loads(b64url_decode(p64))
        except (ValueError, UnicodeDecodeError):
            raise TokenInvalid("malformed token") from None
        if not isinstance(header, dict) or not isinstance(claims, dict):
            raise TokenInvalid("malformed token")
        if header.get("alg") != "RS256":
            raise TokenInvalid("algorithm not allowed")
        if "crit" in header:
            raise TokenInvalid("critical header not supported")
        n, e = self.key(header.get("kid"))
        if not rsa_verify_sha256(n, e, f"{h64}.{p64}".encode(), b64url_decode(s64)):
            raise TokenInvalid("bad signature")
        return header, claims

    def _common(self, c, now):
        if c.get("iss") != self.cfg.issuer:
            raise TokenInvalid("wrong issuer")
        exp, nbf, iat = c.get("exp"), c.get("nbf"), c.get("iat")
        if not isinstance(exp, (int, float)) or exp + LEEWAY < now:
            raise TokenInvalid("token expired")
        if isinstance(nbf, (int, float)) and nbf - LEEWAY > now:
            raise TokenInvalid("token not yet valid")
        if isinstance(iat, (int, float)) and iat - LEEWAY > now:
            raise TokenInvalid("token issued in the future")
        if not isinstance(c.get("sub"), str) or not c["sub"]:
            raise TokenInvalid("no subject")

    @staticmethod
    def _aud(c):
        a = c.get("aud")
        return set(a) if isinstance(a, list) else ({a} if isinstance(a, str) else set())

    def validate_access(self, token, now=None):
        now = time.time() if now is None else now
        _, c = self.decode(token)
        self._common(c, now)
        if c.get("typ", "Bearer") != "Bearer":
            raise TokenInvalid("not an access token")
        if self.cfg.api_audience not in self._aud(c):
            raise TokenInvalid("wrong audience")
        if c.get("azp") not in self.cfg.allowed_azp:
            raise TokenInvalid("token issued to another client")
        return c

    def validate_id(self, token, nonce=None, now=None):
        now = time.time() if now is None else now
        _, c = self.decode(token)
        self._common(c, now)
        if c.get("typ", "ID") != "ID":
            raise TokenInvalid("not an ID token")
        aud = self._aud(c)
        if self.cfg.client_id not in aud:
            raise TokenInvalid("wrong audience")
        if (len(aud) > 1 or "azp" in c) and c.get("azp") != self.cfg.client_id:
            raise TokenInvalid("wrong authorised party")
        if nonce is not None and not hmac.compare_digest(str(c.get("nonce", "")), nonce):
            raise TokenInvalid("nonce mismatch")
        return c

    def validate_logout(self, token, now=None):
        """OpenID Connect Back-Channel Logout 1.0 §2.6."""
        now = time.time() if now is None else now
        _, c = self.decode(token)
        if c.get("iss") != self.cfg.issuer or self.cfg.client_id not in self._aud(c):
            raise TokenInvalid("wrong issuer or audience")
        iat = c.get("iat")
        if not isinstance(iat, (int, float)) or iat > now + LEEWAY or iat < now - 600:
            raise TokenInvalid("stale logout token")
        if isinstance(c.get("exp"), (int, float)) and c["exp"] + LEEWAY < now:
            raise TokenInvalid("token expired")
        ev = c.get("events")
        if not isinstance(ev, dict) or BACKCHANNEL_EVENT not in ev or "nonce" in c or not c.get("jti"):
            raise TokenInvalid("not a logout token")
        if not c.get("sid") and not c.get("sub"):
            raise TokenInvalid("logout token names no session")
        return c

    # -- flows
    def authorization_url(self, state, nonce, challenge, register=False, login_hint=None):
        ep = self.discovery()["authorization_endpoint"]
        if register:   # Keycloak's registration page, same parameters as the authorisation endpoint
            ep = ep.rsplit("/auth", 1)[0] + "/registrations" if ep.endswith("/auth") else ep
        q = {"response_type": "code", "client_id": self.cfg.client_id, "redirect_uri": self.cfg.redirect_uri,
             "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge": challenge,
             "code_challenge_method": "S256"}
        if login_hint:   # standard OIDC: Keycloak pre-fills the username; nothing is trusted from it
            q["login_hint"] = login_hint
        return ep + ("&" if "?" in ep else "?") + urllib.parse.urlencode(q)

    def _tokens(self, form):
        status, body = self._post_form(self.discovery()["token_endpoint"], form)
        if status == 400 and body.get("error") in ("invalid_grant", "invalid_request"):
            raise InvalidGrant(body.get("error"))
        if status != 200 or not isinstance(body.get("access_token"), str):
            raise OIDCError(f"token endpoint answered {status} {body.get('error', '')}".strip())
        return body

    def exchange_code(self, code, verifier):
        return self._tokens({"grant_type": "authorization_code", "code": code, "redirect_uri": self.cfg.redirect_uri,
                             "code_verifier": verifier})

    def refresh(self, refresh_token):
        return self._tokens({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def logout_session(self, refresh_token):
        """Ends the user's Keycloak session from the server (Keycloak accepts the refresh token of a confidential client
        at the end-session endpoint). Best effort: the local session is already gone when this runs."""
        ep = self.discovery().get("end_session_endpoint")
        if not ep or not refresh_token:
            return False
        try:
            status, _ = self._post_form(ep, {"client_id": self.cfg.client_id, "refresh_token": refresh_token})
        except OIDCError:
            return False
        return status in (200, 204)

    def end_session_url(self, id_token=None):
        ep = self.discovery().get("end_session_endpoint")
        if not ep:
            return self.cfg.app_url + "/"
        q = {"client_id": self.cfg.client_id, "post_logout_redirect_uri": self.cfg.app_url + "/"}
        if id_token:
            q["id_token_hint"] = id_token
        return ep + "?" + urllib.parse.urlencode(q)

    def account_url(self):
        return self.cfg.issuer + "/account"

    def reset_url(self):
        """Keycloak's "forgot password" page for this client (the password never passes through the application)."""
        return self.cfg.issuer + "/login-actions/reset-credentials?" + urllib.parse.urlencode({"client_id": self.cfg.client_id})


def platform_roles(claims, allowed):
    ra = claims.get("realm_access")
    roles = ra.get("roles", []) if isinstance(ra, dict) else []
    return sorted({r for r in roles if isinstance(r, str)} & set(allowed))


def display_name(claims):
    n = claims.get("name") or " ".join(x for x in (claims.get("given_name"), claims.get("family_name")) if x)
    return (n or claims.get("preferred_username") or claims.get("email") or "User")[:100]
