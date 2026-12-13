"""Proofs that Phase 2 reuses Phase 1 without gaps or changes:
* every fact and event any decision tree reads is supplied by the profile, the records or a question;
* every question feeds something a tree reads (no questions without a legal purpose);
* Phase 1 legal data and engine are untouched and its own tests still pass."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import KB, ROOT, standard
from server.kb import DERIVED_DEPS
from server.questionnaire import QUESTIONS

PROFILE_EVENTS = {"INCORPORATION_PLANNED", "INCORPORATED", "DIRECTOR_APPOINTED", "DIRECTOR_RESIGNED", "FIRST_AGM"}


class Coverage(unittest.TestCase):
    def test_every_tree_fact_is_built(self):
        _, built, _ = standard()
        needed = set(KB.all_tree_facts())
        for d in DERIVED_DEPS.values():
            needed |= set(d["facts"])
        missing = sorted(f for f in needed if f not in built.facts)
        self.assertEqual(missing, [])
        self.assertTrue(all(f in built.prov for f in needed))                 # every fact has provenance

    def test_every_tree_event_has_a_source(self):
        asked = set()
        for q in QUESTIONS:
            asked |= set(q["feeds"].get("events", []))
        unfed = sorted(set(KB.all_tree_events()) - asked - PROFILE_EVENTS)
        self.assertEqual(unfed, [])

    def test_every_question_has_a_legal_purpose(self):
        facts = set(KB.all_tree_facts())
        for d in DERIVED_DEPS.values():
            facts |= set(d["facts"])
        events = set(KB.all_tree_events())
        for q in QUESTIONS:
            f = q["feeds"]
            used = (set(f.get("facts", [])) & facts) or (set(f.get("events", [])) & events) or \
                   any(oid in KB.by_id for oid, _ in f.get("compliance", []))
            with self.subTest(q=q["id"]):
                self.assertTrue(used)
                self.assertTrue(q["why"])

    def test_no_internal_names_in_question_text(self):
        for q in QUESTIONS:
            for word in ("_", "OB-", "TH-", "{"):
                self.assertNotIn(word, q["text"], q["id"])


class Phase1Regression(unittest.TestCase):
    def test_phase1_engine_tests_pass(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_engine", "-q"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("OK", r.stderr)

    def test_legal_data_and_engine_unchanged(self):
        if not os.path.isdir(os.path.join(ROOT, ".git")):
            self.skipTest("not a git checkout")
        r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "src/legal_data.py", "src/engine", "db/schema.sql", "db/seed.sql"],
                           cwd=ROOT)
        self.assertEqual(r.returncode, 0, "Phase 1 legal data / engine / schema differ from the last commit")

    def test_site_kb_matches_legal_data(self):
        import json
        with open(os.path.join(ROOT, "site", "kb.json"), encoding="utf-8") as f:
            site = json.load(f)
        self.assertEqual(sorted(o["obligation_id"] for o in site["obligations"]), sorted(KB.by_id))


if __name__ == "__main__":
    unittest.main()
