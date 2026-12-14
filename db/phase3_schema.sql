-- Phase 3: compliance tasks, deadlines, evidence, notifications, history.
-- Same conventions as phase2_schema.sql. Legal content is never copied: tasks reference kb_obligation_keys and the
-- deadline rule id/version they were calculated with.

CREATE TABLE IF NOT EXISTS compliance_tasks (
  id                      TEXT PRIMARY KEY,
  company_id              TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  legal_obligation_id     TEXT NOT NULL REFERENCES kb_obligation_keys(obligation_id),
  applicability_assessment_id TEXT REFERENCES applicability_assessments(id) ON DELETE SET NULL,
  applicability_status    TEXT NOT NULL,          -- status of the obligation when the task was last synced
  period_key              TEXT NOT NULL,          -- 'once', 'first', '2026-27', '2026-H2', 'dir-<id>', 'review' ...
  task_title              TEXT NOT NULL,          -- founder title snapshot (display only)
  task_category           TEXT NOT NULL CHECK (task_category IN ('initial','annual','governance','event')),
  task_type               TEXT NOT NULL CHECK (task_type IN ('one_time','recurring','event','ongoing','precondition','review')),
  authority               TEXT NOT NULL CHECK (authority IN ('authoritative','information_required','professional_review')),
  financial_year          TEXT,
  period_label            TEXT,
  statutory_due_date      TEXT,                   -- NULL when no fixed date, an input is missing, or the rule is unverified
  internal_target_date    TEXT,
  deadline_state          TEXT NOT NULL CHECK (deadline_state IN ('computed','no_fixed_date','needs_event_date','review_required','not_applicable')),
  deadline_rule_id        TEXT,
  deadline_rule_version   INTEGER,
  deadline_json           TEXT,                   -- calculation steps and explanation (server generated)
  anchors_json            TEXT,                   -- trigger dates: {"allotment_date": "2026-11-02", ...}
  trigger_event           TEXT,
  trigger_event_id        TEXT,                   -- e.g. director record id
  trigger_date            TEXT,
  kb_version              TEXT NOT NULL,
  status                  TEXT NOT NULL DEFAULT 'not_started' CHECK (status IN
                            ('not_started','in_progress','waiting_for_documents','ready_for_review','completed','not_required')),
  status_reason           TEXT,
  hold_reason             TEXT,                   -- set when the obligation now needs information / professional review
  priority                TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('high','medium','low')),
  assigned_user_id        TEXT REFERENCES users(id) ON DELETE SET NULL,
  assigned_director_id    TEXT REFERENCES company_directors(id) ON DELETE SET NULL,
  evidence_policy         TEXT NOT NULL DEFAULT 'optional' CHECK (evidence_policy IN ('required','optional')),
  evidence_categories     TEXT,                   -- JSON list: any one of these satisfies 'required'
  completed_on            TEXT,                   -- date the work was done (as reported)
  completed_at            TEXT,                   -- when it was recorded
  completed_by            TEXT REFERENCES users(id) ON DELETE SET NULL,
  completion_source       TEXT CHECK (completion_source IN ('user','questionnaire','sample')),
  filing_reference        TEXT,                   -- SRN etc. as entered by the user (never verified by the platform)
  verification_status     TEXT NOT NULL DEFAULT 'self_reported' CHECK (verification_status IN ('self_reported','professionally_verified')),
  verified_by             TEXT REFERENCES users(id) ON DELETE SET NULL,
  verified_at             TEXT,
  is_simulated            INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0,1)),
  generated_at            TEXT NOT NULL,
  created_at              TEXT NOT NULL,
  updated_at              TEXT NOT NULL,
  UNIQUE (company_id, legal_obligation_id, period_key)
);
CREATE INDEX IF NOT EXISTS ix_tasks_company ON compliance_tasks(company_id, status);
CREATE INDEX IF NOT EXISTS ix_tasks_due ON compliance_tasks(statutory_due_date);

