# Share transaction ledger and dynamic cap table

This builds on the Phase 4 Shareholders module. It does not add a second register. Shareholders stay in
`company_shareholders` and companies stay in `companies`. Ownership is never typed in: it is calculated from
effective transactions.

## 1. Architecture

| Layer | Where | Role |
|---|---|---|
| ShareholderService | `server/shares.py`: `add_holder`, `update_holder`, `holder_detail` | Identity only (name, type, category, optional contact details). Status is derived (active / exited / no shares yet); records are never deleted. |
| ShareTransactionService | `shares.py`: `record`, `update`, `transition`, `_reverse`, `_validate` | Creates and moves transactions through their lifecycle. Every write is one `BEGIN IMMEDIATE` transaction; checks and the write see the same ledger. |
| CapTableService | `shares.py`: `cap_table`, `holdings`, `history`, `compare`, `preview_effect` | The only place ownership is calculated: exact integer counts, then percentages (half-up, two decimals) with a labelled denominator. |
| OwnershipSnapshotService | `shares.py`: `_snapshot`, `take_snapshot`, `periodic_snapshots`, `reconcile` | Read-only copies (initial, per transaction, month end, on request) and reconciliation against the ledger. |
| CorporateEventIntegrationService | `server/corporate_events.py` (`CE.process`), called from `_make_effective` and `_reverse` | Event record, re-assessment of applicability, compliance tasks, history, audit. |
| Reports | `server/share_reports.py` | Six reports as CSV and PDF, each labelled "system-generated, not a certified statutory register". |
| API | `server/api_p4.py` | Routes in section 4. |
| UI | `site/captable.js` (attached through `P4.ext` in `site/phase4.js`) | Overview, Cap table, Shareholders, Transactions, Ownership history, the transaction wizard, transaction detail and shareholder profile. |

The Phase 2 columns `company_shareholders.number_of_shares` and `shareholding_percentage` are kept as a cache.
They are recomputed from the ledger after every effective change, so the applicability engine reads the same
figures as before. The engine itself is unchanged.

## 2. Schema and migration (schema v4)

- **`share_classes`**: adds `class_code`, `currency`, `liquidation_preference` and `class_status`. The face value is locked once shares of the class are issued, and a class can't be made inactive while shares are held.
- **`share_transactions`** (rebuilt):
  - `ref_no` is unique per company and shown as SH-001, SH-002 and so on.
  - Dates: `transaction_date`, `effective_date` and `approval_date`.
  - Amounts: `face_value`, `issue_price`, `premium_per_share`, `consideration_*` and `currency`.
  - Links: `resolution_id` and `meeting_id`.
  - Status trail: `status_reason`, `status_changed_by`, `status_changed_at`, `approved_by`.
  - `reverses_id` links a reversal to the transaction it undoes.
  - `request_id` is unique per company, so a submitted form is processed only once.
  - Types: `opening_balance`, `initial_allotment`, `allotment`, `transfer`, `correction`, `reversal`, `buyback`, `cancellation`. Buyback and cancellation exist in the schema but are refused.
  - Statuses: `draft`, `proposed`, `approved`, `effective`, `rejected`, `withdrawn`, `reversed`.
- **`share_transaction_parties`**: adds `consideration_amount` per party.
- **`shareholding_snapshots`**: adds `snapshot_type` (initial / transaction / periodic / manual), `class_totals_json` and `requested_by`.

**Migration.** `db._upgrade_share_ledger` runs once, only when `ref_no` is missing. In a single transaction it:

1. builds the v2 table and copies every row;
2. numbers `ref_no` per company in creation order;
3. sets `effective_date = transaction_date` on effective rows;
4. copies the face value from the class and works out the premium;
5. checks the row count, swaps the tables and runs `foreign_key_check` on the three ledger tables.

Any failure rolls back. No shareholder data is deleted. `tests/phase4/test_cap_table.py::MigrationFromV1` covers this.

## 3. Lifecycle

```
draft ──submit──▶ proposed ──approve──▶ approved ──effective──▶ effective ──reverse (admin)──▶ reversed
   └──────────── reject (reason) / cancel ──────────────┘                     (+ new effective "reversal" entry)
```

- **Approval is not legal effect.** Only `effective` and `reversed` transactions count (a reversed transaction is cancelled out by its reversal entry). Ownership is calculated from `COALESCE(effective_date, transaction_date)`.
- **Making a transaction effective:**
  - the date can't be in the future and can't be before the transaction date;
  - the never-negative check is run again over the whole ledger;
  - authorised capital is checked (a warning while proposed, a refusal at effect);
  - then the cache is recomputed, a snapshot is written and the corporate event is processed.
- **Initial and opening shareholdings** take effect when recorded, and can be recorded only once per company.
- **Manual adjustments** (`correction`):
  - administrators only (`shares.correct`);
  - an explanation is mandatory;
  - always start as proposed and must be approved before they take effect.
