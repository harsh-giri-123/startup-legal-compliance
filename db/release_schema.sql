-- Schema v7: application releases, categorised release notes, corrections and the deployment registry.
-- Platform-level records (not tenant data): no organisation_id, reachable only through /api/admin/* (platform roles)
-- and, for published releases, the read-only version information every signed-in user sees.
--
-- Guarantees enforced here, not only in the application:
--   * a published release and its notes can never be changed or deleted (corrections are appended as amendments);
--   * version numbers are unique; a release is never deleted once published;
--   * deployment records are never deleted; every correction is kept with its reason.

CREATE TABLE IF NOT EXISTS app_releases (
  id                 TEXT PRIMARY KEY,
  version            TEXT NOT NULL UNIQUE,
  major              INTEGER NOT NULL CHECK (major >= 0),
  minor              INTEGER NOT NULL CHECK (minor >= 0),
  patch              INTEGER NOT NULL CHECK (patch >= 0),
  release_type       TEXT NOT NULL CHECK (release_type IN ('major','minor','patch')),
  release_name       TEXT NOT NULL,
  release_date       TEXT NOT NULL,
  summary            TEXT,
  status             TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
  version_source     TEXT NOT NULL DEFAULT 'suggested' CHECK (version_source IN ('suggested','manual','imported')),
  manual_reason      TEXT,
  created_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_by_name    TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  published_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  published_by_name  TEXT,
  published_at       TEXT,
  UNIQUE (major, minor, patch),
  CHECK (status = 'draft' OR published_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_app_releases_order ON app_releases(major DESC, minor DESC, patch DESC);

CREATE TABLE IF NOT EXISTS app_release_notes (
  id          TEXT PRIMARY KEY,
  release_id  TEXT NOT NULL REFERENCES app_releases(id),
  category    TEXT NOT NULL CHECK (category IN ('feature','improvement','bug_fix','security','breaking','migration','known_issue')),
  position    INTEGER NOT NULL,
  text        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_app_release_notes ON app_release_notes(release_id, category, position);

-- Corrections to a published release: appended, never edited, never deleted.
CREATE TABLE IF NOT EXISTS app_release_amendments (
  id               TEXT PRIMARY KEY,
  release_id       TEXT NOT NULL REFERENCES app_releases(id),
  note             TEXT NOT NULL,
  reason           TEXT NOT NULL,
  created_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_by_name  TEXT,
  created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_deployments (
  id                TEXT PRIMARY KEY,
  ref               TEXT NOT NULL UNIQUE,
  application       TEXT NOT NULL,
  target            TEXT NOT NULL,          -- a server or customer environment NAME; never an address or credential
  environment       TEXT NOT NULL CHECK (environment IN ('production','staging','development','test')),
  version           TEXT NOT NULL,
  release_id        TEXT REFERENCES app_releases(id),
  previous_version  TEXT,
  deployed_at       TEXT NOT NULL,
  status            TEXT NOT NULL CHECK (status IN ('in_progress','active','superseded','rolled_back','failed')),
  build_number      TEXT,
  commit_hash       TEXT,
  build_time        TEXT,
  notes             TEXT,
  source            TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual','api')),
  recorded_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  recorded_by_name  TEXT,
  recorded_at       TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_app_deployments_target ON app_deployments(target, environment, deployed_at);

CREATE TABLE IF NOT EXISTS app_deployment_changes (
  id               TEXT PRIMARY KEY,
  deployment_id    TEXT NOT NULL REFERENCES app_deployments(id),
  changes_json     TEXT NOT NULL,
  reason           TEXT NOT NULL,
  changed_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  changed_by_name  TEXT,
  changed_at       TEXT NOT NULL
);

-- ---------------------------------------------------------------- immutability
CREATE TRIGGER IF NOT EXISTS trg_release_published_no_update BEFORE UPDATE ON app_releases
WHEN OLD.status = 'published' BEGIN SELECT RAISE(ABORT, 'published releases are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_published_no_delete BEFORE DELETE ON app_releases
WHEN OLD.status = 'published' BEGIN SELECT RAISE(ABORT, 'published releases are never deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_notes_no_insert BEFORE INSERT ON app_release_notes
WHEN (SELECT status FROM app_releases WHERE id = NEW.release_id) = 'published' BEGIN SELECT RAISE(ABORT, 'published releases are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_notes_no_update BEFORE UPDATE ON app_release_notes
WHEN (SELECT status FROM app_releases WHERE id = OLD.release_id) = 'published' BEGIN SELECT RAISE(ABORT, 'published releases are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_notes_no_delete BEFORE DELETE ON app_release_notes
WHEN (SELECT status FROM app_releases WHERE id = OLD.release_id) = 'published' BEGIN SELECT RAISE(ABORT, 'published releases are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_amendments_no_update BEFORE UPDATE ON app_release_amendments
BEGIN SELECT RAISE(ABORT, 'amendments are append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_release_amendments_no_delete BEFORE DELETE ON app_release_amendments
BEGIN SELECT RAISE(ABORT, 'amendments are append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_deployments_no_delete BEFORE DELETE ON app_deployments
BEGIN SELECT RAISE(ABORT, 'deployment records are never deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_deployment_changes_no_update BEFORE UPDATE ON app_deployment_changes
BEGIN SELECT RAISE(ABORT, 'deployment history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_deployment_changes_no_delete BEFORE DELETE ON app_deployment_changes
BEGIN SELECT RAISE(ABORT, 'deployment history is append-only'); END;
