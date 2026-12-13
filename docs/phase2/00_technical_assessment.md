# Phase 2 – Technical assessment (before implementation)

Date: 13 December 2026. This note records the state of the project at the start of Phase 2 and the decisions that follow from it.

## What exists

| # | Area | Finding |
|---|---|---|
| 1 | Frontend | A static single-page app in `site/` (`index.html`, `app.js`, `copy.js`, `seed.js`, `kb.json`) in plain JavaScript with no framework. It has founder views, the Advanced (research) workspace and a light/dark theme. |
| 2 | Backend | **None.** The app is served as static files (local `python3 -m http.server`, pm2 on the server, GitHub Pages, the Claude artifact). |
| 3 | Database | `db/schema.sql` is a PostgreSQL schema for the **legal knowledge base only**, seeded by `db/seed.sql`. There are no company, user or assessment tables. PostgreSQL is not installed locally, is not running on the server, and no Python driver is available on either. |
| 4 | Authentication | **None.** The "Advanced workspace" is a checkbox, not a permission. |
| 5 | Company model | Browser-only (localStorage) company objects built by the Phase 1 wizard. They are not shared or persisted server-side. |
| 6 | Legal database | `src/legal_data.py` is the single source of truth: 65 obligations (56 in scope, 9 out of scope), 30 threshold versions, deadline rules, sources and amendments. `src/build.py` exports it and runs the QA checks. |
| 7 | Obligations | 56 in scope across Incorporation (7), Post-Incorporation (10), Annual (13), Governance (9) and Event-based (17), plus 9 out-of-scope referrals. |
| 8 | Applicability rules | `src/engine/applicability.py`: an ordered decision tree per obligation with three-valued logic. Missing facts and unverified thresholds raise `Unknown`. The trees reference **22 facts, 36 events, 3 derived tests and 12 thresholds**. Outcomes: `APPLIES`, `APPLIES_MODIFIED`, `NOT_APPLICABLE`, `NOT_TRIGGERED`, `OUT_OF_SCOPE`, `REVIEW_REQUIRED`. |
| 9 | Sources | 33 sources, each linked from obligations, thresholds and rules. |
| 10 | Tests | `tests/test_engine.py` (36 Python tests). There is also a browser test for sample data and JS/Python parity checks for the browser port of the engines. |
| 11 | Sample data | `site/seed.js` (localStorage, Nexora only). |
| 12 | Settings | Client-side page: Sample Data Management and Appearance. |

## Reuse

* **Engine:** Phase 2 imports the Phase 1 `Engine`, `ThresholdRegistry` and `first_fy_end` unchanged, and reads `legal_data.py` directly, so there is no second obligation database. The backend never re-implements a decision tree.
* **Frontend:** the existing founder views, legal-detail dialog, design system, research workspace, deadline display and Settings page are reused. Phase 2 adds account, onboarding, questionnaire, report and administration views in `site/phase2.js`.
* **Build and QA:** `build.py` and the Phase 1 tests are kept and run as regression tests.

## Decisions

1. **Backend stack:** a Python standard-library HTTP server (`server/`) with SQLite (`sqlite3`, stdlib). This keeps the project's no-dependency stack, because nothing can be installed with pip and there is no PostgreSQL. The Phase 2 DDL (`db/phase2_schema.sql`) uses portable SQL (TEXT UUID keys, ISO-8601 text timestamps, CHECK constraints, foreign keys) so it can move to PostgreSQL later (see `docs/phase2/08_deployment_and_migration.md`).
2. **Legal data is not copied.** Company obligations reference Phase 1 obligation IDs. A key-only table (`kb_obligation_keys`) is synced from `legal_data.py` at start-up so that foreign keys can be enforced. Every assessment records the knowledge-base version hash it used.
3. **The engine is untouched.** Phase 2 maps engine outcomes to the five Phase 2 statuses in a separate, documented layer (`server/assessment.py`). "Not sure" answers about events are handled by evaluating both possibilities, not by treating them as "No".
4. **Static deployments keep working.** When no backend answers `/api/health` (GitHub Pages, the artifact), the site runs exactly as in Phase 1 (local mode). When the backend is present, it runs in account mode, and every applicability decision comes from the server.

## Dependencies on Phase 1 data (reported, not invented)

* **Threshold metadata:** thresholds have values, validity dates and verification status, but no explicit *measurement period* or *basis*. The period is encoded in fact names (`turnover_prev_fy`, `total_revenue_curr_fy`, …). Phase 2 defines a documented, reviewable mapping from company data to each fact (`docs/phase2/05_rule_evaluation_methodology.md`) without changing Phase 1 data.
* **One Person Company:** only 3 of 65 trees mention `is_opc`. OPC is therefore marked **unavailable** in onboarding rather than evaluated with Private Limited rules.
* **Unverified thresholds:** four threshold versions (TH-IFC-TO, TH-IFC-BORR, TH-RES-DIR, TH-STARTUP-CN) are marked Needs-Verification. No current decision tree compares against any of them (the affected rules already return a review outcome of their own). If a tree starts to use one, the engine blocks it and Phase 2 reports *Professional review required*; this path is tested with an in-memory copy of the register.
* **First-year companies:** for companies with no preceding financial year, the Phase 1 test profile `FRESH` uses nil prior-year figures. Phase 2 follows that convention, records it as an explicit assumption on each assessment, and lists it for professional confirmation.
