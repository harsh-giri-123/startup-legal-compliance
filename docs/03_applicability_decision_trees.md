# Deliverable 3 – Applicability Decision Trees

_Generated from `src/legal_data.py` by `src/build.py`. Do not edit by hand._

Each tree is evaluated top-down; the first TRUE node wins. A condition that needs a missing fact, or a threshold that is not verified, returns **REVIEW_REQUIRED**. The engine never guesses. Grammar and engine: `src/engine/applicability.py`. Test cases: `tests/test_engine.py`.

## Derived facts

- **is_small_company** = entity_type is PRIVATE_LIMITED AND NOT (holding OR subsidiary OR s.8 OR special-Act company) AND paid_up_capital ≤ TH-SMALL-PUC(as-of) AND turnover_prev_fy ≤ TH-SMALL-TO(as-of). s.2(85); Rule 2(1)(t).
- **demat_mandatory** = private AND NOT government company AND NOT small. Rule 9B PAS Rules.
- **caro_exempt** = private AND NOT holding/subsidiary of a public company AND paid-up+reserves ≤ ₹1 cr AND bank borrowings ≤ ₹1 cr AND revenue ≤ ₹10 cr. CARO 2020 para 1(2)(v).

## Threshold register (versioned)

| ID | v | Metric | Test | Valid | Statute | Rule | Status |
|---|---|---|---|---|---|---|---|
| TH-SMALL-PUC | 1 | paid_up_capital | <= 5,000,000 INR | 2014-04-01 → 2021-03-31 | s.2(85)(i) | R-DEF-2T | Verified-Statute |
| TH-SMALL-PUC | 2 | paid_up_capital | <= 20,000,000 INR | 2021-04-01 → 2022-09-14 | s.2(85)(i) | R-DEF-2T | Verified-Statute |
| TH-SMALL-PUC | 3 | paid_up_capital | <= 40,000,000 INR | 2022-09-15 → 2025-11-30 | s.2(85)(i) | R-DEF-2T | Verified-Statute |
| TH-SMALL-PUC | 4 | paid_up_capital | <= 100,000,000 INR | 2025-12-01 → current | s.2(85)(i) | R-DEF-2T | Verified-Secondary |
| TH-SMALL-TO | 1 | turnover_prev_fy | <= 20,000,000 INR | 2014-04-01 → 2021-03-31 | s.2(85)(ii) | R-DEF-2T | Verified-Statute |
| TH-SMALL-TO | 2 | turnover_prev_fy | <= 200,000,000 INR | 2021-04-01 → 2022-09-14 | s.2(85)(ii) | R-DEF-2T | Verified-Statute |
| TH-SMALL-TO | 3 | turnover_prev_fy | <= 400,000,000 INR | 2022-09-15 → 2025-11-30 | s.2(85)(ii) | R-DEF-2T | Verified-Statute |
| TH-SMALL-TO | 4 | turnover_prev_fy | <= 1,000,000,000 INR | 2025-12-01 → current | s.2(85)(ii) | R-DEF-2T | Verified-Secondary |
| TH-CS-PUC | 1 | paid_up_capital | >= 100,000,000 INR | 2014-06-09 → current | s.203(1) | R-MPR-8A | Verified-Statute |
| TH-MGT8-PUC | 1 | paid_up_capital | >= 100,000,000 INR | 2014-04-01 → current | s.92(2) | R-MA-11 | Verified-Statute |
| TH-MGT8-TO | 1 | turnover_prev_fy | >= 500,000,000 INR | 2014-04-01 → current | s.92(2) | R-MA-11 | Verified-Statute |
| TH-XBRL-PUC | 1 | paid_up_capital | >= 50,000,000 INR | 2015-06-30 → current | s.137 | R-XBRL-3 | Verified-Statute |
| TH-XBRL-TO | 1 | turnover_prev_fy | >= 1,000,000,000 INR | 2015-06-30 → current | s.137 | R-XBRL-3 | Verified-Statute |
| TH-IA-TO | 1 | turnover_prev_fy | >= 2,000,000,000 INR | 2014-04-01 → current | s.138 | R-ACC-13 | Verified-Statute |
| TH-IA-BORR | 1 | max_bank_borrowings_prev_fy | > 1,000,000,000 INR | 2014-04-01 → current | s.138 | R-ACC-13 | Verified-Statute |
| TH-ROT-PUC | 1 | paid_up_capital | >= 500,000,000 INR | 2014-04-01 → current | s.139(2) | R-AUD-5 | Verified-Statute |
| TH-ROT-PBORR | 1 | public_borrowings | >= 500,000,000 INR | 2014-04-01 → current | s.139(2) | R-AUD-5 | Verified-Statute |
| TH-CSR-NW | 1 | net_worth_prev_fy | >= 5,000,000,000 INR | 2021-01-22 → current | s.135(1) | – | Verified-Statute |
| TH-CSR-TO | 1 | turnover_prev_fy | >= 10,000,000,000 INR | 2021-01-22 → current | s.135(1) | – | Verified-Statute |
| TH-CSR-NP | 1 | net_profit_prev_fy | >= 50,000,000 INR | 2021-01-22 → current | s.135(1) | – | Verified-Statute |
| TH-CARO-PUCRES | 1 | paid_up_plus_reserves | <= 10,000,000 INR | 2021-04-01 → current | s.143(11) | CARO 2020 para 1(2)(v) | Verified-Statute |
| TH-CARO-BORR | 1 | max_bank_borrowings_curr_fy | <= 10,000,000 INR | 2021-04-01 → current | s.143(11) | CARO 2020 para 1(2)(v) | Verified-Statute |
| TH-CARO-REV | 1 | total_revenue_curr_fy | <= 100,000,000 INR | 2021-04-01 → current | s.143(11) | CARO 2020 para 1(2)(v) | Verified-Statute |
| TH-IFC-TO | 1 | turnover_latest_audited | < 500,000,000 INR | 2017-06-13 → current | s.143(3)(i) | G.S.R. 583(E) | Needs-Verification |
| TH-IFC-BORR | 1 | max_borrowings_curr_fy | < 250,000,000 INR | 2017-06-13 → current | s.143(3)(i) | G.S.R. 583(E) | Needs-Verification |
| TH-PVT-MEMBERS | 1 | member_count | <= 200 members | 2014-04-01 → current | s.2(68) | – | Verified-Statute |
| TH-MIN-DIR | 1 | director_count | >= 2 directors | 2014-04-01 → current | s.149(1)(a) | – | Verified-Statute |
| TH-MAX-DIR | 1 | director_count | <= 15 directors | 2014-04-01 → current | s.149(1)(b) | – | Verified-Statute |
| TH-RES-DIR | 1 | days_in_india_fy | >= 182 days | 2018-05-07 → current | s.149(3) | – | Needs-Verification |
| TH-STARTUP-CN | 1 | convertible_note_tranche | >= 2,500,000 INR | 2016-06-29 → current | s.73 | R-DEP-2 (xvii) | Needs-Verification |


