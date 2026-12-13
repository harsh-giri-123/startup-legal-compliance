# Phase 2 – Questionnaire specification

Source of truth: `server/questionnaire.py`. The tables below are generated from it: the question text, the conditions and the rules each answer feeds. `tests/phase2/test_coverage.py` proves two things. Every fact and event that any Phase 1 decision tree reads is supplied by a question, the company profile or the company's records. And every question feeds at least one rule, so no question is asked without a Phase 1 purpose.

## Principles

* **Plain language.** No section numbers, fact names or form codes in the question text. A "Why we ask" note is attached to every question.
* **Yes / No / Not sure.** "Not sure" is stored as `response_state = 'unknown'` and gives an unknown fact or event. It is **never** treated as "No". Any requirement that depends on it is reported as *Information required*, never *Not applicable* (property-tested for every rule).
* **Unanswered = unknown.** Founders can save part of the questionnaire and come back later. Progress (%), the last-updated date per question and the last save are shown.
* **Conditional questions.** Questions are shown only when they can matter. Examples: event questions only for incorporated companies; "Is that parent or subsidiary a public company?" only if holding or subsidiary is Yes or Not sure; "Is any shareholder a company…?" only while the shareholding is not fully recorded (otherwise the shareholder list answers it). A question hidden because it is irrelevant counts as "the event did not happen". A question that is shown but unanswered counts as unknown.
* **Event window.** Event questions ask about "the current financial year, or planned in the next three months". This window is a Phase 2 product decision recorded for legal review.
* **Updating later.** Answers can be changed at any time. Once an assessment exists, each change triggers an automatic reassessment.
* **Progress questions (category D).** Some questions ("Has the first board meeting been held?") record progress as compliance records. They do not change applicability.

## Sources other than the questionnaire

| Fact or event | Source |
|---|---|
| `entity_type`, `is_opc` | Company type (only Private Limited is evaluated) |
| `incorporation_date`, `first_fy_completed`, `INCORPORATED`, `INCORPORATION_PLANNED` | Incorporation date. Blank means not incorporated yet. The first FY end follows s.2(41). |
| `paid_up_capital`, `has_share_capital` | Paid-up capital on the profile |
| `director_count`, `director_count_after_event`, `has_din`, `has_resident_director` | Active director records |
| `DIRECTOR_APPOINTED`, `DIRECTOR_RESIGNED` | Director records dated in the current FY (as well as the questionnaire) |
| `has_corporate_shareholder` | The shareholder list, when it adds up to 100%; otherwise question A_CORP_SHAREHOLDER |
| `turnover_prev_fy`, `net_worth_prev_fy`, `net_profit_prev_fy`, `max_bank_borrowings_prev_fy`, `public_borrowings` | Financial profile of the **latest completed FY** |
| `paid_up_plus_reserves`, `total_revenue_curr_fy`, `max_bank_borrowings_curr_fy` | Financial profile of the **current FY** |

## Questions

### A. Company structure

