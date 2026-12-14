"""Dashboard check in a real headless browser, one account per role: the person signs in on the real Keycloak page, lands
in the workspace, and we read what the page shows (organisation, companies in the switcher, navigation, role, sign-out).

Drives Chromium over its DevTools pipe (stdlib only; no Playwright/Node). Screenshots go to var/dev/screens/ (git-ignored).
Run after seed_test_tenants.py on the same LOCAL stack:

    APP_PORT=4190 python3 tests/support/ui_check_test_tenants.py
"""
from __future__ import annotations

import base64
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import seed_test_tenants as S  # noqa: E402

E = S.E
OUT = os.path.join(S.ROOT, "var", "dev", "screens")
ROLES = ["alice.owner@test.local", "bob.admin@test.local", "charlie.manager@test.local", "david.employee@test.local",
         "emily.owner@test.local", "frank.legal@test.local", "grace.auditor@test.local", "ian.director@test.local", "jane.viewer@test.local"]


class Chrome:
    def __init__(self):
        exe = os.environ.get("CHROME") or sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))[-1]
        to_chrome_r, self._w = os.pipe()
        self._r, from_chrome_w = os.pipe()

        hi_r, hi_w = os.dup(to_chrome_r), os.dup(from_chrome_w)       # copies that cannot collide with 3 and 4

        def fds():
            os.dup2(hi_r, 3)
            os.dup2(hi_w, 4)
        # pass_fds keeps 3 and 4 open: subprocess closes every other descriptor after preexec_fn has run
        self.p = subprocess.Popen([exe, "--headless", "--remote-debugging-pipe", "--no-first-run", "--window-size=1440,900",
                                   "--user-data-dir=" + os.path.join(S.ROOT, "var", "dev", "chrome-profile")],
                                  pass_fds=(3, 4, hi_r, hi_w), preexec_fn=fds, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(hi_r)
        os.close(hi_w)
        os.close(to_chrome_r)
        os.close(from_chrome_w)
        self.n, self.buf = 0, b""

    def send(self, method, params=None, session=None):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        os.write(self._w, json.dumps(msg).encode() + b"\0")
        while True:
            while b"\0" not in self.buf:
                self.buf += os.read(self._r, 1 << 20)
            raw, self.buf = self.buf.split(b"\0", 1)
            r = json.loads(raw)
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"{method}: {r['error']}")
                return r.get("result", {})

    def close(self):
        try:
            self.send("Browser.close")
        except Exception:
            pass
        self.p.wait(timeout=10)


