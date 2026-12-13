# Phase 3 – Notifications and background jobs

Code: `server/notify.py` and `server/worker.py`.

## Notification types

| Type | When | Repeats |
|---|---|---|
| `reminder` | A due date is within one of the user's reminder thresholds (default 30, 15, 7, 3 and 1 days). | One per threshold. Only the tightest threshold crossed is sent, so a task created late gets one reminder, not five. |
| `overdue` | The task becomes overdue. | Once, then once more at 30 days overdue. |
| `task_generated` | New tasks are created by a sync. | One summary per sync. |
| `task_assigned` | A task is assigned to someone else. | Once |
| `task_status` / `task_completed` | A task the user is responsible for changes. | Once per event |
| `legal_change` | A legal rule update changes a task's date. | Once per change |

Recipients:
- the user the task is assigned to;
- otherwise, the workspace administrators and compliance managers.

Directors who have no account are recorded as responsible but are not notified.

Duplicates are prevented by UNIQUE(user_id, dedupe_key), so a job can run any number of times a day. Each user can switch each type off in Settings.

## Channels

- **In-app:** the notification centre (`#notifications`) and the unread count next to the bell in the sidebar. The count is refreshed every 60 seconds while the page is visible.
- **Email:** `EmailChannel` uses smtplib from the standard library. It is active only when `LOT_SMTP_HOST` is set. The other settings are `LOT_SMTP_PORT`, `LOT_SMTP_USER`, `LOT_SMTP_PASSWORD`, `LOT_SMTP_FROM`, `LOT_SMTP_TLS` and `LOT_APP_URL`.
  - Each notification gets a `notification_deliveries` row.
  - If email is not configured, the row is marked `skipped`.
  - Failures are retried up to 5 times, then marked `failed`.
  - Sample-company notifications are never emailed.
- New channels implement `send(to, subject, body)` and plug in through `set_email_channel()`.

## Worker

- Runs as a thread inside the server, on by default. Turn it off with `--no-worker` or `LOT_WORKER=0`.
- The interval is 900 s by default; set it with `--job-interval` or `LOT_JOB_INTERVAL`.
- It can also run as a command: `python3 -m server run-jobs --db …`, for cron.
- It does not depend on any browser being open.

Each run:
1. Takes the `job_locks` lease. If another process holds it, the run is skipped.
2. For each active company, once a day: refresh the assessment (which picks up date-driven changes such as a new financial year), then `tasks.sync`.
3. Run reminders.
4. Deliver pending email.
5. Write a `job_runs` row.

Administrators can view runs and start one from **Administration → Background jobs & tasks**.