- **Effective transactions cannot be edited.** A correction is made by a reversal:
  - administrators only, with a reason;
  - it adds a new effective entry with opposite quantities, dated by default to the original's effective date;
  - the original becomes `reversed`, and both stay in the history;
  - a reversal that would leave anyone with negative shares (for example after an onward transfer) is refused.
- **Pending transfers reserve shares.** A second transfer of the same shares is refused while the first is pending.
- **Duplicates:**
  - repeating the same `request_id` returns the existing transaction;
  - a transaction with the same type, date, class and parties is refused unless `allow_duplicate` is confirmed.
- **Concurrency.** Writers are serialised by SQLite `BEGIN IMMEDIATE`, and status changes re-read the row under the lock. Of two transfers spending the same shares, exactly one succeeds (test 14).

## 4. API (all under `/api/companies/{company}`)

| Method and path | Purpose | Permission |
|---|---|---|
| `GET /shareholders[?as_of=]` | Dashboard: cap table, contacts, classes, capital, pending and recent transactions, tasks | view |
| `GET /cap-table[?as_of=]` | Cap table on a date | view |
| `GET /shareholders/history` | Timeline: each date ownership changed, the shareholding after it, and the transactions on that date | view |
| `GET /shareholders/compare?from=&to=` | Change between two dates and the transactions that caused it | view |
| `GET /shareholders/snapshots`, `POST /shareholders/snapshots` | List snapshots / request one | view / `governance.manage` |
| `GET /shareholders/reconcile` | Snapshots compared with the ledger | view |
| `GET /shareholders/reports/{cap-table,historical,holdings,transactions,changes,classes}.{csv,pdf}` | Reports | view |
| `GET /shareholders/{id}` | Shareholder profile: holding over time, transactions, documents | view |
| `POST /share-register/holders`, `PUT /share-register/holders/{id}` | Add or edit a shareholder (identity only) | `governance.manage` |
| `GET /share-transactions?search&type&status(=open)&shareholder_id&date_from&date_to` | Transaction register | view |
| `POST /share-transactions` | Record (with `request_id`; parties may include `new_holder`) | `governance.manage`; correction `shares.correct` |
| `POST /share-transactions/opening` | Opening shareholding from the company profile | `governance.manage` |
| `GET /share-transactions/{id}`, `PUT /share-transactions/{id}` | Detail (with preview, audit, links, tasks) / edit a draft or proposed transaction | view / `governance.manage` |
| `POST /share-transactions/{id}/{submit,approve,effective,reject,cancel,reverse}` | Lifecycle | `governance.manage`; reverse `shares.correct` |
| `POST /share-classes`, `PUT /share-classes/{id}` | Share classes | `governance.manage` |

## 5. Frontend

`#shareholders` has five sections (`#shareholders/overview`, `cap-table`, `holders`, `transactions`, `history`).
There is also a transaction detail page (`#share-tx/{id}`) and a shareholder profile (`#shareholder/{id}`).

- **+ Record Transaction** opens "What would you like to do?" (add an investor, transfer, correct a record; buyback and cancellation shown disabled as "Not available yet"). Before the ledger starts, the guided setup at `#shareholders/setup` is used. See [10_shareholding_setup.md](10_shareholding_setup.md).
- **Preview first.** New transactions show the server's before/after (`POST /share-transactions/preview`, always rolled back) before they are recorded.
- **Forms** allow a new shareholder to be added inline. They link to the meeting and resolution that approved the transaction, and offer four stages: draft, submit for approval, approved, or already legally effective.
- **Confirmation screen.** "Already effective" saves the transaction as awaiting approval and then opens the confirmation screen; the browser never invents an approval. The screen shows the server's before/after preview and needs an explicit confirmation tick. If the user closes it, the transaction stays saved and ownership is unchanged.
- **The browser calculates nothing.** Every number, percentage, denominator, validation message and available action comes from the server.

## 6. Cap table and history views

- **Cap table:**
  - an as-of date;
  - multiple classes, showing both the % of the class and the % of all issued shares;
  - a total row and the denominator, stated explicitly;
  - a class summary (issued, % of all, nominal value);
  - CSV and PDF downloads.
- **Ownership history:**
  - a timeline of every change, newest first, each with its ownership bar and the transactions that caused it;
  - the earlier structure stays visible: the sample still shows 50:50 on 1 Jan 2026;
  - a comparison of two dates;
  - a snapshot list with the reconciliation status (when a snapshot differs, the later back-dated entries that explain it are named);
  - historical and change reports.

## 7. Integration

- **Corporate events.** An effective change emits an event:
  - `opening_balance_recorded` (initial or opening shareholding);
  - `shares_allotted`, `shares_transferred` or `shareholding_corrected`;
  - `shares_reversed` (new).

  Each event triggers re-assessment and the per-record compliance tasks (`alt-` and `trf-` periods). Nothing is completed automatically.
