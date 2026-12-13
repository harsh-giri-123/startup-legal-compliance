"""Rule-level tests for every Phase 1 decision tree, run through the Phase 2 classification.

* Branch coverage: for every rule, every node with a declared outcome is reached by some fact profile, and the engine
  returns exactly that node's declared outcome (positive / negative / exemption branches).
* Boundaries: every comparison against a statutory threshold is checked at value-1, value and value+1.
* Missing information: removing any input never turns a decidable result into a Phase 2 "Not applicable" or
  "Applicable" that would differ with the real value. Phase 2 reports Information required instead.
* Status mapping: each engine outcome maps to the documented Phase 2 status.
"""
from __future__ import annotations

import copy
import datetime as dt
import itertools
import random
import unittest

from helpers import AS_OF, KB
from server.assessment import classify
from server.kb import DERIVED_DEPS

BOOL_FACTS = {"ro_address_in_spice", "has_share_capital", "has_corporate_shareholder", "is_government_company", "is_opc",
              "first_fy_completed", "is_dpiit_startup", "has_din", "has_outstanding_loans_or_receipts",
              "has_mse_dues_over_45_days", "has_resident_director", "books_electronic", "is_holding_company",
              "is_subsidiary_company", "is_section8", "is_special_act_company", "is_holding_or_subsidiary_of_public"}


def _thresholds_for(fact):
    return sorted({t["value"] for t in KB.thresholds if t["metric"] == fact})


def domain(fact):
    if fact in BOOL_FACTS:
        return [True, False]
    if fact == "entity_type":
        return ["PRIVATE_LIMITED", "PUBLIC_LIMITED"]
    if fact == "incorporation_date":
        return ["2026-06-15", "2023-04-10", "2018-01-15", None]   # None = not incorporated yet (a real state)
    if fact in ("director_count", "director_count_after_event"):
        return [0, 1, 2, 3, 15, 16]
    vals = {0, 10 ** 12}
    for v in _thresholds_for(fact):
        vals |= {v - 1, v, v + 1}
    return sorted(vals)


def all_facts(o):
    d = KB.deps[o["obligation_id"]]
    return sorted(set(d["facts"]) | {"entity_type"})


def random_profile(o, rng):
    p = {f: rng.choice(domain(f)) for f in all_facts(o)}
    if rng.random() < 0.85:
        p["entity_type"] = "PRIVATE_LIMITED"
    evs = sorted(KB.deps[o["obligation_id"]]["events"])
    p["events"] = [e for e in evs if rng.random() < 0.4]
    return p


def states(trail):
    out = {}
    for t in trail:
        i, _, rest = t.partition(": ")
        out[int(i.split()[1])] = rest.split()[0]
    return out


class _Built:
    def __init__(self, p):
        self.inc = dt.date.fromisoformat(p["incorporation_date"]) if p.get("incorporation_date") else None


def search(o, n=1500, seed=7):
    """Random search over the rule's input domain. Returns {node_index: (profile, result)} for each node that decided."""
    rng = random.Random(seed + hash(o["obligation_id"]) % 1000)
    eng = KB.engine()
    found = {}
    for _ in range(n):
        p = random_profile(o, rng)
        r = eng.evaluate(o, p, AS_OF)
        st = states(r["trail"])
        last = max(st)
        if st[last] in ("TRUE", "ELSE") and last not in found:
            found[last] = (p, r)
    return found


class BranchCoverage(unittest.TestCase):
    def test_every_node_reachable_with_declared_outcome(self):
        unreachable = []
        for o in KB.obligations:
            found = search(o)
            for i, node in enumerate(o["decision_tree"]):
                want = node.get("then", node.get("else"))
                if i not in found:
                    unreachable.append(f"{o['obligation_id']} node {i}")
                    continue
                with self.subTest(rule=o["obligation_id"], node=i):
                    self.assertEqual(found[i][1]["outcome"], want)
        # OB-POST-003's ELSE (not incorporated) is unreachable in the engine: node 2 compares incorporation_date first and
        # stops with "missing fact". Phase 2 reports that case as Conditional (see test_post003_before_incorporation).
        self.assertEqual(unreachable, ["OB-POST-003 node 4"], "decision-tree nodes not reached by the input search")

    def test_post003_before_incorporation(self):
        o = KB.by_id["OB-POST-003"]
        r = KB.engine().evaluate(o, {"entity_type": "PRIVATE_LIMITED", "has_share_capital": True, "events": []}, AS_OF)
        self.assertEqual(r["outcome"], "REVIEW_REQUIRED")
        self.assertEqual(classify(KB, o, r, _Built({}))["status"], "CONDITIONAL")
        # an incorporated company with a missing date would be a data problem, never assumed
        b = _Built({}); b.inc = dt.date(2023, 4, 10)
        self.assertEqual(classify(KB, o, r, b)["status"], "INFORMATION_REQUIRED")

    def test_out_of_scope_for_other_entity_types(self):
        eng = KB.engine()
        scoped = [o for o in KB.obligations if o["decision_tree"][0].get("then") == "OUT_OF_SCOPE"
                  and o["decision_tree"][0].get("if") == {"not": {"fact": "entity_type", "eq": "PRIVATE_LIMITED"}}]
        self.assertGreater(len(scoped), 40)
        for o in scoped:
            r = eng.evaluate(o, {"entity_type": "PUBLIC_LIMITED", "events": []}, AS_OF)
            with self.subTest(rule=o["obligation_id"]):
                self.assertEqual(r["outcome"], "OUT_OF_SCOPE")
                self.assertEqual(classify(KB, o, r, _Built({}))["status"], "PROFESSIONAL_REVIEW_REQUIRED")