| ID | Question | Type | Shown when | Feeds | Rules that read it |
|---|---|---|---|---|---|
| A_HOLDING | Does your company own more than half of another company? | Yes / No / Not sure | Always | fact `is_holding_company` | OB-ANN-001, OB-ANN-003, OB-ANN-004, OB-ANN-007, OB-EVT-008, OB-EVT-009, OB-POST-004, OB-POST-010, via derived tests (small company / demat / CARO) |
| A_SUBSIDIARY | Does another company own more than half of your company? | Yes / No / Not sure | Always | fact `is_subsidiary_company` | OB-ANN-001, OB-ANN-003, OB-ANN-004, OB-ANN-007, OB-EVT-008, OB-EVT-009, OB-POST-004, OB-POST-010, via derived tests (small company / demat / CARO) |
| A_PUBLIC_LINK | Is that parent or subsidiary a public company? | Yes / No / Not sure | Holding or subsidiary = Yes / Not sure | fact `is_holding_or_subsidiary_of_public` | OB-ANN-005, via derived tests (small company / demat / CARO) |
| A_SPECIAL_TYPE | Is your company any of these? | Single choice + Not sure | Always | fact `is_section8`; fact `is_government_company`; fact `is_special_act_company` | OB-ANN-001, OB-ANN-003, OB-ANN-004, OB-ANN-007, OB-EVT-008, OB-EVT-009, OB-POST-004, OB-POST-010, via derived tests (small company / demat / CARO) |
| A_CORP_SHAREHOLDER | Is any shareholder a company, LLP, fund or trust (not a person)? | Yes / No / Not sure | Shareholding not fully recorded | fact `has_corporate_shareholder` | OB-POST-007 |
| A_RO_IN_SPICE | When you incorporated, did you give your office address in the incorporation form (SPICe+)? | Yes / No / Not sure | Company is incorporated | fact `ro_address_in_spice` | OB-INC-007 |
| A_DPIIT | Is your company recognised as a start-up by DPIIT (Startup India)? | Yes / No / Not sure | Always | fact `is_dpiit_startup` | OB-ANN-004 |

### B. Share capital

| ID | Question | Type | Shown when | Feeds | Rules that read it |
|---|---|---|---|---|---|
| B_NEW_SHARES | Has the company issued, or does it plan to issue, new shares in any of these ways? *(window: current FY or next 3 months)* | Multiple choice + None + Not sure | Company is incorporated | event `ALLOTMENT_PRIVATE_PLACEMENT`; event `ALLOTMENT_RIGHTS`; event `ESOP_SCHEME_OR_EXERCISE` | OB-EVT-005, OB-EVT-006, OB-EVT-007, OB-EVT-008 |
| B_TRANSFER | Has any shareholder transferred shares to someone else? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `SHARE_TRANSFER` | OB-EVT-009 |
| B_AUTH_CAPITAL | Has the company increased its authorised capital (the maximum it may issue)? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `AUTHORISED_CAPITAL_INCREASE` | OB-EVT-010 |
| B_REDUCE | Is the company buying back shares or reducing its share capital? *(window: current FY or next 3 months)* | Multiple choice + None + Not sure | Company is incorporated | event `BUYBACK`; event `CAPITAL_REDUCTION` | OB-OOS-006 |
| B_FOREIGN | Has the company received investment from outside India? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `FOREIGN_INVESTMENT` | OB-OOS-008 |

### C. Financial information

| ID | Question | Type | Shown when | Feeds | Rules that read it |
|---|---|---|---|---|---|
| C_OTHER_MONEY | On the last 31 March, did the company owe any money that isn't share capital, such as loans from directors, advances or convertible notes? | Yes / No / Not sure | Company is incorporated | fact `has_outstanding_loans_or_receipts` | OB-ANN-012 |
| C_MSME_DUES | Does the company owe a micro or small supplier money for more than 45 days? | Yes / No / Not sure | Company is incorporated | fact `has_mse_dues_over_45_days` | OB-ANN-013 |
| C_MONEY_RECEIVED | Has the company received, or is it about to receive, a loan, advance or convertible note? *(window: current FY or next 3 months)* | Yes / No / Not sure | Always | event `MONEY_RECEIVED_NON_EQUITY` | OB-EVT-016 |
| C_LOAN_GIVEN | Has the company given a loan or guarantee, or invested in another company? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `LOAN_OR_INVESTMENT_MADE` | OB-GOV-005 |
| C_CHARGE | Has the company taken a secured loan, with a charge over its assets? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `CHARGE_CREATED` | OB-OOS-005 |

### D. Corporate activities

