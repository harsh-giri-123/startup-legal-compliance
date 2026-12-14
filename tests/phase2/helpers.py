"""Shared fixtures: a profile builder for engine-level tests and a live server + HTTP client for integration tests."""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from server.assessment import evaluate_company, summarise  # noqa: E402
from server.facts import build_facts  # noqa: E402
from server.kb import get_kb  # noqa: E402
from server.questionnaire import context, visible  # noqa: E402

KB = get_kb()
AS_OF = dt.date(2026, 12, 13)

# Answers that say "nothing of this happened / not this kind of company" for every question.
ALL_NO = {"A_HOLDING": "no", "A_SUBSIDIARY": "no", "A_PUBLIC_LINK": "no", "A_SPECIAL_TYPE": "none", "A_CORP_SHAREHOLDER": "no",
          "A_RO_IN_SPICE": "yes", "A_DPIIT": "no", "B_NEW_SHARES": ["none"], "B_TRANSFER": "no", "B_AUTH_CAPITAL": "no",
          "B_REDUCE": ["none"], "B_FOREIGN": "no", "C_OTHER_MONEY": "no", "C_MSME_DUES": "no", "C_MONEY_RECEIVED": "no",
          "C_LOAN_GIVEN": "no", "C_CHARGE": "no", "D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes",
          "D_COMMENCEMENT": "yes", "D_FIRST_AGM_HELD": "yes", "D_AUDITOR_TERM_ENDING": "no", "D_MEETINGS": "yes",
          "D_RO_CHANGE": "none", "D_DIRECTOR_APPOINTED": "no", "D_DIRECTOR_RESIGNED": "no", "D_AUDITOR_CHANGE": "none",
          "D_RESOLUTIONS": ["none"], "D_RELATED_PARTY": "no", "D_SBO": "no", "D_MAJOR_EVENTS": ["none"],
          "E_BOOKS_ELECTRONIC": "yes"}


def company(**kw):
    c = {"id": "c1", "company_type": "PRIVATE_LIMITED", "incorporation_date": "2023-04-10", "paid_up_share_capital": 1_000_000,
         "authorised_share_capital": 1_500_000, "employee_count": 10}
    c.update(kw)
    return c


def director(name, appointed="2023-04-10", resident=1, status="active", ceased=None, din="99000001"):
    return {"full_name": name, "din": din, "appointment_date": appointed, "is_resident_director": resident, "status": status,
            "cessation_date": ceased}


def holder(name, pct, typ="individual", shares=None):
    return {"shareholder_name": name, "shareholder_type": typ, "shareholding_percentage": pct, "number_of_shares": shares,
            "status": "active"}


def fin(fy, status="actual", **kw):
    f = {"financial_year": fy, "data_status": status}
    for k in ("turnover", "other_income", "paid_up_capital", "reserves_and_surplus", "net_worth", "net_profit",
              "outstanding_borrowings", "bank_borrowings", "max_bank_borrowings", "deposits", "employee_count"):
        f.setdefault(k, None)
    f.update(kw)
    return f


def full_fin(fy, **kw):
    base = dict(turnover=0, other_income=0, paid_up_capital=1_000_000, reserves_and_surplus=0, net_worth=1_000_000,
                net_profit=0, outstanding_borrowings=0, bank_borrowings=0, max_bank_borrowings=0, deposits=0)
    base.update(kw)
    return fin(fy, **base)


def answers(**over):
    a = dict(ALL_NO)
    a.update(over)
    return {k: {"value": v, "state": "unknown" if v == "unknown" else "answered", "answered_at": "t"} for k, v in a.items()}


def assess(c, dirs, shs, fins, ans, as_of=AS_OF, trace=False):
    """Profile -> {obligation_id: result}, through the same code path the server uses."""
    act = [s for s in shs if s["status"] == "active"]
    own = bool(act) and all(s["shareholding_percentage"] is not None for s in act) and \
        abs(sum(s["shareholding_percentage"] for s in act) - 100) <= 0.01
    ctx = context(c, ans, own, as_of)
    vis = {q["id"] for q in visible(ctx)}
    built = build_facts(c, dirs, shs, fins, ans, as_of, vis)
    res = evaluate_company(KB, built, as_of, with_trace=trace)
    return {r["obligation_id"]: r for r in res}, built, summarise(res)


def standard(**kw):
    """An established small private company with every question answered and complete figures."""
    c = company(**kw.pop("company", {}))
    dirs = kw.pop("dirs", [director("A"), director("B", din="99000002")])
    shs = kw.pop("shs", [holder("A", 50), holder("B", 50)])
    fins = kw.pop("fins", [full_fin("2025-26"), full_fin("2026-27")])
    ans = answers(**kw.pop("ans", {}))
    return assess(c, dirs, shs, fins, ans, **kw)


# ---------------------------------------------------------------- live server (signs in through a fake Keycloak)
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


