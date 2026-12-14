"""Creates the manual-testing tenants, companies and users on a LOCAL development stack (never production).

Every user is a real Keycloak account in the shared `legalops` realm (no realm per tenant, no tenant roles in Keycloak),
signed in once through the real OIDC flow so that the application provisions and links its own user record. Organisations,
companies, invitations and company access are created through the application's own HTTP API by the owners, exactly as
a person would do it, so every authorisation rule runs. Legal statuses are never written directly: the questionnaire
answers and dates go in, and the existing applicability engine and task generator decide.

Passwords are generated here at run time (secrets module), set in Keycloak as non-temporary, and written ONLY to
test-credentials.local.md (git-ignored, mode 0600). They are never printed to logs or stored in source.

    KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=... APP_PORT=4190 python3 tests/support/seed_test_tenants.py

Re-running resets the ten passwords (new ones are written to the credentials file) and reuses whatever already exists.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import secrets
import string
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "keycloak"))
os.environ.setdefault("LEGALOPS_CLIENT_SECRET", "unused-by-this-script")   # run_e2e reads it at import; the app holds the real one
import run_e2e as E  # noqa: E402

# SEED_TARGET=local (default): loopback Keycloak and app only.
# SEED_TARGET=staging: the user's live deployment, as separate "(Staging)" organisations. Needs SEED_CONFIRM=staging-orgs,
# APP_URL=https://…, and KC_URL pointing at the Keycloak admin API from the server itself (loopback). Real organisations are
# never read or changed: everything goes through the test users' own sessions, which only see their own organisations.
TARGET = os.environ.get("SEED_TARGET", "local")
if TARGET not in ("local", "staging"):
    sys.exit("SEED_TARGET must be local or staging")
if os.environ.get("APP_URL"):
    E.APP = os.environ["APP_URL"].rstrip("/")
CRED_FILE = os.path.join(ROOT, "test-credentials.local.md" if TARGET == "local" else "test-credentials.staging.local.md")
STATE_FILE = os.path.join(ROOT, "var", "dev" if TARGET == "local" else "staging", "test-tenants.json")   # ids only, no secrets
ORG_SUFFIX = "" if TARGET == "local" else " (Staging)"
DEMO = "DEMO DATA – synthetic record for manual testing; not a real company."


# ---------------------------------------------------------------- safety: local development only
def require_local():
    if TARGET == "staging":
        if os.environ.get("SEED_CONFIRM") != "staging-orgs" or not E.APP.startswith("https://"):
            sys.exit("Refusing to run: staging needs SEED_CONFIRM=staging-orgs and an https APP_URL.")
        cfg = json.loads(E.Browser().open(E.APP + "/api/auth/config")[1])
        if not cfg.get("configured"):
            sys.exit(f"Refusing to run: {E.APP} has no sign-in configured.")
        return
    for url in (E.KC, E.APP):
        host = urllib.parse.urlsplit(url).hostname or ""
        try:
            local = host == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if not local:
            sys.exit(f"Refusing to run: {url} is not a loopback address. This script is for a local development stack only.")
    s, b, _ = E.Browser().open(E.APP + "/api/auth/config")
    cfg = json.loads(b)
    if not cfg.get("configured") or not cfg.get("account_url", "").startswith(E.KC + "/realms/" + E.REALM):
        sys.exit(f"Refusing to run: the app at {E.APP} is not signed in through {E.KC}/realms/{E.REALM}.")


# ---------------------------------------------------------------- people and data
USERS = [  # email, first, last, organisation key, role, company keys (None = every company: owners and admins)
    ("alice.owner@test.local", "Alice", "Owner", "acme", "tenant_owner", None),
    ("bob.admin@test.local", "Bob", "Admin", "acme", "tenant_admin", None),
    ("charlie.manager@test.local", "Charlie", "Manager", "acme", "compliance_manager", ["acme_tech", "acme_innov"]),
    ("david.employee@test.local", "David", "Employee", "acme", "compliance_employee", ["acme_tech"]),
    ("emily.owner@test.local", "Emily", "Owner", "cca", "tenant_owner", None),
    ("frank.legal@test.local", "Frank", "Legal", "cca", "legal_professional", ["zenith", "blueorbit"]),
    ("grace.auditor@test.local", "Grace", "Auditor", "cca", "auditor", ["zenith"]),
    ("henry.owner@test.local", "Henry", "Owner", "green", "tenant_owner", None),
    ("ian.director@test.local", "Ian", "Director", "green", "company_director", ["greenfield"]),
    ("jane.viewer@test.local", "Jane", "Viewer", "green", "viewer", ["greenfield"]),
]
ORGS = {"acme": ("Acme Technologies" + ORG_SUFFIX, "alice.owner@test.local"),
        "cca": ("Corporate Compliance Associates" + ORG_SUFFIX, "emily.owner@test.local"),
        "green": ("Greenfield Ventures" + ORG_SUFFIX, "henry.owner@test.local")}

BASE_ANSWERS = {"A_HOLDING": "no", "A_SUBSIDIARY": "no", "A_PUBLIC_LINK": "no", "A_SPECIAL_TYPE": "none", "A_CORP_SHAREHOLDER": "no",
                "A_RO_IN_SPICE": "yes", "A_DPIIT": "no", "B_NEW_SHARES": ["none"], "B_TRANSFER": "no", "B_AUTH_CAPITAL": "no",
                "B_REDUCE": ["none"], "B_FOREIGN": "no", "C_OTHER_MONEY": "no", "C_MSME_DUES": "no", "C_MONEY_RECEIVED": "no",
                "C_LOAN_GIVEN": "no", "C_CHARGE": "no", "D_FIRST_BOARD_MEETING": "no", "D_FIRST_AUDITOR": "no", "D_COMMENCEMENT": "no",
                "D_FIRST_AGM_HELD": "no", "D_AUDITOR_TERM_ENDING": "no", "D_MEETINGS": "yes", "D_RO_CHANGE": "none",
                "D_DIRECTOR_APPOINTED": "no", "D_DIRECTOR_RESIGNED": "no", "D_AUDITOR_CHANGE": "none", "D_RESOLUTIONS": ["none"],
                "D_RELATED_PARTY": "no", "D_SBO": "no", "D_MAJOR_EVENTS": ["none"], "E_BOOKS_ELECTRONIC": "yes"}


def person(name, din, inc, designation="Director"):
    return {"full_name": f"{name} (DEMO)", "din": din, "designation": designation, "appointment_date": inc, "is_resident_director": True}


def holder(name, shares, pct, inc, cat="founder", typ="individual"):
    return {"shareholder_name": f"{name} (DEMO)", "shareholder_type": typ, "number_of_shares": shares, "shareholding_percentage": pct,
            "date_of_acquisition": inc, "holder_category": cat}


def company(name, inc, city, state, pin, industry, business, paid_up, authorised, staff, directors, holders, fy, fin, answers=None, **over):
    """No CIN is set: the spec forbids identifiers that could belong to a real company. DINs use the 99xxxxxx range,
    far above any DIN issued so far, and every name carries (DEMO)."""
    return {"profile": {"company_name": name, "company_type": "PRIVATE_LIMITED", "incorporation_date": inc,
                        "registered_address": f"DEMO DATA – Test Address, {city}", "registered_city": city, "registered_state": state,
                        "pin_code": pin, "industry": industry, "nature_of_business": f"{business} ({DEMO})",
                        "paid_up_share_capital": paid_up, "authorised_share_capital": authorised, "employee_count": staff,
                        "external_investment": over.pop("external_investment", "no"), "shares_issued_after_incorporation": "no",
                        "has_borrowings": "no", "has_employees": "yes" if staff else "no",
                        "directors": directors, "shareholders": holders,
                        "financials": [{"financial_year": fy, **fin, "paid_up_capital": paid_up, "employee_count": staff}], **over},
            "answers": {**BASE_ANSWERS, **(answers or {})}}


COMPANIES = {
    # Incorporated in FY 2025-26: first AGM was due by 30 Sep 2026; first board meeting done (completed below).
    "acme_tech": ("acme", company(
        "Acme Technologies Private Limited", "2025-11-03", "Bengaluru", "Karnataka", "560001", "Software & Technology",
        "Cloud software for retail chains", 100000, 500000, 12,
        [person("Arjun Rao", "99100001", "2025-11-03", "Managing Director"), person("Sneha Kulkarni", "99100002", "2025-11-03")],
        [holder("Arjun Rao", 6000, 60, "2025-11-03"), holder("Sneha Kulkarni", 4000, 40, "2025-11-03")],
        "2025-26", {"data_status": "actual", "turnover": 4200000, "other_income": 0, "reserves_and_surplus": 0, "outstanding_borrowings": 0,
                    "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0},
        {"D_COMMENCEMENT": "yes", "D_FIRST_AUDITOR": "yes"})),
    # Incorporated recently: first board meeting is past its 30-day window (overdue), commencement still pending.
    "acme_innov": ("acme", company(
        "Acme Innovations Private Limited", "2026-08-20", "Pune", "Maharashtra", "411001", "Other",
        "Applied research for industrial sensors", 100000, 100000, 2,
        [person("Vikram Desai", "99100011", "2026-08-20"), person("Lata Menon", "99100012", "2026-08-20")],
        [holder("Acme Technologies Private Limited", 9900, 99, "2026-08-20", "corporate", "company"), holder("Vikram Desai", 100, 1, "2026-08-20")],
        "2026-27", {"data_status": "no_revenue", "turnover": 0, "other_income": 0, "reserves_and_surplus": 0, "outstanding_borrowings": 0,
                    "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0},
        {"A_SUBSIDIARY": "yes", "A_CORP_SHAREHOLDER": "yes"})),
    # Established client; a new director is appointed below (Phase 4 board register) → DIR-12 obligation from the engine.
    "zenith": ("cca", company(
        "Zenith Solutions Private Limited", "2021-06-10", "Chennai", "Tamil Nadu", "600001", "Professional services",
        "Business process consulting", 1000000, 2500000, 40,
        [person("Karthik Iyer", "99200001", "2021-06-10", "Managing Director"), person("Divya Raman", "99200002", "2021-06-10")],
        [holder("Karthik Iyer", 55000, 55, "2021-06-10"), holder("Divya Raman", 45000, 45, "2021-06-10")],
        "2025-26", {"data_status": "actual", "turnover": 38000000, "other_income": 250000, "reserves_and_surplus": 6400000,
                    "outstanding_borrowings": 0, "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0},
        {"D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "yes", "D_FIRST_AGM_HELD": "yes"})),
    # Shares allotted to an investor below → PAS-3 return of allotment from the engine.
    "blueorbit": ("cca", company(
        "BlueOrbit Technologies Private Limited", "2026-04-01", "Hyderabad", "Telangana", "500001", "Software & Technology",
        "Satellite data analytics", 200000, 1000000, 9,
        [person("Neha Sharma", "99200011", "2026-04-01"), person("Rahul Verma", "99200012", "2026-04-01")],
        [holder("Neha Sharma", 10000, 50, "2026-04-01"), holder("Rahul Verma", 10000, 50, "2026-04-01")],
        "2026-27", {"data_status": "estimate", "turnover": 1500000, "other_income": 0, "reserves_and_surplus": 0, "outstanding_borrowings": 0,
                    "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0},
        {"D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "yes"}, external_investment="yes")),
    # Several facts unknown on purpose → the engine must keep "Information required".
    "nexgen": ("cca", company(
        "NexGen Systems Private Limited", "2024-01-15", "Noida", "Uttar Pradesh", "201301", "Manufacturing",
        "Industrial control panels", 500000, 1000000, 25,
        [person("Amit Saxena", "99200021", "2024-01-15"), person("Pooja Gupta", "99200022", "2024-01-15")],
        [holder("Amit Saxena", 25000, 50, "2024-01-15"), holder("Pooja Gupta", 25000, 50, "2024-01-15")],
        "2025-26", {"data_status": "actual", "turnover": 21000000, "other_income": 0, "reserves_and_surplus": 1800000},
        {"D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "yes", "D_FIRST_AGM_HELD": "yes",
         "C_MSME_DUES": "unknown", "C_CHARGE": "unknown", "B_TRANSFER": "unknown", "D_SBO": "unknown", "C_MONEY_RECEIVED": "unknown"})),
    "greenfield": ("green", company(
        "Greenfield Ventures Private Limited", "2025-05-12", "Ahmedabad", "Gujarat", "380001", "Agriculture & Food",
        "Organic produce sourcing and distribution", 300000, 500000, 15,
        [person("Ian Director", "99300001", "2025-05-12"), person("Ritu Patel", "99300002", "2025-05-12")],
        [holder("Henry Owner", 18000, 60, "2025-05-12"), holder("Ritu Patel", 12000, 40, "2025-05-12")],
        "2025-26", {"data_status": "actual", "turnover": 9600000, "other_income": 0, "reserves_and_surplus": 450000, "outstanding_borrowings": 0,
                    "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0},
        {"D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "yes", "D_FIRST_AGM_HELD": "yes"})),
}


# ---------------------------------------------------------------- helpers
def password():
    """20 characters from upper, lower, digits and symbols; every class present. Unique per account."""
    alphabet = string.ascii_letters + string.digits + "!#%+-=?@^_~"
    while True:
        p = "".join(secrets.choice(alphabet) for _ in range(20))
        if all(any(ch in cls for ch in p) for cls in (string.ascii_lowercase, string.ascii_uppercase, string.digits, "!#%+-=?@^_~")):
            return p


def ok(resp, *codes, what=""):
    s, b = resp
    if s not in (codes or (200, 201)):
        raise SystemExit(f"FAILED {what}: HTTP {s} {str(b)[:400]}")
    return b


def kc_user(email, first, last, pw):
    s, found = E.admin("GET", "/users?exact=true&email=" + urllib.parse.quote(email))
    rep = {"username": email, "email": email, "firstName": first, "lastName": last, "enabled": True, "emailVerified": True, "requiredActions": []}
    if found:
        uid = found[0]["id"]
        ok(E.admin("PUT", f"/users/{uid}", rep), 204, what=f"update Keycloak user {email}")
    else:
        ok(E.admin("POST", "/users", rep), 201, what=f"create Keycloak user {email}")
        uid = E.admin("GET", "/users?exact=true&email=" + urllib.parse.quote(email))[1][0]["id"]
    ok(E.admin("PUT", f"/users/{uid}/reset-password", {"type": "password", "value": pw, "temporary": False}), 204, what=f"set password {email}")
    E.admin("DELETE", f"/attack-detection/brute-force/users/{uid}")          # clear any lockout from earlier runs
    return uid


def sign_in(email, pw):
    """Real browser-like sign-in: app → Keycloak login form → callback → session. Waits out the app's sign-in rate limit."""
    for attempt in range(6):
        b = E.Browser()
        s, page, url = E.login(b, email, pw)
        if s == 429:
            time.sleep(60)
            continue
        m = b.me()
        if m and m.get("user") and m["user"]["email"] == email:
            return b
        raise SystemExit(f"FAILED sign-in {email}: {s} {url} {str(m)[:200]}")
    raise SystemExit(f"FAILED sign-in {email}: rate limited")