- **Statutory tasks.** These come only from the verified rules already in the compliance engine. This work adds no deadlines and no filing obligations.
- **Records.** Transactions link to meetings and resolutions of the same company, and the document templates (share certificate, allotment, transfer) read the ledger. Documents can be linked to a transaction.
- **Background jobs.** The worker writes month-end snapshots (`periodic_snapshots`); it is idempotent.

## 8. Test results (2026-12-14)

| Suite | Result |
|---|---|
| Phase 1 engine | 36 OK, build QA OK |
| Phase 2 | 59 OK (1 skipped) |
| Phase 3 | 49 OK |
| Phase 4 Python (`test_governance`, `test_documents_api`, `test_integration`, `test_cap_table`) | 74 OK, of which `test_cap_table` 26 |
| Browser: account, Phase 3, Phase 4 (105 checks), sample data | all passed |

The spec's 18 mandatory tests map to `test_cap_table.py` as follows:

| # | Spec test | Test |
|---|---|---|
| 1 | Initial setup | `test_01_initial_shareholding_setup` |
| 2 | Allotment | `test_02_new_allotment` |
| 3 | Transfer | `test_03_share_transfer` |
| 4 | Insufficient balance | `test_04_transfer_with_insufficient_balance` |
| 5 | Transfer to a new shareholder | `test_05_transfer_to_a_new_shareholder` |
| 6 | Multiple dates | `test_06_multiple_transactions_on_different_dates` |
| 7 | Historical reconstruction | `test_07_historical_ownership_reconstruction` |
| 8 | Rejected has no effect | `test_08_rejected_transaction_does_not_affect_ownership` |
| 9 | Proposed has no effect | `test_09_proposed_and_draft_transactions_do_not_affect_ownership` |
| 10 | Effective updates the cap table | `test_10_effective_transaction_updates_the_cap_table` |
| 11 | Reversal preserves history | `test_11_reversal_preserves_original_history` |
| 12 | Multiple classes | `test_12_multiple_share_classes` |
| 13 | Percentages within the denominator | `test_13_percentages_sum_within_the_denominator` |
| 14 | Concurrent transactions | `Concurrency.test_14_concurrent_transactions` |
| 15 | Company isolation | `Isolation.test_15_company_level_isolation` |
| 16 | Snapshot reconciliation | `Snapshots.test_16_snapshot_reconciliation` |
| 17 | Duplicate prevention | `test_17_duplicate_transaction_prevention` |
| 18 | Compliance event integration | `test_18_compliance_event_integration` |

Further tests cover validation, the edit audit trail, the shareholder profile and exit, permissions, reports, the
v1 → v2 migration and the HTTP API.

## 9. Limitations

- **Not available yet:**
  - buybacks and cancellations;
  - bonus or split mechanics, partly paid shares, convertibles and ESOP vesting.

  Allotments by bonus or "other" methods carry a note that the legal rules don't cover them.
- **Not a statutory register.** Reports are system-generated. They are not a certified register of members (Form MGT-1) and not an MCA filing.
- **Approvals are records, not checks.** Shareholder approvals for a private placement (special resolution, offer letter) are recorded as text or links only. The platform does not check that every legal step happened.
- **Paid-up capital** is taken from the company profile and compared with the issued nominal value. A mismatch is shown, not corrected.
- **Rights are free text.** Liquidation preference and voting or dividend rights are recorded as entered and not interpreted.
- **Concurrency** relies on SQLite's single-writer lock. That is enough for one server process, but a multi-node deployment would need row-level locking in the database.

## 10. Sample data and how to test it

Load sample data (Settings → Sample data), choose **Nexora Technologies**, and open **Shareholders**.

| Date | Transaction | Ownership after |
|---|---|---|
| 1 Jan 2026 | SH-001 Initial shareholding: Aarav 5,000, Priya 5,000 (₹10) | 50.00 / 50.00 |
| 15 Jun 2026 | SH-002 Allotment: 2,000 to Example Angel Investor at ₹250 (premium ₹240), linked to the June board meeting and resolution | Aarav 41.67 / Priya 41.67 / Investor 16.67 |
| 10 Aug 2026 | SH-003 Transfer: Aarav → Investor, 1,000 for ₹2,50,000, linked to the August meeting and resolution | Aarav 33.33 / Priya 41.67 / Investor 25.00 |

To try it:

1. Open **Cap table**, choose 1 March 2026 and check that 50:50 appears.
2. Open **Ownership history** and compare 1 Jan with 30 Jun 2026. SH-002 should be named as the cause.
3. Record an allotment as "Submit for approval". Open it: the preview shows the effect, and the cap table is unchanged.
4. Record approval, then **Record as effective** with the confirmation tick. The cap table updates, and the compliance event and tasks appear on the transaction.
5. As an administrator, **Reverse** it with a reason. Both entries stay, and the cap table returns.

Sample rows are marked "Sample" and labelled "SAMPLE DATA" in reports. They are fictional and are not MCA filings,
and their compliance completions are simulated. "Remove demo data" deletes them.
