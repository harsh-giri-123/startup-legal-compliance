-- Schema v7: central corporate events engine (server/corporate_events.py, event_processor.py, event_handlers.py).
-- corporate_events itself is rebuilt by db._upgrade_events() (lifecycle, legal effectiveness, reference numbers);
-- the tables below are new. All rows belong to one company; every query filters by company_id.

-- Per-subscriber processing of one published event (the outbox): written in the same transaction as the event,
-- worked off after commit and by the background worker. One row per (event, subscriber); a subscriber's work and the
-- row's "completed" mark commit together, so a subscriber never completes twice.
CREATE TABLE IF NOT EXISTS corporate_event_processing (
  id                 TEXT PRIMARY KEY,
  event_id           TEXT NOT NULL REFERENCES corporate_events(id) ON DELETE CASCADE,
  company_id         TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  subscriber_name    TEXT NOT NULL,
  processing_status  TEXT NOT NULL DEFAULT 'pending'
                       CHECK (processing_status IN ('pending','processing','completed','failed','not_required')),
  attempt_count      INTEGER NOT NULL DEFAULT 0,
  max_attempts       INTEGER NOT NULL DEFAULT 5,
  last_attempt_at    TEXT,
  completed_at       TEXT,
  error_kind         TEXT CHECK (error_kind IS NULL OR error_kind IN ('temporary','permanent')),
  error_message      TEXT,
  retry_after        TEXT,              -- failed + retry_after set: retried automatically; failed + NULL: needs an administrator
  locked_by          TEXT,
  locked_until       TEXT,              -- a claim that is not finished by then (crash) can be taken over
  result_json        TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  UNIQUE (event_id, subscriber_name)
);
CREATE INDEX IF NOT EXISTS ix_ceproc_due ON corporate_event_processing(processing_status, retry_after);
CREATE INDEX IF NOT EXISTS ix_ceproc_company ON corporate_event_processing(company_id, processing_status);

-- Immutable timeline of one event: lifecycle changes, subscriber results, retries, reversals.
CREATE TABLE IF NOT EXISTS corporate_event_history (
  id               TEXT PRIMARY KEY,
  event_id         TEXT NOT NULL REFERENCES corporate_events(id) ON DELETE CASCADE,
  company_id       TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  action           TEXT NOT NULL,
  previous_status  TEXT,
  new_status       TEXT,
  subscriber_name  TEXT,
  performed_by     TEXT REFERENCES users(id) ON DELETE SET NULL,
  comments         TEXT,
  metadata_json    TEXT,
  created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cehist_event ON corporate_event_history(event_id, created_at);
CREATE TRIGGER IF NOT EXISTS corporate_event_history_no_update BEFORE UPDATE ON corporate_event_history
BEGIN SELECT RAISE(ABORT, 'corporate_event_history is append-only'); END;
-- rows go only with their company or event (a sample company being removed); never on their own
DROP TRIGGER IF EXISTS corporate_event_history_no_delete;
CREATE TRIGGER corporate_event_history_no_delete BEFORE DELETE ON corporate_event_history
WHEN EXISTS (SELECT 1 FROM corporate_events WHERE id = OLD.event_id) AND EXISTS (SELECT 1 FROM companies WHERE id = OLD.company_id)
BEGIN SELECT RAISE(ABORT, 'corporate_event_history is append-only'); END;

-- Which subscriber responds to which event type. Seeded from server/event_registry.py at every start (new pairs are
-- added; an administrator's is_enabled choice is kept). Platform configuration: no company_id.
CREATE TABLE IF NOT EXISTS corporate_event_subscribers (
  id                  TEXT PRIMARY KEY,
  subscriber_name     TEXT NOT NULL,
  event_type          TEXT NOT NULL,
  is_enabled          INTEGER NOT NULL DEFAULT 1 CHECK (is_enabled IN (0,1)),
  configuration_json  TEXT,
  updated_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  UNIQUE (subscriber_name, event_type)
);

-- Records an event concerns or produced: the source record, the director, the meeting and resolution that approved it,
-- compliance tasks, recommended templates, generated documents, the event it corrects.
CREATE TABLE IF NOT EXISTS corporate_event_relationships (
  id                   TEXT PRIMARY KEY,
  event_id             TEXT NOT NULL REFERENCES corporate_events(id) ON DELETE CASCADE,
  company_id           TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  related_record_type  TEXT NOT NULL,
  related_record_id    TEXT NOT NULL,
  relationship_type    TEXT NOT NULL,
  label                TEXT,
  metadata_json        TEXT,
  created_by_subscriber TEXT,
  created_at           TEXT NOT NULL,
  UNIQUE (event_id, related_record_type, related_record_id, relationship_type)
);
CREATE INDEX IF NOT EXISTS ix_cerel_record ON corporate_event_relationships(company_id, related_record_type, related_record_id);

CREATE INDEX IF NOT EXISTS ix_corpevents_status ON corporate_events(company_id, status);
CREATE INDEX IF NOT EXISTS ix_corpevents_record ON corporate_events(company_id, related_record_type, related_record_id);