def days_ago(n):
    return (dt.date.today() - dt.timedelta(days=n)).isoformat()


# ---------------------------------------------------------------- main
def main():
    require_local()
    creds, kc_ids, sessions = {}, {}, {}
    for email, first, last, *_ in USERS:
        creds[email] = password()
        kc_ids[email] = kc_user(email, first, last, creds[email])
    assert len(set(creds.values())) == len(creds)
    write_credentials(creds, kc_ids)
    print(f"Keycloak: {len(USERS)} users ready (passwords written to {os.path.basename(CRED_FILE)})", flush=True)

    for email, *_ in USERS:
        sessions[email] = sign_in(email, creds[email])
    print("App: every user signed in once through Keycloak (accounts provisioned and linked)", flush=True)

    state = {"orgs": {}, "companies": {}, "users": {}}
    for key, (name, owner) in ORGS.items():
        b = sessions[owner]
        mine = [t for t in b.api("GET", "/api/tenants")[1]["tenants"] if t["name"] == name]
        t = mine[0] if mine else ok(b.api("POST", "/api/tenants", {"name": name}), 201, what=f"create organisation {name}")
        ok(b.api("PUT", f"/api/tenants/{t['id']}", {"description": DEMO, "contact_email": owner}), what="organisation settings")
        state["orgs"][key] = {"id": t["id"], "name": name, "owner": owner}

    for ckey, (okey, spec) in COMPANIES.items():
        org = state["orgs"][okey]
        b = sessions[org["owner"]]
        have = {c["company_name"]: c["id"] for c in b.api("GET", f"/api/tenants/{org['id']}/companies")[1]["companies"]}
        name = spec["profile"]["company_name"]
        if name in have:
            cid = have[name]
        else:
            cid = ok(b.api("POST", "/api/companies", {**spec["profile"], "tenant_id": org["id"]}), 201, what=f"create {name}")["company"]["id"]
            ok(b.api("PUT", f"/api/companies/{cid}/questionnaire", {"answers": spec["answers"]}), what=f"questionnaire {name}")
            ok(b.api("POST", f"/api/companies/{cid}/assessments", {}), what=f"assessment {name}")
            ok(b.api("POST", f"/api/companies/{cid}/tasks/sync", {}), what=f"task sync {name}")
        state["companies"][ckey] = {"id": cid, "name": name, "org": okey}
    print(f"Companies: {len(COMPANIES)} created and assessed by the engine", flush=True)

    # invitations by the owner, accepted by the invitee with their own verified Keycloak identity
    for email, first, last, okey, role, comps in USERS:
        org = state["orgs"][okey]
        state["users"][email] = {"name": f"{first} {last}", "org": okey, "role": role, "companies": comps, "keycloak_id": kc_ids[email]}
        if role == "tenant_owner":
            continue
        owner = sessions[org["owner"]]
        members = {m["email"] for m in owner.api("GET", f"/api/tenants/{org['id']}/users")[1]["members"]}
        if email in members:
            continue
        body = {"email": email, "role": role, "company_scope": "all" if comps is None else "assigned",
                "companies": [{"company_id": state["companies"][c]["id"]} for c in comps or []]}
        inv = ok(owner.api("POST", f"/api/tenants/{org['id']}/invitations", body), 201, what=f"invite {email}")
        ok(sessions[email].api("POST", f"/api/invitations/{inv['invitation_id']}/accept", {}), what=f"accept {email}")
    print("Memberships: invitations sent by owners and accepted by each user", flush=True)

    activity(sessions, state)
    for email in state["users"]:
        state["users"][email]["app_id"] = sessions[email].me()["user"]["id"]
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=1)
    print(f"Done. Ids saved to {os.path.relpath(STATE_FILE, ROOT)}", flush=True)