_IDP = None


def idp():
    """One fake OIDC provider per test process (tests/support/fake_idp.py)."""
    global _IDP
    if _IDP is None:
        from tests.support.fake_idp import FakeIdP
        _IDP = FakeIdP()
    return _IDP


class Client:
    def __init__(self, base):
        self.base, self.csrf = base, None
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect)
        self.email = None

    def req(self, method, path, body=None, csrf=True, headers=None, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        h = {"Content-Type": "application/json"} if data is not None else {}
        if csrf and self.csrf and method != "GET":
            h["X-CSRF-Token"] = self.csrf
        h.update(headers or {})
        r = urllib.request.Request(path if path.startswith("http") else self.base + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(r) as resp:
                payload = resp.read()
                status, hdrs = resp.status, dict(resp.headers)
        except urllib.error.HTTPError as e:
            payload, status, hdrs = e.read(), e.code, dict(e.headers)
            e.close()
        if raw:
            return status, payload, hdrs
        try:
            return status, json.loads(payload or b"null")
        except ValueError:
            return status, payload

    def get(self, p, **kw):
        return self.req("GET", p, **kw)

    def post(self, p, b=None, **kw):
        return self.req("POST", p, b if b is not None else {}, **kw)

    def put(self, p, b, **kw):
        return self.req("PUT", p, b, **kw)

    def delete(self, p, **kw):
        return self.req("DELETE", p, **kw)

    def login(self, email, name="Founder", verified=True, roles=(), register=False):
        """The browser flow: /api/auth/login → Keycloak (fake) → /api/auth/callback → session cookie."""
        i = idp()
        sub = next((s for s, u in i.users.items() if u["email"] == email), None) or i.add_user(email, name, verified, roles)
        s, _, h = self.req("GET", "/api/auth/login?return_to=/%23home" + ("&register=1" if register else ""), raw=True)
        assert s == 302, s
        loc = h["Location"] + "&" + urllib.parse.urlencode({"login_as": sub})
        s, _, h = self.req("GET", loc, raw=True)
        assert s == 302, s
        s, body, _ = self.req("GET", h["Location"], raw=True)
        assert s == 200, (s, body[:300])
        s, me = self.get("/api/auth/me")
        assert s == 200 and me["user"], me
        self.csrf, self.email, self.me = me["csrf"], email, me
        return me

    def register(self, email, pw=None, name="Founder"):
        """Sign-in plus a new organisation, which is what registration did before Keycloak."""
        me = self.login(email, name)
        if not me["tenants"]:
            s, t = self.post("/api/tenants", {"name": f"{name}'s organisation"})
            assert s == 201, (s, t)
            me = self.get("/api/auth/me")[1]
        self.me = me
        return {"user": me["user"], "csrf": self.csrf}

    @property
    def tenant(self):
        return self.get("/api/auth/me")[1]["tenants"][0]["id"]


class LiveServer:
    def __init__(self, **limits):
        from server.api import make_server
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "t.db")
        self.idp = idp()
        cfg = self.idp.config()
        self.srv = make_server(self.db, "127.0.0.1", 0, oidc=cfg,
                               **(limits or {"login_limit": (10000, 60), "register_limit": (10000, 60), "sensitive_limit": (10000, 60)}))
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        cfg.app_url = self.base
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def client(self):
        return Client(self.base)

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.dir.cleanup()


def join(owner, member_client, email, role, tenant=None, scope="all", companies=None, name="Member"):
    """Owner invites email; member_client signs in as that email and accepts. Returns the member's user id."""
    tenant = tenant or owner.tenant
    body = {"email": email, "role": role, "company_scope": scope, "companies": companies or []}
    s, b = owner.post(f"/api/tenants/{tenant}/invitations", body)
    assert s == 201, (s, b)
    if not member_client.csrf:
        member_client.login(email, name)
    inv = [i for i in member_client.get("/api/invitations")[1]["invitations"] if i["organisation_id"] == tenant]
    assert inv, "invitation not visible to the invitee"
    s, b = member_client.post(f"/api/invitations/{inv[0]['id']}/accept")
    assert s == 200, (s, b)
    return member_client.get("/api/auth/me")[1]["user"]["id"]


def db_user(con, email, name="Owner", org_name=None, verified=True):
    """A user and their own organisation created directly in the database (unit tests without HTTP)."""
    from server import db as D
    from server import store as ST
    uid, ts = D.new_id(), D.now()
    with D.transaction(con):
        con.execute("INSERT INTO users(id, keycloak_user_id, email, email_verified, name, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (uid, "kc-" + uid, email.lower(), int(verified), name, "active", ts, ts))
    u = D.row(con, "SELECT * FROM users WHERE id = ?", (uid,))
    ST.create_tenant(con, u, org_name or f"{name}'s organisation")
    return u