## OB-INC-001 – Reserve the company name

_Sections: s.4(2), s.4(4), s.4(5) · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATION_PLANNED
   THEN APPLIES  (s.4(4); Rule 9)
ELSE → NOT_TRIGGERED
```

## OB-INC-002 – Obtain Digital Signature Certificates (DSC)

_Sections: s.7 · Sources: SRC-013, SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATION_PLANNED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-INC-003 – Obtain Director Identification Number (DIN)

_Sections: s.152(3), s.153, s.154, s.159 · Sources: SRC-001, SRC-005 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event INCORPORATION_PLANNED OR event DIRECTOR_APPOINTED)
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-INC-004 – File incorporation application (SPICe+ with e-MOA, e-AOA, AGILE-PRO-S, INC-9)

_Sections: s.3(1)(b), s.7, s.149(1) · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATION_PLANNED
   THEN APPLIES  (s.7)
ELSE → NOT_TRIGGERED
```

## OB-INC-005 – Draft the Memorandum of Association (MOA)

_Sections: s.4, s.13 · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATION_PLANNED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-INC-006 – Draft the Articles of Association (AOA) with private-company restrictions

_Sections: s.2(68), s.5, s.14 · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATION_PLANNED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-INC-007 – Establish and verify the registered office

_Sections: s.12(1), s.12(2) · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event INCORPORATED AND ro_address_in_spice = true)
   THEN APPLIES_MODIFIED  [Verified through SPICe+ – no separate INC-22]
IF event INCORPORATED
   THEN APPLIES  [File INC-22]