def complete(b, cid, oid, on, ref, note, fy=None):
    """Completes the task the engine generated for an obligation (never invents one)."""
    tasks = ok(b.api("GET", f"/api/companies/{cid}/tasks"), what="tasks")["tasks"]
    mine = [t for t in tasks if t.get("legal_obligation_id", t.get("key")) == oid and (fy is None or t.get("financial_year") == fy)]
    if any(t["status"] in ("completed", "verified") for t in mine):
        return None                                                     # done on an earlier run
    if not mine:
        return None
    t = mine[0]
    if t.get("evidence_policy") == "required":
        ok(b.api("PUT", f"/api/companies/{cid}/tasks/{t['id']}/evidence-policy", {"policy": "optional", "reason": "DEMO DATA"}),
           what="evidence policy")
    s, r = b.api("POST", f"/api/companies/{cid}/tasks/{t['id']}/complete", {"completed_on": on, "filing_reference": ref, "note": note})
    if s == 422 and "review item" in str(r):
        print(f"  {oid}: left open — the engine marks it a review item (needs information), so it cannot be completed", flush=True)
        return None
    ok((s, r), what=f"complete {oid}")
    return t


def activity(sessions, state):
    """Real actions through the API. The engine then decides what is due, pending, overdue or completed."""
    C = {k: v["id"] for k, v in state["companies"].items()}
    alice, emily, henry = (sessions[e] for e in ("alice.owner@test.local", "emily.owner@test.local", "henry.owner@test.local"))
    charlie = sessions["charlie.manager@test.local"]
    done = []
    # Acme Technologies: first board meeting held within 30 days of incorporation (completed by the compliance manager)
    done.append(complete(charlie, C["acme_tech"], "OB-POST-001", "2025-11-25", "DEMO-BM-001", "DEMO DATA: first board meeting minutes"))
    # Zenith: DIR-3 KYC for the year and the annual board meetings
    done.append(complete(emily, C["zenith"], "OB-ANN-008", "2026-09-12", "DEMO-KYC-2026", "DEMO DATA: DIR-3 KYC filed"))
    # Greenfield: first-year financial statements
    done.append(complete(henry, C["greenfield"], "OB-ANN-006", "2026-10-20", "DEMO-AOC4-2026", "DEMO DATA: AOC-4 filed", fy="2025-26"))
    print("Completed tasks:", [t and t.get("legal_obligation_id", t.get("key")) for t in done], flush=True)

    # Zenith: a director appointed through the board register (Phase 4) → DIR-12 from the corporate-events engine
    zb = ok(emily.api("GET", f"/api/companies/{C['zenith']}/directors"), what="directors")
    if not any("Farah Khan" in (d.get("name") or "") for d in zb["directors"]):
        ok(emily.api("POST", f"/api/companies/{C['zenith']}/board", {"full_name": "Farah Khan (DEMO)", "din": "99200003", "designation": "Director",
                                                                     "appointment_date": days_ago(20), "category": "additional"}),
           201, 200, what="appoint director")
    # BlueOrbit: founders' subscription recorded, then an allotment to a seed investor → PAS-3 from the engine
    bo = C["blueorbit"]
    txs = ok(emily.api("GET", f"/api/companies/{bo}/share-transactions"), what="share transactions")
    if not txs.get("started"):
        ok(emily.api("POST", f"/api/companies/{bo}/share-transactions/opening",
                     {"transaction_date": "2026-04-01", "notes": "DEMO DATA: founders' subscription confirmed from the profile"}),
           201, 200, what="opening shareholding")
        ok(emily.api("POST", f"/api/companies/{bo}/share-transactions", {
            "transaction_type": "allotment", "transaction_date": days_ago(12), "issue_method": "private_placement", "status": "effective",
            "issue_price": 250, "consideration_type": "cash", "consideration_amount": 500000,
            "parties": [{"new_holder": {"shareholder_name": "Orbit Seed Fund I (DEMO)", "holder_category": "investor", "shareholder_type": "fund"},
                         "role": "allottee", "quantity": 2000}]}), 201, 200, what="allotment")
    # Greenfield: next quarterly board meeting scheduled
    ms = ok(henry.api("GET", f"/api/companies/{C['greenfield']}/meetings"), what="meetings")
    if not ms.get("meetings"):
        ok(henry.api("POST", f"/api/companies/{C['greenfield']}/meetings",
                     {"meeting_type": "board", "title": "Q4 board meeting (DEMO)", "meeting_date": (dt.date.today() + dt.timedelta(days=10)).isoformat()}),
           201, 200, what="meeting")
    for ckey, cid in C.items():
        owner = sessions[state["orgs"][state["companies"][ckey]["org"]]["owner"]]
        ok(owner.api("POST", f"/api/companies/{cid}/tasks/sync", {}), what="task sync")


