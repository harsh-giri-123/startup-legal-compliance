# Phase 2 – Test coverage report

Run everything with `tests/phase2/run_all.sh` (Python), `tests/browser/run_account_test.sh` (account mode, end to end) and `tests/browser/run_sample_data_test.sh` (Phase 1 local mode).

Results on 13 December 2026: **all passing.**

| Suite | File | Tests / checks | What it validates |
|---|---|---|---|
| Phase 1 engine (regression) | `tests/test_engine.py` | 36 | Decision trees and deadline engine, unchanged |
| Phase 1 build QA (regression) | `src/build.py` | all QA checks | Legal database structure and exports |
| Rule-level unit and property tests | `tests/phase2/test_rules.py` | 13 tests, thousands of sub-checks | See below |
| The 15 Part 11 scenarios plus invariants | `tests/phase2/test_scenarios.py` | 20 | Hand-derived expected statuses |
| Coverage and Phase 1 regression | `tests/phase2/test_coverage.py` | 7 | Every tree fact and event has a source; every question has a legal purpose; no internal names in question text; Phase 1 tests pass; `legal_data.py`, the engine and the Phase 1 schema are unchanged against git; site KB matches |
| API integration (real server thread, temporary DB) | `tests/phase2/test_api.py` | 19 | Auth, CSRF, origin, validation, CRUD, multi-company, isolation, reassessment, history, compliance records, report, sample data, admin, rate limiting, lockout, DB integrity |
| Account mode end to end (headless Chromium, real server) | `tests/browser/account_test.js` | 40 checks | The full founder journey through the real UI |
| Local mode (Phase 1 regression) | `tests/browser/sample_data_test.html` | 39 checks | Static deployments behave exactly as before |

## Rule coverage (every Phase 1 decision tree, 65 rules, 206 nodes)

| Condition type | How it is tested |
|---|---|
| Positive and negative | Random search over each rule's input domain (booleans, threshold values ± 1, dates, events). **Every node is reached and returns its declared outcome**, so each rule's applicable and not-applicable branches are exercised. The one unreachable node (OB-POST-003 `ELSE` before incorporation) is reported and covered by its own test. |
| Exemption | The same search reaches every `NOT_APPLICABLE` / `APPLIES_MODIFIED` exemption branch. Named exemptions are checked by hand in the scenarios: small company (s.2(85)), cash-flow statement (s.2(40)), CARO 2020 para 1(2)(v), DPIIT start-up, subsidiary exclusion. |
| Boundary | Every comparison against a threshold in every tree is checked at value − 1, value and value + 1 against its operator. Small-company limits are tested at the inclusive boundary and across dated versions; CARO limits on each of its three conditions. |
| Missing information | Property: for each rule and each reachable profile, each input is removed in turn. The result must be *Information required*, *Professional review*, or a definite status that is the same for every possible value of the input. Removing an input never yields a wrong *Not applicable*. |
| Out of scope | Every rule guarded by the entity-type check returns *Professional review required* for other entity types. |
| Unverified threshold | Tested with an in-memory copy of the register (the live trees reference no Needs-Verification threshold, which is itself asserted as a dependency report). "No version in force on the date" is tested with live data. |

## Part 11 scenarios

