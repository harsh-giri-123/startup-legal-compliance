"""Token validation (server/oidc.py) and token sealing (server/security.py) against a fake Keycloak realm."""
from __future__ import annotations

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import idp  # noqa: E402

from server import oidc as O  # noqa: E402
from server import security as S  # noqa: E402
from tests.support.fake_idp import RSAKey, jwt, shared_key  # noqa: E402


class Tokens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idp = idp()
        cls.p = O.Provider(cls.idp.config())
        cls.sub = cls.idp.add_user("tok@example.com", "Tok")
        cls.sid = "sid-1"

    def acc(self, **over):
        return self.idp.token(self.idp.access_claims(self.sub, self.sid, **over))

    def bad(self, token, fn=None):
        with self.assertRaises(O.TokenInvalid):
            (fn or self.p.validate_access)(token)

    def test_valid_access_token(self):
        c = self.p.validate_access(self.acc())
        self.assertEqual(c["sub"], self.sub)
        self.assertEqual(O.platform_roles({"realm_access": {"roles": ["platform_support", "x"]}}, ("platform_support",)), ["platform_support"])

    def test_expired_and_not_yet_valid(self):
        now = int(time.time())
        self.bad(self.acc(exp=now - 120))
        self.p.validate_access(self.acc(exp=now - 30))                 # within the 60 s leeway
        self.bad(self.acc(nbf=now + 600))
        self.bad(self.acc(iat=now + 600))

    def test_wrong_issuer_audience_client_type(self):
        self.bad(self.acc(iss="https://evil.example/realms/test"))
        self.bad(self.acc(aud=["account"]))                            # not issued for this API
        self.bad(self.acc(azp="some-other-client"))
        self.bad(self.acc(typ="Refresh"))
        self.bad(self.idp.token(self.idp.id_claims(self.sub, self.sid)))   # an ID token is not an access token
        self.bad(self.acc(sub=""))

    def test_signature_and_algorithm(self):
        t = self.acc()
        h, p, s = t.split(".")
        forged = h + "." + O.b64url(O.b64url_decode(p).replace(b'"tok@example.com"', b'"admin@example.com"')) + "." + s
        self.bad(forged)                                               # payload changed after signing
        self.bad(h + "." + p + "." + O.b64url(b"\x00" * 256))
        self.bad(jwt(self.idp.access_claims(self.sub, self.sid), shared_key(), alg="none"))
        self.bad(jwt(self.idp.access_claims(self.sub, self.sid), shared_key(), alg="HS256"))
        other = RSAKey()                                               # a key Keycloak never published
        self.bad(jwt(self.idp.access_claims(self.sub, self.sid), other))
        self.bad(jwt(self.idp.access_claims(self.sub, self.sid), other, kid=shared_key().kid))
        self.bad(jwt(self.idp.access_claims(self.sub, self.sid), shared_key(), header_extra={"crit": ["b64"]}))
        for junk in ("", "a.b", "a.b.c.d", "!!.!!.!!", None, 5, "x" * 20000):
            self.bad(junk)

    def test_short_rsa_keys_are_refused(self):
        with self.assertRaises(O.TokenInvalid):
            O.jwk_to_rsa({"kty": "RSA", "n": O.b64url((2 ** 1023 + 1).to_bytes(128, "big")), "e": "AQAB"})
        with self.assertRaises(O.TokenInvalid):
            O.jwk_to_rsa({"kty": "EC", "n": "AQAB", "e": "AQAB"})

    def test_rsa_verify_exact_encoding(self):
        k = shared_key()
        msg = b"hello"
        self.assertTrue(O.rsa_verify_sha256(k.n, k.e, msg, k.sign(msg)))
        self.assertFalse(O.rsa_verify_sha256(k.n, k.e, b"hellO", k.sign(msg)))
        self.assertFalse(O.rsa_verify_sha256(k.n, k.e, msg, k.sign(msg)[1:]))
        self.assertFalse(O.rsa_verify_sha256(k.n, k.e, msg, (k.n + 1).to_bytes(256, "big")))

    def test_id_token_nonce_and_audience(self):
        t = self.idp.token(self.idp.id_claims(self.sub, self.sid, nonce="n-123"))
        self.assertEqual(self.p.validate_id(t, "n-123")["sub"], self.sub)
        self.bad(t, lambda x: self.p.validate_id(x, "other-nonce"))
        self.bad(self.idp.token(self.idp.id_claims(self.sub, self.sid, aud="other-client")), self.p.validate_id)
        self.bad(self.idp.token(self.idp.id_claims(self.sub, self.sid, aud=["legalops-web", "x"], azp="x")), self.p.validate_id)

    def test_logout_token(self):
        self.assertEqual(self.p.validate_logout(self.idp.logout_token(sid="s1"))["sid"], "s1")
        self.bad(self.idp.logout_token(), self.p.validate_logout)                                # names no session
        self.bad(self.idp.logout_token(sid="s1", events={}), self.p.validate_logout)
        self.bad(self.idp.logout_token(sid="s1", nonce="x"), self.p.validate_logout)
        self.bad(self.idp.logout_token(sid="s1", iat=int(time.time()) - 3600), self.p.validate_logout)
        self.bad(self.acc(), self.p.validate_logout)

    def test_authorization_url_uses_pkce_and_state(self):
        u = self.p.authorization_url("st", "no", "ch")
        for part in ("code_challenge=ch", "code_challenge_method=S256", "state=st", "nonce=no", "response_type=code", "scope=openid"):
            self.assertIn(part, u)
        self.assertIn("/registrations?", self.p.authorization_url("st", "no", "ch", register=True))
        v, c = O.pkce_pair()
        self.assertTrue(43 <= len(v) <= 128)

    def test_configuration_checks(self):
        with self.assertRaises(ValueError):
            O.Config("http://keycloak.example/realms/x", "c", "s", "https://app.example")     # plain http issuer
        with self.assertRaises(ValueError):
            O.Config("https://k.example/realms/x", "c", "", "https://app.example")           # no secret
        O.Config("http://keycloak:8080/realms/x", "c", "s", "http://app:4180", allow_http=True)


class Sealing(unittest.TestCase):
    def test_seal_round_trip_and_tamper(self):
        k = os.urandom(32)
        s = S.seal(k, b"refresh-token-value")
        self.assertNotIn("refresh", s)
        self.assertEqual(S.unseal(k, s), b"refresh-token-value")
        self.assertIsNone(S.unseal(os.urandom(32), s))
        self.assertIsNone(S.unseal(k, s[:-4] + ("AAAA" if s[-4:] != "AAAA" else "BBBB")))
        self.assertIsNone(S.unseal(k, "v2.xyz"))
        self.assertNotEqual(S.seal(k, b"x"), S.seal(k, b"x"))         # fresh nonce every time


if __name__ == "__main__":
    unittest.main()
