# Phase 2 – Database schema changes

File: `db/phase2_schema.sql` (schema version 1, recorded in `schema_migrations`). Runtime: SQLite (WAL mode, `foreign_keys=ON`). The DDL uses portable SQL so it can move to PostgreSQL. See `08_deployment_and_migration.md`.

**The Phase 1 legal database is not changed.** `db/schema.sql`, `db/seed.sql` and `src/legal_data.py` are untouched. A regression test fails if they differ from the last commit.

## Conventions

| Item | Choice |
|---|---|
| Keys | `TEXT` UUIDs (32 hex characters) |
| Timestamps | ISO-8601 UTC text |
| Money | Whole rupees, `INTEGER`. Signed only where the value can be negative (reserves, net worth, net profit). |
| Tri-state answers | `'yes' / 'no' / 'unknown'`, or `INTEGER` with `NULL` = not known. Unknown is never stored as "no". |
| Legal references | `legal_obligation_id` points to `kb_obligation_keys(obligation_id)`. The table is synced from `legal_data.py` at start-up and holds only keys, category and product status. |

## Tables

| Table | Purpose | Notable constraints |
|---|---|---|
| `schema_migrations` | Applied schema versions | – |
| `kb_obligation_keys` | Key-only mirror of Phase 1 obligation IDs, used for foreign keys. Never edited by hand. | PK `obligation_id` |
| `users` | Accounts (`founder` or `admin`). Passwords are stored as scrypt hashes. | unique email; `failed_logins`, `locked_until` |
| `organisations`, `organisation_members` | Data-isolation boundary. Every user gets their own organisation at registration. | role `owner`/`member` |
| `sessions` | Server-side sessions. Stores **sha256(token)**, never the token, plus a per-session CSRF token. | `expires_at` (14 days) |
| `companies` | Company profile (Part 2 fields) | `company_type ∈ {PRIVATE_LIMITED, OPC}`; `financial_year_end = '03-31'` (s.2(41)); `company_status ∈ {active, archived}`; `is_sample` + `sample_key` (unique per organisation) |
| `company_directors` | Directors | `status ∈ {active, resigned, removed}`; `is_resident_director` NULL = unknown; `cessation_date` |
| `company_shareholders` | Shareholders | type ∈ {individual, company, llp, fund, trust, other}; 0 ≤ % ≤ 100; soft delete |
| `company_financial_profiles` | One row per company and financial year | unique `(company_id, financial_year)`; `data_status ∈ {no_revenue, actual, estimate, unavailable}` |
| `applicability_assessments` | Versioned assessments. A version is a draft until completed, then immutable. | unique `(company_id, assessment_version)`; at most one draft per company (partial unique index); stores the input snapshot (`facts_json`), provenance, assumptions, summary, changed inputs, affected rules, `kb_version`, `engine_version`, `as_of_date` |
| `applicability_responses` | Questionnaire answers for each version | unique `(assessment_id, question_id)`; `response_state ∈ {answered, unknown}` |
| `company_obligations` | One result per obligation per completed version (65 rows) | status CHECK limited to the 5 Phase 2 statuses; keeps the raw Phase 1 outcome and variant, triggered and excluded conditions, missing information, and the legal and research review status at evaluation time |
| `applicability_history` | Status changes between versions (first assessment: `previous_status` NULL) | `change_reason`, `changed_inputs`, `compliance_note` |
| `rule_execution_log` | Full trace per obligation per version: Company input → rule condition → exemption check → final result | `evaluations`, `duration_us` |
| `compliance_records` | "Marked as done" progress, kept across reassessments | unique `(company_id, legal_obligation_id, cycle_key)`; `source ∈ {user, questionnaire, sample}` |
| `audit_log` | Append-only log of logins, every write, reassessments, sample load/remove and every administrator read | no foreign keys, so it survives deletions |

## Integrity rules enforced in the database

* Foreign keys with `ON DELETE CASCADE` from company children to `companies`. Removing sample data deletes the company tree in one statement.
* `company_obligations.legal_obligation_id` must exist in the Phase 1 key mirror, so an invented obligation ID cannot be stored (tested).
* Status values are limited by `CHECK` constraints (tested).
* Historical versions are never updated. A reassessment inserts a new version, new `company_obligations` rows and `applicability_history` rows.
* Compliance records are never deleted by a reassessment. When a requirement with records stops applying, the history row carries the note "Your compliance records for this requirement are kept."

## Relationship to Part 2 table names

| Spec name | Table |
|---|---|
| Companies | `companies` |
| Directors | `company_directors` |
| Shareholders | `company_shareholders` |
| Financial_Profile | `company_financial_profiles` |
| Assessments | `applicability_assessments` |
| Responses | `applicability_responses` |
| Company_Obligations | `company_obligations` |
| Applicability_History | `applicability_history` |