| # | Scenario | Key expectations (derived from the trees and register) |
|---|---|---|
| 1 | Newly incorporated | Pre-incorporation steps Not applicable; post-incorporation steps Applicable; first-AGM variant; nil prior-year assumption recorded |
| 2 | Zero turnover | Internal audit and CSR Not applicable; cash-flow exemption |
| 3 | Two directors | Minimum satisfied; a resignation leaving one director flags non-compliance |
| 4 | Three directors | Minimum and resident-director requirements satisfied; no resident director flagged |
| 5 | Share allotment | PAS-3 and private placement Applicable; demat variant only for non-small companies; Conditional otherwise |
| 6 | Director resignation | Derived from director records even if the questionnaire says "No"; modified variant when fewer than 2 remain |
| 7 | Changed paid-up capital | Whole-time CS at ≥ ₹10 cr; MGT-7A vs MGT-7 + MGT-8 switch at the small-company limit (inclusive) |
| 8 | Increased turnover | Internal audit at ≥ ₹200 cr of **last year's** turnover; this year's turnover does not drive it |
| 9 | Outstanding borrowings | Internal audit at > ₹100 cr bank borrowing (strict); DPT-3 Applicable with outstanding money; CARO exemption lost above ₹1 cr borrowing |
| 10 | Missing financial information | No FY record, or one marked unavailable → Information required with a "provide FY figures" hint, never Not applicable |
| 11 | Statutory exemption | CARO and cash-flow exemptions; subsidiary excluded from small company; DPIIT keeps the cash-flow exemption |
| 12 | Event-triggered requirement | Registered-office move within the city → INC-22 Applicable; other moves Conditional |
| 13 | Not sure | MSME return and share transfer → Information required, naming the question; unanswered behaves the same |
| 14 | Unverified threshold | Small-company-dependent rules → Professional review required, naming the threshold |
| 15 | Professional review | Non-equity money (s.73), related party (s.188), nil DPT-3, DIR-3 KYC |

## Sprint log

| Sprint | Delivered | Checks run at the end |
|---|---|---|
| 1 Foundation | Assessment, schema, migrations, KB bridge, auth and sessions, access-controlled company store | Unit smoke tests, FK check, Phase 1 tests |
| 2 Onboarding | Profile, directors, shareholders, financials, questionnaire (API + UI) | API tests, validation tests |
| 3 Applicability engine | Fact builder, status mapping, unknown-event handling, traces, versioning | Rule, scenario and coverage suites |
| 4 Integration | Report, reassessment, history, admin interface, sample data, docs, deployment | All suites, both browser suites, DB integrity |

Defects found by the tests and fixed during Phase 2:
* Account lockout never triggered, because the failure count was rolled back with the failed request.
* The OB-POST-003 pre-incorporation case.
* Clickjacking headers that blocked same-origin embedding.
* Conditional items being counted as "needs attention".

## Acceptance criteria (Part 14)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Create an account and register a company | Met | e2e: registration → 6-step onboarding → company created |
| 2 | Manage multiple independent companies | Met | `test_create_and_manage_multiple_companies`; company switcher |
| 3 | Company information saved correctly | Met | API CRUD tests; profile page |
| 4 | Directors and shareholders added and updated | Met | API and e2e (add, edit, step down, remove) |
| 5 | Financial information maintained | Met | Per-FY upsert and delete; e2e |
| 6 | Questionnaire collects relevant information | Met | Coverage proofs (every tree input has a source; every question has a purpose) |
| 7 | Phase 1 obligations evaluated by the rules engine | Met | 65 results per version, from the unchanged Phase 1 engine |
| 8 | Statutory exemptions considered | Met | Scenario 11, branch coverage |
| 9 | Unverified thresholds not authoritative | Met | Scenario 14, mapping tests |
| 10 | Missing information identified | Met | Scenario 10/13, missing-information property |
| 11 | Traceable result for each obligation | Met | `rule_execution_log`, admin trace, invariant test |
| 12 | Company-specific report | Met | Assessment screen + downloadable report (exact disclaimer, tested) |
| 13 | Changes trigger reassessment | Met | API and e2e reassessment tests |
| 14 | History preserved | Met | Version 1 unchanged after later versions (tested) |
| 15 | Sample data works | Met | Load (idempotent), engine-evaluated, remove keeps real data |
| 16 | Data isolated between users | Met | 16 cross-user calls return 404 |
| 17 | Phase 1 functionality intact | Met | 36 engine tests, build QA, 39-check local browser test, git-diff check |
| 18 | Automated tests pass | Met | All suites above |

"Met" means the functionality exists and is tested. It does **not** mean the Phase 1 legal content is professionally approved: every obligation is still *Pending* professional review (see `07_known_limitations.md`).
