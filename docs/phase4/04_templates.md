# Phase 4 – Document templates

> **Superseded.** The templates now run on the document generation engine (`docs/phase4/09_document_engine.md`). Their definitions are in `server/template_library/` and they are managed in Template administration. The table below still describes what each built-in template covers.

The registry lives in `server/doc_templates.py` (`TEMPLATES`). Each entry has:
- id, name and category;
- company types (Private Limited, OPC);
- the record it is generated from;
- the legal provisions, each with a knowledge-base source id: SRC-001 is the Companies Act, 2013 with its Rules, and SRC-029 is the ICSI Secretarial Standards;
- version and effective date;
- fields (auto-filled from records, `required_if`, `show_if`);
- conditional sections;
- formats (DOCX and PDF);
- a "complex" flag, which adds a professional-review warning.

The browser never holds template text or legal rules. It renders the field list the server returns.

| Id | Document | Record | Main provisions |
|---|---|---|---|
| TPL-BOARD-NOTICE | Notice of Board meeting | meeting | s.173(3); SS-1 |
| TPL-AGENDA | Agenda | meeting | SS-1 / SS-2 |
| TPL-MINUTES | Minutes of meeting (from the approved minutes text) | held meeting | s.118; SS-1 / SS-2 |
| TPL-BOARD-RES | Board resolution, certified copy | board / circular resolution | s.179; s.175 |
| TPL-SH-RES | Shareholders' resolution, certified copy | ordinary / special resolution | s.114; s.102 |
| TPL-AUDITOR-APPT | Board resolution: appointment of auditor | – | s.139(6), s.139(1), s.141, Rule 4 |
| TPL-DIR-APPT | Board resolution: appointment of director | director event | s.161(1), s.152 |
| TPL-DIR-RESIGN-ACK | Board resolution: noting a resignation | director event | s.168(1) |
| TPL-SHARE-CERT | Share certificate | effective allotment / transfer | s.46; Rule 5 |
| TPL-ALLOTMENT | Board resolution: allotment of shares | allotment | s.62, s.42 |
| TPL-TRANSFER | Board resolution: approval of share transfer | transfer | s.56(1); Rule 11 |

## Review status

- **Default status.** Every template ships as **Under legal review**. A template becomes **Approved** only when a platform administrator records a review with the reviewer's name (`PUT /api/admin/templates/{id}`; Admin → Template review). The decision is stored in `template_reviews` with its time.
- **Deprecated templates** cannot be used.
- **Draft** is available for templates still being written.
- **Watermarks.** Output from a template that is not approved carries **"DRAFT – NOT LEGALLY REVIEWED"** in the header and on every page. Output from an approved template still carries **"DRAFT – SUBJECT TO PROFESSIONAL REVIEW"**. Nothing the generator produces is ever presented as final.
- **Generated documents** start with `review_status = draft`. The user records "reviewed by a professional" or "final – signed outside the platform" themselves.
- **Missing details.** Required details (CIN, registered office, auditor's FRN, video-conference details for a video meeting, and so on) are never left blank or invented. Generation stops with a field error instead.

## Output

- **DOCX** is written by `server/docx.py`: standard-library WordprocessingML, with a header, banner, and "Page X of Y" footer.
- **PDF** is written by `server/pdf.py` `render_blocks`: banner and header on every page, and page numbers.
- **Storage.** Both files are stored as repository documents with `source = 'generated'`, linked to the record. Generating a notice marks the meeting's notice as *prepared*. Sending is still recorded separately by the user.
