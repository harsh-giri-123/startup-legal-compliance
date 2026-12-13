# Phase 3 – API

Routes are defined in `server/api_p3.py`. They are JSON unless stated otherwise.

**Rules that apply to every route:**
- You must be signed in.
- Every request except GET must carry the `X-CSRF-Token` header.
- Every company route first resolves the company through `store.company_for()`. A company outside your organisation returns 404.
- Task, evidence and user ids taken from the URL or body are only looked up inside that company. A browser-supplied id is never trusted beyond that.
- A permission failure returns 403. Validation failures return 422 with `fields`.

## Tasks and dashboard

| Method | Path | Role needed | Notes |
|---|---|---|---|
| GET | `/api/companies/{cid}/dashboard` | any member | Filters: `financial_year`, `category`, `status`, `priority`. Returns counts, progress (with its method), attention list (≤5), upcoming, recently completed and overdue. |
| GET | `/api/companies/{cid}/tasks` | any member | Same filters, plus `assigned=me`. Also returns the filter options and your role. |
| POST | `/api/companies/{cid}/tasks/sync` | administrator, compliance manager | Re-runs reconciliation. |
| GET | `/api/companies/{cid}/tasks/{tid}` | any member | Full task detail: instructions, documents, deadline explanation, legal details, evidence, notes, history and permissions. |
| PUT | `…/tasks/{tid}/status` | manager, or the assignee | Body `{status, reason}`. Allowed statuses: not_started, in_progress, waiting_for_documents, ready_for_review. |
| POST | `…/tasks/{tid}/complete` | manager, or the assignee | Body `{completed_on, filing_reference?, note?}`. Enforces the evidence policy. Records a self-reported completion. |
| POST | `…/tasks/{tid}/reopen` | manager, or the assignee | Body `{reason}`. The reason is required. |
| PUT | `…/tasks/{tid}/assignee` | manager | Body `{kind: user|director|none, id, reason?}` |
| POST | `…/tasks/{tid}/notes` | any member | Body `{note}` |
| PUT | `…/tasks/{tid}/event-date` | manager, or the assignee | Body `{anchor, date}`. Only anchors the deadline rule asks the user for are accepted. |
| PUT | `…/tasks/{tid}/evidence-policy` | manager | Body `{policy: required|optional}` |
| POST | `…/tasks/{tid}/verify` | manager | Records professional verification, separately from the completion. |
| GET | `…/tasks/{tid}/history` | any member | |
| GET | `/api/companies/{cid}/compliance-history` | any member | Optional `action` prefix filter. |

## Evidence

| Method | Path | Notes |
|---|---|---|
| POST | `…/tasks/{tid}/evidence?name=&category=&description=&replaces=` | Raw `application/octet-stream` body, at most 10 MB. The file type is detected from its content; the extension must match. |
| GET | `/api/companies/{cid}/evidence` | Lists the company's documents and the evidence categories. |
| GET | `…/evidence/{eid}/download` | Sent as an attachment with `Cache-Control: private, no-store`. Each download is audited. |
| GET | `…/evidence/{eid}/preview` | Shown inline for PDF, PNG and JPG only. Other types are sent as attachments. Each preview is audited. |
| PUT | `…/evidence/{eid}` | Changes `description` or `category`. `verification_status` needs a manager. |
| DELETE | `…/evidence/{eid}?reason=` | Soft delete: the file is removed and the record is kept. |

## Calendar

| Method | Path | Notes |
|---|---|---|
| GET | `…/calendar/month?year=&month=` | Events, each with a colour: red (overdue), orange (due soon), blue (upcoming), green (completed) or grey (not required). |
| GET | `…/calendar/year?year=` | 12 months with counts and events. |
| GET | `…/calendar/upcoming` | The next 4 months, grouped by month. |
| GET | `…/calendar/export.csv` / `.ics` / `.pdf` | Same filters as above. The CSV is protected against formula injection. The ICS is RFC 5545 with folded lines. The PDF needs no external library. |

## Notifications and team

| Method | Path | Notes |
|---|---|---|
| GET | `/api/notifications?limit=&unread=1` | Your own notifications plus the unread count. |
| POST | `/api/notifications/read` | Body `{ids?}`. Without ids, marks everything read. |
| GET/PUT | `/api/notifications/preferences` | Reminder days (1–180, up to 8 values), due-soon window, a switch per notification type, and email. |
| GET/POST | `/api/companies/{cid}/members` | Adds an existing registered user by email. Requires administrator. |
| PUT/DELETE | `/api/companies/{cid}/members/{uid}` | Changes a role or removes a member. The owner always stays administrator. Removing a member unassigns their tasks and records it in the history. |

## Administration (platform admin role only; 404 for everyone else)

| Method | Path |
|---|---|
| GET | `/api/admin/jobs`: job runs, delivery counts, the lease, and whether email is configured |
| POST | `/api/admin/jobs/run` (body `{force}`) |
| GET | `/api/admin/companies/{cid}/tasks`: technical task rows (rule ids, period keys, deadline steps) |