ELSE → NOT_TRIGGERED
```

## OB-POST-001 – Hold the first Board meeting

_Sections: s.173(1), s.173(3) · Sources: SRC-001, SRC-029 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-002 – Appoint the first auditor

_Sections: s.139(6) · Sources: SRC-001, SRC-006 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-003 – File declaration for commencement of business (INC-20A)

_Sections: s.10A · Sources: SRC-001, SRC-026 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF NOT has_share_capital = true
   THEN NOT_APPLICABLE  [s.10A applies only to companies having share capital]
IF incorporation_date < "2018-11-02"
   THEN NOT_APPLICABLE  [Incorporated before the Ordinance of 2-11-2018]
IF event INCORPORATED
   THEN APPLIES  (s.10A(1)(a))
ELSE → NOT_TRIGGERED
```

## OB-POST-004 – Issue share certificates to subscribers

_Sections: s.46, s.56(4)(a) · Sources: SRC-001, SRC-007 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event INCORPORATED AND demat mandatory)
   THEN APPLIES_MODIFIED  [Issue in dematerialised form (Rule 9B)]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-005 – Maintain the register of members (MGT-1)

_Sections: s.88(1)(a), s.88(5) · Sources: SRC-001, SRC-003 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-006 – Maintain register of directors and KMP

_Sections: s.170(1) · Sources: SRC-001, SRC-005 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-007 – Maintain register of significant beneficial owners and file BEN-2

_Sections: s.90 · Sources: SRC-001, SRC-011 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event SBO_DECLARATION_RECEIVED OR has_corporate_shareholder = true)
   THEN APPLIES  [Identify SBO (Rule 2A), issue BEN-4, file BEN-2]
IF event INCORPORATED
   THEN APPLIES_MODIFIED  [Maintain BEN-3; collect BEN-1 where individuals hold ≥10% indirectly]
ELSE → NOT_TRIGGERED
```

## OB-POST-008 – Record minutes of Board and general meetings

_Sections: s.118 · Sources: SRC-001, SRC-003, SRC-029 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event MEETING_HELD
   THEN APPLIES
IF event INCORPORATED
   THEN APPLIES  [Applies to every meeting held]
ELSE → NOT_TRIGGERED
```

## OB-POST-009 – Display company name and particulars

_Sections: s.12(3) · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-POST-010 – Hold securities in dematerialised form (Rule 9B)

_Sections: s.29(1A) · Sources: SRC-008, SRC-023 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF is_government_company = true
   THEN NOT_APPLICABLE  [Government companies excluded]
IF is small company
   THEN NOT_APPLICABLE  [Small companies excluded from Rule 9B]
IF NOT is small company
   THEN APPLIES  (Rule 9B(1))
```

## OB-ANN-001 – Hold the required number of Board meetings

_Sections: s.173(1), s.173(5) · Sources: SRC-001, SRC-029 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF is small company
   THEN APPLIES_MODIFIED  [Small company: ≥1 meeting per half calendar year, gap ≥90 days]  (s.173(5))
ELSE → APPLIES  [≥4 meetings a year; gap ≤120 days]
```

## OB-ANN-002 – Hold the Annual General Meeting (AGM)

_Sections: s.96, s.99, s.101 · Sources: SRC-001, SRC-018 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF is_opc = true
   THEN NOT_APPLICABLE  [OPC exempt from AGM (s.96(1))]
IF first_fy_completed = false
   THEN APPLIES_MODIFIED  [First AGM – 9 months from close of first FY; no extension]  (s.96(1) first proviso)
ELSE → APPLIES  [Subsequent AGM – 6 months from FY end]
```

## OB-ANN-003 – Prepare and approve the Board's report

_Sections: s.134(3), s.134(8) · Sources: SRC-001, SRC-004 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF is small company
   THEN APPLIES_MODIFIED  [Abridged Board's report (Rule 8A)]
ELSE → APPLIES  [Full Board's report (Rule 8)]
```

## OB-ANN-004 – Prepare and approve financial statements

_Sections: s.2(40), s.129, s.134(1) · Sources: SRC-001, SRC-019 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (is small company OR is_dpiit_startup = true OR is_opc = true)
   THEN APPLIES_MODIFIED  [Cash-flow statement not required (s.2(40) proviso)]
ELSE → APPLIES  [Full set including cash-flow statement]
```

## OB-ANN-005 – Statutory audit and auditor's report (incl. CARO 2020 applicability)

_Sections: s.143 · Sources: SRC-001, SRC-016, SRC-019 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF caro exempt
   THEN APPLIES_MODIFIED  [Audit required; CARO 2020 not applicable]
ELSE → APPLIES  [Audit + CARO 2020 reporting]
```

