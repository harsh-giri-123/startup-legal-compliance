# Application-wide UI consistency and readability: implementation report

Branch `ui-consistency` (from `doc-engine` eaaebcc). Front-end only.

Changed files:
- `site/index.html` (design system stylesheet)
- `site/calendar.css`
- `site/phase2.js` (markup of the Company profile view and one inline style)
- asset stamps

No server, API, schema, permission, compliance calculation, obligation or export code was touched. No dependency was added. The colour scheme is unchanged.

## 1. Pages audited

The audit was done with headless Chromium at 100% zoom, signed in as an organisation owner with the sample data loaded (Nexora Technologies). Every route below was captured at 1920, 1440, 1366 and 390 px, before and after the change, and its computed sizes were measured.

| Area | Routes |
|---|---|
| Home / Compliance dashboard | `#home` |
| My company | Company profile, Directors, Director detail, Shareholders (cap table) |
| Governance | Meetings, Meeting detail, Resolutions, Resolution detail, Corporate events, Event detail |
| Documents | Document repository, Document generator |
| Compliance | My Compliance (list), Task detail, Compliance calendar, Compliance history |
| Organisation and account | Organisation settings, Settings, Notifications, My account |

These were **not** inspected one by one, and only inherit the global token changes:
- the applicability questionnaire wizard (a single inline style was removed);
- the onboarding and create-company flows;
- every modal dialog (for example the edit forms, upload, reassign and "+N more");
- the release-management and platform-admin (org switcher) screens;
- the local (no sign-in) mode;
- the sign-in page;
- the 768 px tablet width. Tablet was checked only through the 1366 and 390 captures and the existing breakpoints, not with a separate 768 px capture.

## 2. Shared components modified

All of these live in the existing stylesheet in `site/index.html`. No component was replaced and no markup changed outside the Company profile.

- **Page shell:** `main` padding, `.wrap` width.
- **Headings and text:** `h1`–`h3`, `p`, `.lede`.
- **Containers:** `.card`, `.card.sub`, `.sec`, `.sech` (header row with actions), `.banner`, `.note`, `.grid3`.
- **Buttons:** `.btn`, `.btn.sm`, `.seg` (segmented control).
- **Small elements:** `.pill`, `.kv` (label/value pairs), `.row`.
- **Summary cards:** `.sum`/`.stat`/`.sum5`, `.progress`.
- **Forms:** inputs, selects and textareas, `.fld`, `.fgrid`, `.toolbar`.
- **Tables:** `th`, `td`, row hover, last-row border, and a right-aligned action column.
- **Dialogs:** radius only.
- **Dashboard and task page:** `.dash` and `.tdet` (dashboard workspace, obligations table `.obt`, the `.mini3` panels with the `.mlist` mini lists, and the task-detail sidebar).
- **Calendar page:** `.calpg` controls in `calendar.css`.

## 3. Global CSS tokens

These were added to the existing `:root`. They extend the current design system rather than adding a second one.

| Token | Value | Use |
|---|---|---|
| `--page-max` | 1600px | maximum content width |
| `--page-pad` | clamp(16px, 2.4vw, 32px) | horizontal page padding |
| `--fs-h1` / `--fs-h2` / `--fs-h3` | 26 / 19 / 16px | page title, section title, subsection |
| `--fs-body` | 15px | body text, inputs |
| `--fs-sm` / `--fs-xs` / `--fs-2xs` | 14 / 13 / 12px | table cells and buttons / headers, labels, pills / fine print |
| `--ctl-h` / `--ctl-h-sm` | 40 / 34px | input and button height, compact controls |
| `--r-card` / `--r-ctl` / `--r-sm` | 10 / 8 / 6px | radii |
| `--sp-1` … `--sp-8` | 4, 8, 12, 16, 20, 24, 32px | spacing scale |

The base rules now read from these tokens.

## 4. Page-specific improvements

**Company profile**
- The details use an auto-fill grid. At 1920 they sit in one row of six columns instead of a 3-column grid with a large empty area.
- The registered office spans two columns.
- The separate "Size category" card is folded into the company card as a sub-section. Its wording is unchanged.
- Long values such as the CIN wrap instead of overflowing on mobile.

**Directors / Shareholders**
- These pages benefit from the wider page, the table changes and smaller summary numbers (34px down to 24px), so the cards no longer dominate the page.

**Compliance dashboard (home)**

The layout stays dense:
- obligations table text 14px, headers 13px at 40px high, rows about 50px high;
- workspace controls 36px/14px;
- metrics 24px;
- page title 26px.

The obligation titles wrap to two lines instead of being cut off with an ellipsis. The table's minimum width went from 1000 to 880px and the Category column may wrap. Before, the Status column was cut off at 1366px; now every column is visible without scrolling.

In the "Recently completed" panel, the "Simulated" badge used to overlap the date. Now the title takes the first line and the badge and date sit on the second.

**Task detail**
- Title 24px, detail list 14px, inputs 36px/14px.

