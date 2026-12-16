# Indian Startup Legal Compliance Platform

Phase 1: Legal Foundation · Phase 2: Company Onboarding & Applicability Engine

Legal knowledge base for Indian **Private Limited Companies** under the Companies Act, 2013: obligations, versioned thresholds, decision trees, deadline rules, a source register and a PostgreSQL schema. Everything is generated from one data file and validated automatically.

> **Status:** research complete, **0 of 65 items Approved**. Every obligation awaits review by a practising Company Secretary or advocate. This is not legal advice.

> **Product philosophy (required reading):** every feature, workflow and UI change must follow [docs/PRODUCT_PHILOSOPHY.md](docs/PRODUCT_PHILOSOPHY.md), the founder-first product principle. AI coding agents: see [AGENTS.md](AGENTS.md).

## Deliverables

| # | Deliverable | Where |
|---|---|---|
| 1 | Legal Scope Document | `docs/01_legal_scope.md` |
| 2 | Legal Obligation Master Database | `data/legal_obligation_master.xlsx`, `data/legal_kb.json`, `data/csv/` |
| 3 | Applicability Decision Trees | `docs/03_applicability_decision_trees.md` (generated), `src/engine/applicability.py` |
| 4 | Deadline Calculation Specification | `docs/04_deadline_calculation_spec.md`, `src/engine/deadlines.py` |
| 5 | Legal Source Register | `docs/05_legal_source_register.md` (generated); sheet *Legal Sources* |
| 6 | Database Schema | `db/schema.sql`, `db/seed.sql` (generated), `docs/06_database_schema.md` |
| – | Validation report | `docs/07_validation_report.md`, `data/validation_report.json` |
| – | Founder dashboard + advanced workspace | `site/` (see below) |

## Phase 2 – Company onboarding and applicability engine

Accounts, multiple companies per user, a 6-step onboarding, an applicability questionnaire, and a server-side rules engine that runs the Phase 1 decision trees **unchanged** for each company. It produces five statuses (Applicable, Not applicable, Conditional, Information required, Professional review required), versioned history, automatic reassessment, a downloadable report, an administration interface and sample data (Nexora, Alpha).

```bash
python3 -m server --db var/legalops.db --port 4180   # site + API at http://127.0.0.1:4180
tests/phase2/run_all.sh                             # Phase 1 regression + Phase 2 suites
tests/browser/run_account_test.sh                   # end-to-end account mode (headless Chromium)
```

| Deliverable | Where |
|---|---|
| Technical assessment | `docs/phase2/00_technical_assessment.md` |
| Schema changes | `db/phase2_schema.sql`, `docs/phase2/01_schema_changes.md` |
| API | `server/api.py`, `docs/phase2/02_api.md` |
| Engine architecture / methodology | `server/facts.py`, `server/assessment.py`, `docs/phase2/03_engine_architecture.md`, `05_rule_evaluation_methodology.md` |
| Questionnaire | `server/questionnaire.py`, `docs/phase2/04_questionnaire_spec.md` |
| Frontend (account mode) | `site/phase2.js` (static deployments keep Phase 1 local mode) |
| Tests and acceptance status | `tests/phase2/`, `tests/browser/`, `docs/phase2/06_test_coverage_report.md` |
| Known limitations / deployment | `docs/phase2/07_known_limitations.md`, `08_deployment_and_migration.md` |

## Phase 3 – Compliance management engine

Turns each company's Phase 2 applicability into compliance tasks:
- deadlines from the Phase 1 deadline engine (unverified rules are blocked, not guessed);
- dashboard, My Compliance, task pages, Compliance Calendar (month, year and list; PDF, CSV and ICS export);
- evidence uploads, Compliance History, in-app notifications (email when SMTP is configured), team roles;
- a background worker that runs without any browser.

Completion is always recorded as *reported by the user*, never as an MCA filing confirmation.

```bash
python3 -m server run-jobs --db var/legalops.db     # reminders and daily re-checks (the server also runs them itself)
tests/browser/run_phase3_test.sh                     # end-to-end Phase 3 (headless Chromium)
```

| Deliverable | Where |
|---|---|
| Implementation plan | `docs/phase3/00_implementation_plan.md` |
| Schema | `db/phase3_schema.sql`, `docs/phase3/01_schema.md` |
| API | `server/api_p3.py`, `docs/phase3/02_api.md` |
| Tasks and deadlines | `server/tasks.py`, `server/deadline_service.py`, `docs/phase3/03_task_and_deadline_engine.md` |
| Notifications and jobs | `server/notify.py`, `server/worker.py`, `docs/phase3/04_notifications_and_jobs.md` |
| Evidence, calendar, roles | `server/evidence.py`, `server/calendar_svc.py`, `server/access.py` |
| Frontend | `site/phase3.js` |
| Tests and acceptance status | `tests/phase3/`, `tests/browser/phase3_test.js`, `docs/phase3/05_test_report.md` |
| Known limitations / deployment | `docs/phase3/06_known_limitations.md`, `07_deployment_and_migration.md` |

## Phase 4 – Corporate governance and document management