## OB-ANN-006 – File financial statements with the ROC (AOC-4)

_Sections: s.137 · Sources: SRC-001, SRC-004, SRC-015, SRC-024 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (paid_up_capital ≥ TH-XBRL-PUC OR turnover_prev_fy ≥ TH-XBRL-TO)
   THEN APPLIES_MODIFIED  [File AOC-4 (XBRL)]
ELSE → APPLIES  [File AOC-4]
```

## OB-ANN-007 – File the annual return (MGT-7 / MGT-7A)

_Sections: s.92 · Sources: SRC-001, SRC-003, SRC-024 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (is small company OR is_opc = true)
   THEN APPLIES_MODIFIED  [File MGT-7A (abridged)]
IF (paid_up_capital ≥ TH-MGT8-PUC OR turnover_prev_fy ≥ TH-MGT8-TO)
   THEN APPLIES_MODIFIED  [File MGT-7 with MGT-8 certificate by practising CS]
ELSE → APPLIES  [File MGT-7]
```

## OB-ANN-008 – Director KYC (DIR-3 KYC-Web)

_Sections: s.– · Sources: SRC-005, SRC-022 · Status: In Scope_

```
IF has_din = true
   THEN REVIEW_REQUIRED  [Triennial KYC – date computed only after cycle verification]
ELSE → NOT_APPLICABLE
```

## OB-ANN-009 – Directors' disclosure of interest (MBP-1)

_Sections: s.184(1) · Sources: SRC-001, SRC-009 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-ANN-010 – Directors' non-disqualification declaration (DIR-8)

_Sections: s.164(2), s.143(3)(g) · Sources: SRC-001, SRC-005 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event DIRECTOR_APPOINTED
   THEN APPLIES
IF event INCORPORATED
   THEN APPLIES_MODIFIED  [Annual collection – good practice]
ELSE → NOT_TRIGGERED
```

## OB-ANN-011 – Appoint the auditor at the first AGM for a 5-year term

_Sections: s.139(1), s.139(2), s.142 · Sources: SRC-001, SRC-006 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (paid_up_capital ≥ TH-ROT-PUC OR public_borrowings ≥ TH-ROT-PBORR)
   THEN APPLIES_MODIFIED  [Auditor rotation limits apply (s.139(2))]
IF (event FIRST_AGM OR event AUDITOR_TERM_ENDING)
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-ANN-012 – Return of deposits and exempted receipts (DPT-3)

_Sections: s.73 · Sources: SRC-010 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF has_outstanding_loans_or_receipts = true
   THEN APPLIES
ELSE → REVIEW_REQUIRED  [Nil return – confirm requirement]
```

## OB-ANN-013 – Half-yearly return of MSME dues (MSME Form I)

_Sections: s.405 · Sources: SRC-017 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF has_mse_dues_over_45_days = true
   THEN APPLIES
ELSE → NOT_APPLICABLE
```

## OB-ANN-014 – Internal audit (when thresholds are crossed)

_Sections: s.138 · Sources: SRC-001, SRC-004 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (turnover_prev_fy ≥ TH-IA-TO OR max_bank_borrowings_prev_fy > TH-IA-BORR)
   THEN APPLIES
ELSE → NOT_APPLICABLE
```

## OB-ANN-015 – CSR applicability check

_Sections: s.135 · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (net_worth_prev_fy ≥ TH-CSR-NW OR turnover_prev_fy ≥ TH-CSR-TO OR net_profit_prev_fy ≥ TH-CSR-NP)
   THEN APPLIES  [CSR applicable – detailed CSR workflow: professional assistance recommended]
ELSE → NOT_APPLICABLE
```

## OB-GOV-001 – Maintain minimum directors and a resident director

_Sections: s.149(1), s.149(3) · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF director_count < 2
   THEN APPLIES  [NON-COMPLIANT: fewer than 2 directors – appoint immediately]
IF has_resident_director = false
   THEN APPLIES  [NON-COMPLIANT: no resident director]
ELSE → APPLIES  [Currently satisfied – monitor]
```

## OB-GOV-002 – Appoint a whole-time company secretary (paid-up ≥ ₹10 cr)

_Sections: s.203(1), s.203(4) · Sources: SRC-001, SRC-014 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF paid_up_capital ≥ TH-CS-PUC
   THEN APPLIES
