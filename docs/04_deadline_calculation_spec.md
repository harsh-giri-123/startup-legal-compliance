# Deliverable 4 – Deadline Calculation Specification

Implementation: `src/engine/deadlines.py` · Data: `Deadline_Rules` (sheet *Deadline Rules*, table `legal.deadline_rules`) · Tests: `tests/test_engine.py::TestDeadlines`

## 1. Separation of logic and display

Each deadline rule stores:

| Field | Meaning |
|---|---|
| `deadline_rule_id`, `version` | Stable id plus version number. A change in law adds a version and never overwrites one. |
| `type` | Calculation method (§3) |
| `anchor` | The trigger the period runs from (incorporation date, AGM date, allotment date, FY end …) |
| `offset` | `{"days": n}`, `{"months": n}` or `{"month": m, "day": d}` for fixed dates |
| `counting`, `roll` | Counting convention (§2) and holiday treatment (§4) |
| `valid_from` / `valid_to` | Period during which this version of the rule is law |
| `display_text` | Wording shown to founders. It is **not** used for computation. |
| `statutory_basis`, `verification_status` | Section/rule, and whether the calculation may be released |

The engine **refuses to compute** a rule whose current version is `Needs-Verification` or `MANUAL_REVIEW`. It returns `REVIEW_REQUIRED` instead.

## 2. Counting rules

| Wording in statute | Rule | Source |
|---|---|---|
| "within N days **of / from** X" | Exclude day X, include the last day. **Due = X + N days.** | General Clauses Act s.9 |
| "within N months" | Calendar months. If the target month has no matching day, use its last day (31 Dec + 2 months = 28/29 Feb). | GCA s.3(35) |
| "not more than N days shall intervene" (Board meetings) | Conservative: next meeting ≤ previous + 120 days | s.173(1). Flagged as a conservative reading. |
| "clear days" (notices) | Exclude both the day of the notice and the day of the meeting | SS-1 / SS-2 (not computed in V1) |

## 3. Calculation types

| Type | Formula | Examples |
|---|---|---|
| `EVENT_OFFSET` | anchor + offset | INC-20A = incorporation + 180 days; PAS-3 (private placement) = allotment + 15 days; DIR-12 = change + 30 days; AOC-4 = AGM + 30 days; MGT-7 = AGM + 60 days |
| `FY_OFFSET` | FY end (or first FY end) + months | AGM = FY end + 6 months, capped at previous AGM + 15 months. First AGM = first FY end + 9 months. Demat = end of the FY in which the company ceased to be small + 18 months. |
| `FIXED_ANNUAL` | Fixed calendar date after the FY end | DPT-3 → 30 June; DIR-3 KYC (pre-2026) → 30 September |
| `HALF_YEARLY` | Fixed date per half-year | MSME Form I → 31 Oct (Apr–Sep), 30 Apr (Oct–Mar). Small-company Board meetings → one per calendar half-year, ≥ 90 days apart. |
| `RECURRING_GAP` | previous occurrence + max gap | Board meetings ≤ 120 days apart; MBP-1 at the first Board meeting of each FY |
| `PRECONDITION` | Must happen before an event; no date | DIN/DIR-8 before appointment; Board approval of FS before audit |
| `CONTINUOUS` | Ongoing duty; no date | Registers, minimum directors, books of account |
| `MANUAL_REVIEW` | Not computed until verified | DIR-3 KYC triennial cycle (2026 regime) |

### First financial year (s.2(41) proviso)
A company incorporated **on or after 1 January** has its first FY end on **31 March of the following year**.
`first_fy_end(2026-01-10) = 2027-03-31` → first AGM due **2027-12-31**. `first_fy_end(2025-12-15) = 2026-03-31` → first AGM due **2026-12-31**.

### Chained deadlines (worked example, FY 2025-26, AGM on the last permissible day)
FY end 2026-03-31 → AGM by **2026-09-30** → AOC-4 by **2026-10-30** → MGT-7/7A by **2026-11-29**.
Relaxation AM-007 (GC 05/2026) is returned alongside: no additional fees until 31-12-2026 (AOC-4) and 31-01-2027 (MGT-7). **The statutory due dates above do not change.**

If no AGM is held, AOC-4 and MGT-7 run from the **last date on which the AGM should have been held** (s.137(1), s.92(4)).

## 4. Holidays and weekends

The MCA21 portal accepts filings every day. Whether GCA s.10 (an act due on a day the office is closed may be done on the next open day) extends e-filing deadlines is unsettled. V1 therefore **never moves a due date**. It returns `warning` when the due date falls on a weekend. Holiday calendars can be added later as a `roll` policy (e.g. `NEXT_WORKING_DAY`) once a professional confirms the position.

## 5. Versioning of statutory deadlines

* Select the version **valid on the trigger date**. Example: `DL-KYC` v1 (annual, 30 Sep) applies to FYs ending up to 30-03-2026. v2 (triennial, 30 June, `MANUAL_REVIEW`) applies from 31-03-2026 (G.S.R. 943(E)).
* Versions may not overlap. The database enforces this with an `EXCLUDE USING gist` constraint, and `build.py` checks it as well.
* Temporary relaxations live in `Legal_Amendments` (`is_temporary = true`, `applies_to_fy`) and are attached to results, never merged into the rule.
* A rule with no version in force on the trigger date returns `NO_VERSION` (e.g. INC-20A for a company incorporated before 02-11-2018).

## 6. Engine outputs

`COMPUTED` (with `due_date`, optional `capped_by`, `warning`, `relaxations`) · `NO_FIXED_DATE` · `NEEDS_INPUT` (anchor missing) · `NO_VERSION` · `REVIEW_REQUIRED` · `UNSUPPORTED`.

## 7. Open verification items affecting deadlines

| Rule | Issue |
|---|---|
| DL-KYC v2 | Anchor of the triennial cycle under substituted Rule 12A |
| DL-KYC-CHG | 30-day window for updating changed contact details (single secondary source) |
| DL-SH4-DELIVER | 60-day delivery window for the transfer instrument after the 2017 amendments |
| DL-RO-30 / DL-INC22 / DL-PAS3-PP | Commencement dates of the 2017-amendment versions (the dates themselves are verified) |
