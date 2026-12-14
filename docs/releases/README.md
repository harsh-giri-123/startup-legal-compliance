# Versioning and release management

Legally on Track has one version number, a catalogue of releases with categorised notes, and a registry of which
version runs on which server. Everyone signed in can see the version and the history (Settings → About). Only platform
administrators can manage releases and deployments (Administration → Release management).

## 1. Version numbers

Versions follow Semantic Versioning, `MAJOR.MINOR.PATCH`, with no prerelease or build suffix in the number itself.

| Change | Bump | Example |
|---|---|---|
| Incompatible change: removed or renamed feature, data model change users must act on, API break | MAJOR | 1.4.2 → 2.0.0 |
| New feature or improvement, backwards-compatible | MINOR | 1.4.2 → 1.5.0 |
| Bug fix, security fix, small correction | PATCH | 1.4.2 → 1.4.3 |

Rules the server enforces (server/version.py `kind_of_step`, server/releases.py):

- A version never goes down and is never reused. `version` and `(major, minor, patch)` are both UNIQUE in the database.
- A minor bump resets PATCH to 0, a major bump resets MINOR and PATCH to 0. A version that skips numbers is only accepted as a
  manual version (see §4), with a reason.
- The version must match the release type chosen (a "minor" release must be a minor step).
- Until the product is declared stable it stays at `0.x.y`. **1.0.0 is the first stable release** and is a deliberate
  decision, made by publishing a Major release from 0.x.
- Staging and development builds use the same version number as the release they are built from. They are told apart by
  the environment and build number, which are shown next to it: `v0.9.0 (staging, build 57)`. Production shows `v0.9.0`.

The history before release management (0.1.0 to 0.8.0) was reconstructed from the git log. It is imported once, into an
empty catalogue, marked "Imported from the git history".

## 2. The one source of the version

| What | Where | Who sets it |
|---|---|---|
| Application name, version, release name, release date | `release.json` (committed) | the developer cutting the release |
| Environment, build number, commit, build time | `build-info.json` (git-ignored), or environment variables | the deployer (by hand today, a CI job later) |

`release.json` is the single authoritative source of the version of the code. The server reads it at start-up
(server/version.py), and so do the About page and `/api/version`. A test checks that the newest release in the built-in
history matches it, so they cannot drift apart.

`build-info.json`, placed next to release.json on the server:

```json
{"environment": "staging", "buildNumber": "57", "commitHash": "125758a", "buildTime": "2026-12-14T10:00:00Z"}
```

The environment variables override it: `LOT_ENVIRONMENT` (production | staging | development | test),
`LOT_BUILD_NUMBER`, `LOT_COMMIT_HASH` (7–40 hex characters), `LOT_BUILD_TIME`. Values that do not fit are dropped, and
an unknown environment falls back to `development`. **Without them a server says "Development"**, so production must set
`LOT_ENVIRONMENT=production` (pm2 environment or build-info.json).

## 3. Cutting a release

1. Administration → Release management → **New release**. Choose Patch, Minor or Major. The next version is suggested
   from the newest published release.
2. Give it a name, the release date and the notes. Every category is optional, but a release needs a summary or at least
   one note. Categories: New features, Improvements, Bug fixes, Security, Breaking changes, Database changes, Known issues.
   One line per item; a leading `-` or `*` is removed.
3. Save. This is a **draft**. It can be edited or discarded. There is one draft at a time.
4. **Publish**, and tick the confirmation. The server checks the sequence again (another release may have been published
   since), and that the date is not in the future.
5. Update `release.json` to the same version, name and date, commit, and deploy.
6. Record the deployment (§5).

Once published, a release is **immutable**: the API refuses changes (422), and database triggers refuse UPDATE and DELETE
on the release and its notes, whatever the caller. A mistake is fixed with **Add a correction**: a note and a reason,
appended with who added it and when, and shown next to the original notes. Releases are never deleted.

## 4. Manual version entry

The suggested version can be replaced, for example to skip a number. A manual version must:

