# Manual-testing tenants (local development only)

Three demo organisations, six demo companies and ten real Keycloak users on a **local** stack. They let you click through
every role by hand. Nothing here touches production, and the scripts refuse to run unless both Keycloak and the app are on a
loopback address.

Passwords are generated at run time. They are written only to `test-credentials.local.md` in the repository root, which is
git-ignored and has mode 0600. They never appear in source, logs or these docs.

## What gets created

| Tenant | Companies | Users (role → companies) |
|---|---|---|
| Acme Technologies | Acme Technologies Pvt Ltd, Acme Innovations Pvt Ltd | Alice Owner (Tenant Owner → all) · Bob Admin (Tenant Admin → all) · Charlie Manager (Compliance Manager → both) · David Employee (Compliance Employee → Acme Technologies) |
| Corporate Compliance Associates | Zenith Solutions, BlueOrbit Technologies, NexGen Systems (all Pvt Ltd) | Emily Owner (Tenant Owner → all) · Frank Legal (Legal Professional → Zenith, BlueOrbit) · Grace Auditor (Auditor → Zenith) |
| Greenfield Ventures | Greenfield Ventures Pvt Ltd | Henry Owner (Tenant Owner → all) · Ian Director (Company Director → Greenfield) · Jane Viewer (Viewer → Greenfield) |

All emails are `firstname.role@test.local`, for example `alice.owner@test.local`.

How it is built: everything goes through the real system.

- **Keycloak users** are created in the shared `legalops` realm.
  - Not one realm per tenant.
  - No tenant roles in Keycloak.
  - Users are enabled, their email is verified, and they have no pending required actions.
  - Passwords are permanent (non-temporary), so manual testing is not interrupted by password-reset prompts.
- **App accounts** are created by the app when each person first signs in through the real OIDC flow. It links the
  Keycloak `sub` to the app user at that sign-in.
- **Organisations and companies** are created by the owners through the app API.
- **Memberships** come from invitations sent by the owner and accepted by the invitee with their own verified sign-in. The
  application database stays the only authority for membership and company access.
- **Company data** is synthetic and labelled `DEMO DATA`.
  - The nature of business and registered address carry the label, and every director and shareholder name ends in `(DEMO)`.
  - No CIN is set.
  - DINs use the `99xxxxxx` range, far above any DIN issued so far.
- **Compliance states are never written directly.**
  - Questionnaire answers, dates and events go in. The existing applicability engine and task generator decide what is
    Applicable, Not applicable, Conditional, Information required, pending or overdue.
  - The only explicit actions are real ones:
    - completing the Acme first board meeting and the Greenfield FY 2025-26 AOC-4, with dates;
    - appointing a director at Zenith, which triggers DIR-12;
    - allotting shares at BlueOrbit, which triggers PAS-3;
    - scheduling a Greenfield board meeting;
    - uploading one document to Zenith.
  - Where the engine says it needs information (DIR-3 KYC, NexGen's unknown facts), the item stays that way.

## Run it

Start the local stack. Keycloak runs from `var/dev/` (git-ignored); see [05_local_development.md](05_local_development.md)
for the realm import.

```sh
# 1. Keycloak on :8081 with the legalops realm (start-dev, see 05)
# 2. the app on :4190 with its own dev database
var/dev/run-app.sh            # LOT_OIDC_ISSUER=http://127.0.0.1:8081/realms/legalops, db var/dev/legalops-dev.db

# 3. create or refresh everything (resets the ten passwords and rewrites test-credentials.local.md)
KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=… APP_PORT=4190 python3 tests/support/seed_test_tenants.py

# 4. backend security, isolation and role checks with real sessions (134 checks)
KC_URL=http://127.0.0.1:8081 KC_ADMIN_PASSWORD=… APP_PORT=4190 python3 tests/support/verify_test_tenants.py

# 5. dashboard in a real headless browser, one account per role (screenshots in var/dev/screens/)
APP_PORT=4190 python3 tests/support/ui_check_test_tenants.py
```

The app allows 30 sign-in requests per 5 minutes from one IP address, and every login uses two of them. Back-to-back runs
therefore pause for a minute at a time; that is the rate limiter working, not a hang.

## What the checks cover

`verify_test_tenants.py` makes HTTP calls with each user's own session cookie and CSRF token. It never uses the page, so a
pass means the backend allowed or refused the request.

- **Sign-in and company lists:** every account signs in, and each sees exactly its own organisation and its allowed companies.
- **Isolation matrix:** the six-endpoint matrix from the task (company, tasks, dashboard, assessment, directors,
  shareholders).
  - Alice ↔ Zenith, Emily ↔ all three of her companies, Frank ↔ NexGen, Grace ↔ BlueOrbit, Henry, Ian ↔ other tenants,
    David ↔ Acme Innovations.
  - Jane's attempt to edit the company is refused, and the record is checked afterwards to confirm it did not change.
- **Tampered tenant ids:** reading, renaming or inviting into another tenant, and creating a company there through either
  route.
- **Tampered company and record ids:** another tenant's task id under the attacker's own company URL; edit, delete and
  complete; unassigned companies within the same tenant.
- **Document URLs:** download and preview of another tenant's file directly, through the attacker's own company URL, and
  through an unassigned company of the same tenant. An auditor cannot delete a document.
- **Reports and history:** 14 endpoints of another tenant (assessment report, calendar CSV, ICS and PDF, cap-table and
  transaction reports, compliance history, documents, meetings, ledger, events, members). Each is denied to the outsider
  and allowed to the owner.
- **Role changes:**
  - promoting yourself or others;
  - an admin demoting the owner or inviting an owner;
  - changing role permissions;
  - widening someone's company access;
  - granting access to another tenant's company;
  - inviting as a director;
  - a viewer or auditor changing tasks or company details.
- **Suspension:** a live session is refused immediately and comes back after re-activation.
- **Removal:** uses a temporary user who is deleted afterwards. A live session is refused immediately, and the old
  invitation cannot be reused.
- **Session controls:** no session gets 401; a request without the CSRF token gets 403; logout ends the session.

Results are written to `var/dev/verify-results.json`.

## Staging organisations on the live deployment

The same tenants can be created on a live deployment, as three separate organisations whose names end in "(Staging)". This
needs an explicit opt-in.

Run it on the server itself, because the Keycloak admin API is only reachable on loopback there:

```sh
SEED_TARGET=staging SEED_CONFIRM=staging-orgs APP_URL=https://<app host> KC_URL=http://127.0.0.1:8180 KC_ADMIN_PASSWORD=… \
  python3 tests/support/seed_test_tenants.py
SEED_TARGET=staging APP_URL=https://<app host> KC_URL=http://127.0.0.1:8180 KC_ADMIN_PASSWORD=… \
  python3 tests/support/verify_test_tenants.py
```

What this does and doesn't touch:

- **Real organisations are never read or changed.** Every call is made with a test user's own session, and a test user can
  only see their own staging organisation. The verify run proves this: each user's company list must match exactly.
- **Credentials** go to `test-credentials.staging.local.md` (git-ignored, mode 0600). Copy that file off the server and
  delete it there.
- **Removing them later:** delete the ten `@test.local` users in Keycloak. In the app, an owner can delete each staging
  company; each staging organisation then has no members, and nobody else ever had access to it.
