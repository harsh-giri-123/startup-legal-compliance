"""Backup and restore: consistent copy, manifest verification, and a restore that keeps the data it replaces."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from server import backup as B  # noqa: E402
from server import db as D  # noqa: E402
from server.kb import get_kb  # noqa: E402


class BackupRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "live", "legalops.db")
        os.makedirs(os.path.dirname(self.db))
        D.migrate(self.db, get_kb())
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO organisations(id, name, slug, created_at, updated_at) VALUES ('o1', 'Org One', 'org-one', '2026-01-01', '2026-01-01')")
        con.commit()
        con.close()
        ev = os.path.join(self.tmp.name, "live", "evidence", "c1")
        os.makedirs(ev)
        with open(os.path.join(ev, "file"), "w") as f:
            f.write("original")

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_restore_round_trip(self):
        target, m = B.backup(self.db, os.path.join(self.tmp.name, "backups"))
        self.assertEqual(m["row_counts"]["organisations"], 1)
        self.assertEqual(m["schema_version"], D.SCHEMA_VERSION)
        self.assertEqual(oct(os.stat(os.path.join(target, "legalops.db")).st_mode & 0o777), "0o600")
        # damage after the backup, then restore
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM organisations")
        con.commit()
        con.close()
        with open(os.path.join(self.tmp.name, "live", "evidence", "c1", "file"), "w") as f:
            f.write("changed")
        _, kept = B.restore(self.db, target)
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT name FROM organisations").fetchone()[0], "Org One")
        con.close()
        with open(os.path.join(self.tmp.name, "live", "evidence", "c1", "file")) as f:
            self.assertEqual(f.read(), "original")
        self.assertTrue(kept and all(os.path.exists(k) for k in kept), "replaced data is kept, never deleted")

    def test_damaged_backup_refused(self):
        target, _ = B.backup(self.db, os.path.join(self.tmp.name, "backups"))
        with open(os.path.join(target, "legalops.db"), "r+b") as f:
            f.seek(200)
            f.write(b"\x00garbage\x00")
        with self.assertRaises(SystemExit):
            B.restore(self.db, target)
        self.assertTrue(os.path.exists(self.db), "the live database is untouched when the backup is damaged")


if __name__ == "__main__":
    unittest.main()