ELSE → NOT_APPLICABLE
```

## OB-GOV-003 – Comply with Secretarial Standards SS-1 and SS-2

_Sections: s.118(10) · Sources: SRC-029 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-GOV-004 – Maintain register of contracts with related parties (MBP-4)

_Sections: s.189 · Sources: SRC-001, SRC-009 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event RELATED_PARTY_CONTRACT
   THEN APPLIES
IF event INCORPORATED
   THEN APPLIES_MODIFIED  [Maintain register; entries when contracts arise]
ELSE → NOT_TRIGGERED
```

## OB-GOV-005 – Maintain register of loans, guarantees and investments (MBP-2)

_Sections: s.186(9) · Sources: SRC-001, SRC-009 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event LOAN_OR_INVESTMENT_MADE
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-GOV-006 – Keep books of account at the registered office

_Sections: s.128 · Sources: SRC-001, SRC-004 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event INCORPORATED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-GOV-007 – Use accounting software with an audit trail (edit log)

_Sections: s.128 · Sources: SRC-004, SRC-025 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF books_electronic = true
   THEN APPLIES
ELSE → NOT_APPLICABLE
```

## OB-EVT-001 – Appoint a director (incl. additional director) and file DIR-12

_Sections: s.152, s.161, s.170(2) · Sources: SRC-001, SRC-005 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event DIRECTOR_APPOINTED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-002 – Process a director's resignation

_Sections: s.168, s.149(1) · Sources: SRC-001, SRC-005 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event DIRECTOR_RESIGNED AND director_count_after_event < 2)
   THEN APPLIES_MODIFIED  [Resignation leaves fewer than 2 directors – appoint a replacement first (s.149(1))]
IF event DIRECTOR_RESIGNED
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-003 – Change registered office within the same city/town/village

_Sections: s.12(4) · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event RO_CHANGE_SAME_CITY
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-004 – Change registered office to another city within the same ROC jurisdiction

_Sections: s.12(5), s.117 · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event RO_CHANGE_DIFF_CITY_SAME_ROC
   THEN APPLIES
IF (event RO_CHANGE_DIFF_ROC_SAME_STATE OR event RO_CHANGE_OTHER_STATE)
   THEN OUT_OF_SCOPE  [Needs Regional Director / Central Government approval (s.13(4)) – professional assistance recommended]
ELSE → NOT_TRIGGERED
```

## OB-EVT-005 – Issue shares by private placement (s.42 / s.62(1)(c))

_Sections: s.42, s.62(1)(c), s.117 · Sources: SRC-001, SRC-008 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event ALLOTMENT_PRIVATE_PLACEMENT
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-006 – Rights issue to existing shareholders (s.62(1)(a))

_Sections: s.62(1)(a), s.39(4) · Sources: SRC-001, SRC-008, SRC-019 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event ALLOTMENT_RIGHTS
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-007 – Employee stock options (ESOP) – grant and allotment

_Sections: s.62(1)(b), s.39(4) · Sources: SRC-001, SRC-007 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event ESOP_SCHEME_OR_EXERCISE
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-008 – Issue share certificates after allotment

_Sections: s.56(4)(c) · Sources: SRC-001, SRC-007 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF ((event ALLOTMENT_PRIVATE_PLACEMENT OR event ALLOTMENT_RIGHTS OR event ESOP_SCHEME_OR_EXERCISE) AND demat mandatory)
   THEN APPLIES_MODIFIED  [Credit in demat form]
IF (event ALLOTMENT_PRIVATE_PLACEMENT OR event ALLOTMENT_RIGHTS OR event ESOP_SCHEME_OR_EXERCISE)
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-009 – Transfer of shares

_Sections: s.56, s.58 · Sources: SRC-001, SRC-007 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF (event SHARE_TRANSFER AND demat mandatory)
   THEN APPLIES_MODIFIED  [Transfer only in demat form]
IF event SHARE_TRANSFER
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-010 – Increase authorised share capital (SH-7)

_Sections: s.61(1)(a), s.64 · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event AUTHORISED_CAPITAL_INCREASE
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-011 – File special resolutions and specified resolutions (MGT-14)

_Sections: s.117(1), s.117(3) · Sources: SRC-001, SRC-003, SRC-018 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event BOARD_RESOLUTION_179_3
   THEN NOT_APPLICABLE  [Private companies exempt from filing s.179(3) Board resolutions (s.117(3)(g) proviso)]