class Boundaries(unittest.TestCase):
    OPS = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
           "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b}

    def _threshold_comparisons(self, e, acc):
        if isinstance(e, dict):
            if "fact" in e:
                for op in self.OPS:
                    if isinstance(e.get(op), dict) and "threshold" in e[op]:
                        acc.append((e["fact"], op, e[op]["threshold"]))
            for k in ("all", "any"):
                for x in e.get(k, []):
                    self._threshold_comparisons(x, acc)
            if "not" in e:
                self._threshold_comparisons(e["not"], acc)
        return acc

    def test_threshold_boundaries(self):
        eng, reg = KB.engine(), KB.threshold_registry()
        checked = 0
        for o in KB.obligations:
            for i, node in enumerate(o["decision_tree"]):
                if "if" not in node:
                    continue
                for fact, op, tid in self._threshold_comparisons(node["if"], []):
                    v = reg.resolve(tid, AS_OF)["value"]
                    # A single-comparison probe: evaluate the comparison expression itself at the boundary.
                    for x in (v - 1, v, v + 1):
                        got = eng.eval({"fact": fact, op: {"threshold": tid}}, {fact: x}, AS_OF, [])
                        with self.subTest(rule=o["obligation_id"], threshold=tid, value=x):
                            self.assertEqual(got, self.OPS[op](x, v))
                        checked += 1
        self.assertGreater(checked, 0)

    def test_small_company_boundary(self):
        """s.2(85) limits in force on the assessment date (v4: ₹10 cr paid-up, ₹100 cr turnover), inclusive."""
        eng = KB.engine()
        base = {"entity_type": "PRIVATE_LIMITED", "is_holding_company": False, "is_subsidiary_company": False,
                "is_section8": False, "is_special_act_company": False}
        for puc, to, want in [(100_000_000, 0, True), (100_000_001, 0, False), (0, 1_000_000_000, True),
                              (0, 1_000_000_001, False)]:
            with self.subTest(puc=puc, to=to):
                self.assertEqual(eng.is_small_company({**base, "paid_up_capital": puc, "turnover_prev_fy": to}, AS_OF), want)
        # the limit in force depends on the date: on 2022-01-01 v2 (₹2 cr) applied
        self.assertFalse(eng.is_small_company({**base, "paid_up_capital": 30_000_000, "turnover_prev_fy": 0}, dt.date(2022, 1, 1)))
        self.assertTrue(eng.is_small_company({**base, "paid_up_capital": 30_000_000, "turnover_prev_fy": 0}, AS_OF))

    def test_caro_boundary(self):
        eng = KB.engine()
        base = {"entity_type": "PRIVATE_LIMITED", "is_holding_or_subsidiary_of_public": False,
                "paid_up_plus_reserves": 10_000_000, "max_bank_borrowings_curr_fy": 10_000_000, "total_revenue_curr_fy": 100_000_000}
        self.assertTrue(eng.caro_exempt(base, AS_OF))
        for k in ("paid_up_plus_reserves", "max_bank_borrowings_curr_fy", "total_revenue_curr_fy"):
            with self.subTest(over=k):
                self.assertFalse(eng.caro_exempt({**base, k: base[k] + 1}, AS_OF))
        self.assertFalse(eng.caro_exempt({**base, "is_holding_or_subsidiary_of_public": True}, AS_OF))


class MissingInformation(unittest.TestCase):
    def test_missing_input_never_yields_a_wrong_definite_status(self):
        """For every rule and every input: if the input is removed and Phase 2 still gives a definite status, that status
        must be the same for every possible value of the input. Otherwise it must be Information required."""
        eng = KB.engine()
        checked = 0
        for o in KB.obligations:
            found = search(o, n=600)
            for _, (p, _) in found.items():
                for f in all_facts(o):
                    if f in ("entity_type", "incorporation_date"):   # no incorporation date = not incorporated, not unknown
                        continue
                    q = dict(p)
                    q[f] = None
                    r = eng.evaluate(o, q, AS_OF)
                    st = classify(KB, o, r, _Built(q))["status"]
                    if st in ("INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"):
                        continue
                    for v in domain(f):
                        rv = eng.evaluate(o, {**p, f: v}, AS_OF)
                        with self.subTest(rule=o["obligation_id"], fact=f, value=v):
                            self.assertEqual(classify(KB, o, rv, _Built({**p, f: v}))["status"], st)
                    checked += 1
        self.assertGreater(checked, 50)

    def test_missing_fact_maps_to_information_required(self):
        o = KB.by_id["OB-ANN-013"]
        r = KB.engine().evaluate(o, {"entity_type": "PRIVATE_LIMITED", "events": []}, AS_OF)
        self.assertEqual(r["outcome"], "REVIEW_REQUIRED")
        c = classify(KB, o, r, _Built({}))
        self.assertEqual(c["status"], "INFORMATION_REQUIRED")
        self.assertEqual(c["missing"], ["has_mse_dues_over_45_days"])