**Settings**
- Single text fields in cards are capped at 640px. Before, they stretched to about 1400px at 1920.
- The Governance form's Save button no longer stretches to the full width of its grid cell.

**Document repository**
- Dates, statuses and action buttons no longer wrap mid-cell.
- Cells are vertically centred.
- Actions are right-aligned.

**Compliance calendar**
- The calendar's own 1560px width override was removed, so it follows the shared page width.
- Calendar controls now use the shared sizes.

**Questionnaire**
- The inline `font-size:30px` on its heading was removed, so it uses the shared `h1` size.

## 5. Typography changes

| Element | Before | After |
|---|---|---|
| Page title `h1` | 40px on most pages (22–24px on the redesigned pages) | 26px everywhere (task detail 24px) |
| Section `h2` | 22px / 500 (dashboard 16px) | 19px / 600 (dashboard panels 17px) |
| Body | 16px | 15px |
| Table cells | 14px, padding 9px 8px, top-aligned (dashboard 13px) | 14px, padding 12px, vertically centred |
| Table headers | 13px, padding 8px, about 35px high (dashboard 12px, 34px high) | 13px, 40–44px high, no wrap |
| Inputs / selects | 44px / 16px (dashboard 32px / 13px) | 40px / 15px (dense dashboard and task controls 36px / 14px) |
| Buttons | 44px / 15px, radius 10px (dashboard 28px / 13px) | 40px / 14px, radius 8px; small and dashboard 34px / 14px |
| Pills / badges | 13px, fully rounded (dashboard 12px) | 13px, radius 6px (same as the dashboard's existing badges) |
| Summary numbers | 28–34px | 24px |
| Mobile ≤600px | — | h1 23px; inputs 16px (prevents iOS zoom on focus); buttons 42px tall |

## 6. Width changes

- `.wrap` max-width went from 1080px to `--page-max` (1600px). Page padding is fluid, from 16 to 32px.
- The per-page overrides were removed so that every page shares one width: `home` (1560px), `task` (1320px) and `calendar` (1560px).
- Long-form text is still limited for readability: paragraphs to 75ch, the lede to 90ch, and single form fields to 640px.

Measured content width:

| Viewport | Before | After |
|---|---|---|
| 1366px | about 1000px | about 1089px |
| 1440px | about 1057px | about 1089px |
| 1920px | 1080px | about 1600px |

At 1920px the 280px empty gutters on each side are gone.

## 7. Responsive improvements

- I measured horizontal overflow on all 21 routes at 1440 and at 390px.
  - At 1440: none.
  - At 390: none after the fix below. The base build also had none.
- I found and fixed one regression that my own change introduced: the CIN overflowed by 10px on the Company profile at 390px.
- At 1366, the dashboard obligations table no longer cuts off the Status column.
- On mobile the stacked table cards, two-column company details, single-column `.grid3` and 16px inputs were all checked in the 390 captures.

## 8. Regression results

These were run on the final tree with restamped assets:

- **Python suites** (`tests/phase2/run_all.sh`): all OK, 369 tests in total.

  | Suite | Tests |
  |---|---|
  | Phase 1 | 36 |
  | Phase 2 | 58 (1 skipped) |
  | Phase 3 | 51 |
  | Phase 4 | 104 |
  | Corporate events | 42 |
  | Tenancy | 60 |
  | Releases | 18 |

  Phase 1 build and QA also ran.
- **Browser suites:** all 9 passed (`phase3`, `account`, `sample_data`, `events`, `orgswitch`, `phase4`, `tenancy`, `auth`, `releases`). These run in headless Chromium against the full stack, and they cover the dashboard, calendar and timeline, task page, company and directors pages, the governance pages, the document engine and settings.
- **Before/after screenshots:** 21 routes at 1920, 1440, 1366 and 390 px.
  - At 1440 the computed sizes are consistent on every route: h1 26px, th 13px, td 14px, inputs 40px/15px (dashboard 36px/14px).
  - No route scrolls horizontally at 1440 or at 390 px.
- **Code untouched:** no JS behaviour changed. The only markup change is the layout of the Company profile, with the same fields and the same text.

## 9. Known remaining issues

- **Tablet width.** The 768px width was not captured on its own. Tables at that width rely on the existing `.scroll` horizontal scrolling or stacked-card fallback.
- **Dashboard Category column.** At 1366 the category wraps to two or three lines ("Event-based compliance"), so some rows are taller than 52px.
- **Duplicated "(simulated)" marker.** Completed sample tasks show "Done … (simulated)" in the date as well as a "Simulated" tag. This was there before and is content, not layout, so I left it.
- **Long titles in the dashboard mini lists.** They are still cut off with an ellipsis on one line by design. The full title is available on the task page.
- **Pages not inspected individually.** Dialogs, the questionnaire and the onboarding, release and platform-admin screens (see section 1) only received the global token changes and were not checked visually.
- **No reference screenshots.** The spec mentions screenshots, but none were provided, so the audit used my own before and after captures.