Builds on the Phase 2 directors and shareholders and feeds every change back into Phases 2 and 3:
- **Directors:** appointment and resignation workflows (never deleted), DIN/KYC status ("Verified" needs a document).
- **Shareholders:** a transaction ledger (SH-001…) and a dynamic cap table. It covers the initial or opening shareholding, allotments, transfers, manual adjustments (administrators) and reversals. Transactions move through draft → awaiting approval → approved → effective, and approval is not the same as legal effect. You can view ownership on any date, compare two dates, keep snapshots and reconcile them, and download six CSV/PDF reports labelled as not a statutory register. Percentages are always calculated by the server from the ledger, never typed in. See `docs/phase4/08_share_ledger.md`.
- **Meetings and resolutions:** Board meetings, AGMs and EGMs; agenda, attendance, quorum from statutory rules (or "Manual review required"), decisions, resolutions, versioned **DRAFT** minutes, approval and signed copy.
- **Document Repository and one document generation engine:** search, versions and links. All 13 templates run through one engine. Each template is a versioned Word template (`{{placeholders}}`, conditions, repeating sections) with its own data mapping, required fields and rules. Documents are produced as DOCX and PDF, with a data review before generation, a review workflow (submit, request changes, approve, reject, signed, filed) and reproduction from the recorded inputs. Template administration lets template managers write or upload versions, and separate reviewers approve them with their name recorded. Every built-in template is "Under review" until a qualified reviewer approves it, and its output is watermarked. See `docs/phase4/09_document_engine.md`.
- **One corporate event service:** reassessment, a Phase 3 task per record, history and audit.

```bash
tests/browser/run_phase4_test.sh                     # end-to-end Phase 4 (headless Chromium)
```

| Deliverable | Where |
|---|---|
| Technical assessment | `docs/phase4/00_technical_assessment.md` |
| Schema | `db/phase4_schema.sql`, `docs/phase4/01_schema.md` |
| API | `server/api_p4.py`, `docs/phase4/02_api.md` |
| Corporate events | `server/corporate_events.py`, `server/governance_rules.py`, `docs/phase4/03_corporate_events.md` |
| Document generation engine | `server/docgen.py`, `docgen_context.py`, `docgen_lang.py`, `docgen_docx.py`, `doc_templates.py`, `server/template_library/`, `db/docgen_schema.sql`, `docs/phase4/09_document_engine.md` |
| Registers and meetings | `server/directors.py`, `server/shares.py`, `server/meetings.py`, `server/documents.py` |
| Frontend | `site/phase4.js`, `site/captable.js` (share ledger and cap table), `site/docgen.js` (generator and template administration) |
| Tests and acceptance status | `tests/phase4/`, `tests/browser/phase4_test.js`, `docs/phase4/05_test_report.md` |
| Known limitations / deployment | `docs/phase4/06_known_limitations.md`, `07_deployment_and_migration.md` |
| Share ledger and cap table | `server/shares.py`, `server/share_reports.py`, `docs/phase4/08_share_ledger.md` |

## Commands (Python 3.10+, standard library only)

```bash
python3 src/build.py                              # validate + regenerate every export
python3 -m unittest discover -s tests -v          # decision-tree & deadline test cases
psql legal_kb -f db/schema.sql -f db/seed.sql     # load into PostgreSQL 14+
```

## The site (`site/`)

* `index.html` is the app shell and styles. `app.js` is the app. `copy.js` holds the founder-facing plain-language text. `kb.json` is generated by `build.py`.
* **Founder view:** a guided company setup, a dashboard (attention / upcoming / completed), and every obligation explained in two levels: plain language first, legal detail on request.
* **Advanced workspace:** switch it on in the sidebar. It holds the full obligation register, an applicability-rule tester, the deadline calculator, validation, sources and amendments, scope and file downloads.
* `app.js` ports the two engines without changing them. A headless-browser parity run on 2026-12-04 compared 520 applicability evaluations and 1,161 deadline cases against `src/engine/` and found 0 differences.
* Company profiles and "done" marks live only in the browser (localStorage). The founder copy also needs professional review.
* **Sample data** (Settings → Sample Data Management): `seed.js` loads or removes a fictional company, Nexora Technologies Private Limited, with its directors, shareholders, board meetings, resolutions, documents and simulated completions. Every record is tagged `sample: true, seed: "nexora-demo-v1"`. Load and remove are idempotent. Each one stages a copy of the state, checks referential integrity and commits in a single write, so a failure changes nothing. Completions attach to activities computed by the existing engine. No obligations are created and no MCA filing confirmations are generated. The PostgreSQL schema covers only the legal knowledge base; it has no company tables.
* Acceptance test: `tests/browser/run_sample_data_test.sh` (headless Chromium, 39 checks).
* Run locally: `./serve.sh 8080`, then open http://localhost:8080.

## Editing workflow

1. Edit `src/legal_data.py`, the single source of truth.
2. Add or adjust a test in `tests/test_engine.py` for any new tree or deadline.
3. Run `python3 src/build.py`. It exits non-zero if any structural QA check fails.
4. Record a professional review in `legal_review_history`. Only that can move an item to **Approved**.

## Verification vocabulary

* `Verified-Statute`: checked against the statutory wording.
* `Verified-Secondary`: a 2025–26 change confirmed by two or more independent secondary sources. The Gazette text is still to be pulled.
* `Needs-Verification`: blocked in the engine, so no date or threshold is computed from it.
* `legal_review_status`: Pending → Reviewed → Approved. Only a professional reviewer can change it.
