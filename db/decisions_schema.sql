-- Schema v10: company decisions and meeting sources (docs/phase4/11_decisions_resolutions.md).
-- New tables only, plus nullable columns on resolutions added by db.migrate (RESOLUTION_COLS). Nothing existing changes.

-- Where a decision came from: a manually recorded meeting, notes, an uploaded transcript or (later) a meeting provider.
-- Large content (transcripts, recordings) stays in the document repository (evidence); only references are kept here.
CREATE TABLE IF NOT EXISTS meeting_sources (
  id                     TEXT PRIMARY KEY,
  company_id             TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  meeting_id             TEXT REFERENCES meetings(id) ON DELETE SET NULL,
  source_type            TEXT NOT NULL CHECK (source_type IN ('manual','meeting_notes','uploaded_transcript','google_meet','microsoft_teams','zoom')),
  external_reference     TEXT,
  title                  TEXT,
  meeting_date           TEXT,
  participants_json      TEXT,
  transcript_document_id TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  recording_document_id  TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  processing_status      TEXT NOT NULL DEFAULT 'not_processed' CHECK (processing_status IN ('not_processed','queued','processing','ready_for_review','reviewed','failed')),
  created_by             TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at             TEXT NOT NULL,
  updated_at             TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_meeting_sources ON meeting_sources(company_id, meeting_id);

-- A company decision. Not a resolution: recording a decision as agreed never makes it formally approved.
CREATE TABLE IF NOT EXISTS company_decisions (
  id                  TEXT PRIMARY KEY,
  company_id          TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  ref_no              INTEGER NOT NULL,              -- per company; shown as DEC-001
  title               TEXT NOT NULL,
  description         TEXT,
  category            TEXT NOT NULL DEFAULT 'general',
  template_id         TEXT,                          -- server/resolution_templates.py, when one fits
  meeting_id          TEXT REFERENCES meetings(id) ON DELETE SET NULL,
  agenda_item_id      TEXT REFERENCES meeting_agenda_items(id) ON DELETE SET NULL,
  source_id           TEXT REFERENCES meeting_sources(id) ON DELETE SET NULL,
  source_excerpt      TEXT,                          -- the words a decision was taken from, for verification
  source_locator      TEXT,                          -- e.g. a timestamp or line range in the transcript
  origin              TEXT NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','extracted')),
  date_discussed      TEXT,
  status              TEXT NOT NULL DEFAULT 'agreed' CHECK (status IN ('identified','under_discussion','agreed','requires_approval','converted','completed','not_proceeding')),
  participants_json   TEXT,
  is_sample           INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at          TEXT NOT NULL,
  updated_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  updated_at          TEXT NOT NULL,
  UNIQUE (company_id, ref_no)
);
CREATE INDEX IF NOT EXISTS ix_decisions ON company_decisions(company_id, status);

-- Supporting documents of a decision. The files stay in the document repository (evidence, linked to the company);
-- this only records which of them support which decision.
CREATE TABLE IF NOT EXISTS decision_documents (
  decision_id  TEXT NOT NULL REFERENCES company_decisions(id) ON DELETE CASCADE,
  document_id  TEXT NOT NULL REFERENCES evidence(id) ON DELETE CASCADE,
  created_by   TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at   TEXT NOT NULL,
  PRIMARY KEY (decision_id, document_id)
);
