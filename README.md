# Indian Startup Legal Compliance Platform – Phase 1: Legal Foundation

Legal knowledge base for Indian **Private Limited Companies** under the Companies Act, 2013: obligations, versioned thresholds, decision trees, deadline rules, a source register and a PostgreSQL schema. Everything is generated from one data file and validated automatically.

> **Status:** research complete, **0 of 65 items Approved**. Every obligation awaits review by a practising Company Secretary or advocate. This is not legal advice.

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
| – | Explorer site | `site/index.html` + `site/kb.json` |

## Commands (Python 3.10+, standard library only)

```bash
python3 src/build.py                              # validate + regenerate every export
python3 -m unittest discover -s tests -v          # decision-tree & deadline test cases
psql legal_kb -f db/schema.sql -f db/seed.sql     # load into PostgreSQL 14+
```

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
