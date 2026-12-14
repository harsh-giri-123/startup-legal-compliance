-- Document generation engine (schema v6): template library, immutable template versions, approval history,
-- generation inputs and the review history of generated documents. Generated files live in the existing document
-- repository (evidence + document_links); generated_documents (Phase 4) is extended in place by db._upgrade_docgen.

CREATE TABLE IF NOT EXISTS document_templates (
  id                        TEXT PRIMARY KEY,                -- stable key, e.g. TPL-BOARD-RES
  name                      TEXT NOT NULL,
  category                  TEXT NOT NULL,
  description               TEXT,
  document_format           TEXT NOT NULL DEFAULT 'docx_pdf' CHECK (document_format IN ('docx','pdf','docx_pdf')),
  applicable_company_types  TEXT NOT NULL DEFAULT '["PRIVATE_LIMITED","OPC"]',   -- JSON list
  legal_reference_json      TEXT NOT NULL DEFAULT '[]',
  current_version_id        TEXT,                            -- the approved version used for standard generation (NULL: none)
  is_builtin                INTEGER NOT NULL DEFAULT 0 CHECK (is_builtin IN (0,1)),
  archived_at               TEXT,
  created_by                TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at                TEXT NOT NULL,
  updated_at                TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_template_versions (
  id                        TEXT PRIMARY KEY,
  template_id               TEXT NOT NULL REFERENCES document_templates(id) ON DELETE CASCADE,
  seq                       INTEGER NOT NULL,
  version_number            TEXT NOT NULL,                   -- "1.0", "1.1", …
  status                    TEXT NOT NULL CHECK (status IN ('draft','under_review','approved','deprecated','archived')),
  source_kind               TEXT NOT NULL CHECK (source_kind IN ('markup','docx')),
  source_text               TEXT,                            -- markup source (built-in or text-edited templates)
  file_sha256               TEXT NOT NULL,                   -- the DOCX template, content-addressed under <db dir>/templates/
  file_name                 TEXT,
  placeholder_schema_json   TEXT NOT NULL DEFAULT '{}',      -- placeholders, sections and conditions found by the parser
  config_json               TEXT NOT NULL DEFAULT '{}',      -- records, inputs, required/optional fields, rules, settings
  metadata_json             TEXT NOT NULL DEFAULT '{}',      -- name, category, description, format, company types, legal references
  effective_from            TEXT,
  change_summary            TEXT,
  validation_json           TEXT,
  legal_reference_status    TEXT NOT NULL DEFAULT 'not_verified' CHECK (legal_reference_status IN ('not_verified','verified','not_applicable')),
  created_by                TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at                TEXT NOT NULL,
  updated_at                TEXT NOT NULL,
  submitted_by              TEXT REFERENCES users(id) ON DELETE SET NULL,
  submitted_at              TEXT,
  reviewed_by               TEXT REFERENCES users(id) ON DELETE SET NULL,
  reviewer_name             TEXT,                            -- the qualified professional, as recorded by the reviewer
  approved_at               TEXT,
  review_notes              TEXT,
  UNIQUE (template_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_tplver_template ON document_template_versions(template_id, seq);

-- A version's content can change only while it is a draft; approved, deprecated and archived versions are immutable.
CREATE TRIGGER IF NOT EXISTS tr_tplver_immutable BEFORE UPDATE ON document_template_versions
WHEN OLD.status != 'draft' AND (NEW.file_sha256 != OLD.file_sha256 OR NEW.config_json != OLD.config_json OR NEW.metadata_json != OLD.metadata_json
     OR COALESCE(NEW.source_text, '') != COALESCE(OLD.source_text, '') OR NEW.version_number != OLD.version_number)
BEGIN SELECT RAISE(ABORT, 'template version is locked'); END;
CREATE TRIGGER IF NOT EXISTS tr_tplver_no_delete BEFORE DELETE ON document_template_versions
WHEN OLD.status != 'draft' BEGIN SELECT RAISE(ABORT, 'template versions are kept'); END;

CREATE TABLE IF NOT EXISTS template_approval_history (
  id                        TEXT PRIMARY KEY,
  template_id               TEXT NOT NULL,
  template_version_id       TEXT REFERENCES document_template_versions(id) ON DELETE SET NULL,
  version_number            TEXT,
  user_id                   TEXT REFERENCES users(id) ON DELETE SET NULL,
  action                    TEXT NOT NULL,
  from_status               TEXT,
  to_status                 TEXT,
  comments                  TEXT,
  reviewer_name             TEXT,
  legal_reference_status    TEXT,
  at                        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tplhist ON template_approval_history(template_id, at);

CREATE TABLE IF NOT EXISTS generated_document_inputs (
  id                        TEXT PRIMARY KEY,
  generated_id              TEXT NOT NULL REFERENCES generated_documents(id) ON DELETE CASCADE,
  input_key                 TEXT NOT NULL,                   -- a record slot, an entered input, or a placeholder path
  input_value               TEXT,                            -- only for values entered for this document (JSON)
  value_sha256              TEXT,                            -- fingerprint of the value printed (reproduction check without copying personal data)
  source_type               TEXT NOT NULL,                   -- company, meeting, resolution, …, manual, system
  source_record_id          TEXT,
  is_manually_entered       INTEGER NOT NULL DEFAULT 0 CHECK (is_manually_entered IN (0,1)),
  created_at                TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_geninputs ON generated_document_inputs(generated_id);

CREATE TABLE IF NOT EXISTS generated_document_reviews (
  id                        TEXT PRIMARY KEY,
  generated_id              TEXT NOT NULL REFERENCES generated_documents(id) ON DELETE CASCADE,
  company_id                TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  user_id                   TEXT REFERENCES users(id) ON DELETE SET NULL,
  action                    TEXT NOT NULL,
  comments                  TEXT,
  from_status               TEXT,
  to_status                 TEXT,
  at                        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_genreviews ON generated_document_reviews(generated_id, at);
