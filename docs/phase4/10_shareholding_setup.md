# Guided shareholding setup

This adds a founder-friendly way into the share ledger described in [08_share_ledger.md](08_share_ledger.md).
It adds no second register, no second transaction table and no second ownership calculation.
A setup is recorded as one ordinary ledger transaction through `shares.record()`:

- an `initial_allotment` for a newly incorporated company;
- an `opening_balance` for a company that already has shareholders.

Proposed structures are stored separately and never touch the ledger.

## 1. What changed

| Area | Change |
|---|---|
| Backend | New `server/share_setup.py`: the allocation calculator, the wizard context, the commit through `shares.record()`, proposed structures, Excel cap table reading and a dry-run transaction preview. |
| Schema | **v9**: a new `share_plans` table (`db/shareplan_schema.sql`). Additive; `D.migrate` creates it on startup. Nothing else changes. |
| Cap table API | Each `cap_table` row gains `nominal` (shares × face value of their class). Additive. |
| API | 8 new routes, listed in section 4. |
| Frontend | New `site/sharesetup.js` (the wizard at `#shareholders/setup`). `site/captable.js` changes: onboarding and redesigned Overview, the cap table donut, search, category filter, status and nominal columns, the "What would you like to do?" chooser, and a preview step and optional document on transaction forms. |

## 2. The wizard (`#shareholders/setup`)

1. **Company stage.**
   - *Newly incorporated* records an initial allotment, dated the incorporation date.
   - *Already incorporated* records an opening balance on a date you choose.
   - *Planning* saves a proposal only.

   A stage the company can't use is disabled, with the reason:
   - no incorporation date: only Planning;
   - the ledger has already started: only Planning;
   - the profile already lists share counts: not "Newly incorporated".

   Open proposals are listed, with Continue and Discard.
2. **Starting point.** You can start from:
   - a template: Solo 100, 50/50, 40/30/30, 40/30/20/10, Founder + Investor 70/30, or Custom;
   - "Use my company profile", when the profile has share counts;
   - a document.

   Templates are labelled as a starting point, not legal or financial advice.
3. **Who owns what.** Enter percentages or share numbers.
   - Every change is sent to `POST /shareholders/setup/calculate`. The server returns the share counts, the percentages, the nominal value, the totals, any rounding adjustments (each explained in words), warnings and errors.
   - Switching mode carries the server's exact figures across, so the split never changes silently.
   - **Review** stays disabled until the server says the allocation is valid.
4. **Review.** This step shows:
   - what will be recorded (type and date);
   - the final table;
   - authorised, issued (nominal) and paid-up capital and the share class, all kept separate (the setup never changes paid-up capital);
   - an optional supporting document, which is linked to the new transaction.

   Two confirmations are required: one for the shareholding, and one for the rounding if any percentage was adjusted.

### Rounding

With percentage input, each holder's exact figure is `percent × total ÷ 100`. Each figure is rounded down. Then the shares still to place go one each to the largest remainders (ties go by row order). That only happens when the percentages add up to exactly 100%.

For every holder whose figure wasn't a whole number, the server explains the adjustment, for example "33.33% of 1,000 shares is 333.3 shares … gets 333 (33.30%)". It also suggests the smallest total that makes every percentage exact, for example 10,000.

Displayed percentages use the cap table's own `_pcts` rounding (half up, 2 decimals). The wizard and the cap table therefore always agree.

### Validation (server)

- Percentages over 100% are refused.
- A total below 100% is refused for setup, with the unallocated part shown. A proposal may leave ownership open.
- A holder whose percentage gives less than one share is refused.
- Share counts must be whole numbers above zero.
- The same name may not appear twice (case-insensitive).
- The amount paid may not be below face value.
- The face value is locked once equity shares exist.
- A warning is shown if the nominal value exceeds the authorised capital.
- The missing-information list names a missing incorporation date or authorised capital.

### Recording

`POST /shareholders/setup` recalculates everything on the server; the browser's figures are never used.

- Existing shareholder records are reused, matched by id or by case-insensitive name. No duplicates are created.
- The ledger's own rules still apply:
  - only one starting shareholding per company;
  - `request_id` de-duplicates a double submission;
  - `governance.manage` permission is required;
  - tenant and company scoping.
- If a proposal is being converted, it is marked `converted` with the transaction id in the same database transaction.

## 3. Proposed structures (`share_plans`)

| Column | Meaning |
|---|---|
| `status` | `proposed`, `converted` or `discarded`. Discarded and converted plans are kept. |
| `data_json` | The server's calculation at save time: mode, totals, face value, nominal, rows. |
| `converted_transaction_id` | The ledger transaction it became, if any. |

Plans never appear in the cap table, ownership history, reports or snapshots. Saving, converting and discarding are audited (`share_plan.saved`, `share_plan.converted`, `share_plan.discarded`).

