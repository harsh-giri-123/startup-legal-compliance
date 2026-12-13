"""The 15 Part 11 scenarios. Each expectation is derived by hand from the Phase 1 decision tree and threshold register
(docs/03_applicability_decision_trees.md, src/legal_data.py), not from the engine's own output."""
from __future__ import annotations

import copy
import unittest

from helpers import AS_OF, KB, answers, assess, company, director, fin, full_fin, holder, standard

CR = 10_000_000   # ₹1 crore
LAKH = 100_000


def st(res, oid):
    return res[oid]["status"]


class Scenarios(unittest.TestCase):
    # 1 -------------------------------------------------------------------------------------------------
    def test_01_newly_incorporated(self):
        c = company(incorporation_date="2026-06-15", paid_up_share_capital=LAKH, authorised_share_capital=LAKH)
        ans = answers(D_FIRST_AGM_HELD="no", D_COMMENCEMENT="no")
        res, built, _ = assess(c, [director("A", "2026-06-15"), director("B", "2026-06-15", din="99000002")],
                               [holder("A", 50), holder("B", 50)], [fin("2026-27", "no_revenue", paid_up_capital=LAKH)], ans)
        self.assertTrue(built.no_preceding_fy)
        self.assertIn("no-preceding-fy", [a["id"] for a in built.assumptions])
        for oid in ("OB-INC-001", "OB-INC-002", "OB-INC-004", "OB-INC-005", "OB-INC-006"):
            self.assertEqual(st(res, oid), "NOT_APPLICABLE", oid)          # pre-incorporation steps: stage passed
        for oid in ("OB-POST-001", "OB-POST-002", "OB-POST-003", "OB-POST-005", "OB-POST-006"):
            self.assertEqual(st(res, oid), "APPLICABLE", oid)
        self.assertEqual(res["OB-ANN-002"]["variant"], "First AGM – 9 months from close of first FY; no extension")
        self.assertFalse(built.facts["first_fy_completed"])               # first FY ends 31 Mar 2027 (s.2(41))

    # 2 -------------------------------------------------------------------------------------------------
    def test_02_zero_turnover(self):
        res, built, _ = standard()
        self.assertEqual(built.facts["turnover_prev_fy"], 0)
        self.assertEqual(st(res, "OB-ANN-014"), "NOT_APPLICABLE")       # internal audit: below ₹200 cr / ₹100 cr borrowing
        self.assertEqual(st(res, "OB-ANN-015"), "NOT_APPLICABLE")       # CSR limits not met
        self.assertEqual(res["OB-ANN-004"]["variant"], "Cash-flow statement not required (s.2(40) proviso)")   # small company

    # 3 -------------------------------------------------------------------------------------------------
    def test_03_two_directors(self):
        res, built, _ = standard()
        self.assertEqual(built.facts["director_count"], 2)
        self.assertEqual(res["OB-GOV-001"]["variant"], "Currently satisfied – monitor")
        # one director leaves a 2-director board -> s.149 minimum breached
        res2, _, _ = standard(dirs=[director("A"), director("B", status="resigned", ceased="2026-10-01", din="99000002")],
                              ans={"D_DIRECTOR_RESIGNED": "yes"})
        self.assertTrue(res2["OB-GOV-001"]["variant"].startswith("NON-COMPLIANT: fewer than 2 directors"))

    # 4 -------------------------------------------------------------------------------------------------
    def test_04_three_directors(self):
        dirs = [director("A"), director("B", din="99000002"), director("C", din="99000003", resident=0)]
        res, built, _ = standard(dirs=dirs)
        self.assertEqual(built.facts["director_count"], 3)
        self.assertTrue(built.facts["has_resident_director"])
        self.assertEqual(res["OB-GOV-001"]["variant"], "Currently satisfied – monitor")

    def test_04b_no_resident_director(self):
        res, _, _ = standard(dirs=[director("A", resident=0), director("B", resident=0, din="99000002")])
        self.assertEqual(res["OB-GOV-001"]["variant"], "NON-COMPLIANT: no resident director")

    # 5 -------------------------------------------------------------------------------------------------
    def test_05_additional_share_allotment(self):
        res, _, _ = standard(ans={"B_NEW_SHARES": ["ALLOTMENT_PRIVATE_PLACEMENT"]})
        self.assertEqual(st(res, "OB-EVT-005"), "APPLICABLE")
        self.assertEqual(st(res, "OB-EVT-008"), "APPLICABLE")
        self.assertEqual(res["OB-EVT-008"]["raw_outcome"], "APPLIES")      # small company: demat not mandatory (Rule 9B)
        res2, _, _ = standard()
        self.assertEqual(st(res2, "OB-EVT-005"), "CONDITIONAL")
        # a company that is not small must issue in demat form
        res3, _, _ = standard(company={"paid_up_share_capital": 11 * CR, "authorised_share_capital": 20 * CR},
                              ans={"B_NEW_SHARES": ["ALLOTMENT_PRIVATE_PLACEMENT"]})
        self.assertEqual(res3["OB-EVT-008"]["variant"], "Credit in demat form")

    # 6 -------------------------------------------------------------------------------------------------
    def test_06_director_resignation(self):
        dirs = [director("A"), director("B", din="99000002"), director("C", status="resigned", ceased="2026-09-30", din="99000003")]
        res, built, _ = standard(dirs=dirs)          # questionnaire says no, but the director records show a resignation
        self.assertIn("DIRECTOR_RESIGNED", built.events)
        self.assertEqual(st(res, "OB-EVT-002"), "APPLICABLE")
        self.assertEqual(res["OB-EVT-002"]["raw_outcome"], "APPLIES")       # 2 remain
        res2, _, _ = standard(dirs=[director("A"), director("B", status="resigned", ceased="2026-09-30", din="99000002")])
        self.assertEqual(res2["OB-EVT-002"]["raw_outcome"], "APPLIES_MODIFIED")   # leaves fewer than 2

    # 7 -------------------------------------------------------------------------------------------------
    def test_07_changed_paid_up_capital(self):
        small, _, _ = standard()
        self.assertEqual(st(small, "OB-GOV-002"), "NOT_APPLICABLE")
        self.assertEqual(small["OB-ANN-007"]["variant"], "File MGT-7A (abridged)")
        big, _, _ = standard(company={"paid_up_share_capital": 10 * CR, "authorised_share_capital": 10 * CR})
        self.assertEqual(st(big, "OB-GOV-002"), "APPLICABLE")                # whole-time CS at ≥ ₹10 cr
        self.assertEqual(big["OB-ANN-007"]["variant"], "File MGT-7A (abridged)")   # ₹10 cr is still small (≤ limit)
        bigger, _, _ = standard(company={"paid_up_share_capital": 10 * CR + 1, "authorised_share_capital": 11 * CR})
        self.assertEqual(bigger["OB-ANN-007"]["variant"], "File MGT-7 with MGT-8 certificate by practising CS")
        self.assertEqual(bigger["OB-ANN-001"]["raw_outcome"], "APPLIES")     # no longer small: 4 meetings a year

    # 8 -------------------------------------------------------------------------------------------------
    def test_08_increased_turnover(self):
        below, _, _ = standard(fins=[full_fin("2025-26", turnover=200 * CR - 1), full_fin("2026-27")])
        self.assertEqual(st(below, "OB-ANN-014"), "NOT_APPLICABLE")
        at, _, _ = standard(fins=[full_fin("2025-26", turnover=200 * CR), full_fin("2026-27")])
        self.assertEqual(st(at, "OB-ANN-014"), "APPLICABLE")                 # ≥ ₹200 cr: internal auditor
        self.assertEqual(at["OB-ANN-004"]["raw_outcome"], "APPLIES")         # not small: cash-flow statement required
        # the period matters: this year's turnover does not drive prior-year tests
        cur, _, _ = standard(fins=[full_fin("2025-26"), full_fin("2026-27", turnover=300 * CR)])
        self.assertEqual(st(cur, "OB-ANN-014"), "NOT_APPLICABLE")

    # 9 -------------------------------------------------------------------------------------------------
    def test_09_outstanding_borrowings(self):
        res, _, _ = standard(fins=[full_fin("2025-26", max_bank_borrowings=100 * CR + 1, bank_borrowings=50 * CR), full_fin("2026-27")])
        self.assertEqual(st(res, "OB-ANN-014"), "APPLICABLE")                # > ₹100 cr bank borrowing
        res2, _, _ = standard(fins=[full_fin("2025-26", max_bank_borrowings=100 * CR), full_fin("2026-27")])
        self.assertEqual(st(res2, "OB-ANN-014"), "NOT_APPLICABLE")           # strictly greater than
        res3, _, _ = standard(ans={"C_OTHER_MONEY": "yes"})
        self.assertEqual(st(res3, "OB-ANN-012"), "APPLICABLE")               # DPT-3 return
        # CARO: bank borrowing this year above ₹1 cr removes the exemption
        res4, _, _ = standard(fins=[full_fin("2025-26"), full_fin("2026-27", max_bank_borrowings=CR + 1)])
        self.assertEqual(res4["OB-ANN-005"]["raw_outcome"], "APPLIES")

    # 10 ------------------------------------------------------------------------------------------------
    def test_10_missing_financial_information(self):
        res, built, _ = standard(fins=[full_fin("2026-27")])                 # no FY 2025-26 figures at all
        self.assertIsNone(built.facts["turnover_prev_fy"])
        for oid in ("OB-ANN-014", "OB-ANN-015", "OB-ANN-001", "OB-ANN-004"):
            self.assertEqual(st(res, oid), "INFORMATION_REQUIRED", oid)
            self.assertNotEqual(st(res, oid), "NOT_APPLICABLE")
        prov = [m["provide"] for m in res["OB-ANN-014"]["missing_information"]]
        self.assertIn({"kind": "financials", "fy": "2025-26", "field": "turnover", "label": "Turnover"}, prov)
        res2, _, _ = standard(fins=[fin("2025-26", "unavailable"), full_fin("2026-27")])
        self.assertEqual(st(res2, "OB-ANN-014"), "INFORMATION_REQUIRED")

    # 11 ------------------------------------------------------------------------------------------------
    def test_11_statutory_exemption(self):
        res, _, _ = standard()
        self.assertEqual(res["OB-ANN-005"]["variant"], "Audit required; CARO 2020 not applicable")   # CARO para 1(2)(v)
        self.assertEqual(res["OB-ANN-004"]["raw_outcome"], "APPLIES_MODIFIED")                       # s.2(40) proviso
        # a subsidiary is never a small company (s.2(85) exclusion)
        sub, _, _ = standard(ans={"A_SUBSIDIARY": "yes", "A_PUBLIC_LINK": "no"})
        self.assertEqual(sub["OB-ANN-004"]["raw_outcome"], "APPLIES")
        # but a DPIIT start-up keeps the cash-flow exemption
        sub2, _, _ = standard(ans={"A_SUBSIDIARY": "yes", "A_PUBLIC_LINK": "no", "A_DPIIT": "yes"})
        self.assertEqual(sub2["OB-ANN-004"]["raw_outcome"], "APPLIES_MODIFIED")

    # 12 ------------------------------------------------------------------------------------------------
    def test_12_event_triggered(self):
        none_, _, _ = standard()
        self.assertEqual(st(none_, "OB-EVT-003"), "CONDITIONAL")
        moved, _, _ = standard(ans={"D_RO_CHANGE": "RO_CHANGE_SAME_CITY"})
        self.assertEqual(st(moved, "OB-EVT-003"), "APPLICABLE")
        self.assertEqual(st(moved, "OB-EVT-004"), "CONDITIONAL")

    # 13 ------------------------------------------------------------------------------------------------
    def test_13_not_sure(self):
        res, built, _ = standard(ans={"C_MSME_DUES": "unknown", "B_TRANSFER": "unknown"})
        self.assertIsNone(built.facts["has_mse_dues_over_45_days"])
        self.assertEqual(st(res, "OB-ANN-013"), "INFORMATION_REQUIRED")      # never "Not applicable"
        self.assertEqual(st(res, "OB-EVT-009"), "INFORMATION_REQUIRED")
        self.assertIn("Possible results", res["OB-EVT-009"]["reason"])
        self.assertEqual(res["OB-EVT-009"]["missing_information"][0]["provide"], {"kind": "question", "id": "B_TRANSFER"})
        no, _, _ = standard(ans={"C_MSME_DUES": "no"})
        self.assertEqual(st(no, "OB-ANN-013"), "NOT_APPLICABLE")
        # an unanswered question behaves the same as Not sure
        ans = answers()
        del ans["C_MSME_DUES"]
        res2, _, _ = assess(company(), [director("A"), director("B")], [holder("A", 50), holder("B", 50)],
                            [full_fin("2025-26"), full_fin("2026-27")], ans)
        self.assertEqual(st(res2, "OB-ANN-013"), "INFORMATION_REQUIRED")

    # 14 ------------------------------------------------------------------------------------------------
    def test_14_unverified_threshold(self):
        """In-memory copy only: marks the small-company paid-up limit in force on the date as Needs-Verification."""
        saved = KB.thresholds
        try:
            KB.thresholds = copy.deepcopy(saved)
            for t in KB.thresholds:
                if t["threshold_id"] == "TH-SMALL-PUC" and t["version"] == 4:
                    t["verification_status"] = "Needs-Verification"
            res, _, _ = standard()
        finally:
            KB.thresholds = saved
        for oid in ("OB-ANN-001", "OB-ANN-003", "OB-ANN-004", "OB-ANN-007", "OB-POST-004"):
            self.assertEqual(st(res, oid), "PROFESSIONAL_REVIEW_REQUIRED", oid)
        self.assertIn("TH-SMALL-PUC", res["OB-ANN-001"]["thresholds_blocked"])

    # 15 ------------------------------------------------------------------------------------------------
    def test_15_professional_review(self):
        res, _, _ = standard(ans={"C_MONEY_RECEIVED": "yes", "D_RELATED_PARTY": "yes"})
        self.assertEqual(st(res, "OB-EVT-016"), "PROFESSIONAL_REVIEW_REQUIRED")
        self.assertEqual(st(res, "OB-EVT-017"), "PROFESSIONAL_REVIEW_REQUIRED")
        self.assertEqual(st(res, "OB-ANN-012"), "PROFESSIONAL_REVIEW_REQUIRED")   # nil DPT-3: confirm requirement
        self.assertEqual(st(res, "OB-ANN-008"), "PROFESSIONAL_REVIEW_REQUIRED")   # DIR-3 KYC cycle unverified


