# Compliance Calendar and Timeline: implementation report

Branch `calendar-timeline`, based on production `doc-engine` 1f82b19 (0.9.0). Date: 15 December 2026.

## 1. Components modified

| File | Change |
|---|---|
| `site/phase3.js` | The old calendar view and its four click handlers were removed. The file now exposes its shared helpers (`need`, `cur`, `opts`, `qs`, `F`, the date formatters, the status and priority pills) to `site/calendar.js`. The dashboard, My Compliance, task, history and documents views are unchanged. |
| `site/index.html` | The old calendar CSS block was removed. Added links to `calendar.css` and `calendar.js` and re-stamped the `?v=` hashes. |
| `server/calendar_svc.py` | Added `statutory_window()` and `timeline()`. Both only read data. |
| `server/api_p3.py` | Added the route `GET /api/companies/{id}/calendar/timeline?start=&end=` (start and end are validated, at most 4 years per request). Added the optional `assignee` filter parameter. `/tasks` now returns the assignee options in `filters.assignees`. |
| `server/tasks.py` | `list_tasks` accepts the `assignee` filter: `none`, `user:<id>` or `director:<id>`. It filters rows and changes nothing else. |
| `tests/phase3/test_api3.py` | Added `test_calendar_timeline` and `test_assignee_filter`. |
| `tests/browser/phase3_test.js` | The calendar section now covers the new controls, plus 30 new Month, Year, List and Timeline checks. |

## 2. Components created

- `site/calendar.js`: the four views, the filter bar, the Coming up panel, the hover preview, and all calendar interactions.
- `site/calendar.css`: the calendar styles. It uses only the existing tokens: `--surf`, `--line`, `--ink`, `--mute`, the accent `--or`, and the status colours `--red`, `--or`, `--blu`, `--grn` and `--gry`.

## 3. Calendar redesign

- **Header.** A compact title and a one-line description. Export PDF, Export CSV and Calendar file (ICS) sit on the right, and they use the active filters.
- **Toolbar.**
  - The view switcher (Month, Year, List, Timeline) sits on the left.
  - Date navigation (‹ period › and Today) is centred and separate from the switcher.
  - "Show coming up" appears when the panel is hidden.
  - Changing the view or the date re-renders in place. The page does not reload.
- **Filters.**
  - Company (shown only when there is more than one), Financial year, Category, Status, Priority and Assignee.
  - Every control is the same height. An active filter gets a bold label and an outlined control.
  - "Reset filters" shows how many filters are active. Filters wrap on narrow screens.
  - Filters are shared by all four views and the exports.
- **Month grid.**
  - Full width, Monday first, whole weeks, with neighbouring-month days shaded.
  - Today has an accent badge and the selected date an inset outline.
  - Event cards have a white background, a thin border, a 4 px radius and a 3 px left strip in the status colour. Each shows a two-line title and the line "High priority · Overdue".
  - Up to 3 cards per day, or 2 plus "+N more" when there are more. "+N more" opens a dialog listing everything due that day.
- **Date interactions.**
  - Clicking a date selects it and lists what is due in the panel. If the panel is hidden, the list opens in a dialog.
  - Clicking a card opens the existing task page.
  - Hovering a card, or focusing it with the keyboard, shows a preview: due date, status, priority, category, assignee and period. Where there is one, the preview also shows the statutory window.
  - Clicking a date never creates anything.
- **Colours.** A colour always means a status: red overdue, orange due soon, blue upcoming, green completed, grey not required. Category is always shown as text, never as a colour.
- **Coming up panel.**
  - 22% of the width, clamped between 240 and 300 px, so the calendar keeps 76–80% of the content width.
  - Entries are grouped by month and capped at 8, with "View all N", which opens the List view.
  - It can be collapsed, and the choice is remembered in the browser.
- **Year view.** Twelve month tiles. Each tile shows the count due and a stacked status bar scaled to the busiest month. Months with heavy workloads are marked "Busy month". Clicking a month opens it in Month view.
- **List view.** A compact table with the columns Obligation, Due date, Category, Assignee, Priority and Status. Every column sorts (`aria-sort`).
- **Responsive.**
  - Below 1020 px, the panel moves under the calendar.
  - Below 600 px, the cards become colour bars and a list appears under the grid.
  - At 390 px and 1440 px the page has no horizontal overflow.

## 4. Timeline

- **Layout.** A fixed left section (Obligation, Assignee, Status) and a date area on the right that scrolls sideways. The header and the left columns stay in place while scrolling.
- **Header.** Two rows: months, or financial years, above the unit labels. A current-date line runs down the timeline. The top bar has:
  - zoom: Days (6 weeks), Weeks (6 months), Months (one financial year, the default) and Quarters (three financial years);
  - Fit to screen;
  - previous and next period, and previous and next financial year;
  - Today;
  - Group by: none, assignee, category or status.
- **Bars and milestones.**
  - A bar is drawn only where the server's stored deadline calculation contains a trigger date before the due date. Examples: the half-year start → 30 June or 31 December for board meetings; the end of the financial year → the AGM deadline; the allotment date → the filing deadline.
  - Every bar ends in a due-date diamond. Every other obligation is a diamond only.
  - Bars that run past the visible period have a dashed edge.
- **Overlap.**
  - A "deadlines per period" lane counts the open deadlines in each column.
  - A period is highlighted when it has three or more open deadlines, or two or more high-priority ones.
  - Its tooltip names anyone who has several deadlines in that period.
  - Grouping by assignee shows each person's load.
- **Selection.** Clicking a bar, a milestone or a row title opens the existing task page.

## 5. New data requirements

None. There is no schema change and no migration. Two existing data sources were used:

- `compliance_tasks.deadline_json`, the stored deadline calculation: its step `trigger_date`, `anchor_label` and `basis` give the statutory window. The deadline engine already writes these. This change only reads them.
- `assigned_user_id` and `assigned_director_id` for the assignee filter.

## 6. Permission handling

- Every new endpoint resolves the company through `store.company_for()`, like every other calendar route. Another organisation's company returns 404 (tested).
- The timeline is **read-only for everyone**, and says so on screen. "Platform view · read-only" is shown when a platform admin is viewing.
- No permission was widened.

## 7. Existing functionality preserved

- The deadline engine, obligation generation, statuses, financial-year logic and colour rules are untouched. The timeline test checks that every timeline row has the same due date and colour as the task list and the month endpoint.
- The `/calendar/month`, `/year`, `/upcoming` and `/export.*` endpoints and their responses are unchanged. The exports gained only the optional assignee filter.
- The Month, Year and List views use the same endpoints as before. Exports are verified by the browser test (CSV, ICS, PDF) and the API test.

## 8. Deferred: not supported by the current data model

- **Dragging to change dates.** Statutory due dates are computed and must not be moved by hand. The table has an `internal_target_date` column for planned execution dates, but nothing reads or writes it, and it has no API, permission, history entry or UI. Enabling it needs:
  - a `PUT …/tasks/{id}/target-date` endpoint gated by `compliance.update` / `can_update_task`;
  - a `task_history` entry ("Planned date changed");
  - a distinct "planned" bar on the timeline;
  - a confirmation step.
  None of this exists, so the timeline is read-only.
- **Dependencies.** There is no dependency relationship between tasks. Some deadline anchors refer to another obligation's date (for example, filing accounts counts from the AGM), but turning that into dependency lines would be inference. Nothing is drawn until an approved data model exists.
- **Blocked-task highlighting and cycle prevention.** These depend on dependencies.
- **Assignee filter on other pages.** The filter exists only on the calendar. The dashboard and My Compliance filters were not changed.
