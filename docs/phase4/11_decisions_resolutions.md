# Phase 4 – Decisions and resolutions (founder-first)

The Resolutions module now starts from what a founder wants to record. A founder can write down a decision, or prepare a resolution from a template. The rules for approval, events and filing tasks are unchanged: they live in the existing resolution workflow (`server/meetings.py`, `server/compliance_engine` events).

## What the user sees

- **Overview** (`#resolutions`).
  - When the company has no resolutions or decisions, the page shows "Manage Your Company Decisions" with three choices: Record a Decision, Create a Resolution, and Import Meeting Notes (marked *Coming soon*; it does nothing yet).
  - Otherwise it shows counts (resolutions, drafts, awaiting approval, approved), recent decisions, recent activity and the lists of resolutions and decisions.
- **Guided creation** (`#resolutions/new`) has four steps:
  1. **What to record:** a board meeting decision, a shareholder meeting decision, a circular resolution, a general company decision (this records a decision) or a custom resolution.
  2. **Template:** search the library or filter it by category (Company management, Finance and banking, Shareholding, Governance, Business operations, General). Each template shows which records it relies on, such as the incorporation date, the directors or the share ledger.
  3. **Details:**
     - The form asks only for what the records don't already hold. Directors come from the director register, which also fills in the DIN, and authorised capital and face value come from the company record.
     - The meeting list shows only meetings of the right kind. A circular resolution has no meeting.
     - A custom resolution asks what it is about (the subject), because the subject decides which filing events follow approval.
  4. **Review draft:**
     - The draft shows the company's name, CIN and registered office, the meeting line, a title and wording that can be edited, and the placeholders still to be filled in.
     - It can be saved as a draft, saved and downloaded (through the existing *Draft resolution for consideration* generator template), or saved with a review request.
- **Resolution page** (`#resolution/<id>`):
  - Separate steps: Drafting → Internal review → Corporate approval → Signed / executed → Filing → Complete.
  - Approval never marks a filing as done: the Filing step follows the compliance tasks, and shows "none needed" when there are none.
  - The page also shows who created, edited, requested review, sent for approval, recorded approval and executed the resolution.
- **Decisions** (`#resolutions/decide`, `#decision/<id>`):
  - A decision records what was agreed, when, at which meeting and by whom. It can have supporting documents.
  - Its statuses are Identified, Under discussion, Agreed, Needs formal approval, Turned into a resolution, Completed and Not proceeding.
  - **Agreed is not a formal approval.** A decision can be turned into one or more resolutions, each linked back to it.

The stage labels shown are Draft, Awaiting review, Ready for approval, Approved, Rejected and Completed (executed). They map onto the existing statuses:

- *Awaiting review* is a draft with `review_requested_at` set.
- *Ready for approval* is `awaiting_approval`.

No new resolution status was added.

## Templates (`server/resolution_templates.py`)

- There are 17 resolution templates in code (plus one for recording a general decision), at version `1` (`template_version` is stored on each resolution).
- **None has been reviewed by a professional.** Every draft carries that notice, and the template does not decide whether a resolution is legally required or valid.
- `draft()` writes nothing. Saving goes through `MT.create_resolution`, so the existing checks still apply: the type must suit the subject and the meeting, and the meeting must belong to the same company.

## Data (schema v10, `db/decisions_schema.sql`)

| Table / column | Purpose |
|---|---|
| `company_decisions` | The decision record: `ref_no` (DEC-001), title, description, category, template, meeting, agenda item, source, source excerpt and locator, `origin` (manual / extracted), status, participants, audit fields |
| `decision_documents` | Links a decision to existing repository documents (`evidence`). No file is stored twice. |
| `meeting_sources` | Where meeting content comes from: manual, meeting notes, uploaded transcript, Google Meet, Microsoft Teams or Zoom. It holds a reference to the transcript or recording document and a processing status. Large content is never stored in a resolution. |
| `resolutions.decision_id, template_id, template_version, review_requested_at, review_requested_by, updated_by` | Nullable columns added in place. Existing resolutions are unchanged. |

Relationships:

- a meeting has many decisions and many resolutions;
- a decision has many resolutions;
- a resolution has at most one decision.

## API (`server/api_p4.py`, all under `/api/companies/{id}`)

| Method | Path | Notes |
|---|---|---|
| GET | `/resolutions/overview` | counts, recent decisions, activity |
| GET | `/resolutions/templates` | template catalogue with the company context |
| POST | `/resolutions/draft` | prepares the wording; writes nothing |
| POST | `/resolutions/{id}/review` | asks for a review; the resolution stays a draft |
| GET, POST | `/decisions` | list, record |
| GET, PUT | `/decisions/{id}` | detail, update |
| POST | `/decisions/{id}/convert` | creates a resolution linked to the decision |
| POST | `/decisions/{id}/documents` | links a document of the same company |
| GET, POST | `/meeting-sources` | manual, notes and uploaded transcripts only; providers refused as "not connected yet" |

Viewing needs access to the company. Every change needs `governance.manage`, the same permission as the rest of Governance. A user who is not a member of the company's organisation gets 404. Every change is written to `audit_log` (`decision.*`, `resolution.review_requested`, `resolution.created` with its template and decision).

## Not in this phase

- Importing meeting notes and transcripts, the Google Meet, Teams and Zoom integrations, and AI extraction of decisions. The data model is ready for them: `meeting_sources` and `origin = 'extracted'`.
- A review by a qualified professional of the templates.
- Decision documents appear on the decision page. In the repository they are linked to the company, not to the decision.

## Tests

- `tests/phase4/test_decisions.py` (Python; the classes are Templates, Resolutions, Decisions, Sources and API).
- `tests/browser/run_resolutions_test.sh` (end to end).
