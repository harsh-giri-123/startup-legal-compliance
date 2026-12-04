# Deliverable 1 – Legal Scope Document

**Product:** Indian Startup Legal Compliance Platform – Version 1
**Phase:** 1 (legal foundation and scope freeze)
**Law as researched on:** 4 December 2026
**Status:** Research complete. Every item is **Pending** professional legal review. Nothing is Approved.

---

## 1. Purpose

V1 turns the Companies Act, 2013 and its Rules into concrete obligations a first-time founder can act on: what must be done, when, by whom, with which MCA form, and what happens if it is missed. Every statement in the knowledge base traces back to a section, rule, notification or circular.

## 2. Supported company types

| Entity | V1 status | Notes |
|---|---|---|
| Private Limited Company (limited by shares), s.2(68) | **Supported** | Primary target. |
| …classified as a **small company**, s.2(85) | Supported, with the modified obligations | Paid-up ≤ ₹10 cr **and** turnover ≤ ₹100 cr, effective 1 Dec 2025 (G.S.R. 880(E)). Holding/subsidiary companies are never small. |
| …recognised as a **DPIIT start-up** | Supported for the Companies-Act concessions modelled | Cash-flow statement exemption, ESOP to promoters, convertible notes. |
| …that is a **subsidiary of a foreign company** | Supported for Companies Act obligations | FEMA/RBI reporting is out of scope. |
| One Person Company | Partly handled (engine recognises `is_opc`) | Not a V1 target segment. Not separately reviewed. |
| Public company, Section 8 company, LLP, Producer company, Government company, Nidhi | **Not supported** | The engine returns `OUT_OF_SCOPE` for non-private entity types. |

## 3. Covered legal areas (56 in-scope obligations)

| Area | Count | Examples |
|---|---|---|
| A. Incorporation | 7 | Name reservation, DSC, DIN, SPICe+, MOA, AOA, registered office |
| B. Post-incorporation | 10 | First Board meeting, first auditor, INC-20A, share certificates, statutory registers, SBO, minutes, Rule 9B demat |
| C. Annual | 13 | Board meetings, AGM, FS, audit/CARO, AOC-4, MGT-7/7A, DIR-3 KYC, DPT-3, MSME-1, internal audit, CSR applicability |
| Governance (continuous) | 9 | MBP-1, DIR-8, minimum and resident directors, whole-time CS, SS-1/SS-2, registers, books of account, audit trail |
| D. Event-based | 17 | Director appointment and resignation, RO change, private placement, rights issue, ESOP, transfer, authorised capital, MGT-14, name change, AOA change, auditor vacancy and resignation, deposits, related parties |

Full list: `data/legal_obligation_master.xlsx` → *Legal Obligations*.

## 4. Excluded legal areas

These are recorded in the knowledge base (`OB-OOS-*`) so they are never silently omitted. When a user's facts or events touch one of them, the engine returns:

> **Outside current product scope – professional legal or Company Secretary assistance recommended.**

| ID | Area | Statutory anchor |
|---|---|---|
| OB-OOS-001 | Mergers, amalgamations, demergers | ss.230–240 |
| OB-OOS-002 | Winding up, liquidation, strike-off | ss.248, 271; IBC |
| OB-OOS-003 | Insolvency proceedings | IBC, 2016 |
| OB-OOS-004 | Public issue / conversion to public company | ss.23–41, 14 |
| OB-OOS-005 | Registration and management of charges | s.77 (CHG-1) |
| OB-OOS-006 | Buy-back, reduction of capital, restructuring | ss.66, 68 |
| OB-OOS-007 | Shifting the RO to another state or ROC | s.13(4) |
| OB-OOS-008 | Foreign investment reporting | FEMA (not the Companies Act) |
| OB-OOS-009 | Removal of auditor before end of term | s.140(1), ADT-2 |

CSR is covered **for applicability only** (OB-ANN-015). Spending and reporting workflows are referred to a professional.

## 5. Assumptions

1. The company's financial year ends on 31 March (s.2(41)). Tribunal-approved different financial years are not modelled.
2. "Turnover" for threshold tests is the turnover of the **immediately preceding financial year**, where the provision says so (s.2(85), s.135, Rule 13 Accounts Rules). The engine requires the user to supply it and never infers it.
3. Time is computed under the General Clauses Act, 1897: the first day is excluded and months are calendar months. Due dates are **not** moved for holidays (see Deliverable 4 §4).
4. A rule is applied in the version **in force on the trigger date**. Threshold tests use the version in force on the evaluation (as-of) date.
5. MCA relaxation circulars (e.g. General Circular 05/2026) waive additional fees. They are shown as relaxations and never replace the statutory due date.
6. State stamp duty, income tax, GST, labour law and FEMA are outside the Companies-Act knowledge base.

## 6. Limitations (read before relying on the data)

* **No professional review has occurred yet.** The research was AI-assisted desk research against statutory wording. Recent changes (2025–26) were confirmed through at least two independent secondary sources (law-firm notes, ICAI, legal news), but **the Gazette texts were not retrieved**. These items are marked `Verified-Secondary`.
* **Official URLs were not click-checked** (`url_checked = false` for all 33 sources). The register records the expected official location.
* **Penalty amounts:** 15 of the 31 penalty rules are marked `Needs-Verification`. Most of these sections were amended by the Companies (Amendment) Acts 2019 and 2020.
* **Interpretation points** are flagged, not resolved. Examples: whether ADT-1 is needed for the first auditor, whether a nil DPT-3 is required, the triennial DIR-3 KYC cycle anchor, Rule 9B for companies that became small after 1 December 2025, and the AND/OR structure of the IFC exemption.
* **Pending legislation:** the Companies / Corporate Laws (Amendment) Bill (CSR thresholds, small-company audit exemption and other changes) is tracked as AM-012 for **monitoring only**. It is not law and is not applied.
* The knowledge base reflects law as found on 4 December 2026. Notifications after that date are not included.

## 7. Distinguishing statute from good practice

Each obligation carries `requirement_type` (Statutory / Good practice) and a separate `good_practice_notes` field. Examples:
* DIR-8 is statutorily required **before appointment or re-appointment**. Collecting it **annually** is good practice (OB-ANN-010).
* A trademark search before name reservation is good practice (OB-INC-001).
* Founder vesting and IP-assignment clauses are commercial practice, not statute (OB-INC-006).

## 8. Scope freeze

The scope above is frozen for V1. Changes need: (a) a new obligation row with sources, (b) a decision tree and test case, (c) a deadline rule, and (d) a clean `python3 src/build.py` validation run.