def write_credentials(creds, kc_ids):
    role_label = {"tenant_owner": "Tenant Owner", "tenant_admin": "Tenant Admin", "compliance_manager": "Compliance Manager",
                  "compliance_employee": "Compliance Employee", "legal_professional": "Legal Professional", "auditor": "Auditor",
                  "company_director": "Company Director", "viewer": "Viewer"}
    lines = ["# Test credentials (" + ("LOCAL DEVELOPMENT ONLY" if TARGET == "local" else "STAGING organisations on the live deployment") + ")", "",
             "Generated by tests/support/seed_test_tenants.py on " + dt.datetime.now().strftime("%Y-%m-%d %H:%M") + ".",
             (f"Sign in at {E.APP}/ (Keycloak realm `{E.REALM}` at {E.KC}). These accounts exist only on this machine's dev Keycloak."
              if TARGET == "local" else f"Sign in at {E.APP}/ with \"Sign in with SSO\". STAGING organisations on the live deployment: "
              "test accounts only, isolated from real organisations."),
             "This file is git-ignored and must never be committed or copied to a shared location.", "",
             "| Name | Email | Password | Tenant | Role | Companies |", "|---|---|---|---|---|---|"]
    for email, first, last, okey, role, comps in USERS:
        names = "All companies" if comps is None else ", ".join(COMPANIES[c][1]["profile"]["company_name"].replace(" Private Limited", "") for c in comps)
        lines.append(f"| {first} {last} | {email} | `{creds[email]}` | {ORGS[okey][0]} | {role_label[role]} | {names} |")
    lines += ["", "Keycloak user ids:", ""] + [f"- {e}: `{kc_ids[e]}`" for e in kc_ids] + [""]
    fd = os.open(CRED_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines))
    os.chmod(CRED_FILE, 0o600)


if __name__ == "__main__":
    main()