- be higher than every existing version,
- be a step of the release type chosen,
- be unused,
- come with a reason, which is stored with the release and in the audit log.

Only platform super administrators can create releases at all, so manual entry needs the same permission.

## 5. Deployment registry

Each record has:

- a reference (`DEP-001`, …);
- the application;
- the server's name and its environment;
- the version and its release;
- the previous version on that server (filled in automatically);
- the date;
- the status: in progress, active, superseded, rolled back or failed;
- optionally, the build number, commit and build time;
- notes;
- who recorded it, and whether by hand or through the API.

- A server is identified by a **name** ("Production 1", "Staging EU"). Addresses (IP addresses, URLs, user@host) are
  refused in the name and the notes, so infrastructure details do not end up in the registry. The registry itself is
  visible only to platform administrators.
- Only published releases can be recorded as deployed to production. Drafts may go to staging or development.
- Recording an active deployment marks the previous active one on the same server superseded, with a history entry.
- Records are never deleted. A correction needs a reason and is kept as a before/after entry in the record's history.

## 6. Access control

| | Signed-in user (any organisation role) | platform_support | platform_super_admin |
|---|---|---|---|
| About, version history, release notes | read | read | read |
| Release management, deployment registry | — (404) | read | read, create, publish, correct, record |

The admin routes check the platform realm role from the Keycloak token on the server (`admin=True` in server/api.py).
Organisation roles (owner, admin, …) are never consulted, so no organisation role can reach them. Other platform roles
(template manager, template reviewer) cannot either. The UI hides the controls too, but the server is what refuses.

Every change is in the audit log: `release.create`, `release.update`, `release.discard`, `release.publish`,
`release.amend`, `deployment.record`, `deployment.correct`. Releases also store created by and published by, with
timestamps.

## 7. Interface for future CI (Jenkins)

There is no CI integration, automatic deployment or pipeline. The following is the contract a CI job can use later.

**Read what a server runs**: `GET /api/version` (any authenticated caller):

```json
{"application": "Legally on Track", "version": "0.9.0", "display": "v0.9.0 (staging, build 57)",
 "release_name": "…", "release_date": "2026-12-20", "environment": "staging", "environment_label": "Staging",
 "build_number": "57", "commit_hash": "125758a", "build_time": "2026-12-20T09:58:00Z", "release": {…notes…}}
```

**Set the build metadata**: write `build-info.json` (or the `LOT_*` variables) at deploy time, as in §2.

**Record a deployment**: `POST /api/admin/deployments` with `Authorization: Bearer <access token>`:

```json
{"target": "Staging EU", "environment": "staging", "version": "0.9.0", "deployed_at": "2026-12-20",
 "status": "active", "build_number": "57", "commit_hash": "125758a", "build_time": "2026-12-20T09:58:00Z",
 "notes": "Deployed by job legal-app/57"}
```

The response is the record (201) with its `ref`. Records made with a bearer token are marked `source: "api"`. A failed
job can record `status: "failed"`, and `PUT /api/admin/deployments/{id}` with a `reason` can correct a record.

To wire it up later:

1. Create a Keycloak client with a service account.
2. Give the service account the `platform_super_admin` realm role, or a narrower role added for the purpose.
3. Link it to an app user, the same way as any platform administrator.
4. Test this on staging first.

Its secret belongs in the CI's credential store, never in the repository.

## 8. Files

| File | Purpose |
|---|---|
| release.json | the version of the code (single source) |
| server/version.py | parsing, bumping, sequencing rules; reads release.json, build-info.json, LOT_* |
| server/releases.py | catalogue, notes, publishing, corrections, deployment registry, imported history |
| server/api_releases.py | HTTP routes |
| db/release_schema.sql | tables and immutability triggers (schema version 7) |
| site/releases.js | Settings → About, Release management screens |
| tests/releases/test_releases.py | unit and API tests |
| tests/browser/run_releases_test.sh | end-to-end test in a browser |
