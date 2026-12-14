"""Schema v4 → v5 migration: an existing database with password accounts and the old roles is upgraded in place."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from server import db as D  # noqa: E402
from server.kb import get_kb  # noqa: E402

OLD = [("owner", "administrator", "tenant_owner"), ("member", "administrator", "tenant_admin"),
       ("member", "compliance_manager", "compliance_manager"), ("member", "director", "company_director"),
       ("member", "contributor", "compliance_employee"), ("member", "read_only", "viewer")]


def old_database(path):
    """The pre-tenancy layout (users with password hashes, owner/member + access_role), with data in it."""
    con = sqlite3.connect(path)
    for f in ("phase2_schema.sql", "phase3_schema.sql"):
        with open(os.path.join(ROOT, "db", f), encoding="utf-8") as fh:
            con.executescript(fh.read())
    con.execute("ALTER TABLE organisation_members ADD COLUMN access_role TEXT")
    ts = "2026-12-01T00:00:00+00:00"
    con.execute("INSERT INTO organisations VALUES ('o1', 'Old Workspace', ?)", (ts,))
    for i, (role, access, _) in enumerate(OLD):
        con.execute("INSERT INTO users(id, email, name, password_hash, role, failed_logins, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (f"u{i}", f"User{i}@Example.com", f"User {i}", "scrypt$16384$8$1$c2FsdA==$aGFzaA==", "admin" if i == 0 else "founder", 2, ts, ts))
        con.execute("INSERT INTO organisation_members(organisation_id, user_id, role, access_role, created_at) VALUES (?,?,?,?,?)",
                    ("o1", f"u{i}", role, access, ts))
    con.execute("INSERT INTO companies(id, organisation_id, created_by, company_name, company_type, created_at, updated_at) "
                "VALUES ('c1','o1','u0','Old Co Private Limited','PRIVATE_LIMITED',?,?)", (ts, ts))
    con.execute("INSERT INTO sessions VALUES ('s1','u0','csrf',?,?,?,NULL,NULL)", (ts, "2099-01-01T00:00:00+00:00", ts))
    con.execute("INSERT INTO audit_log(id, at, user_id, organisation_id, company_id, action) VALUES ('a1', ?, 'u0', 'o1', 'c1', 'company.create')", (ts,))
    con.commit()
    con.close()


class Migration(unittest.TestCase):
    def test_upgrade_v4_to_v5(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.db")
            old_database(path)
            D.migrate(path, get_kb())
            con = D.connect(path)
            cols = {r["name"] for r in con.execute("PRAGMA table_info(users)")}
            self.assertFalse(cols & {"password_hash", "failed_logins", "locked_until", "role"})
            self.assertTrue({"keycloak_user_id", "email_verified", "status", "platform_roles"} <= cols)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM users").fetchone()[0], len(OLD))
            self.assertEqual(D.row(con, "SELECT email FROM users WHERE id = 'u0'")["email"], "user0@example.com")
            self.assertEqual(D.row(con, "SELECT platform_roles FROM users WHERE id = 'u0'")["platform_roles"], "platform_super_admin")
            for i, (_, _, new) in enumerate(OLD):
                m = D.row(con, "SELECT * FROM organisation_members WHERE user_id = ?", (f"u{i}",))
                self.assertEqual((m["access_role"], m["company_scope"], m["status"]), (new, "all", "active"), i)
                self.assertTrue(m["id"])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
            o = D.row(con, "SELECT * FROM organisations WHERE id = 'o1'")
            self.assertEqual((o["status"], o["slug"]), ("active", "old-workspace-o1"))
            self.assertEqual(D.row(con, "SELECT COUNT(*) AS n FROM companies")["n"], 1)
            self.assertEqual(D.row(con, "SELECT MAX(version) AS v FROM schema_migrations")["v"], D.SCHEMA_VERSION)
            self.assertTrue(D.row(con, "SELECT 1 FROM audit_log WHERE id = 'a1'"))                 # history kept
            self.assertTrue(D.row(con, "SELECT 1 FROM audit_log WHERE action = 'schema.tenancy_migrated'"))
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM audit_log WHERE id = 'a1'")
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            # every existing member keeps today's access to the company
            from server import access as AC
            c = D.row(con, "SELECT * FROM companies WHERE id = 'c1'")
            self.assertEqual({m["id"] for m in AC.company_members(con, c)}, {f"u{i}" for i in range(len(OLD))})
            con.close()
            D.migrate(path, get_kb())                                       # idempotent
            con = D.connect(path)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM organisation_members").fetchone()[0], len(OLD))
            con.close()

    def test_fresh_database(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "new.db")
            D.migrate(path, get_kb())
            con = D.connect(path)
            from server import rbac as R
            self.assertTrue(R.check_catalogue())
            self.assertEqual(con.execute("SELECT COUNT(*) FROM roles WHERE scope <> 'platform'").fetchone()[0], len(R.ROLES))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM role_permissions").fetchone()[0], sum(len(v) for v in R.DEFAULTS.values()))
            con.close()


if __name__ == "__main__":
    unittest.main()
