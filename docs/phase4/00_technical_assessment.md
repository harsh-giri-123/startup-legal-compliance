# Phase 4 – Technical assessment

Written before any Phase 4 code. Records what exists, what is reused, and the decisions taken.

## 1. What exists (inspected)

| Area | Implementation | Phase 4 use |
|---|---|---|
| Auth, sessions, CSRF | `server/store.py`, `server/api.py` (session cookie, CSRF header, login throttling) | Reused unchanged |
| Organisations and roles | `organisation_members.access_role`: administrator, compliance_manager, director, contributor. Checked in `server/access.py` (`PERMS`, `require`, `Denied` → 403). | Extended: new `read_only` role and governance/document permissions |
| Multi-company | `companies.organisation_id`; `store.company_for()` returns 404 outside the organisation | Every Phase 4 route goes through it |
| Company profile | `companies` + `store.update_company` | "Company Overview" = the existing company profile page |
| Directors | `company_directors` (name, DIN, designation, appointment/cessation date, email, status active/resigned/removed, resident flag). Feeds facts (`DIRECTOR_APPOINTED/RESIGNED`, minimum/resident director rules) and Phase 3 director-event tasks (`dir-<id>-appointed/resigned`). | **Extended in place**; no second director table |
| Shareholders | `company_shareholders` (name, type, shares, %, acquisition date). Feeds facts (ownership completeness, corporate shareholder). | **Kept as the party list**. Shares and % become a cache derived from the new transaction ledger. |
| Financials | `company_financial_profiles` per FY | Read only (paid-up capital shown next to issued shares) |
| Applicability | `server/facts.py` → `server/assessment.py` (Phase 1 decision trees, unchanged). Events come from questionnaire answers and director records. | Unchanged rules. Effective corporate records become an additional *event source*, the same way director records already are. |
| Tasks | `server/tasks.py` `sync()` with event tasks per director, or one per FY for questionnaire events | Extended: one task per recorded allotment, transfer, resolution and auditor appointment, with anchors taken from the record |
| Evidence/files | `evidence` table + `server/evidence.py` (content sniffing, 10 MB, 0600 files outside the web root, soft delete, audited download/preview) | **Extended into the document repository**: task becomes optional, versions are kept, links to any record. Same storage. |
| Notifications | `server/notify.py` | Reused for governance events (task generation already notifies) |
| History/audit | `compliance_history` (task level), `audit_log` (security) | Reused. New `corporate_events` table for company-level events. |
| Sample data | `server/sample.py` (Nexora, Alpha), removable, marked | Extended with governance records for Nexora |
| UI | `site/app.js` (router, views), `phase2.js` (account mode), `phase3.js` (tasks). Light/dark themes, `.card/.row/.pill/.stack` components. | New `site/phase4.js` using the same components and patterns |
| Phase 1 local mode | "Meetings & resolutions", "Company documents" and "Templates" views in `app.js` (browser storage) | Untouched. Static mode keeps working. |

## 2. Gaps found

1. **No quorum rule in the knowledge base.** There are thresholds for minimum and maximum directors, but nothing for quorum, notice periods or general-meeting quorum.
2. **The director KYC deadline rule (DL-KYC v2) is marked Needs-Verification.** No KYC date may be shown.
3. **No document templates exist.** The Phase 1 "Templates" page says "coming in the next phase".
4. **Evidence must belong to a task** (`task_id NOT NULL`), and replacing a file deletes the old one.
5. **Shareholding is a single editable number/percentage per shareholder.** There are no classes and no history.

## 3. Decisions

