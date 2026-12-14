# Security testing report

Deliverable 10. Run date: **2026-12-14**. All results below are from the current working tree.

## Summary

| Suite | Tests | Result |
|---|---|---|
| Phase 1 engine, Phase 2, Phase 3, Phase 4 (regression) | 36 + 58 + 49 + 74 | all pass |
| Tenancy: OIDC, auth API, isolation, migration, backup | 46 | all pass |
| Browser (headless Chromium): account, Phase 3, Phase 4, sample data, **organisations (41 checks)** | 5 suites | all pass |
| Real Keycloak 26.7.4 end-to-end (`tests/keycloak/run_e2e.py`) | 44 checks | all pass |

The isolation fixture (`tests/tenancy/test_isolation.py`) has:

- **2 tenants and 4 companies:** tenant A with companies A1 and A2; tenant B with B1 and B2;
- **8 users:**
  - tenant A: admin, compliance manager (A1), legal professional (A2), employee (A2), auditor (A1), viewer (A1);
  - tenant B: owner, director.

## Mandatory tests (required before production)

| Requirement | Test | Result |
|---|---|---|
| Tenant A cannot access Tenant B's company, compliance records, uploaded documents or reports | `test_tenant_a_cannot_access_tenant_b_company_on_any_route` sweeps **every** `/api/companies/{id}/…` route and method in the route table with B's IDs. Also `…_compliance_records`, `…_documents` (evidence download, document files), `…_reports`, `test_listings_and_search_do_not_leak`. | pass: 404 everywhere, nothing listed |
| An employee cannot access an unassigned company | `test_employee_cannot_access_unassigned_company`; browser: "unassigned company refused by the API (404)" | pass |
| A viewer cannot modify compliance records | `test_viewer_cannot_modify` (task status, assignee, note; company edit and archive; creating companies; inviting) and `test_role_matrix` (evidence upload and verification by role) | pass: 403 |
| A removed user immediately loses access | `test_removed_or_suspended_user_loses_access_immediately` (the next request after removal or suspension); browser: suspended member sees no organisation, company 404 | pass |
| A user cannot change `tenant_id` in a request to reach another organisation | `test_tenant_id_in_requests_cannot_reach_another_organisation` (`tenant_id` in bodies, `?tenant=`, `/api/tenants/{B}` paths, creating a company in B, invitations into B) | pass: 404 |

## Authentication tests

| Area | Tests |
|---|---|
| Token validation | wrong issuer, audience, `azp` or `typ`; expired and not-yet-valid; `alg: none` and HS256 with the public key; tampered signature; RSA keys under 2048 bits; exact PKCS#1 encoding; ID-token nonce; logout-token event claim (`test_oidc.py`) |
| Login flow | user created without any password column; state single-use and bound to the browser that started it; replayed or forged code; cancel at Keycloak; `return_to` limited to local paths; unauthenticated API → 401 (`test_auth_api.py`) |
| Sessions | refresh before expiry; disabled Keycloak account → refresh fails → 401; suspended app account → 401 on the next request; logout revokes at Keycloak; back-channel logout ends the matching sessions; bearer tokens; linking only through a verified email |
| Real Keycloak | discovery, self-registration, email verification, bearer use, refresh, wrong password, logout, platform role through a group, TOTP enrolment and login (with OTP replay refused), invitation by email, back-channel logout, disabled account (`run_e2e.py`) |

## RBAC and tenant administration tests

- `test_role_matrix`: every role against representative actions.
- `test_owner_protections`: an admin cannot demote an owner or make one; the last owner cannot leave; nobody changes
  their own role.
- `test_configurable_role_permissions`: overrides apply to one organisation only, and owner, admin and platform
  permissions are refused.
- `test_platform_admin_routes_are_not_tenant_routes`.
- `test_invitations`:
  - expiry, cancel, decline;
  - resend (new token, old one dead); single use;
  - another user on the same email domain holding the link is refused (no domain matching);
  - an unverified email is refused;
  - duplicates, existing members and another tenant's company are refused;
  - company grants are applied;
  - only token hashes are stored.
- `test_multiple_tenants_and_switching`.
- `test_background_jobs_respect_membership`.
- `test_audit_log_is_append_only`: UPDATE and DELETE are refused by triggers, and details are redacted.

## Findings

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | **Pre-existing.** `DELETE /api/companies/{id}` (archive) had no permission check: any member of the organisation could archive a company. | High | **Fixed.** Now requires `company.delete` (owner and admin). Covered by `test_viewer_cannot_modify` and `test_role_matrix`. |
| 2 | **Pre-existing.** Passwords were hashed and stored by the app, with app-level lockout. | n/a | Replaced by Keycloak. The migration deletes the hashes. |
| 3 | Behind Docker networking the proxy is not on loopback, so rate limits would have keyed on the proxy's address. | Medium | Fixed: `LOT_TRUSTED_PROXIES`. |
| 4 | A disabled Keycloak user keeps an app session until the access token expires (≤ 5 min) if back-channel logout cannot reach the app. | Low | Accepted. The back-channel URL is configured, the refresh fails at expiry, and suspension inside the app is immediate. |

## Not covered (manual or external)

- Dependency and container image scanning (the app has no third-party Python dependencies; images are official
  Caddy, Keycloak and Postgres).
- External penetration test and TLS configuration scan of the deployed domains. Recommended before go-live.
- Load and DoS testing beyond the per-IP rate limits.
