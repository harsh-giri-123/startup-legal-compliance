# Phase 2 – API

Base path `/api`. JSON in and out. Served by `python3 -m server` (`server/api.py`), which also serves the `site/` files.

## Conventions

* **Authentication:** an HttpOnly, `SameSite=Strict` session cookie `lot_session`, marked `Secure` behind HTTPS. Sessions last 14 days and only their sha256 is stored.
* **CSRF:** every `POST`, `PUT` and `DELETE` needs the header `X-CSRF-Token: <csrf>`. The token comes from login, registration or `GET /api/auth/me`. Bodies must be `application/json`. A cross-origin `Origin` header is refused (403).
* **Access control:** each `/api/companies/{id}/…` route loads the company through one function that checks organisation membership. Another organisation's company, an archived company and an unknown ID all return **404**, so the API does not reveal whether a company exists. Child IDs (directors, shareholders) must belong to the company in the path.
* **Errors:** `{"error": "..."}`, and for validation `422 {"error", "fields": {"field": "message"}}`. Nested fields are named like `directors[0].din`.
* **Rate limits:** login is limited to 10 attempts per 5 minutes per IP, and registration to 5 per hour per IP. An account locks for 15 minutes after 8 failed logins.
* **Server-side evaluation only:** no endpoint accepts an applicability result. A `results` or `summary` sent by a client is ignored (tested).
* **Automatic reassessment:** any change to the profile, directors, shareholders, financials or questionnaire triggers one once a first assessment exists. Write responses include `reassessment: {created, version, changes[]}` or `null`.

## Endpoints

### Public and auth
| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | `{ok, mode: "account", kb_version, engine, obligations}`. The frontend uses it to choose account mode. |
| POST | `/api/auth/register` | `{email, password (≥10), name}` → 201 `{user, csrf}` + cookie |
| POST | `/api/auth/login` | `{email, password}` → `{user, csrf}` + cookie |
| POST | `/api/auth/logout` | Ends the session |
| GET | `/api/auth/me` | `{user|null, csrf}` |
| GET | `/api/meta/onboarding` | Company types (OPC `available: false`), states, industries, designations, shareholder types, financial years, data-status options, the five step-5 questions, categories and statuses |

### Companies
| Method | Path | Description |
|---|---|---|
| GET | `/api/companies` | The caller's active companies, with the latest assessment summary |
| POST | `/api/companies` | Create the company with optional `directors[]`, `shareholders[]` and `financials[]` in one transaction → 201 profile |
| GET | `/api/companies/{id}` | Profile: company, directors, shareholders, financials, ownership summary, latest version |
| PUT | `/api/companies/{id}` | Partial update of company fields |
| DELETE | `/api/companies/{id}` | Archive (soft delete). History is kept. |
| POST | `/api/companies/{id}/directors` | Add a director |
| PUT | `/api/companies/{id}/directors/{did}` | Edit, or record a resignation (`status: resigned`, `cessation_date`) |
| DELETE | `/api/companies/{id}/directors/{did}` | Remove a record entered by mistake (soft delete) |
| POST / PUT / DELETE | `/api/companies/{id}/shareholders[/{sid}]` | Same pattern. Total ownership above 100% is rejected. |
| PUT | `/api/companies/{id}/financials/{fy}` | Upsert one financial year (`2025-26`). `data_status` is required. Future years are rejected. |
| DELETE | `/api/companies/{id}/financials/{fy}` | Remove a year |

### Questionnaire and assessments
| Method | Path | Description |
|---|---|---|
| GET | `/api/companies/{id}/questionnaire` | The visible questions (plain text, why-we-ask, options, the stored answer and `answered_at`) with `answered`, `total`, `percent` and `last_updated`. No fact names are sent. |
| PUT | `/api/companies/{id}/questionnaire` | `{answers: {QUESTION_ID: value}}`. Values: `yes`/`no`/`unknown`, a choice, or a list for multi-select (`["none"]`, `"unknown"`). Partial saves are allowed. |
| POST | `/api/companies/{id}/assessments` | Complete the assessment (the first one, or an update) → `{created, version, summary, changes}` |
| POST | `/api/companies/{id}/assessments/refresh` | Re-run for today's date. A new version is created only if inputs or results changed. |
| GET | `/api/companies/{id}/assessments/current` | The latest completed version with 65 items: plain title, why, status, status label, reason, category, missing information (each with a `provide` hint), legal review status, completion records |
| GET | `/api/companies/{id}/assessments/{version}` | A historical version, unchanged |
| GET | `/api/companies/{id}/assessments/{current|N}/report.html` | Downloadable HTML report with the exact disclaimer and no internal IDs |
| GET | `/api/companies/{id}/history` | Versions (trigger, reason, counts) and every status change |
| GET / PUT | `/api/companies/{id}/compliance` | List, or mark done `{obligation_id, cycle_key, completed_on}` |
| DELETE | `/api/companies/{id}/compliance/{obligation}/{cycle}` | Undo |

### Sample data (scoped to the caller's organisation)
| Method | Path | Description |
|---|---|---|
| GET | `/api/sample-data` | `{loaded[], available[], ids{}}` |
| POST | `/api/sample-data/load` | Adds whichever of Nexora and Alpha are missing (idempotent, all or nothing) and assesses them through the engine |
| POST | `/api/sample-data/remove` | Deletes only `is_sample` companies of the caller's organisation |

### Administration (role `admin`; for anyone else the endpoints return 404; every call is audited)
| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/companies` | All companies with owner and latest counts |
| GET | `/api/admin/companies/{id}[?version=N]` | Assessment with internal IDs and raw outcomes, facts with provenance, versions, responses |
| GET | `/api/admin/companies/{id}/trace/{obligation}[?version=N]` | Node-by-node trace: company input → rule condition → exemption check → final result, thresholds resolved, unknown-event combinations |
| GET | `/api/admin/rule-logs[?obligation=]` | The last 300 rule executions |
| GET | `/api/admin/review-queue` | Information-required and professional-review items across the latest assessments, plus the unverified thresholds |
| POST | `/api/admin/rule-test` | `{obligation_id, facts{}, events[], as_of}` → engine result, Phase 2 status, tree. Nothing is stored. |
| GET | `/api/admin/audit[?company=]` | The last 300 audit entries |

Grant the admin role on the server: `python3 -m server make-admin someone@example.com --db <path>`.