IF event SPECIAL_RESOLUTION
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-012 – Change of company name

_Sections: s.13(2), s.13(3) · Sources: SRC-001, SRC-002 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event NAME_CHANGE
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-013 – Alter the Articles of Association

_Sections: s.14, s.117 · Sources: SRC-001 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event CONVERSION_PRIVATE_TO_PUBLIC
   THEN OUT_OF_SCOPE  [Conversion to public company – professional assistance recommended]
IF event AOA_ALTERATION
   THEN APPLIES
ELSE → NOT_TRIGGERED
```

## OB-EVT-014 – Fill an auditor casual vacancy

_Sections: s.139(8) · Sources: SRC-001, SRC-006 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event AUDITOR_RESIGNED
   THEN APPLIES  [Board fills within 30 days; members approve within 3 months]
IF event AUDITOR_VACANCY_OTHER
   THEN APPLIES  [Board fills within 30 days]
ELSE → NOT_TRIGGERED
```

## OB-EVT-015 – Auditor resignation statement (ADT-3)

_Sections: s.140(2), s.140(3) · Sources: SRC-001, SRC-006 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event AUDITOR_RESIGNED
   THEN APPLIES
IF event AUDITOR_REMOVAL
   THEN OUT_OF_SCOPE  [Removal before term needs a special resolution and Central Government approval (ADT-2) – professional assistance recommended]
ELSE → NOT_TRIGGERED
```

## OB-EVT-016 – Accepting money other than equity: deposits, director loans, start-up convertible notes

_Sections: s.73, s.2(31) · Sources: SRC-001, SRC-010 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event MONEY_RECEIVED_NON_EQUITY
   THEN REVIEW_REQUIRED  [Classify receipt (deposit vs exempted) – professional review]
ELSE → NOT_TRIGGERED
```

## OB-EVT-017 – Related-party transactions – Board/member approval and disclosure

_Sections: s.188, s.184(2) · Sources: SRC-001, SRC-009, SRC-018 · Status: In Scope_

```
IF NOT entity_type = "PRIVATE_LIMITED"
   THEN OUT_OF_SCOPE  [Only Private Limited Companies are in V1 scope.]
IF event RELATED_PARTY_CONTRACT
   THEN REVIEW_REQUIRED  [Evaluate s.188 approval thresholds – professional review]
ELSE → NOT_TRIGGERED
```

## OB-OOS-001 – Mergers, amalgamations and demergers

_Sections: s.230-240 · Sources: SRC-001 · Status: Out of Scope_

```
IF event MERGER_OR_ACQUISITION
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-002 – Winding up, liquidation and strike-off

_Sections: s.248, s.271 · Sources: SRC-001, SRC-033 · Status: Out of Scope_

```
IF event WINDING_UP_OR_STRIKE_OFF
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-003 – Insolvency proceedings (IBC, 2016)

_Sections: s.– · Sources: SRC-033 · Status: Out of Scope_

```
IF event INSOLVENCY
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-004 – Public issue of securities / conversion to public company

_Sections: s.23-41, s.14 · Sources: SRC-001 · Status: Out of Scope_

```
IF (event PUBLIC_ISSUE OR event CONVERSION_PRIVATE_TO_PUBLIC)
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-005 – Registration and management of charges (CHG-1)

_Sections: s.77 · Sources: SRC-001 · Status: Out of Scope_

```
IF event CHARGE_CREATED
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-006 – Buy-back, reduction of capital and complex restructuring

_Sections: s.66, s.68 · Sources: SRC-001 · Status: Out of Scope_

```
IF (event BUYBACK OR event CAPITAL_REDUCTION)
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-007 – Shifting registered office to another state / another ROC

_Sections: s.13(4) · Sources: SRC-001, SRC-002 · Status: Out of Scope_

```
IF (event RO_CHANGE_OTHER_STATE OR event RO_CHANGE_DIFF_ROC_SAME_STATE)
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-008 – Foreign investment reporting (FEMA / RBI)

_Sections: s.– · Sources: – · Status: Out of Scope_

```
IF event FOREIGN_INVESTMENT
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```

## OB-OOS-009 – Removal of auditor before end of term

_Sections: s.140(1) · Sources: SRC-001 · Status: Out of Scope_

```
IF event AUDITOR_REMOVAL
   THEN OUT_OF_SCOPE  [Outside current product scope – professional legal or Company Secretary assistance recommended.]
ELSE → NOT_TRIGGERED
```