class Page:
    def __init__(self, ch):
        self.ch = ch
        self.ctx = ch.send("Target.createBrowserContext")["browserContextId"]          # fresh cookies per person
        tid = ch.send("Target.createTarget", {"url": "about:blank", "browserContextId": self.ctx})["targetId"]
        self.s = ch.send("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        ch.send("Page.enable", session=self.s)
        ch.send("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False}, self.s)

    def js(self, expr):
        r = self.ch.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True}, self.s)
        return r.get("result", {}).get("value")

    def go(self, url):
        self.ch.send("Page.navigate", {"url": url}, self.s)

    def wait(self, expr, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            try:
                v = self.js(expr)
                if v:
                    return v
            except RuntimeError:
                pass
            time.sleep(0.3)
        return None

    def shot(self, path):
        data = self.ch.send("Page.captureScreenshot", {"format": "png"}, self.s)["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))

    def close(self):
        self.ch.send("Target.disposeBrowserContext", {"browserContextId": self.ctx})


RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)


def main():
    S.require_local()
    st = json.load(open(S.STATE_FILE))
    creds = dict(re.findall(r"\| (\S+@test\.local) \| `([^`]+)`", open(S.CRED_FILE).read()))
    os.makedirs(OUT, exist_ok=True)
    ch = Chrome()
    try:
        for email in ROLES:
            u = st["users"][email]
            org = st["orgs"][u["org"]]["name"]
            want = sorted(c["name"] for k, c in st["companies"].items() if c["org"] == u["org"] and (u["companies"] is None or k in u["companies"]))
            p = Page(ch)
            p.go(E.APP + "/")
            on_login = p.wait("document.body.dataset.shell === 'auth' && !!document.querySelector('[data-auth=sso]')")
            check(f"{email}: signed-out visitor sees the sign-in page (no workspace sidebar)", on_login and not p.js("!!document.querySelector('.side:not([hidden]) #nav a')"))
            p.js("document.querySelector('[data-auth=sso]').click()")
            at_kc = p.wait("!location.href.startsWith(" + json.dumps(E.APP) + ") && !!document.querySelector('#kc-form-login')")
            check(f"{email}: SSO button leads to the Keycloak sign-in form", at_kc)
            if not at_kc:
                for _ in range(4):                                     # the app's sign-in rate limit: wait it out and retry
                    time.sleep(60)
                    p.go(E.APP + "/api/auth/login")
                    if p.wait(f"!!document.querySelector('#kc-form-login')", 15):
                        break
            p.js(f"""(() => {{ const f = document.querySelector('#kc-form-login');
                     f.querySelector('[name=username]').value = {json.dumps(email)};
                     f.querySelector('[name=password]').value = {json.dumps(creds[email])};
                     f.submit(); return true; }})()""")
            ready = p.wait(f"location.origin === {json.dumps(E.APP)} && document.body.dataset.shell === 'app' && "
                           "!!document.querySelector('#acctbox') && document.querySelectorAll('#nav a, #nav button').length > 0 && "
                           "document.querySelectorAll('#cosel option').length > 0", 40)
            check(f"{email}: back in the workspace after Keycloak sign-in", ready, "" if ready else str(p.js("location.href")))
            time.sleep(1.0)
            info = p.js("""(() => ({
                org: document.querySelector('#orgbox')?.innerText || '',
                companies: [...document.querySelectorAll('#cosel option')].map(o => o.textContent.trim()),
                nav: [...document.querySelectorAll('#nav a, #nav button')].map(a => a.textContent.trim()).filter(Boolean),
                acct: document.querySelector('#acctbox')?.innerText || '',
                signout: !!document.querySelector('[data-p2=logout]'),
                h1: document.querySelector('#main h1')?.innerText || ''}))()""") or {}
            companies = sorted(c for c in info.get("companies", []) if not c.startswith("+"))
            check(f"{email}: organisation shown is '{org}'", org in info.get("org", ""), info.get("org", "").replace("\n", " "))
            check(f"{email}: company switcher lists exactly {len(want)} allowed companies", companies == want, str(companies))
            check(f"{email}: account box shows the user and their role", u["name"].split()[0] in info.get("acct", "") and "·" in info.get("acct", ""),
                  info.get("acct", "").replace("\n", " "))
            check(f"{email}: sign-out is available", info.get("signout"))
            nav = info.get("nav", [])
            add_co = p.js("[...document.querySelectorAll('#cosel option')].some(o => o.textContent.includes('Add a company'))")
            manages = u["role"] in ("tenant_owner", "tenant_admin")
            check(f"{email}: 'Add a company' only for owners/admins (shown={add_co})", bool(add_co) == manages)
            shot = os.path.join(OUT, f"dashboard-{email.split('@')[0]}.png")
            p.shot(shot)
            print(f"     org={info.get('org', '').splitlines()[1:2]} nav={nav}", flush=True)
            p.js("document.querySelector('[data-p2=logout]').click()")
            out = p.wait("document.body.dataset.shell === 'auth' && !!document.querySelector('[data-auth=sso]')", 20)
            check(f"{email}: sign-out returns to the sign-in page", out)
            p.close()
    finally:
        ch.close()
    failed = sum(1 for _, ok in RESULTS if not ok)
    print(f"\nRESULT: {len(RESULTS) - failed} passed, {failed} failed. Screenshots in {os.path.relpath(OUT, S.ROOT)}/")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
