# Organisation switcher for platform administrators (platform view)

Platform administrators (Keycloak realm role `platform_super_admin`) can open any active organisation from an **Organisation** menu in a bar at the top of the page. If they are a member of that organisation they act with their own membership. Otherwise they get a **read-only platform view**. No other role sees the menu.

## Why the backend changed

Before this change, every tenant check went through an active membership (`access.membership`), so a platform administrator could not see an organisation they had not joined. Opening any organisation therefore needed one new access path on the server. Adding memberships would have changed membership relationships, and trusting the browser would have broken isolation, so neither was used. Memberships, roles and the permissions of members are unchanged.

## Server

- **`access.platform_view(con, user_id, org_id)`** gives the platform view of an organisation, if the user qualifies. It is never stored. All of the following must hold:
  - the user is active;
  - the user currently holds `platform_super_admin`, as synced from Keycloak at sign-in;
  - the organisation is active;
  - the user is not a member of it.

  It is used only as a fallback when there is no membership, in `_company_role`, `tenant_perms`, `tenancy._tenant`, `store.list_companies` (one organisation only) and `GET /api/companies?tenant=`. Members are never routed through it, so nobody is downgraded or upgraded.
- **Permissions** come from `rbac.PLATFORM_VIEW_PERMS`, a fixed set that organisations cannot configure: the read permissions of a viewer, plus `tenant.users.read` and `audit_logs.read`.
- **Write guard (`api._platform_view_guard`):** every non-GET request under `/api/companies/{id}/…` or `/api/tenants/{id}/…` is refused with 403 (`reason: platform_view_read_only`) when the user reaches that organisation only through platform view. The check runs before the handler, so it does not rely on each module's permission checks. Platform administration routes (`admin=…`) are not affected.
- **Company creation and sample data** go through `tenant_for_create`, which still accepts memberships only.
- **API**
  - `GET /api/admin/organisations[?search=]` returns every organisation: id, name, status, company and member counts, and whether the administrator is a member. It returns no company or member data. Platform administrators only; everyone else gets 404.
  - `POST /api/admin/organisations/{id}/view` checks the organisation, records the switch in **that organisation's audit log** (`platform.view_organisation`) and returns its entry. A suspended or deactivated organisation gives 422.
  - `GET /api/auth/me?tenant={id}` adds the viewed organisation (`platform_view: true`) for a platform administrator. For anyone else the parameter is ignored. Re-opening a view is recorded as `platform.view_resumed`, at most every 30 minutes.

## Browser (`site/orgswitch.js`, `site/phase2.js`)

- **Same organisation context as before.** The choice is kept in `P2.tid` and `localStorage['lot.tenant']`. Switching uses `P2.switchTenant()`, which reloads the page, so no data, cache or pending request of the previous organisation survives. The session is kept; there is no new sign-in.
- **The choice belongs to the administrator who made it** (`lot.tenant.user`). It is never applied to another account on the same browser.
- **Start state.** A platform administrator with no organisation chosen gets "Choose an organisation". Nothing is loaded until they choose. The same applies when the remembered organisation has become unavailable, with an explanation.
- **The menu.** It has a search field and a scrollable list showing each organisation's status, membership and company count. Suspended organisations are shown but cannot be opened. The current organisation is marked, and keyboard use works (arrow keys, Enter, Escape). On narrow screens the bar sits under the mobile header and the menu fits the screen width.
- **Read-only marker.** The bar says "Platform view · read-only". Editing controls are hidden because the server reports read-only permissions; the server refuses writes regardless.

## Tests

- **`tests/tenancy/test_platform_view.py`** (8 tests, three organisations) covers:
  - list access by role, and search;
  - switching A, B and C with no records leaking between them;
  - read-only enforcement on company, organisation and member writes;
  - no downgrade in the administrator's own organisation;
  - audit entries;
  - ordinary users and platform support refused;
  - suspended organisations;
  - removal of the realm role.
- **`tests/browser/run_orgswitch_test.sh`** (end to end) covers:
  - three organisations with a director unique to each;
  - an ordinary owner seeing no menu;
  - the start state;
  - search and keyboard selection;
  - per-organisation isolation of directors;
  - refresh persistence;
  - a write refused by the server;
  - the phone layout;
  - an organisation that is no longer available;
  - no carry-over of another user's choice.
