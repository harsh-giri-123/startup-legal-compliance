"""Decision-tree and deadline test cases.  Run:  python3 -m unittest discover -s tests -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import legal_data as L  # noqa: E402
from engine.applicability import Engine  # noqa: E402
from engine.deadlines import DeadlineEngine, first_fy_end, add_months  # noqa: E402

CR, LAKH = 10_000_000, 100_000

BASE = dict(entity_type="PRIVATE_LIMITED", has_share_capital=True, is_opc=False, is_holding_company=False,
            is_subsidiary_company=False, is_section8=False, is_special_act_company=False, is_government_company=False,
            is_holding_or_subsidiary_of_public=False, is_dpiit_startup=False, ro_address_in_spice=True,
            has_corporate_shareholder=False, books_electronic=True, has_din=True, director_count=2,
            has_resident_director=True, first_fy_completed=True, has_outstanding_loans_or_receipts=False,
            has_mse_dues_over_45_days=False, public_borrowings=0, net_worth_prev_fy=0, net_profit_prev_fy=0,
            max_bank_borrowings_prev_fy=0, max_bank_borrowings_curr_fy=0, events=[])


def profile(**kw):
    p = dict(BASE)
    p.update(kw)
    return p


# Profile 1 – fresh IIT founders' start-up
FRESH = profile(incorporation_date="2026-06-15", paid_up_capital=1 * LAKH, turnover_prev_fy=0,
                paid_up_plus_reserves=1 * LAKH, total_revenue_curr_fy=0, is_dpiit_startup=True, first_fy_completed=False)
# Profile 2 – scaled-up company after Series B
SCALED = profile(incorporation_date="2019-05-01", paid_up_capital=12 * CR, turnover_prev_fy=150 * CR,
                 paid_up_plus_reserves=80 * CR, total_revenue_curr_fy=180 * CR, max_bank_borrowings_prev_fy=40 * CR,
                 max_bank_borrowings_curr_fy=40 * CR)
# Profile 3 – Indian subsidiary of a foreign parent, tiny numbers
SUBSIDIARY = profile(incorporation_date="2024-01-10", paid_up_capital=10 * LAKH, turnover_prev_fy=2 * CR,
                     is_subsidiary_company=True, paid_up_plus_reserves=50 * LAKH, total_revenue_curr_fy=3 * CR,
                     has_corporate_shareholder=True)
# Profile 4 – mid-size company: ₹6 cr paid-up (not small before 1-12-2025, small after)
MID = profile(incorporation_date="2020-04-01", paid_up_capital=6 * CR, turnover_prev_fy=60 * CR,
              paid_up_plus_reserves=9 * CR, total_revenue_curr_fy=70 * CR)


class TestApplicability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E = Engine(L.OBLIGATIONS, L.THRESHOLDS)
        cls.ob = {o["obligation_id"]: o for o in L.OBLIGATIONS}

    def run_ob(self, oid, p, as_of="2026-12-04"):
        return self.E.evaluate(self.ob[oid], p, as_of)

    # --- small company classification & threshold versioning
    def test_small_company_fresh(self):
        self.assertTrue(self.E.is_small_company(FRESH, L_date("2026-12-04")))

    def test_subsidiary_never_small(self):
        self.assertFalse(self.E.is_small_company(SUBSIDIARY, L_date("2026-12-04")))

    def test_threshold_versioning_mid_company(self):
        self.assertFalse(self.E.is_small_company(MID, L_date("2025-06-01")))   # ₹4 cr cap then
        self.assertTrue(self.E.is_small_company(MID, L_date("2026-01-01")))    # ₹10 cr cap after 1-12-2025

    def test_threshold_boundary_inclusive(self):
        p = profile(incorporation_date="2020-01-01", paid_up_capital=10 * CR, turnover_prev_fy=100 * CR)
        self.assertTrue(self.E.is_small_company(p, L_date("2026-12-04")))      # "does not exceed"
        p["paid_up_capital"] += 1
        self.assertFalse(self.E.is_small_company(p, L_date("2026-12-04")))

    # --- board meetings s.173
    def test_board_meetings_small(self):
        r = self.run_ob("OB-ANN-001", FRESH)
        self.assertEqual(r["outcome"], "APPLIES_MODIFIED")
        self.assertIn("half", r["variant"])

    def test_board_meetings_subsidiary(self):
        self.assertEqual(self.run_ob("OB-ANN-001", SUBSIDIARY)["outcome"], "APPLIES")

    # --- annual return form
    def test_annual_return_forms(self):
        self.assertIn("MGT-7A", self.run_ob("OB-ANN-007", FRESH)["variant"])
        self.assertIn("MGT-8", self.run_ob("OB-ANN-007", SCALED)["variant"])
        self.assertEqual(self.run_ob("OB-ANN-007", SUBSIDIARY)["outcome"], "APPLIES")

    # --- INC-20A
    def test_inc20a(self):
        self.assertEqual(self.run_ob("OB-POST-003", FRESH)["outcome"], "APPLIES")
        old = profile(incorporation_date="2017-05-05", paid_up_capital=LAKH, turnover_prev_fy=0)
        self.assertEqual(self.run_ob("OB-POST-003", old)["outcome"], "NOT_APPLICABLE")
        noshare = profile(incorporation_date="2025-05-05", has_share_capital=False, paid_up_capital=0, turnover_prev_fy=0)
        self.assertEqual(self.run_ob("OB-POST-003", noshare)["outcome"], "NOT_APPLICABLE")

    # --- thresholds
    def test_company_secretary(self):
        self.assertEqual(self.run_ob("OB-GOV-002", SCALED)["outcome"], "APPLIES")
        self.assertEqual(self.run_ob("OB-GOV-002", FRESH)["outcome"], "NOT_APPLICABLE")

    def test_xbrl(self):
        self.assertIn("XBRL", self.run_ob("OB-ANN-006", SCALED)["variant"])
        self.assertEqual(self.run_ob("OB-ANN-006", FRESH)["outcome"], "APPLIES")

    def test_internal_audit(self):
        self.assertEqual(self.run_ob("OB-ANN-014", SCALED)["outcome"], "NOT_APPLICABLE")   # 150 cr < 200 cr, 40 cr ≤ 100 cr
        big = dict(SCALED, max_bank_borrowings_prev_fy=101 * CR)
        self.assertEqual(self.run_ob("OB-ANN-014", big)["outcome"], "APPLIES")

    def test_caro(self):
        self.assertIn("not applicable", self.run_ob("OB-ANN-005", FRESH)["variant"])
        self.assertEqual(self.run_ob("OB-ANN-005", SCALED)["outcome"], "APPLIES")

    def test_demat(self):
        self.assertEqual(self.run_ob("OB-POST-010", FRESH)["outcome"], "NOT_APPLICABLE")
        self.assertEqual(self.run_ob("OB-POST-010", SUBSIDIARY)["outcome"], "APPLIES")
        self.assertEqual(self.run_ob("OB-POST-010", MID, "2025-06-01")["outcome"], "APPLIES")
        self.assertEqual(self.run_ob("OB-POST-010", MID, "2026-12-04")["outcome"], "NOT_APPLICABLE")

    def test_cash_flow_startup_exemption(self):
        self.assertEqual(self.run_ob("OB-ANN-004", FRESH)["outcome"], "APPLIES_MODIFIED")
        self.assertEqual(self.run_ob("OB-ANN-004", SCALED)["outcome"], "APPLIES")

    def test_csr(self):
        self.assertEqual(self.run_ob("OB-ANN-015", SCALED)["outcome"], "NOT_APPLICABLE")
        self.assertEqual(self.run_ob("OB-ANN-015", dict(SCALED, net_profit_prev_fy=6 * CR))["outcome"], "APPLIES")

    # --- events
    def test_private_placement_event(self):
        p = dict(FRESH, events=["ALLOTMENT_PRIVATE_PLACEMENT"])
        self.assertEqual(self.run_ob("OB-EVT-005", p)["outcome"], "APPLIES")
        self.assertEqual(self.run_ob("OB-EVT-005", FRESH)["outcome"], "NOT_TRIGGERED")
        self.assertEqual(self.run_ob("OB-EVT-008", p)["outcome"], "APPLIES")
        self.assertEqual(self.run_ob("OB-EVT-008", dict(SUBSIDIARY, events=["ALLOTMENT_PRIVATE_PLACEMENT"]))["outcome"], "APPLIES_MODIFIED")

    def test_resignation_below_minimum(self):
        p = dict(FRESH, events=["DIRECTOR_RESIGNED"], director_count_after_event=1)
        self.assertIn("fewer than 2", self.run_ob("OB-EVT-002", p)["variant"])

    def test_179_3_exemption(self):
        p = dict(FRESH, events=["BOARD_RESOLUTION_179_3"])
        self.assertEqual(self.run_ob("OB-EVT-011", p)["outcome"], "NOT_APPLICABLE")

    def test_out_of_scope_routing(self):
        p = dict(FRESH, events=["RO_CHANGE_OTHER_STATE", "MERGER_OR_ACQUISITION"])
        self.assertEqual(self.run_ob("OB-EVT-004", p)["outcome"], "OUT_OF_SCOPE")
        self.assertEqual(self.run_ob("OB-OOS-001", p)["outcome"], "OUT_OF_SCOPE")
        self.assertIn("Company Secretary", self.run_ob("OB-OOS-001", p)["variant"])

    def test_non_private_out_of_scope(self):
        p = dict(FRESH, entity_type="PUBLIC_LIMITED")
        self.assertEqual(self.run_ob("OB-ANN-001", p)["outcome"], "OUT_OF_SCOPE")

    # --- never guess
    def test_missing_fact_requires_review(self):
        p = dict(FRESH)
        del p["turnover_prev_fy"]
        r = self.run_ob("OB-ANN-001", p)
        self.assertEqual(r["outcome"], "REVIEW_REQUIRED")
        self.assertIn("turnover_prev_fy", r["variant"])

    def test_unverified_kyc_not_computed(self):
        self.assertEqual(self.run_ob("OB-ANN-008", FRESH)["outcome"], "REVIEW_REQUIRED")

    def test_no_obligation_crashes(self):
        for p in (FRESH, SCALED, SUBSIDIARY, MID):
            for r in self.E.evaluate_all(p, "2026-12-04"):
                self.assertIn(r["outcome"], {"APPLIES", "APPLIES_MODIFIED", "NOT_APPLICABLE", "NOT_TRIGGERED", "OUT_OF_SCOPE", "REVIEW_REQUIRED"})


def L_date(s):
    import datetime
    return datetime.date.fromisoformat(s)


class TestDeadlines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = DeadlineEngine(L.DEADLINE_RULES, L.AMENDMENTS)

    def due(self, rid, **anchors):
        return self.D.compute(rid, anchors)

    def test_day_offsets_exclude_first_day(self):
        self.assertEqual(self.due("DL-FIRST-BM", incorporation_date="2026-01-31")["due_date"], "2026-03-02")
        self.assertEqual(self.due("DL-INC20A", incorporation_date="2026-01-31")["due_date"], "2026-07-30")
        self.assertEqual(self.due("DL-PAS3-PP", allotment_date="2026-12-20")["due_date"], "2027-01-04")

    def test_month_offsets_clamp(self):
        self.assertEqual(add_months(L_date("2026-12-31"), 2).isoformat(), "2027-02-28")
        self.assertEqual(self.due("DL-CERT-INC", incorporation_date="2027-12-31")["due_date"], "2028-02-29")

    def test_first_fy_rule(self):
        self.assertEqual(first_fy_end("2026-01-10").isoformat(), "2027-03-31")   # on/after 1 Jan → next year
        self.assertEqual(first_fy_end("2025-12-15").isoformat(), "2026-03-31")
        self.assertEqual(self.due("DL-AGM-FIRST", incorporation_date="2026-01-10")["due_date"], "2027-12-31")
        self.assertEqual(self.due("DL-AGM-FIRST", incorporation_date="2025-12-15")["due_date"], "2026-12-31")

    def test_agm_and_chain(self):
        agm = self.due("DL-AGM", fy_end="2026-03-31")["due_date"]
        self.assertEqual(agm, "2026-09-30")
        self.assertEqual(self.due("DL-AOC4", agm_date=agm)["due_date"], "2026-10-30")
        self.assertEqual(self.due("DL-MGT7", agm_date=agm)["due_date"], "2026-11-29")

    def test_agm_15_month_cap(self):
        r = self.due("DL-AGM", fy_end="2026-03-31", previous_agm_date="2025-06-15")
        self.assertEqual(r["due_date"], "2026-09-15")
        self.assertIn("15 months", r["capped_by"])

    def test_relaxation_does_not_move_due_date(self):
        r = self.due("DL-AOC4", agm_date="2026-09-30", fy_label="2025-26")
        self.assertEqual(r["due_date"], "2026-10-30")
        self.assertEqual(r["relaxations"][0]["amendment_id"], "AM-007")
        self.assertEqual(self.due("DL-AOC4", agm_date="2027-09-30", fy_label="2026-27")["relaxations"], [])

    def test_fixed_annual(self):
        self.assertEqual(self.due("DL-DPT3", fy_end="2026-03-31")["due_date"], "2026-06-30")

    def test_kyc_versioning(self):
        old = self.due("DL-KYC", fy_end="2025-03-31")
        self.assertEqual((old["version"], old["due_date"]), (1, "2025-09-30"))
        new = self.due("DL-KYC", fy_end="2026-03-31")
        self.assertEqual((new["version"], new["status"]), (2, "REVIEW_REQUIRED"))

    def test_msme(self):
        self.assertEqual(self.due("DL-MSME1", half_year_end="2026-09-30")["due_date"], "2026-10-31")
        self.assertEqual(self.due("DL-MSME1", half_year_end="2027-03-31")["due_date"], "2027-04-30")

    def test_missing_anchor(self):
        self.assertEqual(self.due("DL-AOC4")["status"], "NEEDS_INPUT")

    def test_rule_not_in_force(self):
        self.assertEqual(self.due("DL-INC20A", incorporation_date="2017-01-01")["status"], "NO_VERSION")

    def test_board_gap(self):
        self.assertEqual(self.due("DL-BM-GAP", previous_board_meeting_date="2026-06-01")["due_date"], "2026-09-29")

    def test_weekend_warning(self):
        r = self.due("DL-AOC4", agm_date="2026-09-29")  # +30 → 2026-10-29 Thu
        self.assertNotIn("warning", r)
        r = self.due("DL-AOC4", agm_date="2026-10-01")  # +30 → 2026-10-31 Sat
        self.assertIn("warning", r)


if __name__ == "__main__":
    unittest.main()
