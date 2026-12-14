# Phase 4 – Document generation engine

One engine produces every generated document. A template contains the document's wording and layout, a list of the records it uses, its required fields and its rules. Adding a document means adding a template version, configuring its data, and having it approved. The engine itself does not change.

## Architecture

| Service | Module | Responsibility |
|---|---|---|
| TemplateManagementService | `server/doc_templates.py` | Template library and versions, lifecycle (draft → under review → approved → deprecated → archived), validation, preview with fictional data, approval history |
| TemplateParserService | `server/docgen_lang.py` | Placeholder language: parsing, validation against the field catalogue, rendering and formatting |
| DocumentContextService | `server/docgen_context.py` | Field catalogue and the data of one company: profile, directors, shareholders (cap table on the document date), share capital, meeting, resolution, director change, share transaction, task, signatory. Every query is scoped to the company. |
| DocumentRenderingService | `server/docgen_docx.py`, `server/pdf.py` | Renders the template inside the Word XML; checks uploaded Word files; extracts the rendered document as blocks for the PDF and the on-screen preview |
| DocumentGenerationService | `server/docgen.py` | Choice of template version and mode, required data, rules, generation, storage in the repository, regeneration, reproduction, review workflow, edited uploads |
| Repository | `server/evidence.py`, `server/documents.py` | The existing document store (no second repository): files, versions, links to records, download audit |

The browser (`site/docgen.js`) shows what the server returns. It holds no template text and no legal rules.

## Templates

- Each template version is stored as a Word file. The file is content-addressed (`<database folder>/templates/<sha256>.docx`, mode 0600) and named by its hash, so its path cannot be guessed. A version can come from two sources:
  - **template text**, a short markup that is compiled to Word;
  - **an uploaded Word file**, which keeps its own formatting.
- Uploaded files are refused if they contain:
  - macros (`vbaProject`, `.docm`), ActiveX or embedded objects;
  - external relationships (other than hyperlinks) or attached templates;
  - DTD or entity declarations, or unsafe paths;
  - more than 5 MB, more than 400 parts, or more than 40 MB uncompressed.
- **Versions cannot change.** A version can be edited, or have a file uploaded, only while it is a draft. Database triggers also refuse content changes to a version that is not a draft, and refuse to delete it. A new version starts as a draft copy (minor `1.1` or major `2.0`), and a template has at most one draft at a time.
- **Approval**
  - Only a *template reviewer* can approve, and that reviewer may not have created or submitted the version.
  - Approval needs the reviewer's name and qualification, and the legal-reference status: *verified*, or *not applicable* when the template lists no references.
  - The version must still pass validation.
  - Approving a version deprecates the previously approved one.
  - The history records the reviewer, date, version, notes and legal-reference status.
- **Library seeding:** `server/template_library/library.json` and the `.tpl` files seed 13 built-in templates as version 1.0, **Under review**. Their wording is the Phase 4 wording. Nothing is approved by seeding; a qualified professional must approve each one in Template administration.

### Template language

| Feature | Syntax |
|---|---|
| Field | `{{company.legal_name}}`, `{{meeting.chair.full_name}}` |
| Formats | `{{meeting.date \| date:"DD Month YYYY"}}`, `\| time`, `\| number`, `\| inr` (₹1,50,000), `\| inr_words` (Rupees One Lakh Fifty Thousand only), `\| words`, `\| percent`, `\| upper`, `\| title`, `\| default:"…"`, `\| join`, `\| count`, `\| yesno` |
| Condition | `{{#if meeting.is_virtual}} … {{else}} … {{/if}}`, `{{#unless …}}`, comparisons `== != > < >= <=` |
| Repeating section | `{{#each directors}} {{full_name}} {{/each}}` (also inside table rows), `{{@index}}`, `{{@last}}`, `../` for the outer scope |

Placeholders split across Word runs keep the formatting of their first run. Paragraphs that held only tags and render empty are removed. Any `{{` left in the output stops generation.

The template text markup (compiled to Word) supports:
- `#` title, `##` subtitle, `###` heading;
- `>` note, `-` bullet;
- `@center`, `@right`, `@blank`, `@pagebreak`;
- `@table Head | Cols` with `| … |` rows and `@end`;
- `@sig` signature columns and `@end`;
- `**bold**`, `@header`, `@footer`;
- `@include` for the built-in shared parts.

The footer always shows "Page X of Y".

### Configuration (per version)

- `records`: the company records the document is made from, for example `{"slot": "meeting", "filter": {"status": ["held"]}}`.
- `inputs`: details the user types, with these types: text, textarea, date, number, money, select, bool, pick. Each input can have `required`, `show_when` and `required_when`.
- `required` / `optional`: field paths. `required` entries can carry a `when` condition and a plain-language `message`.
- `rules`:
  - `block` stops generation;
  - `warn` adds a warning;
  - `draft_label` adds a banner;
  - `range_count` checks a number range against a quantity.
