-- Phase 4: corporate governance and document management (schema version 3; share ledger v2 = version 4).
-- Extends the Phase 2/3 schema. Directors and shareholders reuse company_directors / company_shareholders
-- (new columns are added by server/db.py migrate()). The evidence table is extended into the document repository
-- by the same migration (task becomes optional, versions are kept).

-- ---------------------------------------------------------------- shares
CREATE TABLE IF NOT EXISTS share_classes (
  id             TEXT PRIMARY KEY,
  company_id     TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  class_name     TEXT NOT NULL,
  class_type     TEXT NOT NULL DEFAULT 'equity' CHECK (class_type IN ('equity','preference')),
  face_value     REAL CHECK (face_value IS NULL OR face_value > 0),
  voting_rights  TEXT,
  dividend_rights TEXT,
  other_terms    TEXT,
  is_default     INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)),
  is_sample      INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  -- share ledger v2 (older databases get these columns from db.migrate)
  class_code     TEXT,
  currency       TEXT DEFAULT 'INR',
  liquidation_preference TEXT,
  class_status   TEXT DEFAULT 'active',
  UNIQUE (company_id, class_name)
);

-- Share ledger v2 (schema version 4). Older databases are rebuilt into this layout by db._upgrade_share_ledger,
-- which reads this statement, so this is the single definition of the table.
CREATE TABLE IF NOT EXISTS share_transactions (
  id                    TEXT PRIMARY KEY,
  company_id            TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  ref_no                INTEGER NOT NULL,                      -- shown as SH-001, per company
  transaction_type      TEXT NOT NULL CHECK (transaction_type IN ('opening_balance','initial_allotment','allotment','transfer','correction',
                                                                  'reversal','buyback','cancellation')),
  transaction_date      TEXT NOT NULL,                         -- date the transaction was agreed / entered into
  effective_date        TEXT,                                  -- date it took legal effect (ownership changes from this date)
  share_class_id        TEXT NOT NULL REFERENCES share_classes(id),
  status                TEXT NOT NULL CHECK (status IN ('draft','proposed','approved','effective','rejected','withdrawn','reversed')),
  issue_method          TEXT CHECK (issue_method IN ('private_placement','rights','esop','bonus','subscriber','other')),
  face_value            REAL,                                  -- per share, copied from the class when recorded
  issue_price           REAL CHECK (issue_price IS NULL OR issue_price >= 0),
  premium_per_share     REAL,
  currency              TEXT NOT NULL DEFAULT 'INR',
  consideration_type    TEXT CHECK (consideration_type IN ('cash','other_than_cash','none')),
  consideration_amount  REAL CHECK (consideration_amount IS NULL OR consideration_amount >= 0),
  application_money_received_on TEXT,
  instrument_executed_on TEXT,          -- transfers: date the transfer deed (SH-4) was signed
  instrument_received_on TEXT,          -- transfers: date the company received it
  approval_details      TEXT,
  approval_date         TEXT,
  approved_by           TEXT REFERENCES users(id) ON DELETE SET NULL,
  resolution_id         TEXT REFERENCES resolutions(id) ON DELETE SET NULL,
  meeting_id            TEXT REFERENCES meetings(id) ON DELETE SET NULL,
  reference             TEXT,                                  -- the user's own reference (e.g. resolution number)
  notes                 TEXT,
  status_reason         TEXT,                                  -- why it was rejected, cancelled or reversed
  status_changed_by     TEXT REFERENCES users(id) ON DELETE SET NULL,
  status_changed_at     TEXT,
  reverses_id           TEXT REFERENCES share_transactions(id),
  request_id            TEXT,                                  -- client idempotency key: the same form submitted twice is one transaction
  is_sample             INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by            TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at            TEXT NOT NULL,
  updated_at            TEXT NOT NULL,
  effective_at          TEXT,
  effective_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  UNIQUE (company_id, ref_no),
  UNIQUE (company_id, request_id)
);
CREATE INDEX IF NOT EXISTS ix_sharetx_company ON share_transactions(company_id, status, transaction_date);

CREATE TABLE IF NOT EXISTS share_transaction_parties (
  id                     TEXT PRIMARY KEY,
  transaction_id         TEXT NOT NULL REFERENCES share_transactions(id) ON DELETE CASCADE,
  shareholder_id         TEXT NOT NULL REFERENCES company_shareholders(id),
  party_role             TEXT NOT NULL CHECK (party_role IN ('holder','allottee','transferor','transferee','increase','decrease')),
  quantity               INTEGER NOT NULL CHECK (quantity > 0),
  certificate_reference  TEXT,
  consideration_amount   REAL
);
CREATE INDEX IF NOT EXISTS ix_sharetxp_tx ON share_transaction_parties(transaction_id);

