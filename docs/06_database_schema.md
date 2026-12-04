# Deliverable 6 – Database Schema (PostgreSQL)

Files: `db/schema.sql` (DDL) and `db/seed.sql` (generated sample/master data).

```bash
createdb legal_kb
psql legal_kb -f db/schema.sql
psql legal_kb -f db/seed.sql
```
Requires PostgreSQL 14+ and the `btree_gist` extension, which ships with PostgreSQL contrib. Everything lives in schema `legal`.
> The DDL and seed were generated and checked for key and reference integrity in Python. They were **not** executed against a live PostgreSQL server in this environment. Run the two commands above once as a smoke test.

## Entity map

```
legal_acts ─┬─< legal_sections
            └─< legal_obligations >─┬─< obligation_sections   (act + section_ref, e.g. 139(6))
legal_sources ─┬─< legal_rules      ├─< obligation_rules      >── legal_rules
               ├─< legal_thresholds ├─< obligation_forms      >── legal_forms
               ├─< penalty_rules    ├─< obligation_sources    >── legal_sources
               └─< legal_amendments ├─< obligation_penalties  >── penalty_rules
                     ├─< amendment_targets (threshold / rule / deadline / penalty ids)
                     └─< amendment_obligations >── legal_obligations
                                    ├─< obligation_deadlines  >── deadline_rules (id, version)
                                    ├─< applicability_conditions
                                    ├─< decision_tree_rules
                                    └─< legal_review_history (append-only)
```

The 12 required logical entities map to tables as follows: Legal_Acts → `legal_acts` · Legal_Sections → `legal_sections` · Legal_Rules → `legal_rules` · Legal_Forms → `legal_forms` · Legal_Obligations → `legal_obligations` · Applicability_Conditions → `applicability_conditions` (+ `legal_thresholds`) · Decision_Tree_Rules → `decision_tree_rules` · Legal_Amendments → `legal_amendments` (+ targets) · Legal_Sources → `legal_sources` · Deadline_Rules → `deadline_rules` · Penalty_Rules → `penalty_rules` · Legal_Review_History → `legal_review_history`.

## Validation constraints

| Constraint | Purpose |
|---|---|
| ID pattern CHECKs (`OB-…`, `SRC-nnn`, `DL-…`, `TH-…`, `PEN-…`, `AM-nnn`) | Stable, human-readable keys |
| `CHECK (NOT (legal_review_status='Approved' AND research_status='Needs-Verification'))` | No unverified requirement can be approved |
| Trigger `obligation_approval_guard` | Approval needs a `legal_review_history` row by a Company Secretary, Advocate or Chartered Accountant |
| Trigger `review_history_append_only` | Review history cannot be edited or deleted |
| `CHECK (product_status='In Scope' OR consequence LIKE 'Outside current product scope%')` | Excluded areas always carry the referral message |
| `EXCLUDE USING gist (id WITH =, daterange(valid_from, valid_to,'[]') WITH &&)` on `deadline_rules` and `legal_thresholds` | Versions of the same rule or threshold can never overlap |
| `CHECK (valid_to IS NULL OR valid_to >= valid_from)` | Sane version windows |
| Threshold columns `section_ref`, `rule_ref`, `source_id`, `company_class`, `verification_status` are NOT NULL | Every threshold carries its legal basis |
| `CHECK (url ~ '^https://')` on sources | Only secure links |
| Offset required unless the rule type is PRECONDITION / CONTINUOUS / RECURRING_GAP / HALF_YEARLY / MANUAL_REVIEW | Calculation completeness |

## Useful queries

```sql
-- Full trace of an obligation to its law
SELECT * FROM legal.v_obligation_traceability WHERE obligation_id = 'OB-ANN-007';

-- Small-company paid-up threshold as it stood on a date
SELECT value, valid_from, source_id FROM legal.threshold_on('TH-SMALL-PUC', DATE '2025-06-01');  -- 4 crore
SELECT value, valid_from, source_id FROM legal.threshold_on('TH-SMALL-PUC', DATE '2026-01-01');  -- 10 crore

-- Everything a 2025 amendment touched
SELECT a.amendment_id, a.title, t.target_ref, ao.obligation_id
  FROM legal.legal_amendments a
  LEFT JOIN legal.amendment_targets t USING (amendment_id)
  LEFT JOIN legal.amendment_obligations ao USING (amendment_id)
 WHERE a.effective >= DATE '2025-01-01';

-- Review queue
SELECT * FROM legal.v_pending_reviews ORDER BY obligation_id;

-- Recording a professional approval (only path to 'Approved')
INSERT INTO legal.legal_review_history VALUES
  ('REV-1001','OB-POST-003',CURRENT_DATE,'<name>','Company Secretary','Pending','Approved','Checked s.10A & Rule 23A', now());
UPDATE legal.legal_obligations SET legal_review_status='Approved' WHERE obligation_id='OB-POST-003';
```

## Sample record (abridged)

```json
{
  "obligation_id": "OB-POST-003",
  "obligation_name": "File declaration for commencement of business (INC-20A)",
  "category": "Post-Incorporation",
  "sections": ["10A"], "rules": ["R-INC-23A"], "mca_forms": ["INC-20A"],
  "deadline_rule_ids": ["DL-INC20A"],          // incorporation_date + 180 days, valid from 2018-11-02
  "penalty_ids": ["PEN-10A"], "source_ids": ["SRC-001", "SRC-026"],
  "research_status": "Verified-Statute", "legal_review_status": "Pending",
  "decision_tree": [
    {"if": {"not": {"fact": "entity_type", "eq": "PRIVATE_LIMITED"}}, "then": "OUT_OF_SCOPE"},
    {"if": {"not": {"fact": "has_share_capital", "eq": true}}, "then": "NOT_APPLICABLE"},
    {"if": {"fact": "incorporation_date", "lt": "2018-11-02"}, "then": "NOT_APPLICABLE"},
    {"if": {"event": "INCORPORATED"}, "then": "APPLIES", "ref": "s.10A(1)(a)"},
    {"else": "NOT_TRIGGERED"}
  ]
}
```