class StatusMapping(unittest.TestCase):
    def _r(self, outcome, variant=""):
        return {"outcome": outcome, "variant": variant, "legal_ref": "", "trail": []}

    def test_mapping(self):
        o = KB.by_id["OB-EVT-005"]
        inc = _Built({"incorporation_date": "2023-04-10"})
        self.assertEqual(classify(KB, o, self._r("APPLIES"), inc)["status"], "APPLICABLE")
        self.assertEqual(classify(KB, o, self._r("APPLIES_MODIFIED", "x"), inc)["status"], "APPLICABLE")
        self.assertEqual(classify(KB, o, self._r("NOT_APPLICABLE"), inc)["status"], "NOT_APPLICABLE")
        c = classify(KB, o, self._r("NOT_TRIGGERED"), inc)
        self.assertEqual(c["status"], "CONDITIONAL")
        self.assertIn("new shares are issued", c["reason"])
        self.assertEqual(classify(KB, o, self._r("REVIEW_REQUIRED", "Classify receipt"), inc)["status"], "PROFESSIONAL_REVIEW_REQUIRED")
        self.assertEqual(classify(KB, o, self._r("REVIEW_REQUIRED", "Cannot decide: missing fact 'turnover_prev_fy'"), inc)["status"],
                         "INFORMATION_REQUIRED")
        self.assertEqual(classify(KB, o, self._r("REVIEW_REQUIRED", "Cannot decide: threshold TH-X v1 is not verified"), inc)["status"],
                         "PROFESSIONAL_REVIEW_REQUIRED")
        self.assertEqual(classify(KB, o, self._r("OUT_OF_SCOPE"), inc)["status"], "PROFESSIONAL_REVIEW_REQUIRED")

    def test_pre_incorporation_steps_after_incorporation(self):
        o = KB.by_id["OB-INC-001"]
        r = KB.engine().evaluate(o, {"entity_type": "PRIVATE_LIMITED", "incorporation_date": "2023-04-10", "events": []}, AS_OF)
        self.assertEqual(r["outcome"], "NOT_TRIGGERED")
        self.assertEqual(classify(KB, o, r, _Built({"incorporation_date": "2023-04-10"}))["status"], "NOT_APPLICABLE")
        self.assertEqual(classify(KB, o, r, _Built({}))["status"], "CONDITIONAL")


class UnverifiedThresholds(unittest.TestCase):
    def test_needs_verification_threshold_gives_professional_review(self):
        """No Phase 1 tree currently compares against a Needs-Verification threshold (TH-IFC-*, TH-RES-DIR, TH-STARTUP-CN are
        unreferenced). This proves the safeguard with an in-memory copy where the small-company limit is unverified. The
        legal database itself is not modified."""
        from server.kb import Engine
        ths = copy.deepcopy(KB.thresholds)
        for t in ths:
            if t["threshold_id"] == "TH-SMALL-PUC" and t["version"] == 4:
                t["verification_status"] = "Needs-Verification"
        eng = Engine(KB.obligations, ths)
        o = KB.by_id["OB-ANN-001"]
        p = {"entity_type": "PRIVATE_LIMITED", "is_holding_company": False, "is_subsidiary_company": False, "is_section8": False,
             "is_special_act_company": False, "paid_up_capital": 100_000, "turnover_prev_fy": 0, "events": []}
        r = eng.evaluate(o, p, AS_OF)
        self.assertEqual(r["outcome"], "REVIEW_REQUIRED")
        c = classify(KB, o, r, _Built({}))
        self.assertEqual(c["status"], "PROFESSIONAL_REVIEW_REQUIRED")
        self.assertEqual(c["thresholds_blocked"], ["TH-SMALL-PUC"])

    def test_threshold_not_in_force_gives_professional_review(self):
        o = KB.by_id["OB-GOV-002"]   # TH-CS-PUC in force from 2014-06-09
        r = KB.engine().evaluate(o, {"entity_type": "PRIVATE_LIMITED", "paid_up_capital": 1, "events": []}, dt.date(2014, 5, 1))
        self.assertEqual(classify(KB, o, r, _Built({}))["status"], "PROFESSIONAL_REVIEW_REQUIRED")

    def test_no_referenced_threshold_is_unverified_today(self):
        """Dependency report: the live trees reference only verified thresholds. If this changes, the safeguard above applies."""
        unv = {t["threshold_id"] for t in KB.thresholds if t["verification_status"] == "Needs-Verification"}
        used = set()
        for d in KB.deps.values():
            used |= set(d["thresholds"])
        self.assertEqual(used & unv, set())


if __name__ == "__main__":
    unittest.main()
