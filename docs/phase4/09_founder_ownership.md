# Founder Ownership Setup (Shareholders, Stage 1)

Founders can plan who owns what before they know anything about shares. They add founders, pick a template,
adjust the percentages with a live chart and save a **Proposed Founder Ownership**. After incorporation they can
convert it into the company's first shareholding. This module is a plan only. The share ledger, the cap table and
the applicability engine are unchanged and never read it.

Stage 1 excludes fundraising, investors, ESOPs, convertibles and advanced cap-table features.

## 1. What changed

| Area | File | Change |
|---|---|---|
| Schema (v9) | `db/founders_schema.sql`, `server/db.py` | Two new tables. Existing tables are untouched. `SCHEMA_VERSION` 8 → 9. |
| Service | `server/founders.py` (new) | Read, save (draft or proposed), conversion status, preview and conversion. |
| API | `server/api_p4.py` | Four routes (section 4). |
| UI | `site/founders.js` (new), `site/founders.css` (new) | Guided page `#founder-setup[/1-4]`, conversion page `#founder-convert`, overview entry point and plan card. |
| UI hooks | `site/captable.js` | Two lines: the empty-register start panel and the overview delegate to `window.FOUNDERS` when present. The existing start panel is passed through unchanged. |
| Assets | `site/index.html` | Script and stylesheet tags, stamped by `src/build.py`. |
| Tests | `tests/phase4/test_founders.py`, `tests/browser/founders_test.*`, `run_founders_test.sh` | New. `run_all.sh` runs `test_founders`. |
| Test fix | `tests/events/test_migration.py` | Compares the latest migration with `D.SCHEMA_VERSION` instead of a hard-coded 8. |

The following were not modified: `server/shares.py`, `share_reports.py`, the transaction ledger, the cap-table
calculations, permissions, authentication and any other module.

## 2. Data model (schema v9)

**`founder_ownership_plans`** has one row per saved version. Stage 1 keeps one current version per company (the highest
`version_no`). `UNIQUE (company_id, version_no)` lets later versions be added without changing the schema.

| Column | Purpose |
|---|---|
| `id`, `company_id`, `version_no` | Identity. The company is reused, never duplicated. |
| `status` | `draft`, `proposed`, `confirmed` (reserved, not offered in Stage 1) or `converted`. |
| `template_key`, `current_step` | `solo`, `two`, `three`, `four` or `custom`, and the wizard step to resume at. |
| `converted_transaction_id`, `converted_at`, `converted_by`, `conversion_json` | Set only by a conversion. `conversion_json` holds the date, face value, total shares and each founder's shares. |
| `created_by`, `created_at`, `updated_at` | Audit fields. |

**`founder_ownership_allocations`** has one row per founder.

| Column | Purpose |
|---|---|
| `full_name`, `founder_type` | Required. The type is `individual` or `corporate`. |
| `email`, `phone`, `founder_role` | Optional. The role is `ceo`, `cto`, `coo`, `cofounder` or `other`. |
| `ownership_percentage` | 0–100 with at most two decimals. Calculations use integer hundredths, so 33.34 + 33.33 + 33.33 = 100 exactly. |
| `shareholder_id` | An existing `company_shareholders` record of the same company, or the one created at conversion. |
| `position` | The founder's order, which also sets their colour. |

No PAN, Aadhaar or DIN is collected.

## 3. Rules

- **Saving:**
  - A plan needs at least one founder and at most eight (one fixed colour each).
  - Names must be distinct.
  - The total can never exceed 100%, in a draft or a proposal.
  - A **draft** may be under 100%.
  - A **proposal** needs exactly 100%, with every founder above 0%.
- **Editing a proposal:**
  - Stepping through it unchanged keeps it *proposed*.
  - Changing it and leaving without saving makes it a *draft* again, so the overview never shows a split that was not saved as proposed.
- **Removing a founder:** their percentage becomes unallocated. Nobody else's share changes, and the UI says so and offers Undo.
- **Prefill:** a company with shareholders in its profile starts with those people as founders, linked to their records. This avoids duplicate shareholders.
- **Converted proposals:** a converted plan is a record and cannot be edited (the server refuses with 422).

## 4. API (under `/api/companies/{company}`)

| Method and path | Purpose | Permission |
|---|---|---|
| `GET /founder-ownership` | Current plan (or a prefill), templates, roles, company status, conversion availability with reasons | view |
| `PUT /founder-ownership` | Create or update the current plan (`status`: `draft` or `proposed`) | `governance.manage` |
| `POST /founder-ownership/conversion-preview` | Share counts for a date, face value and total. Optional per-founder corrections. Changes nothing. | `governance.manage` |
| `POST /founder-ownership/convert` | Record the initial allotment (needs `confirm: true`) | `governance.manage` |

Companies are loaded through `store.company_for()`, so another organisation's company returns 404. Linked
shareholder ids are looked up only inside the same company. The read-only platform view and viewers can read but not
write.

## 5. Conversion into shareholding

"Convert to Shareholding" is offered only when all of the following hold:

