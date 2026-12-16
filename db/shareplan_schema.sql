-- Schema v9: proposed ownership structures from the guided shareholding setup (server/share_setup.py).
-- Kept apart from the share ledger on purpose: no cap table, report, snapshot or the applicability engine reads this
-- table, so a proposal can never change actual ownership. Converting one records a normal initial allotment through
-- the ledger and links it here.
CREATE TABLE IF NOT EXISTS share_plans (
  id                        TEXT PRIMARY KEY,
  company_id                TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  name                      TEXT NOT NULL,
  status                    TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','converted','discarded')),
  data_json                 TEXT NOT NULL,          -- mode, totals and rows as calculated by the server
  notes                     TEXT,
  converted_transaction_id  TEXT REFERENCES share_transactions(id),
  created_by                TEXT REFERENCES users(id),
  created_at                TEXT NOT NULL,
  updated_by                TEXT REFERENCES users(id),
  updated_at                TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_share_plans_company ON share_plans(company_id, status);
