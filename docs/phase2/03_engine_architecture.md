# Phase 2 – Applicability engine architecture

```
 company profile ─┐
 directors        │   server/facts.py          server/assessment.py                      Phase 1 (unchanged)
 shareholders     ├─► FactBuilder ──facts──►  evaluate_company() ──profile──────────►  src/engine/applicability.py
 financials (FY)  │   (+ provenance,          • one fresh Engine per run                 Engine.evaluate(tree)
 questionnaire ───┘     assumptions,          • unknown events: evaluate every            ThresholdRegistry
                        unknown events)         combination (≤ 8 events)                  (legal_data.py)
                                              • classify(): engine outcome → 5 statuses
                                              • trace per node
                                                    │
                                                    ▼
                         server/assessment.run(): compare with the previous version → new immutable version,
                         company_obligations ×65, applicability_history, rule_execution_log, audit_log
```

## Components

| Module | Responsibility |
|---|---|
| `server/kb.py` | Loads `src/legal_data.py` and the Phase 1 engine **unchanged**. Computes the knowledge-base version hash, walks each tree for its dependencies (facts, events, derived tests, thresholds) and parses the founder text from `site/copy.js`. |
| `server/questionnaire.py` | The question catalogue (A–E). Each question lists exactly which facts and events it feeds. |
| `server/facts.py` | Turns stored company data into the engine's input. Every fact has provenance (source, note, and a hint telling the founder how to provide it). Nothing is guessed. |
| `server/assessment.py` | Evaluates, classifies, builds traces, stores versions and history. |
| `server/store.py` | Access control, validation, and the reassessment hook on every write |
| `server/api.py` | HTTP, sessions, CSRF, rate limits, static files, security headers |
| `server/sample.py` / `server/report.py` | Sample companies / downloadable report |

## Key properties

* **No duplicate legal data.** Obligations, trees, thresholds and deadline rules are read from `legal_data.py` at start-up. The database stores only obligation keys (for foreign keys) and results.
* **The engine is untouched.** Phase 2 never edits a tree, threshold or deadline rule. Status mapping is a separate layer (`classify()`), documented in `05_rule_evaluation_methodology.md`.
* **Thread safety.** The Phase 1 `Engine` keeps per-call state (`_missing`), so a fresh `Engine` is created for every assessment. The KB object is read-only.
* **Reproducibility.** Each version stores the exact engine input (`facts_json`), where every value came from (`provenance_json`), assumptions, `kb_version`, `engine_version` and `as_of_date`.
* **Reassessment** (`run()`):
  1. Build the facts from the current data.
  2. Evaluate all 65 rules.
  3. Compare the inputs and results with the latest completed version.
  4. If nothing changed, write an audit entry and stop: no new version.
  5. Otherwise record the changed inputs, the affected rules (from the dependency map) and the new version, with one history row per status change.
  6. Compliance records are untouched.
* **Performance.** About 3 ms to evaluate all 65 rules for one company (measured locally).
* **Frontend.** In account mode, `site/app.js` takes every obligation's status from the server (`P2.result`/`P2.kind`). It uses its own Phase 1 deadline port only to display dates for items the server marked *Applicable*. In static mode (no backend) the Phase 1 local engine runs as before.
