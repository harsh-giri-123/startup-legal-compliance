# Phase 4 – API

All routes are under `/api/companies/{company}` and need a signed-in member of the company's organisation. A company in another organisation returns **404**. Writes need the CSRF header, and also the listed permission (otherwise **403**). Validation errors return **422** with `{"error": "...", "fields": {field: message}}`.

| Area | Routes | Permission for writes |
|---|---|---|
| Directors | `GET /directors`, `GET /directors/{id}`, `POST /board`, `PUT /board/{id}`, `POST /board/{id}/resign`, `POST /director-events/{id}/{approve\|effective\|file\|withdraw}` | `governance.manage` |
| Shareholders | `GET /shareholders[?as_of=]`, `GET /shareholders/history`, `GET /shareholders/{id}`, `POST /share-register/holders`, `PUT /share-register/holders/{id}` | `governance.manage` |
| Share transactions | `POST /share-transactions`, `POST /share-transactions/opening`, `POST /share-transactions/{id}/{approve\|effective\|withdraw}` | `governance.manage` |
| Share classes | `POST /share-classes`, `PUT /share-classes/{id}` | `governance.manage` |
| Meetings | `GET/POST /meetings`, `GET/PUT /meetings/{id}`, `POST /meetings/{id}/agenda/{add\|edit\|delete\|reorder\|outcome}`, `PUT /meetings/{id}/attendance`, `POST /meetings/{id}/status/{held\|cancel\|notice_prepared\|notice_sent}`, `POST /meetings/{id}/minutes/{generate\|save\|submit\|approve\|signed}` | `governance.manage`; approving minutes needs `minutes.approve` |
| Governance settings | `GET/PUT /governance` | `governance.manage` |
| Resolutions | `POST /resolutions`, `GET/PUT /resolutions/{id}`, `POST /resolutions/{id}/{submit\|approve\|reject\|execute\|withdraw}` | `governance.manage` |
| Corporate events | `GET /corporate-events` | – |
| Documents | `GET /documents?search=&category=&doc_type=&record_type=&record_id=&date_from=&date_to=&sort=`, `GET /documents/records`, `GET /documents/{id}`, `POST /documents?name=&doc_type=&category=&title=&description=&replaces=&link_type=&link_id=` (raw file body), `POST /documents/{id}/links`, `POST /documents/{id}/unlink` | `documents.manage` |
| Files | `GET /evidence/{id}/download`, `GET /evidence/{id}/preview` (Phase 3 routes, now covering every document version) | `view` |
| Templates | `GET /templates`, `GET /templates/{TPL-…}[?record_id=]` (prefill), `POST /templates/{TPL-…}/generate`, `PUT /generated/{id}` (review status of a generated draft) | `documents.manage` |
| Platform admin | `GET /api/admin/templates`, `PUT /api/admin/templates/{TPL-…}` `{status, reviewer_name, notes}` | platform admin only (404 for everyone else) |

The Phase 2 routes `POST/PUT/DELETE /directors` and `/shareholders` are unchanged, and the company profile form still uses them. Once a share ledger exists, the Phase 2 shareholder save keeps the ledger's share counts and changes only the contact details.

## Share ledger and cap table

The full route list (cap table on a date, history, compare, snapshots, reconcile, reports, transaction register and lifecycle) is in `08_share_ledger.md` section 4. Manual adjustments and reversals need `shares.correct` (administrators).