CREATE TABLE IF NOT EXISTS task_notes (
  id          TEXT PRIMARY KEY,
  company_id  TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  task_id     TEXT NOT NULL REFERENCES compliance_tasks(id) ON DELETE CASCADE,
  user_id     TEXT REFERENCES users(id) ON DELETE SET NULL,
  note        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_notes_task ON task_notes(task_id);

-- append-only: every generation, deadline, assignment, status, evidence and applicability change
CREATE TABLE IF NOT EXISTS compliance_history (
  id              TEXT PRIMARY KEY,
  company_id      TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  task_id         TEXT REFERENCES compliance_tasks(id) ON DELETE CASCADE,
  user_id         TEXT REFERENCES users(id) ON DELETE SET NULL,   -- NULL = the system
  action          TEXT NOT NULL,
  previous_value  TEXT,
  new_value       TEXT,
  reason          TEXT,
  detail_json     TEXT,
  at              TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_chist_company ON compliance_history(company_id, at);
CREATE INDEX IF NOT EXISTS ix_chist_task ON compliance_history(task_id, at);

CREATE TABLE IF NOT EXISTS evidence (
  id                   TEXT PRIMARY KEY,
  company_id           TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  task_id              TEXT NOT NULL REFERENCES compliance_tasks(id) ON DELETE CASCADE,
  file_name            TEXT NOT NULL,             -- sanitised original name (display only)
  file_type            TEXT NOT NULL CHECK (file_type IN ('pdf','docx','xlsx','jpg','png')),
  file_size            INTEGER NOT NULL,
  sha256               TEXT NOT NULL,
  storage_reference    TEXT NOT NULL UNIQUE,      -- random id; the file lives outside the web root
  document_category    TEXT NOT NULL,
  description          TEXT,
  uploaded_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  uploaded_at          TEXT NOT NULL,
  verification_status  TEXT NOT NULL DEFAULT 'not_verified' CHECK (verification_status IN ('not_verified','verified','rejected')),
  verified_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
  is_sample            INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
  replaces_id          TEXT REFERENCES evidence(id) ON DELETE SET NULL,
  deleted_at           TEXT,
  deleted_by           TEXT REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_evidence_task ON evidence(task_id);
CREATE INDEX IF NOT EXISTS ix_evidence_company ON evidence(company_id);

CREATE TABLE IF NOT EXISTS notifications (
  id                 TEXT PRIMARY KEY,
  company_id         TEXT REFERENCES companies(id) ON DELETE CASCADE,
  user_id            TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  task_id            TEXT REFERENCES compliance_tasks(id) ON DELETE CASCADE,
  notification_type  TEXT NOT NULL CHECK (notification_type IN
                       ('deadline_reminder','overdue','task_generated','task_assigned','task_status','task_completed','legal_change','corporate_event')),
  title              TEXT NOT NULL,
  message            TEXT NOT NULL,
  dedupe_key         TEXT NOT NULL,
  scheduled_at       TEXT NOT NULL,
  sent_at            TEXT,
  read_at            TEXT,
  delivery_status    TEXT NOT NULL DEFAULT 'delivered',   -- in-app delivery; e-mail is tracked per channel below
  is_sample          INTEGER NOT NULL DEFAULT 0,
  created_at         TEXT NOT NULL,
  UNIQUE (user_id, dedupe_key)
);
CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id, read_at, created_at);

CREATE TABLE IF NOT EXISTS notification_deliveries (
  id               TEXT PRIMARY KEY,
  notification_id  TEXT NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
  channel          TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('pending','sent','failed','skipped')),
  attempts         INTEGER NOT NULL DEFAULT 0,
  last_error       TEXT,
  sent_at          TEXT,
  created_at       TEXT NOT NULL,
  UNIQUE (notification_id, channel)
);
CREATE INDEX IF NOT EXISTS ix_deliv_pending ON notification_deliveries(status, channel);

CREATE TABLE IF NOT EXISTS notification_preferences (
  user_id            TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  deadline_reminders INTEGER NOT NULL DEFAULT 1,
  reminder_days      TEXT NOT NULL DEFAULT '30,15,7,3,1',
  overdue_reminders  INTEGER NOT NULL DEFAULT 1,
  task_assignment    INTEGER NOT NULL DEFAULT 1,
  task_updates       INTEGER NOT NULL DEFAULT 1,
  legal_changes      INTEGER NOT NULL DEFAULT 1,
  corporate_events   INTEGER NOT NULL DEFAULT 1,
  email_enabled      INTEGER NOT NULL DEFAULT 0,
  due_soon_days      INTEGER NOT NULL DEFAULT 30,
  updated_at         TEXT NOT NULL
);

-- per-company sync bookkeeping for the worker
CREATE TABLE IF NOT EXISTS company_task_state (
  company_id      TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
  last_synced_on  TEXT,
  last_kb_version TEXT,
  updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_locks (
  name        TEXT PRIMARY KEY,
  holder      TEXT,
  expires_at  TEXT
);

CREATE TABLE IF NOT EXISTS job_runs (
  id           TEXT PRIMARY KEY,
  job          TEXT NOT NULL,
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  status       TEXT NOT NULL,
  detail_json  TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobruns ON job_runs(job, started_at);