## 4. API (under `/api/companies/{company}`)

| Method and path | Purpose | Permission |
|---|---|---|
| `GET /shareholders/setup` | Wizard context: stages, templates, holders, profile holdings, plans, company documents | company read |
| `POST /shareholders/setup/calculate` | The calculation. Writes nothing. | company read |
| `POST /shareholders/setup` | Record the setup through the ledger | `governance.manage` |
| `GET /shareholders/setup/read/{document}` | Read an uploaded Excel cap table into draft rows | company read |
| `GET /shareholders/plans` | All plans, including closed ones | company read |
| `POST /shareholders/plans`, `PUT /shareholders/plans/{id}` | Save a proposal | `governance.manage` |
| `POST /shareholders/plans/{id}/discard` | Discard a proposal (kept, marked discarded) | `governance.manage` |
| `POST /share-transactions/preview` | Before/after of an allotment, transfer or adjustment, validated by the real ledger code inside a transaction that is always rolled back | `governance.manage` |

## 5. Document-assisted setup

There is no AI or OCR extraction in the platform, so none is claimed.

- **Excel (.xlsx) cap tables are read.** The reader uses only the standard library (zipfile and ElementTree), rejects DOCTYPE and entity declarations, and limits the size of each XML part. It reads the first sheet, finds the header row (name, shares, %, class, type) and stops at a "Total" row. It also picks up a face value cell if there is one.
- **Every value carries its cell reference.** Rows the reader is unsure about are flagged with the reason, not guessed. Reasons include a non-numeric share count, or a percentage that doesn't match the shares. A stated total that doesn't match is reported.
- **The person checks the figures.** They are applied to step 3 as editable rows, and nothing is saved by reading.
- **PDF, Word and images are kept, not read.** They stay with the company's documents, and the wizard says plainly that they can't be read automatically.

## 6. Overview, cap table and transactions

- **Overview before setup** is an onboarding panel: the four steps, a "Set up shareholding" button, continue-a-proposal if one exists, and the older ways to start under "Other ways to start". These are confirming the profile holdings, or recording the initial shareholding by hand.
- **Overview after setup** shows:
  - summary cards;
  - an ownership donut with a legend;
  - share capital: authorised, issued (nominal), paid-up and room to issue, each separate;
  - not-yet-effective transactions;
  - recent activity;
  - proposed structures;
  - share compliance tasks.
- **Cap table** adds:
  - a donut;
  - search and a category filter (they only hide rows; totals stay the server's);
  - Status and Nominal value columns;
  - a "Compare two dates" link to Ownership history;
  - the existing as-of date and downloads.
- **"+ Record Transaction"** opens "What would you like to do?" with five actions:
  - **Add an investor**: an allotment; new holders are categorised as investors.
  - **Transfer shares.**
  - **Correct a record**: administrators only.
  - **Buy back shares** and **Cancel shares**: shown disabled ("Not available yet"), because they need a verified legal workflow.

  Before the ledger starts, the chooser leads to the setup wizard.
- **Guided forms.** The first submit shows the server's before/after preview and records nothing. Changing any field asks for a new preview. The second submit records the transaction in the chosen stage (draft, awaiting approval, approved, or confirm as effective), as before. An optional supporting document is uploaded and linked to the new transaction.

## 7. Tests

- `tests/phase4/test_share_setup.py` has 21 tests:
  - all templates, percent-to-shares and back, and share-mode percentages;
  - rounding (333/333/334 with explanations and the suggested total);
  - every validation rule, and adding or removing rows;
  - setup reusing holders without duplicates;
  - a repeated `request_id`, a refused second setup, required confirmations, and a missing incorporation date;
  - existing-company migration as an opening balance;
  - history preserved; permissions and company isolation;
  - plans never affecting ownership, conversion and discard;
  - Excel reading with cell references, flagged rows and a total mismatch, and the honest refusal for PDF;
  - the preview writing nothing (including the audit log) and reporting problems;
  - the HTTP flow.
- `tests/browser/run_shares_test.sh` has 60 browser checks of the wizard, the overview, the cap table, the transfer preview, and planning with the PDF message.
- `tests/browser/phase4_test.js` is updated for the chooser, the preview step and the document upload.

## 8. Limitations

- Excel reading covers simple single-sheet tables. Merged headers, formulas without cached values and multiple sheets are not interpreted, so the person types those figures in. CSV is not read; save it as .xlsx.
- Setup records equity shares of one class. Preference shares or several classes are added afterwards with transactions.
- The amount paid per holder is recorded as consideration. Paid-up capital in the company profile is not changed automatically.
- Buyback and cancellation remain unavailable. They need verified legal workflows first.
- Templates are generic splits, not advice.
