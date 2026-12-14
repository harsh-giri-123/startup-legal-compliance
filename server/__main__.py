"""python3 -m server [serve] [--db PATH] [--host H] [--port N] [--secure-cookies]
   python3 -m server link-user EMAIL KEYCLOAK_USER_ID [--db PATH]   (connect an existing account to a Keycloak user)
   python3 -m server migrate [--db PATH]
   python3 -m server run-jobs [--db PATH]      (reminders, daily re-checks, e-mail; for cron if the worker thread is off)
   python3 -m server backup DIR [--db PATH]    (online, consistent copy of the database and evidence into DIR/legalops-<time>)
   python3 -m server restore BACKUP_DIR [--db PATH]   (server stopped; keeps the current data as *.pre-restore-<time>)"""
from __future__ import annotations

import argparse
import os
import sys

from . import db as D
from .kb import get_kb

DEFAULT_DB = os.environ.get("LOT_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "var", "legalops.db"))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m server")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "make-admin", "link-user", "migrate", "run-jobs", "run-events", "backup", "restore"])
    p.add_argument("email", nargs="?")
    p.add_argument("subject", nargs="?")
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--host", default=os.environ.get("LOT_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("LOT_PORT", "4180")))
    p.add_argument("--secure-cookies", action="store_true", default=os.environ.get("LOT_SECURE_COOKIES") == "1")
    p.add_argument("--no-worker", action="store_true", default=os.environ.get("LOT_WORKER") == "0",
                   help="do not run scheduled jobs inside the server (use run-jobs from cron instead)")
    p.add_argument("--job-interval", type=int, default=int(os.environ.get("LOT_JOB_INTERVAL", "900")))
    a = p.parse_args(argv)
    os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    if a.command == "migrate":
        D.migrate(a.db, get_kb())
        print("migrated", a.db)
        return 0
    if a.command == "make-admin":
        print("Platform administrators are now assigned in Keycloak: give the user the realm role platform_super_admin\n"
              "(or platform_support for read-only access) in the legalops realm. It applies at their next sign-in.")
        return 1
    if a.command == "link-user":
        if not a.email or not a.subject:
            p.error("link-user needs EMAIL and KEYCLOAK_USER_ID (the user's ID in the Keycloak admin console)")
        D.migrate(a.db, get_kb())
        con = D.connect(a.db)
        with D.transaction(con):
            if con.execute("SELECT 1 FROM users WHERE keycloak_user_id = ?", (a.subject,)).fetchone():
                print("that Keycloak user is already linked")
                return 1
            n = con.execute("UPDATE users SET keycloak_user_id = ?, updated_at = ? WHERE email = ? AND keycloak_user_id IS NULL",
                            (a.subject, D.now(), a.email.strip().lower())).rowcount
            if n:
                D.audit(con, None, None, "user.linked", "user", None, {"email": a.email.strip().lower(), "via": "cli"})
        print("linked" if n else "no unlinked account with that email")
        return 0 if n else 1
    if a.command in ("backup", "restore"):
        import json
        from . import backup as B
        if not a.email:
            p.error(f"{a.command} needs a directory")
        if a.command == "backup":
            os.makedirs(a.email, mode=0o700, exist_ok=True)
            target, m = B.backup(a.db, a.email)
            print(target)
            print(json.dumps(m["row_counts"]))
            return 0
        m, kept = B.restore(a.db, a.email)
        D.migrate(a.db, get_kb())
        print("restored", a.email, "(schema", m["schema_version"], ")")
        for k in kept:
            print("kept", k)
        return 0
    if a.command == "run-jobs":
        import json
        from .worker import run_jobs
        D.migrate(a.db, get_kb())
        print(json.dumps(run_jobs(a.db, get_kb())))
        return 0
    if a.command == "run-events":
        import json
        from .worker import run_events
        D.migrate(a.db, get_kb())
        print(json.dumps(run_events(a.db, get_kb())))
        return 0
    from .api import make_server
    srv = make_server(a.db, a.host, a.port, a.secure_cookies, worker=not a.no_worker, worker_interval=max(60, a.job_interval))
    print(f"LegalOps server on http://{a.host}:{a.port} (db {a.db}; scheduled jobs {'off' if a.no_worker else 'every %ss' % a.job_interval})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