class Invariants(unittest.TestCase):
    def test_every_obligation_gets_one_traceable_result(self):
        res, _, summary = standard(trace=True)
        self.assertEqual(len(res), len(KB.obligations))
        self.assertEqual(summary["total"], len(KB.obligations))
        for oid, r in res.items():
            self.assertIn(r["status"], ("APPLICABLE", "NOT_APPLICABLE", "CONDITIONAL", "INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"))
            self.assertTrue(r["reason"])
            self.assertTrue(r["trace"]["nodes"])
            self.assertTrue(r["trace"]["engine_trail"])

    def test_not_incorporated_company(self):
        c = company(incorporation_date=None)
        res, built, _ = assess(c, [], [], [], answers())
        self.assertIn("INCORPORATION_PLANNED", built.events)
        self.assertEqual(st(res, "OB-INC-001"), "APPLICABLE")
        self.assertEqual(st(res, "OB-POST-003"), "CONDITIONAL")
        self.assertEqual(st(res, "OB-POST-001"), "CONDITIONAL")

    def test_opc_rejected(self):
        with self.assertRaises(ValueError):
            assess(company(company_type="OPC"), [], [], [], answers())

    def test_as_of_is_today_default_independent(self):
        self.assertEqual(AS_OF.isoformat(), "2026-12-13")


if __name__ == "__main__":
    unittest.main()
