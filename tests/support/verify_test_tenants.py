"""Security, isolation and role checks for the manual-testing tenants, with REAL Keycloak sign-ins and REAL backend calls.

Run after seed_test_tenants.py, on the same LOCAL stack. Nothing here looks at the frontend: every check is an HTTP call
to the application API with the user's own session (cookie + CSRF token), so a pass means the backend refused or allowed.

    KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=... APP_PORT=4190 python3 tests/support/verify_test_tenants.py

Leaves the data as it found it: the suspended user is re-activated; the temporary user used for the removal test is
deleted from Keycloak afterwards (its app record stays, without any membership, as the audit trail requires).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import seed_test_tenants as S  # noqa: E402

E = S.E
RESULTS = []          # (section, name, passed, detail)
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
DENY = (403, 404)


def check(section, name, cond, detail=""):
    RESULTS.append((section, name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + f"[{section}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def status(b, method, path, body=None):
    return b.api(method, path, body)[0]


def raw_get(b, path):
    s, body, _ = b.open(E.APP + path, headers={"Accept": "*/*"})
    return s, body


def upload(b, path, data):
    s, body, _ = b.open(E.APP + path, data, "POST", {"Content-Type": "application/octet-stream", "X-CSRF-Token": b.csrf or ""})
    return s, json.loads(body or "null") if body.startswith("{") else body


def main():
    S.require_local()
    st = json.load(open(S.STATE_FILE))
    creds = dict(re.findall(r"\| (\S+@test\.local) \| `([^`]+)`", open(S.CRED_FILE).read()))
    C = {k: v["id"] for k, v in st["companies"].items()}
    T = {k: v["id"] for k, v in st["orgs"].items()}
    NAME = {k: v["name"] for k, v in st["companies"].items()}
    U = {e: v["app_id"] for e, v in st["users"].items()}
    co = lambda k: f"/api/companies/{C[k]}"                                    # noqa: E731

    # ---------------------------------------------------------------- 1. real sign-in for every account
    s = {}
    for email in st["users"]:
        s[email] = S.sign_in(email, creds[email])
        m = s[email].me()
        check("sign-in", f"{email} signs in with Keycloak and gets an app session", m["user"]["email"] == email and m["user"]["email_verified"])
    a, bob, ch, dv, em, fr, gr, he, ian, ja = (s[e] for e in st["users"])

    # ---------------------------------------------------------------- 2. company lists contain exactly the expected companies
    expect = {e: ({k for k, v in st["companies"].items() if v["org"] == u["org"]} if u["companies"] is None else set(u["companies"]))
              for e, u in st["users"].items()}
    for email, b in s.items():
        got = {c["id"] for c in b.api("GET", "/api/companies")[1]["companies"]}
        want = {C[k] for k in expect[email]}
        check("company list", f"{email} sees exactly {sorted(expect[email])}", got == want, f"extra={len(got - want)} missing={len(want - got)}")
        tn = b.me()["tenants"]
        u = st["users"][email]
        check("company list", f"{email} belongs only to {st['orgs'][u['org']]['name']} as {u['role']}",
              [(t["id"], t["my_role"]) for t in tn] == [(T[u["org"]], u["role"])], str([(t["name"], t["my_role"]) for t in tn]))

    # ---------------------------------------------------------------- 3. the isolation matrix from the spec (§7)
    def can_open(section, who, b, k, allowed):
        paths = ["", "/tasks", "/dashboard", "/assessments/current", "/directors", "/shareholders"]
        codes = [status(b, "GET", co(k) + p) for p in paths]
        if allowed:
            check(section, f"{who} can open {NAME[k]}", all(c == 200 for c in codes), str(codes))
        else:
            body = json.dumps(b.api("GET", co(k))[1])
            check(section, f"{who} is denied {NAME[k]} (company, tasks, dashboard, assessment, directors, shareholders)",
                  all(c in DENY for c in codes) and NAME[k] not in body, str(codes))

    M = "isolation matrix"
    for k in ("acme_tech", "acme_innov"):
        can_open(M, "Alice", a, k, True)
    can_open(M, "Alice", a, "zenith", False)
    for k in ("zenith", "blueorbit", "nexgen"):
        can_open(M, "Emily", em, k, True)
    can_open(M, "Frank", fr, "zenith", True)
    can_open(M, "Frank", fr, "nexgen", False)
    can_open(M, "Grace", gr, "zenith", True)
    can_open(M, "Grace", gr, "blueorbit", False)
    can_open(M, "Henry", he, "greenfield", True)
    can_open(M, "Ian", ian, "greenfield", True)
    for k in ("acme_tech", "zenith"):
        can_open(M, "Ian", ian, k, False)
    can_open(M, "David", dv, "acme_tech", True)
    can_open(M, "David", dv, "acme_innov", False)
    gf = ja.api("GET", co("greenfield"))[1]["company"]
    code = status(ja, "PUT", co("greenfield"), {**{k: gf[k] for k in ("company_name", "company_type")}, "nature_of_business": "changed by viewer"})
    check(M, "Jane (viewer) cannot edit Greenfield company details", code == 403, str(code))
    after = he.api("GET", co("greenfield"))[1]["company"]["nature_of_business"]
    check(M, "Greenfield details unchanged after Jane's attempt", "changed by viewer" not in (after or ""))

    # ---------------------------------------------------------------- 4. tampered tenant ids
    X = "tenant id tampering"
    for path in (f"/api/tenants/{T['cca']}", f"/api/tenants/{T['cca']}/users", f"/api/tenants/{T['cca']}/companies",
                 f"/api/tenants/{T['cca']}/audit", f"/api/tenants/{T['cca']}/roles"):
        code = status(a, "GET", path)
        check(X, f"Alice GET {path.replace(T['cca'], '<CCA>')}", code == 404, str(code))
    code, body = a.api("POST", "/api/companies", {"company_name": "Injected Private Limited", "company_type": "PRIVATE_LIMITED", "tenant_id": T["cca"]})
    check(X, "Alice cannot create a company inside another tenant by sending its tenant_id", code in (403, 404, 422), str(code))
    names = {c["company_name"] for c in em.api("GET", "/api/companies")[1]["companies"]}
    check(X, "…and no such company appears in that tenant", "Injected Private Limited" not in names)
    code, body = a.api("GET", f"/api/companies?tenant={T['cca']}")
    check(X, "Alice listing companies with ?tenant=<CCA> gets none of CCA's", code in (200, 403, 404) and not any(
        c["id"] in (C["zenith"], C["blueorbit"], C["nexgen"]) for c in (body or {}).get("companies", []) if isinstance(body, dict)), str(code))
    code = status(a, "POST", f"/api/tenants/{T['cca']}/invitations", {"email": "x@test.local", "role": "viewer", "company_scope": "all"})
    check(X, "Alice cannot invite people into another tenant", code == 404, str(code))
    code = status(a, "PUT", f"/api/tenants/{T['cca']}", {"name": "Hijacked"})
    check(X, "Alice cannot rename another tenant", code == 404, str(code))
    code = status(a, "POST", f"/api/tenants/{T['cca']}/companies", {"company_name": "Injected Two Private Limited", "company_type": "PRIVATE_LIMITED"})
    check(X, "Alice cannot create a company via another tenant's companies route", code == 404, str(code))

    # ---------------------------------------------------------------- 5. tampered company / record ids
    X = "company id tampering"
    zt = em.api("GET", co("zenith") + "/tasks")[1]["tasks"][0]["id"]
    check(X, "Alice: another tenant's task id under its own company URL", status(a, "GET", co("zenith") + f"/tasks/{zt}") == 404)
    check(X, "Alice: another tenant's task id under HER company URL", status(a, "GET", co("acme_tech") + f"/tasks/{zt}") == 404)
    code = status(a, "POST", co("acme_tech") + f"/tasks/{zt}/complete", {"completed_on": "2026-12-01"})
    check(X, "Alice cannot complete another tenant's task through her own company URL", code == 404, str(code))
    code = status(a, "PUT", co("zenith"), {"company_name": "Hijack Private Limited", "company_type": "PRIVATE_LIMITED"})
    check(X, "Alice cannot edit another tenant's company", code == 404, str(code))
    code = status(a, "DELETE", co("zenith"))
    check(X, "Alice cannot delete another tenant's company", code == 404, str(code))
    code = status(fr, "PUT", co("nexgen") + "/questionnaire", {"answers": {"A_HOLDING": "yes"}})
    check(X, "Frank cannot answer the questionnaire of an unassigned company (same tenant)", code in DENY, str(code))
    code = status(dv, "GET", co("acme_innov") + "/tasks")
    check(X, "David cannot read tasks of an unassigned company (same tenant)", code in DENY, str(code))

    # ---------------------------------------------------------------- 6. documents
    X = "document URLs"
    ztask = next(t for t in em.api("GET", co("zenith") + "/tasks")[1]["tasks"] if t["status"] not in ("completed", "verified"))
    code, up = upload(em, co("zenith") + f"/tasks/{ztask['id']}/evidence?name=DEMO-board-resolution.pdf&category=other&description=DEMO%20DATA", PDF)
    check(X, "Emily uploads a document to a Zenith task", code == 201, str(code))
    eid = up["id"] if isinstance(up, dict) else ""
    dl = f"/evidence/{eid}/download"
    check(X, "Grace (auditor, Zenith) can download it", raw_get(gr, co("zenith") + dl)[0] == 200)
    check(X, "Frank (legal, Zenith) can download it", raw_get(fr, co("zenith") + dl)[0] == 200)
    for who, b, k in (("Alice (other tenant)", a, "zenith"), ("Alice via her own company URL", a, "acme_tech"),
                      ("Henry (other tenant)", he, "zenith"), ("Frank via NexGen URL", fr, "nexgen"), ("Frank via BlueOrbit URL", fr, "blueorbit")):
        c1, body = raw_get(b, co(k) + dl)
        c2, _ = raw_get(b, co(k) + f"/evidence/{eid}/preview")
        check(X, f"{who} cannot download or preview it", c1 in DENY and c2 in DENY and "%PDF" not in body, f"{c1}/{c2}")
    code = status(gr, "DELETE", co("zenith") + f"/evidence/{eid}")
    check(X, "Grace (auditor) cannot delete it", code == 403, str(code))

    # ---------------------------------------------------------------- 7. reports, exports and history of another tenant
    X = "reports and history"
    for p in ("/assessments/current/report.html", "/calendar/export.csv", "/calendar/export.ics", "/calendar/export.pdf",
              "/shareholders/reports/cap-table.csv", "/shareholders/reports/transactions.pdf", "/compliance-history", "/history",
              "/documents", "/meetings", "/cap-table", "/share-transactions", "/corporate-events", "/members"):
        c1, _ = raw_get(a, co("blueorbit") + p)
        c2, _ = raw_get(em, co("blueorbit") + p)
        check(X, f"BlueOrbit {p}: Alice denied, Emily allowed", c1 in DENY and c2 == 200, f"alice={c1} emily={c2}")
    c, _ = raw_get(ian, co("zenith") + "/compliance-history")
    check(X, "Ian cannot read another tenant's compliance history", c in DENY, str(c))

    # ---------------------------------------------------------------- 8. role changes and permissions
    X = "role changes"
    code = status(ch, "PUT", f"/api/tenants/{T['acme']}/users/{U['david.employee@test.local']}", {"role": "tenant_admin"})
    check(X, "Charlie (compliance manager) cannot promote David", code == 403, str(code))
    code = status(dv, "PUT", f"/api/tenants/{T['acme']}/users/{U['david.employee@test.local']}", {"role": "tenant_owner"})
    check(X, "David cannot promote himself", code in (403, 422), str(code))
    code = status(bob, "PUT", f"/api/tenants/{T['acme']}/users/{U['alice.owner@test.local']}", {"role": "viewer"})
    check(X, "Bob (admin) cannot demote the owner", code == 403, str(code))
    code = status(bob, "POST", f"/api/tenants/{T['acme']}/invitations", {"email": "new.owner@test.local", "role": "tenant_owner"})
    check(X, "Bob (admin) cannot invite a new owner", code == 403, str(code))
    code = status(fr, "PUT", f"/api/tenants/{T['cca']}/roles/auditor", {"permissions": ["company.update"]})
    check(X, "Frank (legal professional) cannot change role permissions", code == 403, str(code))
    code = status(fr, "PUT", f"/api/tenants/{T['cca']}/users/{U['grace.auditor@test.local']}/companies",
                  {"companies": [{"company_id": C["blueorbit"]}]})
    check(X, "Frank cannot widen Grace's company access", code == 403, str(code))
    code = status(a, "PUT", f"/api/tenants/{T['cca']}/users/{U['frank.legal@test.local']}", {"role": "tenant_admin"})
    check(X, "Alice cannot change roles in another tenant", code == 404, str(code))
    code = status(a, "PUT", f"/api/tenants/{T['acme']}/users/{U['frank.legal@test.local']}", {"role": "viewer"})
    check(X, "Alice cannot change a user who is not in her tenant", code == 404, str(code))
    code = status(a, "PUT", f"/api/tenants/{T['acme']}/users/{U['charlie.manager@test.local']}/companies",
                  {"companies": [{"company_id": C["zenith"]}]})
    check(X, "Alice cannot grant Charlie access to another tenant's company", code == 422, str(code))
    code = status(ja, "PUT", f"/api/tenants/{T['green']}", {"name": "Renamed by viewer"})
    check(X, "Jane (viewer) cannot rename the organisation", code == 403, str(code))
    code = status(ian, "POST", f"/api/tenants/{T['green']}/invitations", {"email": "x@test.local", "role": "viewer", "company_scope": "all"})
    check(X, "Ian (director) cannot invite users", code == 403, str(code))
    code = status(dv, "GET", f"/api/tenants/{T['acme']}/users")
    check(X, "David (employee) cannot list organisation users", code == 403, str(code))
    code = status(gr, "PUT", f"/api/tenants/{T['cca']}/users/{U['grace.auditor@test.local']}", {"role": "tenant_admin"})
    check(X, "Grace cannot promote herself", code in (403, 422), str(code))
    # what each role may do with a task (backend decides, not the page)
    gtask = next(t for t in he.api("GET", co("greenfield") + "/tasks")[1]["tasks"] if t["status"] not in ("completed", "verified"))
    for who, b, want in (("Jane (viewer)", ja, False), ("Grace (auditor)", gr, False)):
        k = "greenfield" if b is ja else "zenith"
        t = gtask if b is ja else ztask
        code = status(b, "PUT", co(k) + f"/tasks/{t['id']}/status", {"status": "in_progress"})
        check(X, f"{who} cannot change task status", code == 403, str(code))
    code = status(gr, "PUT", co("zenith"), {"company_name": NAME["zenith"], "company_type": "PRIVATE_LIMITED"})
    check(X, "Grace (auditor) cannot edit company details", code == 403, str(code))
    code = status(fr, "PUT", co("zenith") + f"/tasks/{ztask['id']}/status", {"status": "in_progress", "reason": "DEMO"})
    check(X, "Frank (legal professional) can update a task in an assigned company", code == 200, str(code))
    code = status(dv, "POST", "/api/companies", {"company_name": "Employee Co Private Limited", "company_type": "PRIVATE_LIMITED", "tenant_id": T["acme"]})
    check(X, "David (employee) cannot create companies", code in (403, 422), str(code))
    check(X, "Alice is not a platform administrator", status(a, "GET", "/api/admin/companies") in DENY)

    # ---------------------------------------------------------------- 9. suspension (real user, restored afterwards)
    X = "suspension"
    did = U["david.employee@test.local"]
    code = status(a, "PUT", f"/api/tenants/{T['acme']}/users/{did}", {"status": "suspended"})
    check(X, "Alice suspends David", code == 200, str(code))
    codes = [status(dv, "GET", co("acme_tech")), status(dv, "GET", co("acme_tech") + "/tasks"), status(dv, "GET", f"/api/tenants/{T['acme']}")]
    check(X, "David's existing session is refused immediately (company, tasks, organisation)", all(c in DENY for c in codes), str(codes))
    check(X, "David's company list is empty while suspended", dv.api("GET", "/api/companies")[1]["companies"] == [])
    code = status(a, "PUT", f"/api/tenants/{T['acme']}/users/{did}", {"status": "active"})
    check(X, "Alice re-activates David", code == 200)
    check(X, "David has access again after re-activation", status(dv, "GET", co("acme_tech")) == 200)

    # ---------------------------------------------------------------- 10. removal (temporary user, deleted afterwards)
    X = "removal"
    tmp = f"temp.removal.{secrets.token_hex(4)}@test.local"     # unique per run: an email stays bound to its first Keycloak id
    tpw = S.password()
    kid = S.kc_user(tmp, "Temporary", "Removal", tpw)
    try:
        inv = a.api("POST", f"/api/tenants/{T['acme']}/invitations", {"email": tmp, "role": "viewer", "company_scope": "assigned",
                                                                   "companies": [{"company_id": C["acme_tech"]}]})[1]
        tb = S.sign_in(tmp, tpw)
        code = status(tb, "POST", f"/api/invitations/{inv['invitation_id']}/accept", {})
        check(X, "temporary viewer joins Acme (invitation accepted)", code == 200, str(code))
        check(X, "temporary viewer can open Acme Technologies", status(tb, "GET", co("acme_tech")) == 200)
        tid = tb.me()["user"]["id"]
        code = status(a, "DELETE", f"/api/tenants/{T['acme']}/users/{tid}")
        check(X, "Alice removes the temporary viewer", code == 200, str(code))
        codes = [status(tb, "GET", co("acme_tech")), status(tb, "GET", co("acme_tech") + "/dashboard"), status(tb, "GET", f"/api/tenants/{T['acme']}")]
        check(X, "removed user's live session is refused at once", all(c in DENY for c in codes), str(codes))
        check(X, "removed user has no organisations left", tb.me()["tenants"] == [])
        code = status(tb, "POST", f"/api/invitations/{inv['invitation_id']}/accept", {})
        check(X, "the old invitation cannot be reused to get back in", code in (403, 404, 409, 410, 422), str(code))
    finally:
        E.admin("DELETE", f"/users/{kid}")

    # ---------------------------------------------------------------- 11. transport-level controls
    X = "session controls"
    anon = E.Browser()
    check(X, "no session: company API returns 401", status(anon, "GET", co("zenith")) == 401)
    saved, em.csrf = em.csrf, None
    code = status(em, "PUT", co("zenith") + f"/tasks/{ztask['id']}/status", {"status": "not_started"})
    em.csrf = saved
    check(X, "state-changing call without the CSRF token is refused", code == 403, str(code))
    code, body = anon.api("GET", co("zenith") + dl)
    check(X, "document download without a session is refused", code == 401, f"{code} {str(body)[:200]}")

    # ---------------------------------------------------------------- 12. dashboard data per role (what the page renders comes from these)
    X = "dashboard"
    for email, b in s.items():
        u = st["users"][email]
        m = b.me()
        t = m["tenants"][0]
        first = sorted(expect[email])[0]
        d = b.api("GET", co(first) + "/dashboard")
        tasks = b.api("GET", co(first) + "/tasks")[1]
        ok_ = (t["name"] == st["orgs"][u["org"]]["name"] and t["my_role"] == u["role"] and d[0] == 200 and "counts" in d[1]
               and tasks.get("role") in (u["role"], None))
        check(X, f"{email}: tenant '{t['name']}', role {t['my_role_label']}, dashboard for {NAME[first]} loads "
                 f"(effective role {tasks.get('role')}, {len(t['permissions'])} permissions)", ok_)

    # ---------------------------------------------------------------- logout ends the session
    code = status(ja, "POST", "/api/auth/logout", {})
    check("session controls", "logout ends the session (next call 401)", code == 200 and status(ja, "GET", co("greenfield")) == 401, str(code))

    passed = sum(1 for r in RESULTS if r[2])
    failed = len(RESULTS) - passed
    print(f"\nRESULT: {passed} passed, {failed} failed, {len(RESULTS)} total")
    out = os.path.join(S.ROOT, "var", "dev", "verify-results.json")
    with open(out, "w") as f:
        json.dump([{"section": a_, "check": b_, "passed": c_, "detail": d_} for a_, b_, c_, d_ in RESULTS], f, indent=1)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
