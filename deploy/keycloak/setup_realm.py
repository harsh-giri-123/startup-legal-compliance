"""Create or update the legalops realm in an existing Keycloak through its admin REST API (standard library only).

    KC_URL=http://127.0.0.1:8180 APP_URL=https://law.example.com CLIENT_SECRET_FILE=deploy/secrets/oidc_client_secret \
        python3 deploy/keycloak/setup_realm.py
Optional: KC_ADMIN_USER (default admin), KC_ADMIN_PASSWORD (asked for when unset), BACKCHANNEL_URL (how Keycloak reaches
the app; default APP_URL), REALM (default legalops), SMTP settings as LEGALOPS_SMTP_* (see legalops-realm.json).

Idempotent: a missing realm is imported from legalops-realm.json; an existing one keeps its users and settings, and only
the legalops-web client's redirect URIs, logout URLs and (when given) secret are brought in line. Secrets are never printed."""
from __future__ import annotations

import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def req(method, url, token=None, body=None, form=None):
    data, headers = None, {}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    r = urllib.request.Request(url, data, headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw and resp.headers.get_content_type() == "application/json" else None)
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read() or b"null")
        except ValueError:
            detail = None
        return e.code, detail


def substitute(text, env):
    def one(m):
        name, default = m.group(1), m.group(3)
        if name in env and env[name] is not None:
            return json.dumps(str(env[name]))[1:-1]
        if default is not None:
            return default
        raise SystemExit(f"missing value for ${{{name}}}")
    return re.sub(r"\$\{([A-Z0-9_]+)(:([^}]*))?\}", one, text)


def main():
    kc = os.environ.get("KC_URL", "http://127.0.0.1:8180").rstrip("/")
    app = os.environ.get("APP_URL") or sys.exit("set APP_URL, e.g. https://law.example.com")
    realm_name = os.environ.get("REALM", "legalops")
    secret = None
    if os.environ.get("CLIENT_SECRET_FILE"):
        with open(os.environ["CLIENT_SECRET_FILE"]) as f:
            secret = f.read().strip()
    user = os.environ.get("KC_ADMIN_USER", "admin")
    pw = os.environ.get("KC_ADMIN_PASSWORD") or getpass.getpass(f"Keycloak admin password for {user}: ")
    s, tok = req("POST", f"{kc}/realms/master/protocol/openid-connect/token", form={"grant_type": "password", "client_id": "admin-cli", "username": user, "password": pw})
    if s != 200:
        sys.exit(f"admin sign-in failed ({s})")
    t = tok["access_token"]
    env = {k: v for k, v in os.environ.items() if k.startswith("LEGALOPS_SMTP_")}
    env.update(LEGALOPS_APP_URL=app.rstrip("/"), LEGALOPS_APP_BACKCHANNEL_URL=(os.environ.get("BACKCHANNEL_URL") or app).rstrip("/"),
               LEGALOPS_CLIENT_SECRET=secret)
    s, _ = req("GET", f"{kc}/admin/realms/{realm_name}", t)
    if s == 404:
        if not secret:
            sys.exit("CLIENT_SECRET_FILE is required to create the realm")
        with open(os.path.join(HERE, "legalops-realm.json")) as f:
            rep = json.loads(substitute(f.read(), env))
        rep["realm"] = rep["id"] = realm_name
        if not (rep.get("smtpServer") or {}).get("host"):
            rep.pop("smtpServer", None)   # no email yet: Keycloak refuses an empty sender; configure SMTP later
            print("note: no LEGALOPS_SMTP_HOST, so email verification and password reset mails cannot be sent yet")
        s, err = req("POST", f"{kc}/admin/realms", t, rep)
        if s not in (201, 204):
            sys.exit(f"realm import failed ({s}): {err}")
        print(f"created realm {realm_name}")
    elif s != 200:
        sys.exit(f"cannot read realm ({s})")
    else:
        print(f"realm {realm_name} exists: keeping users and settings")
    with open(os.path.join(HERE, "legalops-realm.json")) as f:
        roles_wanted = json.loads(substitute(f.read(), {**env, "LEGALOPS_CLIENT_SECRET": secret or "x"}))["roles"]["realm"]
    for role in roles_wanted:                       # platform roles added after the realm was created (idempotent)
        s, _ = req("GET", f"{kc}/admin/realms/{realm_name}/roles/{role['name']}", t)
        if s == 404:
            s, _ = req("POST", f"{kc}/admin/realms/{realm_name}/roles", t, role)
            print(f"realm role {role['name']}: " + ("created" if s in (200, 201, 204) else f"failed ({s})"))
    with open(os.path.join(HERE, "legalops-realm.json")) as f:
        want = next(c for c in json.loads(substitute(f.read(), {**env, "LEGALOPS_CLIENT_SECRET": secret or "x"}))["clients"] if c["clientId"] == "legalops-web")
    s, cs = req("GET", f"{kc}/admin/realms/{realm_name}/clients?clientId=legalops-web", t)
    if s != 200 or not cs:
        sys.exit("client legalops-web not found in the realm")
    c = cs[0]
    c["redirectUris"], c["webOrigins"] = want["redirectUris"], want.get("webOrigins", [])
    c["attributes"] = {**c.get("attributes", {}), **{k: v for k, v in want["attributes"].items()
                                                    if k in ("post.logout.redirect.uris", "backchannel.logout.url", "backchannel.logout.session.required",
                                                             "pkce.code.challenge.method")}}
    if secret:
        c["secret"] = secret
    s, _ = req("PUT", f"{kc}/admin/realms/{realm_name}/clients/{c['id']}", t, c)
    if s not in (200, 204):
        sys.exit(f"client update failed ({s})")
    s, disc = req("GET", f"{kc}/realms/{realm_name}/.well-known/openid-configuration")
    print("client legalops-web: redirect", want["redirectUris"][0], "· back-channel logout", want["attributes"].get("backchannel.logout.url"))
    print("issuer", disc["issuer"] if disc else "(discovery failed)")
    print("set on the app: LOT_OIDC_ISSUER=" + (disc["issuer"] if disc else f"{kc}/realms/{realm_name}"), "LOT_APP_URL=" + app.rstrip("/"))


if __name__ == "__main__":
    main()
