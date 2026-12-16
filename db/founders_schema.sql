-- Schema v9: proposed founder ownership (Shareholders → Founder Ownership Setup, Stage 1).
-- A planning record only. It is never read by the share ledger, the cap table or the applicability engine:
-- percentages here are intentions, not shares. Converting a plan records an initial allotment through the
-- existing share ledger (server/shares.py) and links it here; the plan itself is kept unchanged.

CREATE TABLE IF NOT EXISTS founder_ownership_plans (
  id                        TEXT PRIMARY KEY,
  company_id                TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  version_no                INTEGER NOT NULL,                 -- one row per saved version (Stage 1 keeps one current version)
  status                    TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','proposed','confirmed','converted')),
  template_key              TEXT CHECK (template_key IN ('solo','two','three','four','custom')),
  current_step              INTEGER NOT NULL DEFAULT 1 CHECK (current_step BETWEEN 1 AND 4),
  converted_transaction_id  TEXT REFERENCES share_transactions(id) ON DELETE SET NULL,
  converted_at              TEXT,
  converted_by              TEXT REFERENCES users(id) ON DELETE SET NULL,
  conversion_json           TEXT,                             -- date, face value, total and per-founder shares used at conversion
  created_by                TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at                TEXT NOT NULL,
  updated_at                TEXT NOT NULL,
  UNIQUE (company_id, version_no)
);
CREATE INDEX IF NOT EXISTS ix_founder_plans_company ON founder_ownership_plans(company_id);

CREATE TABLE IF NOT EXISTS founder_ownership_allocations (
  id                    TEXT PRIMARY KEY,
  plan_id               TEXT NOT NULL REFERENCES founder_ownership_plans(id) ON DELETE CASCADE,
  company_id            TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  position              INTEGER NOT NULL,
  full_name             TEXT NOT NULL,
  founder_type          TEXT NOT NULL DEFAULT 'individual' CHECK (founder_type IN ('individual','corporate')),
  email                 TEXT,
  phone                 TEXT,
  founder_role          TEXT CHECK (founder_role IN ('ceo','cto','coo','cofounder','other')),
  ownership_percentage  REAL NOT NULL DEFAULT 0 CHECK (ownership_percentage >= 0 AND ownership_percentage <= 100),
  shareholder_id        TEXT REFERENCES company_shareholders(id) ON DELETE SET NULL,   -- an existing shareholder record, or the one created at conversion
  created_at            TEXT NOT NULL,
  updated_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_founder_alloc_plan ON founder_ownership_allocations(plan_id, position);
