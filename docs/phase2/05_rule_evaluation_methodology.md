# Phase 2 – Rule evaluation methodology

Phase 2 runs the Phase 1 decision trees unchanged. This document defines (a) how company data becomes engine input, and (b) how engine outcomes become the five Phase 2 statuses. Both layers live in `server/facts.py` and `server/assessment.py`. Neither adds a threshold or a legal condition.

## 1. From company data to engine facts

1. **Nothing is guessed.** An unanswered question, a "Not sure" answer, a missing figure or a year marked *Financial information unavailable* each leave the fact as `None`. The engine then cannot decide, and Phase 2 reports *Information required*, naming what is missing and where to provide it.
2. **Measurement period.** Phase 1 thresholds carry no period field. The period is in the fact name, and Phase 2 reads exactly that period:
   * `*_prev_fy`: the latest **completed** financial year before the assessment date (e.g. on 13 Dec 2026, FY 2025-26).
   * `*_curr_fy`, `paid_up_plus_reserves`: the financial year **containing** the assessment date.
   * `paid_up_capital`: the paid-up capital on the profile today, used for the "as on date" tests.
   * `public_borrowings`: bank borrowings + deposits at the end of the last completed FY.
3. **First financial year.** When no financial year has closed yet (assessment date ≤ the s.2(41) first FY end), there is no preceding year. Prior-year figures are taken as nil, following the Phase 1 test profile `FRESH`. This is stored as an explicit assumption on the assessment, shown to the founder and marked *pending professional review*.
4. **"No revenue yet"** means turnover (and other income, if blank) is 0 for that year. Other blank figures stay unknown.
5. **Classification facts** (holding, subsidiary, section 8, special Act, government, link to a public company) come only from the questionnaire. If holding and subsidiary are both "No", the link to a public company is "No" by definition.
6. **Events.** An event is present if the founder says it happened in the current FY or is planned within three months, or if the company's records show it (a director appointed after incorporation or resigned in the current FY). It is absent if the answer is "No", or if the question was not shown because it cannot apply. It is unknown if the answer is "Not sure" or missing.

## 2. Unknown events

The engine treats an event as a plain yes or no. For each rule, Phase 2 evaluates **every combination** of that rule's unknown events (at most 2⁸):

* If every combination gives the same status, that status is reported (the unknown answer does not matter for that rule).
* Otherwise the rule is *Information required*: "The answer depends on something you marked 'Not sure' or haven't answered yet: … Possible results: …". The trace lists every combination.

## 3. Engine outcome → Phase 2 status

| Phase 1 engine outcome | Phase 2 status | Reason shown |
|---|---|---|
| `APPLIES` | **Applicable** | The variant text, or "The legal conditions for this requirement are met." |
| `APPLIES_MODIFIED` (exemption or relaxation) | **Applicable** | The variant, e.g. "Cash-flow statement not required (s.2(40) proviso)" |
| `NOT_APPLICABLE` | **Not applicable** | The variant, or "A legal condition or exemption means this does not apply." |
| `NOT_TRIGGERED`, company incorporated and the only trigger is `INCORPORATION_PLANNED` | **Not applicable** | "This step comes before incorporation. Your company is already incorporated." |
| `NOT_TRIGGERED` (other) | **Conditional** | "Applies when …" (plain event names) |
| `REVIEW_REQUIRED` because a fact is missing | **Information required** | The missing items, in plain words |
| `REVIEW_REQUIRED` because a threshold version is unverified (`Needs-Verification`) or none is in force on the date | **Professional review required** | "This depends on a legal limit our legal team is still verifying…" |
| `REVIEW_REQUIRED` returned by the tree itself (e.g. nil DPT-3, s.188 thresholds, DIR-3 KYC cycle) | **Professional review required** | The tree's own variant |
| `OUT_OF_SCOPE` | **Professional review required** | The tree's referral text |
| `REVIEW_REQUIRED` with only `incorporation_date` missing, for a company that is not incorporated | **Conditional** | "Applies once the company is incorporated." |

The last row exists because OB-POST-003 compares the incorporation date before checking `INCORPORATED`, so its own `ELSE → NOT_TRIGGERED` branch cannot be reached for a company that is not incorporated yet. A missing date for an incorporated company is still *Information required*. Both cases are tested.

## 4. Safeguards (tested)

* Removing any input never turns a result into a definite status that would differ for the real value (property test over every rule and input).
* Thresholds are compared at value − 1, value and value + 1 for every threshold comparison in every tree. The small-company and CARO limits are also tested across their dated versions.
* Every decision-tree node is reached by some input and returns its declared outcome. The one exception is the OB-POST-003 node described above.
* An unverified threshold returns *Professional review required* and names the threshold.

## 5. Traceability

Each result stores the raw engine outcome and variant, the legal reference, the conditions that triggered or excluded it, the missing information, and the Phase 1 legal-review and research status at evaluation time. Each rule execution stores a node-by-node trace in this shape:

`Company input (value, source) → Rule condition (rendered expression, result TRUE/FALSE/UNKNOWN) → Exemption check (nodes whose outcome is NOT_APPLICABLE/OUT_OF_SCOPE) → Final result`

Administrators can view these traces per company and per version (Administration → Company assessments → Inspect → Trace).