- `effects`: `meeting.notice_prepared` sets the meeting's notice to "prepared". It is never set to "sent".
- `settings`: date format, document type.

Validation (Validate button, required before submission) checks:
- the metadata, and that the legal references are given;
- the safety of the Word file and the tag syntax;
- that each field exists in the catalogue and each repeating section has the right scope;
- that records are declared, along with the inputs, the conditions and the rules;
- that the template renders with fictional sample data.

## Generation

1. The founder chooses a template from the library, grouped by category. Only approved or under-review versions for the company type are offered.
2. The founder chooses the related records (their own company's only).
3. **Data review:** every field the template uses is shown as *available*, *missing* (required; generation is blocked, with where to fix it) or *optional – not recorded*.
4. The founder enters details: inputs, document date, place, signatory, repository category and name.
5. The founder generates. A DOCX and a PDF are made from the same rendered document and stored in the Document Repository. They are linked to the records used, the company, the director (for a director change) and the shareholder (for a certificate).

| Template version | Mode | Output |
|---|---|---|
| Approved | standard | no review banner |
| Under review | draft | "DRAFT – NOT LEGALLY REVIEWED" on every page |
| Deprecated (chosen explicitly) | exceptional | needs a reason and the `documents.template_exception` permission (owner or administrator); bannered |
| Documents made before the engine | legacy | kept as they were |

Documents of the fictional sample company always carry "FICTIONAL DEMO DOCUMENT – NOT A REAL COMPANY RECORD". These documents cannot be recorded as signed or filed.

**Generation record:** `generated_documents` stores:
- the template, version id and version label;
- the mode and banners;
- the inputs as JSON and a fingerprint of the printed values;
- the version chain (`root_id`, `version_no`, `superseded_at`).

`generated_document_inputs` stores each record reference, each typed input, and a fingerprint of every printed field.

**Reproduce** renders the document again from the original template version, with the recorded inputs and today's records. It reports whether the bytes are identical, or lists the fields whose source data changed. Output is deterministic, so identical data gives an identical file.

**Regenerate** makes the next version from current records (optionally from the latest template version). **Upload edited Word file** stores the user's edited DOCX as the next file version, rebuilds the PDF from it, marks the document as edited, and returns it to Draft. Earlier versions are kept in both cases.

## Review workflow

The statuses are generated, draft, under review, changes requested, approved, rejected, signed, filed and archived.

| Action | From | Permission |
|---|---|---|
| Save as draft | generated, changes requested | `documents.manage` |
| Submit for review | generated, draft, changes requested | `documents.manage` |
| Approve / request changes / reject (comments required for the last two) | under review | `documents.review` |
| Record as signed (date and names) | approved | `documents.manage` |
| Record filing (reference, date, and confirmation that the user holds the acknowledgement) | signed | `documents.manage` |
| Archive | any | `documents.manage` |

Signing and filing are recorded only as the user states them, and only for standard documents of a real company. The platform does not file with the MCA and does not check filing references. Every action is written to the document's review history and the audit log.

## Roles

| Role | Can |
|---|---|
| Owner, administrator (Company Admin) | everything, including exceptional use of a deprecated template |
| Compliance manager | generate, regenerate, submit; not approve |
| Legal professional | generate and review |
| Director | review (approve, request changes, reject); not generate |
| Viewer, auditor | read only |
| `platform_template_manager` (Keycloak realm role) | create templates and versions, edit drafts, upload Word files, validate, preview, submit, deprecate, archive |
| `platform_template_reviewer` (Keycloak realm role) | validate, preview, approve, request changes, reject (not their own versions) |
| `platform_super_admin` | both template roles (still not for a version they created or submitted) |
| `platform_support` | read-only template administration |

Template administration returns 404 to everyone else. All checks are made on the server. Company data is always looked up with the company id, so a record of another company, or of another organisation, is refused.

The realm roles are in `deploy/keycloak/legalops-realm.json`. `deploy/keycloak/setup_realm.py` adds them to an existing realm.

## Schema (version 6)

`db/docgen_schema.sql` holds `document_templates`, `document_template_versions`, `template_approval_history`, `generated_document_inputs` and `generated_document_reviews`.

`server/db.py` rebuilds `generated_documents` with the engine columns. Existing rows are kept as follows:
- they become *legacy* mode;
- the old *draft* review stays draft, and other reviewed states become approved;
- their files and links in the repository are unchanged.

Old `template_reviews` rows are copied into the history as `legacy_review`.

## API

Company:
- `GET /api/companies/{id}/templates`
- `GET|POST /templates/{TPL}` (`/check`)
- `POST /templates/{TPL}/generate`
- `GET /generated`, `GET /generated/{gid}`
- `POST /generated/{gid}/regenerate|reproduce|edited|save_draft|submit|approve|request_changes|reject|sign|file|archive`

Administration:
- `GET|POST /api/admin/templates`, `GET /api/admin/templates/{TPL}`, `POST /api/admin/templates/{TPL}/versions`
- `GET|PUT /api/admin/template-versions/{vid}`
- `GET|POST …/file`, `POST …/validate`, `GET …/preview[?format=docx|pdf]`
- `POST …/submit|approve|request_changes|reject|deprecate|archive`

## Mandatory tests

`tests/phase4/test_doc_engine.py` (30 tests, live HTTP server) and the existing suites.

| # | Requirement | Test |
|---|---|---|
| 1 | Create template | `test_01_create_template` |
| 2 | Upload template | `test_02_upload_docx_template`, `test_03_rejects_unsafe_word_files` |
| 3 | Validate placeholders | `test_04_validate_placeholders` |
| 4 | Reject invalid syntax | `test_05_invalid_syntax_cannot_be_submitted` |
| 5 | New template version | `test_06_new_version_and_previous_versions_kept` |
| 6 | Approve template | `test_07_approval_needs_reviewer_and_references`, `test_10_no_self_approval_and_roles`, `test_11_request_changes_and_reject_template` |
| 7 | Prevent unapproved generation | `test_08_unapproved_templates_cannot_make_standard_documents`, `test_54_deprecated_template_needs_an_exceptional_reason` |
| 8 | Preserve previous versions | `test_06…`, `test_09_locked_versions_are_immutable` |
| 9–12 | Company, director, shareholder, meeting data | `test_20_company_director_shareholder_meeting_mapping` |
| 13 | Resolution data | `test_21_resolution_mapping` |
| 14 | Missing required fields | `test_22_missing_required_data_blocks_generation`, `test_documents_api.test_required_fields_are_never_omitted`, `test_integration` (CIN) |
| 15 | Optional fields | `test_23_optional_and_conditional_sections` |
| 16 | Repeating sections | `test_20…` (one line per shareholder and director) |
| 17 | Conditional sections | `test_23…` |
| 18 | Cross-company access | `test_24_records_of_another_company_are_refused`, `test_documents_api.test_records_of_one_company_cannot_be_used_in_another` |
| 19–20 | DOCX, PDF | `test_30_docx_and_pdf_from_the_same_content` |
| 21 | Template formatting | `test_31_word_formatting_is_preserved` (bold placeholder split across runs, italic text kept) |
| 22 | Rendering errors | `test_32_render_errors_are_reported` |
| 23 | Incomplete documents not shown as complete | `test_22…` (nothing stored), `test_08…` (watermarked draft), `test_40…` (sample never signed) |
| 24 | Generation records | `test_33_generation_record_and_reproduction` |
| 25 | Reproduce | `test_33…`, `test_43…` (edited documents are reported as not reproducible) |
| 26–29 | Submit, request changes, approve, reject | `test_40_submit_request_changes_approve`, `test_41_reject` |
| 30 | Saved to repository | `test_42_saved_in_the_repository` |
| 31 | Document versions | `test_43_regenerate_and_edited_upload_keep_versions` |
| 32 | Role permissions | `test_50_viewer_is_read_only`, `test_51_director_reviews_but_does_not_generate`, `test_52_compliance_manager_generates_but_cannot_approve`, `test_10…`, `test_documents_api.test_template_review_status` |
| 33–36 | Repository, directors, shareholders, meetings and resolutions | `tests/phase4/test_governance.py`, `test_documents_api.py`, `test_integration.py`, `test_cap_table.py` |
| 37 | Phases 1–3 | `tests/phase2/run_all.sh` (Phase 1 engine and build QA, Phase 2, Phase 3) |
| 38 | Multi-company isolation | `test_53_other_organisations_see_nothing`, `tests/tenancy/test_isolation.py` |

The browser test `tests/browser/run_phase4_test.sh` covers:
- the wizard from a meeting, through the data review, conditional input, generation, preview and downloads, to submission and change requests;
- the blocked generation;
- template administration, from creation, editing, validation and preview to submission, refused self-approval, and approval by a second reviewer.

## Acceptance status

Criteria 1–20 are met in code and tests, with one exception: **no built-in template is approved yet.** Each of the 13 is "Under review" and produces watermarked drafts until a qualified professional approves it in Template administration. That approval cannot be done by the software.

## Known limitations

- The PDF is a plain rendering of the document's structure (headings, paragraphs, lists, tables, signature blocks), not a pixel copy of Word's layout. Use the DOCX where the exact layout matters.
- A logo or other picture placed in an uploaded Word template is kept in the generated DOCX, but the PDF does not show pictures. Embedded objects (spreadsheets, OLE packages) are refused.
- Reproduction compares against current records. When records changed, it lists the changed fields and does not rebuild the old data.