| # | Decision |
|---|---|
| D1 | **Directors.** `company_directors` gets new columns: phone, category, executive status, nominee details, DIN status, KYC status, KYC updated date. Date of birth, residential address and identity documents are **not collected**: no current feature needs them, and the DIR-12 filing itself is prepared by the professional. |
| D2 | **Director appointments and resignations** go through `director_events` with statuses proposed → approved internally → effective → filed. A proposal creates **no** director record. Only an *effective* appointment activates the director, which in turn triggers reassessment and Phase 3 tasks. Resigned directors are never deleted. |
| D3 | **Shares.** New tables `share_classes`, `share_transactions`, `share_transaction_parties` and `shareholding_snapshots`. Current holdings are calculated only from **effective** transactions. `company_shareholders.number_of_shares` and `shareholding_percentage` are rewritten from the ledger after every effective transaction, so the Phase 2 facts keep working unchanged. Once a ledger exists, Phase 2 forms can no longer edit share numbers directly. |
| D4 | **Migration of shares (as built).** Existing share counts are **not** turned into ledger entries automatically. The Shareholders page shows the counts already on file and asks the founder to **"Confirm as opening shareholding"**: one effective opening-balance transaction per holder, in a default "Equity shares" class, recorded as a corporate event and audited. Until then, allotments and transfers are refused with an explanation. A company with no share counts starts the ledger with an opening balance or a first allotment. Percentages are never turned into share counts. (The plan said "automatic where every holder has a count". It was changed so that no legal register is created without the founder confirming it.) |
| D5 | **Meetings, resolutions and minutes** get new tables. Minutes are versioned and start as **DRAFT – SUBJECT TO REVIEW**. Generated text never becomes final automatically: draft → in review → approved → signed copy uploaded. |
| D6 | **Documents.** The `evidence` table is rebuilt (migration) so that `task_id` is optional, with new columns for title, repository category, version number, root/previous version, `superseded_at`, source (upload, generated, sample) and template reference. Replacing a file now **keeps** the old version. `document_links` connects one file to many records (director, director event, shareholder, transaction, meeting, resolution, task, corporate event). The files stay in the same storage. |
| D7 | **Corporate events.** A single `server/corporate_events.py` service, used by every module, runs these steps in one transaction: validate → record event (unique dedupe key) → update the register → reassess (`store.reassess` → `assessment.run` + `tasks.sync`) → link documents → company history and audit. Any failure rolls the whole thing back. |
| D8 | **Feeding applicability.** Effective allotments, transfers and approved resolutions in the current financial year add the same event codes the questionnaire uses (for example `ALLOTMENT_PRIVATE_PLACEMENT`, `SHARE_TRANSFER`, `SPECIAL_RESOLUTION`), with provenance `records:…`. No decision tree, threshold or deadline rule changes. Which resolution subject maps to which event code is product configuration in `server/governance_rules.py`, and is shown to admins. |
| D9 | **Quorum and notice rules** go in `server/governance_rules.py`. Each rule carries its statutory source (s.174(1), s.103(1)(b), s.173(3), s.101(1) of the Companies Act, 2013), a version, research status "Verified-Statute" and legal review "Pending". |
| D10 | **When quorum is evaluated.** Only when the company has confirmed what its Articles say about quorum, and nothing on the agenda needs interested-director handling. Otherwise the app shows **Manual Review Required** (with the statutory minimum as information). Video-conference attendance at general meetings is always Manual Review. |
| D11 | **Templates.** `server/doc_templates.py` is a central registry: id, name, category, company types, legal provisions, version, effective date, fields, conditional sections, formats, review status and sources. Every shipped template is **Under Legal Review**, because no Company Secretary has approved them. Platform admins can record a review decision (approve or deprecate, with reviewer name and date) in `template_reviews`. Unapproved templates generate only drafts watermarked "DRAFT – NOT LEGALLY REVIEWED". Complex templates (allotment, transfer, auditor) also show a professional-review warning. |
| D12 | **Output formats.** DOCX is written with the standard library (`zipfile` + WordprocessingML). The PDF writer (`server/pdf.py`) is extended with headings, multiple pages and page numbers. No new dependencies. |
| D13 | **Roles.** New `read_only` role. New permissions: `governance.manage` and `documents.manage` (administrator, compliance manager), `minutes.approve` (administrator, compliance manager) and `templates.review` (platform admin only). Directors see everything and can add notes; read-only users cannot change anything, notes included. |
| D14 | **Navigation (Part 10).** My Company (Company Overview, Directors, Shareholders) · Governance (Meetings, Resolutions) · Documents (Document Repository, Document Generator) · Compliance (My Compliance, Compliance Calendar) · Settings. **Home and Compliance History stay** at the top and under Compliance so no Phase 3 function is lost. `#people` and `#my-documents` redirect. |
| D15 | **DIN/KYC.** Statuses are Verified, Pending verification, KYC required and Review required. "Verified" can only be set when a supporting document (DIN letter / KYC acknowledgement) is linked. KYC dates come only from the Phase 3 task for OB-ANN-008, which shows no date while its rule is unverified. |

## 4. Reused vs new

**Reused:**
- auth and roles (`access.py`);
- `store.company_for`/`editable`/`reassess`;
- `assessment.run`;
- `tasks.sync`;
- evidence storage and sniffing;
- `notify`;
- `compliance_history`/`audit_log`;
- the PDF writer;
- the sample-data loader;
- the UI shell, router, dialogs and form helpers (`P2.lib`).

**New:**
- `db/phase4_schema.sql`;
- `server/governance_rules.py`, `corporate_events.py`, `directors.py`, `shares.py`, `meetings.py`, `documents.py`, `doc_templates.py`, `docx.py`, `api_p4.py`;
- `site/phase4.js`;
- `tests/phase4/`.

## 5. Risks

- **Evidence table rebuild.** Done in `db.migrate` with foreign keys off, inside a transaction, copying every row. It is tested on a copy of production before the server restarts.
- **Ledger vs Phase 2 edits.** Blocked with a clear message once a ledger exists. Contact details stay editable.
- **Templates are not approved.** Stated everywhere a template is used. Criterion 20 ("generated using approved templates") is met by the approval mechanism, but real approval needs a Company Secretary.