-- Derived records: the ledger is the source of truth. Snapshots are never edited; they can be reconciled against the ledger.
CREATE TABLE IF NOT EXISTS shareholding_snapshots (
  id              TEXT PRIMARY KEY,
  company_id      TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  effective_date  TEXT NOT NULL,
  transaction_id  TEXT REFERENCES share_transactions(id) ON DELETE CASCADE,
  total_shares    INTEGER NOT NULL,
  ownership_json  TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  snapshot_type   TEXT DEFAULT 'transaction',                   -- initial / transaction / periodic / manual
  class_totals_json TEXT,
  requested_by    TEXT
);
CREATE INDEX IF NOT EXISTS ix_snap_company ON shareholding_snapshots(company_id, effective_date);

-- ---------------------------------------------------------------- directors
CREATE TABLE IF NOT EXISTS director_events (
  id               TEXT PRIMARY KEY,
  company_id       TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  director_id      TEXT REFERENCES company_directors(id),        -- NULL while an appointment is only proposed
  event_type       TEXT NOT NULL CHECK (event_type IN ('appointment','resignation')),
  status           TEXT NOT NULL CHECK (status IN ('proposed','approved','effective','filed','withdrawn')),
  proposed_name    TEXT,
  details_json     TEXT,
  submission_date  TEXT,              -- resignation letter received
  effective_date   TEXT,
  designation      TEXT,
  reason           TEXT,
  resolution_id    TEXT REFERENCES resolutions(id) ON DELETE SET NULL,
  filing_reference TEXT,
  is_sample        INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_direvents ON director_events(company_id, director_id);

-- ---------------------------------------------------------------- meetings and resolutions
CREATE TABLE IF NOT EXISTS meetings (
  id                 TEXT PRIMARY KEY,
  company_id         TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  meeting_type       TEXT NOT NULL CHECK (meeting_type IN ('board','agm','egm')),
  title              TEXT NOT NULL,
  meeting_date       TEXT NOT NULL,
  start_time         TEXT,
  end_time           TEXT,
  venue              TEXT,
  mode               TEXT NOT NULL DEFAULT 'physical' CHECK (mode IN ('physical','video','hybrid')),
  chair_director_id  TEXT REFERENCES company_directors(id),
  status             TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','held','cancelled')),
  financial_year     TEXT,            -- AGM: the financial year whose accounts it adopts
  notice_status      TEXT NOT NULL DEFAULT 'not_prepared' CHECK (notice_status IN ('not_prepared','prepared','sent')),
  notice_sent_on     TEXT,
  notice_method      TEXT,
  is_sample          INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_meetings ON meetings(company_id, meeting_date);

CREATE TABLE IF NOT EXISTS meeting_agenda_items (
  id               TEXT PRIMARY KEY,
  meeting_id       TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
  position         INTEGER NOT NULL,
  title            TEXT NOT NULL,
  description      TEXT,
  interested_directors INTEGER NOT NULL DEFAULT 0 CHECK (interested_directors IN (0,1)),
  discussion       TEXT,
  decision         TEXT,
  voting_outcome   TEXT,
  responsible      TEXT,
  follow_up        TEXT,
  resolution_id    TEXT REFERENCES resolutions(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_agenda ON meeting_agenda_items(meeting_id, position);

CREATE TABLE IF NOT EXISTS meeting_attendees (
  id                 TEXT PRIMARY KEY,
  meeting_id         TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
  participant_type   TEXT NOT NULL CHECK (participant_type IN ('director','member','invitee')),
  director_id        TEXT REFERENCES company_directors(id),
  shareholder_id     TEXT REFERENCES company_shareholders(id),
  name               TEXT NOT NULL,
  designation        TEXT,
  attendance_status  TEXT NOT NULL DEFAULT 'not_recorded' CHECK (attendance_status IN ('not_recorded','present','absent','leave','not_applicable')),
  attendance_mode    TEXT CHECK (attendance_mode IN ('physical','video')),
  joined_at          TEXT,
  left_at            TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_attendees ON meeting_attendees(meeting_id);

CREATE TABLE IF NOT EXISTS meeting_minutes (
  id                  TEXT PRIMARY KEY,
  meeting_id          TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
  version             INTEGER NOT NULL,
  content             TEXT NOT NULL,
  review_status       TEXT NOT NULL CHECK (review_status IN ('draft','in_review','approved','signed')),
  change_note         TEXT,
  created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at          TEXT NOT NULL,
  approved_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
  approved_at         TEXT,
  signed_document_id  TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  UNIQUE (meeting_id, version)
);

CREATE TABLE IF NOT EXISTS resolutions (
  id               TEXT PRIMARY KEY,
  company_id       TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  meeting_id       TEXT REFERENCES meetings(id) ON DELETE SET NULL,
  resolution_type  TEXT NOT NULL CHECK (resolution_type IN ('board','circular','ordinary','special')),
  subject          TEXT NOT NULL,
  title            TEXT NOT NULL,
  content          TEXT,
  status           TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','awaiting_approval','approved','rejected','withdrawn','executed')),
  approval_date    TEXT,
  votes_for        INTEGER CHECK (votes_for IS NULL OR votes_for >= 0),
  votes_against    INTEGER CHECK (votes_against IS NULL OR votes_against >= 0),
  votes_abstain    INTEGER CHECK (votes_abstain IS NULL OR votes_abstain >= 0),
  reference        TEXT,
  is_sample        INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_resolutions ON resolutions(company_id, status);

-- ---------------------------------------------------------------- corporate events (central event log)
-- Schema v7 layout (db._upgrade_events rebuilds older tables). Lifecycle and processing: server/corporate_events.py;
-- processing rows, history, subscribers and relationships: db/events_schema.sql.
CREATE TABLE IF NOT EXISTS corporate_events (
  id                   TEXT PRIMARY KEY,
  company_id           TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  ref_no               INTEGER NOT NULL,          -- per company; shown as EV-00001
  event_type           TEXT NOT NULL,             -- server/event_registry.py
  event_category       TEXT NOT NULL,
  source_module        TEXT NOT NULL,
  event_date           TEXT NOT NULL,             -- when it happened (or was recorded, for a proposal)
  effective_date       TEXT,                      -- when it took legal effect (NULL while not effective)
  status               TEXT NOT NULL DEFAULT 'published' CHECK (status IN
                         ('draft','pending_confirmation','confirmed','published','processing','partially_processed','processed',
                          'failed','cancelled','reversed')),
  legal_effectiveness_status TEXT NOT NULL DEFAULT 'not_applicable' CHECK (legal_effectiveness_status IN
                         ('effective','not_effective','pending_review','not_applicable')),
  priority             TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low','medium','high','critical')),
  related_record_type  TEXT NOT NULL,             -- the source record
  related_record_id    TEXT NOT NULL,
  summary              TEXT NOT NULL,
  description          TEXT,
  payload_json         TEXT,
  outcome_json         TEXT,                      -- subscriber results (reassessment version, tasks created/updated, ...)
  dedupe_key           TEXT NOT NULL,             -- idempotency key
  correction_of_id     TEXT REFERENCES corporate_events(id) ON DELETE SET NULL,   -- this event reverses/corrects that one
  is_sample            INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by           TEXT REFERENCES users(id) ON DELETE SET NULL,
  confirmed_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
  confirmed_at         TEXT,
  published_at         TEXT,
  processed_at         TEXT,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL,
  UNIQUE (company_id, dedupe_key),
  UNIQUE (company_id, ref_no)
);
CREATE INDEX IF NOT EXISTS ix_corpevents ON corporate_events(company_id, event_date);

-- ---------------------------------------------------------------- documents
CREATE TABLE IF NOT EXISTS document_links (
  id           TEXT PRIMARY KEY,
  company_id   TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  document_id  TEXT NOT NULL REFERENCES evidence(id) ON DELETE CASCADE,
  record_type  TEXT NOT NULL CHECK (record_type IN ('task','director','director_event','shareholder','share_transaction',
                                                    'meeting','resolution','corporate_event','company')),
  record_id    TEXT NOT NULL,
  created_by   TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at   TEXT NOT NULL,
  UNIQUE (document_id, record_type, record_id)
);
CREATE INDEX IF NOT EXISTS ix_doclinks_record ON document_links(company_id, record_type, record_id);

CREATE TABLE IF NOT EXISTS generated_documents (
  id                TEXT PRIMARY KEY,
  company_id        TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  template_id       TEXT NOT NULL,
  template_version  INTEGER NOT NULL,
  template_status   TEXT NOT NULL,
  inputs_json       TEXT NOT NULL,
  docx_document_id  TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  pdf_document_id   TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  related_record_type TEXT,
  related_record_id TEXT,
  review_status     TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ('draft','professionally_reviewed','final')),
  is_sample         INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  created_by        TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS template_reviews (
  id                TEXT PRIMARY KEY,
  template_id       TEXT NOT NULL,
  template_version  INTEGER NOT NULL,
  review_status     TEXT NOT NULL CHECK (review_status IN ('draft','under_review','approved','deprecated')),
  reviewer_name     TEXT,
  reviewer_user_id  TEXT REFERENCES users(id) ON DELETE SET NULL,
  notes             TEXT,
  at                TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tplreviews ON template_reviews(template_id, template_version, at);

-- ---------------------------------------------------------------- company governance settings
CREATE TABLE IF NOT EXISTS company_governance (
  company_id                 TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
  articles_board_quorum      TEXT CHECK (articles_board_quorum IN ('statutory','higher','unknown')),
  articles_board_quorum_min  INTEGER CHECK (articles_board_quorum_min IS NULL OR articles_board_quorum_min >= 2),
  articles_member_quorum     TEXT CHECK (articles_member_quorum IN ('statutory','higher','unknown')),
  articles_member_quorum_min INTEGER CHECK (articles_member_quorum_min IS NULL OR articles_member_quorum_min >= 2),
  updated_by                 TEXT REFERENCES users(id) ON DELETE SET NULL,
  updated_at                 TEXT NOT NULL
);
