# Notification Centre (founder-first redesign, 2026-12-18)

The `#notifications` page is now a filtered, paged notification centre. Notifications are still created by the same jobs and
events. No notification type, preference, table or column was added. Applicability, obligation generation, compliance
scoring and due-date calculation are unchanged.

## What the user sees

- **Heading:** "Notifications" — *Important updates and reminders from your companies, all in one place.*
- **Header actions:**
  - **Mark all as read** applies to the current filter.
  - **Notification settings** opens the existing preferences in Settings (`#notif-settings`). There is no second settings system.
- **Tabs:**
  - All, Unread, Compliance, Company updates, each with its unread count.
  - **Account** is not shown because no account or security notification type exists. Add it only when one does.
- **Organisation filter:**
  - Shown only to users who belong to more than one organisation.
  - Lists only their own active memberships and defaults to *All organisations*.
  - It is not the platform-admin organisation switcher.
- **Rows** show:
  - A plain-language label: Action required, Still overdue, Upcoming deadline, New tasks, Assigned to you, Task update, Completed, Completed since, Legal update, Company update.
  - The title.
  - For deadline notices, **live** due information ("Due 31 Dec 2026 · In 12 days", "Overdue by 30 days"). It comes from the task's current due date and status, so a stored "Due in 17 days" title never goes stale.
  - The company, plus the organisation for multi-organisation users.
  - The time.
  - **One action:** View obligation (`#task/…`), View event (`#event/…`), View compliance, or View company.
- **Unread rows** have a tint, a dot, a left accent bar and a slightly stronger title.
- **Row menu:** Mark as read / Mark as unread.
- **Date groups:** Today, Yesterday, Earlier this week, Earlier.
- **Empty states:**
  - *You're all caught up.*
  - *You're up to date.* (Unread tab)
  - *No notifications are available for this organisation.*
  - *Nothing to show here right now.* (empty category)
- **Paging:** "Show older notifications" loads the next page from a server cursor.
- **Read state:** displaying a row never marks it read. Opening it does, as do the menu and Mark all as read.
- **Opening a notification from another organisation** switches organisation with a full reload, then lands on the item.
  - `P2.switchTenant(tid, hash, company)` now takes an optional target hash and company. Existing callers are unchanged.

## API (backwards compatible)

| Call | Change |
|---|---|
| `GET /api/notifications` | New optional `category` (`compliance`, `company`), `org` and `before` (cursor `created_at\|id`).<br>Each item gains `category`, `organisation_id`, `organisation_name`, `task_title`, `task_status`, `due_date`, `event_id` and `follow_up`.<br>The response gains `unread_by_category`, `organisations` (`{id, name, unread}`) and `next`.<br>`unread` is still the bell total across all organisations. |
| `POST /api/notifications/read` | Unchanged with `ids`. Without ids it now accepts optional `category` and `org`, and marks only what is visible under them. |
| `POST /api/notifications/unread` | New: `{ids}`, which must not be empty. |

Security:
- Every query is limited to `user_id = <session user>`, and to companies the user can still access (`AC.COMPANY_ACCESS_SQL`).
- An `org` the user is not an active member of is refused with 422, as is an unknown category.
- Mark read and mark unread change only the caller's own rows. Ids belonging to someone else are silently ignored.

## Duplicates

Production audit, 2026-12-18:
- All 26 "Still overdue" notices had been created **the same day** as their "Overdue" notice. A task first seen 30 or more days overdue received both in one reminder run.
- Same-title rows on the same day were the same obligation at different companies. These are legitimate.
- "Due in 17 days" followed by "Due in 15 days" are separate reminder thresholds. These are legitimate.

Fix (`server/notify.py`, `run_reminders`):
- The overdue notice records `scheduled_at` (the job's date).
- The 30-day follow-up is sent only when the first notice is at least 30 days old, so new pairs are no longer created.
- History is kept: existing same-day pairs are not deleted. The listing hides the follow-up when its first notice was created the same day, and reading the first notice reads the follow-up with it.
- Deduplication uses the existing `dedupe_key` (task id and due date), never the title.

## Tests

- `tests/phase3/test_notification_centre.py`, 7 tests:
  - no new pair, with the follow-up after 30 days;
  - a legacy pair listed once and nothing deleted;
  - categories and enrichment;
  - paging with no gaps or repeats;
  - unread and mark unread on own rows only;
  - filtered mark-all;
  - organisation filter and isolation.
- `tests/browser/run_notifications_test.sh` (port 8787), 44 checks: two organisations with sample data, every UI behaviour above, the API refusals, the cross-organisation open, the settings link, and 390 px width.