| ID | Question | Type | Shown when | Feeds | Rules that read it |
|---|---|---|---|---|---|
| D_FIRST_BOARD_MEETING | Has the company held its first board meeting? | Yes / No / Not sure | Company is incorporated | progress record OB-POST-001 (once) | — |
| D_FIRST_AUDITOR | Has the board appointed the company's first auditor? | Yes / No / Not sure | Company is incorporated | progress record OB-POST-002 (once) | — |
| D_COMMENCEMENT | Have you filed the declaration that your business has started (form INC-20A)? | Yes / No / Not sure | Incorporated on or after 2 Nov 2018 | progress record OB-POST-003 (once) | — |
| D_FIRST_AGM_HELD | Has the company held its first annual general meeting (AGM)? | Yes / No / Not sure | Company is incorporated | event `FIRST_AGM`; progress record OB-ANN-002 (first) | OB-ANN-011 |
| D_AUDITOR_TERM_ENDING | Does your auditor's current term end at the next AGM? | Yes / No / Not sure | Incorporated and first AGM held | event `AUDITOR_TERM_ENDING` | OB-ANN-011 |
| D_MEETINGS | Has the company held any board or shareholder meetings? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `MEETING_HELD` | OB-POST-008 |
| D_RO_CHANGE | Has the company moved, or is it planning to move, its registered office? *(window: current FY or next 3 months)* | Single choice + Not sure | Company is incorporated | event `RO_CHANGE_SAME_CITY`; event `RO_CHANGE_DIFF_CITY_SAME_ROC`; event `RO_CHANGE_DIFF_ROC_SAME_STATE`; event `RO_CHANGE_OTHER_STATE` | OB-EVT-003, OB-EVT-004, OB-OOS-007 |
| D_DIRECTOR_APPOINTED | Has a new director been appointed, or will one be soon? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `DIRECTOR_APPOINTED` | OB-ANN-010, OB-EVT-001, OB-INC-003 |
| D_DIRECTOR_RESIGNED | Has a director resigned, or is one about to? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `DIRECTOR_RESIGNED` | OB-EVT-002 |
| D_AUDITOR_CHANGE | Has anything changed with your auditor? *(window: current FY or next 3 months)* | Single choice + Not sure | Company is incorporated | event `AUDITOR_RESIGNED`; event `AUDITOR_VACANCY_OTHER`; event `AUDITOR_REMOVAL` | OB-EVT-014, OB-EVT-015, OB-OOS-009 |
| D_RESOLUTIONS | Have shareholders or the board passed any of these resolutions? *(window: current FY or next 3 months)* | Multiple choice + None + Not sure | Company is incorporated | event `SPECIAL_RESOLUTION`; event `BOARD_RESOLUTION_179_3`; event `NAME_CHANGE`; event `AOA_ALTERATION` | OB-EVT-011, OB-EVT-012, OB-EVT-013 |
| D_RELATED_PARTY | Has the company signed a contract with a director, a director's relative or a related company? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `RELATED_PARTY_CONTRACT` | OB-EVT-017, OB-GOV-004 |
| D_SBO | Has anyone given the company a declaration that they control 10% or more of it? *(window: current FY or next 3 months)* | Yes / No / Not sure | Company is incorporated | event `SBO_DECLARATION_RECEIVED` | OB-POST-007 |
| D_MAJOR_EVENTS | Is the company going through any of these? *(window: current FY or next 3 months)* | Multiple choice + None + Not sure | Company is incorporated | event `MERGER_OR_ACQUISITION`; event `WINDING_UP_OR_STRIKE_OFF`; event `INSOLVENCY`; event `PUBLIC_ISSUE`; event `CONVERSION_PRIVATE_TO_PUBLIC` | OB-EVT-013, OB-OOS-001, OB-OOS-002, OB-OOS-003, OB-OOS-004 |

### E. Employment and other information

| ID | Question | Type | Shown when | Feeds | Rules that read it |
|---|---|---|---|---|---|
| E_BOOKS_ELECTRONIC | Does the company keep its accounts in accounting software? | Yes / No / Not sure | Always | fact `books_electronic` | OB-GOV-007 |