- the plan is proposed;
- the company has an incorporation date;
- no starting shareholding has been recorded;
- the company profile lists no share counts. If it does, "I already have shareholding records" (the existing opening-shareholding path) is the right route.

Otherwise the card lists the reasons in plain words. The steps are:

1. The user enters the allotment date (default: the incorporation date), the face value per share and the total initial shares.
2. The server works out each founder's shares: it rounds down, then hands the leftover shares to the largest remainders. It shows the resulting percentage and nominal value, and warns when rounding moves a percentage or when authorised capital would be exceeded.
3. The user can correct any count. The total must still match.
4. The user ticks an explicit confirmation.
5. In one database transaction, `founders.convert`:
   - reuses linked or same-name shareholder records and creates only the missing ones (category Founder);
   - calls `shares.record(... "initial_allotment" ...)`, the existing ShareTransactionService. Its own validation, authorised-capital check, snapshot, cache refresh, corporate event and re-assessment all apply. The request id `founders-<plan>` makes a repeated submission idempotent;
   - marks the plan *converted* and links SH-00x. The proposed percentages are not changed.

**Lifecycle note.** In the existing ledger an initial allotment takes effect when it is recorded; it has no
approval stage. This module does not change that lifecycle. Nothing is converted automatically: conversion happens
only on the user's explicit, confirmed request, and is refused without `confirm: true`.

## 6. UI

- **Shareholders, empty register.** A card titled "Set up your company's ownership" offers two actions:
  - **Set Up Founder Ownership** opens the guided page.
  - **I Already Have Shareholding Records** shows the existing start panel unchanged, with a way back.
- **Guided page** (`#founder-setup`): four steps with a progress bar (Founders, Ownership template, Adjust ownership, Summary).
  - Founders can be reordered and removed (with Undo).
  - Templates mark the one that "fits your N founders".
  - On the allocation step:
    - each founder has a slider and a percentage box;
    - the total, the unallocated share, the over-100% state and the donut update as the user types;
    - "Distribute remaining X% equally" splits the remainder between the ticked founders.
  - The summary shows the company, the founder directory, the chart, the total and the date created, with **Save Proposed Ownership** and **Go back and edit**.
  - "Save and exit" keeps a draft.
- **Overview card.** Shows:
  - the "Proposed Founder Ownership" label;
  - the donut and legend;
  - the number of founders, the percentage allocated, the last updated date and the setup status;
  - Edit or Continue setup, and Convert to Shareholding (or the reasons it is unavailable).

  After conversion, the card stays below the ledger overview, linked to SH-001.
- **Colours.** The validated 8-slot categorical palette (light and dark steps), assigned in fixed founder order. The same founder has the same colour in the inputs, the chart and the legend. Every chart has a text legend, and each segment has a tooltip.
- **Mobile.** The chart moves above the list, rows stack, and the page does not scroll sideways at 390px (tested).

## 7. Test results (2026-12-16)

| Suite | Result |
|---|---|
| Phase 1 engine, build QA | 36 OK, QA OK |
| Phase 2 / Phase 3 | 58 OK (1 skipped) / 51 OK |
| Phase 4 Python, including `test_founders` (22) | 125 OK |
| Corporate events / Tenancy + Keycloak / Releases | 42 / 60 / 18 OK |
| Browser: account, phase3, phase4, events, orgswitch, releases, auth, tenancy, sample data | all passed |
| Browser: founders (`run_founders_test.sh`, 66 checks) | all passed |
| Migration trial on a copy of the local dev database | new tables only, FK and integrity checks clean, idempotent |

Spec test → test:

| # | Spec test | Python (`test_founders.py`) | Browser |
|---|---|---|---|
| 1–4 | Solo, two, three and four founders | `test_01`–`test_04` | template step |
| 5 | Custom allocation | `test_05_custom_allocation` | allocation step |
| 6 | Equal distribution | `test_06_equal_distribution_totals_exactly` | "remaining 20% split equally" |
| 7 | Removing founders | `test_07_removing_a_founder_leaves_the_rest_unchanged` | remove, Undo, no redistribution |
| 8 | Adding founders after setup | `test_08_adding_founders_after_setup` | add founder |
| 9 | Allocation above 100% | `test_09_allocation_above_100_is_refused` | "Over by 10%", slider stops at 100% |
| 10 | Allocation below 100% | `test_10_allocation_below_100` | unallocated shown, save blocked |
| 11 | Save and reopen drafts | `test_11_save_and_reopen_draft` | Save and exit, Continue setup |
| 12 | Update proposed ownership | `test_12_update_proposed_ownership` | Edit proposal |
| 13 | Company isolation | `test_13_company_level_isolation`, `FounderAPI` (404s) | |
| 14 | Conversion | `test_14_conversion_into_shareholding`, `test_conversion_preconditions`, `test_conversion_refused_when_ledger_already_started` | full conversion to SH-001 |
| 15 | Proposal never changes the cap table | `test_15_proposed_ownership_never_changes_the_cap_table` | cap table empty until conversion |

`tests/browser/phase4_test.js`: one assertion was updated. An empty register now opens on the founder-first entry
point; the old start panel is one click away.
