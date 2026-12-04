# Phase 1 Validation Report

_Generated 2026-12-04 by `src/build.py`._

## Summary

| Metric | Value |
|---|---|
| Total obligations created | 65 |
| In-scope obligations | 56 |
| Out-of-scope obligations (documented with referral) | 9 |
| Research-verified obligations (statute or 2+ secondary sources) | 56 |
| …of which have no open review flags | 34 |
| Pending legal reviews (no professional sign-off yet) | 65 |
| Approved obligations | 0 |
| Missing statutory references | 0 |
| Unverified thresholds (blocked in engine) | 4 |
| Missing deadline calculations | 0 |
| Unverified current deadline rules (not computed) | 3 |
| Penalties needing quantum verification | 15 |
| Sources whose URL has been click-checked | 0 / 33 |
| Decision-tree & deadline tests | 36 / 36 passed |
| Confidence (High / Medium / Low) | 35 / 20 / 1 |


## QA checklist

| Check | Result | Items |
|---|---|---|
| Every obligation has a traceable legal source | PASS | 0 |
| Every in-scope obligation cites a section or rule | PASS | 0 |
| Cited sections exist in Legal_Sections | PASS | 0 |
| Cited rules exist in Legal_Rules | PASS | 0 |
| Cited forms exist in Legal_Forms | PASS | 0 |
| No superseded / outdated MCA form presented as current | PASS | 0 |
| Cited penalties exist in Penalty_Rules | PASS | 0 |
| Every in-scope obligation has a deadline calculation rule | PASS | 0 |
| Deadline rule ids resolve | PASS | 0 |
| Current deadline rules verified (unverified rules are not computed) | WARN | 3 |
| Every threshold has statute, rule, effective date, class and source | PASS | 0 |
| Thresholds used in decision trees exist | PASS | 0 |
| Thresholds verified (unverified thresholds are blocked in the engine) | WARN | 4 |
| Unverified thresholds are not used by any decision tree | PASS | 0 |
| Every exemption / modified node carries a statutory reason | PASS | 0 |
| No unverified obligation marked Approved | PASS | 0 |
| No obligation marked Approved without professional review | PASS | 0 |
| Out-of-scope areas carry the referral message | PASS | 0 |
| Amendments link to existing sources, targets and obligations | PASS | 0 |
| Versioned rules do not overlap in time | PASS | 0 |
| Decision-tree and deadline test cases pass | PASS | 0 |


## Phase 1 exit position

Every structural QA gate passes: traceability, references, deadline rules, threshold metadata, no outdated forms, out-of-scope documentation, version history and tests. The warnings are open legal-verification items, and they are deliberately blocked in the engine. **No obligation is marked Approved.** Approval needs sign-off by a practising Company Secretary or advocate, and the database enforces this with a trigger. Phase 1 is complete as a research foundation. Professional review of the Pending Legal Reviews sheet is the gate to Phase 2.

## Details

### Current deadline rules verified (unverified rules are not computed) (WARN)

- DL-KYC v2
- DL-KYC-CHG v1
- DL-SH4-DELIVER v1

### Thresholds verified (unverified thresholds are blocked in the engine) (WARN)

- TH-IFC-BORR v1
- TH-IFC-TO v1
- TH-RES-DIR v1
- TH-STARTUP-CN v1

## Test log

```
test_179_3_exemption (test_engine.TestApplicability.test_179_3_exemption) ... ok
test_annual_return_forms (test_engine.TestApplicability.test_annual_return_forms) ... ok
test_board_meetings_small (test_engine.TestApplicability.test_board_meetings_small) ... ok
test_board_meetings_subsidiary (test_engine.TestApplicability.test_board_meetings_subsidiary) ... ok
test_caro (test_engine.TestApplicability.test_caro) ... ok
test_cash_flow_startup_exemption (test_engine.TestApplicability.test_cash_flow_startup_exemption) ... ok
test_company_secretary (test_engine.TestApplicability.test_company_secretary) ... ok
test_csr (test_engine.TestApplicability.test_csr) ... ok
test_demat (test_engine.TestApplicability.test_demat) ... ok
test_inc20a (test_engine.TestApplicability.test_inc20a) ... ok
test_internal_audit (test_engine.TestApplicability.test_internal_audit) ... ok
test_missing_fact_requires_review (test_engine.TestApplicability.test_missing_fact_requires_review) ... ok
test_no_obligation_crashes (test_engine.TestApplicability.test_no_obligation_crashes) ... ok
test_non_private_out_of_scope (test_engine.TestApplicability.test_non_private_out_of_scope) ... ok
test_out_of_scope_routing (test_engine.TestApplicability.test_out_of_scope_routing) ... ok
test_private_placement_event (test_engine.TestApplicability.test_private_placement_event) ... ok
test_resignation_below_minimum (test_engine.TestApplicability.test_resignation_below_minimum) ... ok
test_small_company_fresh (test_engine.TestApplicability.test_small_company_fresh) ... ok
test_subsidiary_never_small (test_engine.TestApplicability.test_subsidiary_never_small) ... ok
test_threshold_boundary_inclusive (test_engine.TestApplicability.test_threshold_boundary_inclusive) ... ok
test_threshold_versioning_mid_company (test_engine.TestApplicability.test_threshold_versioning_mid_company) ... ok
test_unverified_kyc_not_computed (test_engine.TestApplicability.test_unverified_kyc_not_computed) ... ok
test_xbrl (test_engine.TestApplicability.test_xbrl) ... ok
test_agm_15_month_cap (test_engine.TestDeadlines.test_agm_15_month_cap) ... ok
test_agm_and_chain (test_engine.TestDeadlines.test_agm_and_chain) ... ok
test_board_gap (test_engine.TestDeadlines.test_board_gap) ... ok
test_day_offsets_exclude_first_day (test_engine.TestDeadlines.test_day_offsets_exclude_first_day) ... ok
test_first_fy_rule (test_engine.TestDeadlines.test_first_fy_rule) ... ok
test_fixed_annual (test_engine.TestDeadlines.test_fixed_annual) ... ok
test_kyc_versioning (test_engine.TestDeadlines.test_kyc_versioning) ... ok
test_missing_anchor (test_engine.TestDeadlines.test_missing_anchor) ... ok
test_month_offsets_clamp (test_engine.TestDeadlines.test_month_offsets_clamp) ... ok
test_msme (test_engine.TestDeadlines.test_msme) ... ok
test_relaxation_does_not_move_due_date (test_engine.TestDeadlines.test_relaxation_does_not_move_due_date) ... ok
test_rule_not_in_force (test_engine.TestDeadlines.test_rule_not_in_force) ... ok
test_weekend_warning (test_engine.TestDeadlines.test_weekend_warning) ... ok

----------------------------------------------------------------------
Ran 36 tests in 0.006s

OK
```
