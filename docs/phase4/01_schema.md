# Phase 4 – Database schema

Schema version 3. It is applied by `db.migrate()` from `db/phase4_schema.sql`, together with a small set of steps written in Python. Every change adds to the schema. No Phase 1–3 table is dropped. The `evidence` table is rebuilt **with all of its rows**.

## Changes to existing tables

| Table | Change |
|---|---|
| `company_directors` | New columns: `phone`, `director_category`, `executive_status`, `is_nominee`, `nominee_of`, `din_status`, `kyc_status`, `kyc_updated_on`, `notes`. Directors are never deleted: a resignation sets `status = 'resigned'` and `cessation_date`. |
| `company_shareholders` | New columns: `email`, `phone`, `address`, `holder_category`, `is_sample_party`. Once a ledger exists, `number_of_shares` and `shareholding_percentage` are a **cache** rewritten from the ledger, so the Phase 2 applicability facts keep working unchanged. |
| `evidence` | Rebuilt (`_upgrade_evidence`). `task_id` is now optional. New columns: `title`, `repo_category`, `version_no`, `root_id`, `superseded_at`, `source` (upload / generated / sample) and `generated_id`. Every existing row is copied. Its `root_id` is set to itself. Replacement chains get version numbers. |

## New tables

| Table | Purpose |
|---|---|
| `director_events` | Appointment and resignation workflow: proposed → approved → effective → filed, or withdrawn. Holds dates, reasons and the filing reference (as entered by the user). |
| `share_classes` | Share classes per company, with face value. The face value is locked once shares of that class are issued. |
| `share_transactions` | Opening balance, allotment, transfer and correction, with statuses proposed / approved / effective / withdrawn. Allotments record the issue method, consideration and price. |
| `share_transaction_parties` | Who gains (+) and who loses (−) how many shares in each transaction. |
| `shareholding_snapshots` | Holdings after each effective transaction (ownership history). |
| `meetings` | Board, AGM and EGM. Holds date, time, mode, venue, video-conference details, notice status, notice dates and held status. |
| `meeting_agenda_items` | Ordered agenda, with outcome fields: discussion, decision, voting, responsible person, follow-up. |
| `meeting_attendees` | Directors, members and invitees, with attendance status and mode. |
| `meeting_minutes` | Versioned minutes: draft → in review → approved → signed (with the signed document). |
| `resolutions` | Board, circular, ordinary and special resolutions, with subject, status, approval date and votes. |
| `corporate_events` | One row per processed event. Holds a unique `dedupe_key` and the outcome (reassessment and task counts). |
| `document_links` | Many-to-many link between documents and records: company, director, director event, shareholder, transaction, meeting, resolution, task, corporate event. |
| `generated_documents` | Each document generated from a template: template id and version, values, DOCX and PDF document ids, and review status. |
| `template_reviews` | Review decisions recorded by platform administrators: approve or deprecate, reviewer name, notes and time. |
| `company_governance` | What the company has confirmed about its Articles (board and member quorum). |

All new tables carry `company_id`, with `ON DELETE CASCADE` where it applies. Every query is scoped by the company that `store.company_for` resolved for the signed-in user.

## Share ledger v2 (schema v4)

`share_transactions` is rebuilt with:

- references (`ref_no`);
- effective and approval dates;
- face value and premium;
- meeting and resolution links;
- a status trail and reversal links (`reverses_id`);
- an idempotency key (`request_id`);
- the full status set: draft, proposed, approved, effective, rejected, withdrawn, reversed.

New columns also go on `share_classes`, `share_transaction_parties` and `shareholding_snapshots`. Details and the migration are in `08_share_ledger.md`.
