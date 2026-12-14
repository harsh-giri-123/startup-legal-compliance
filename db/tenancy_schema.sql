-- Schema version 5: multi-tenancy, Keycloak identities, roles and permissions, company access, invitations.
-- Applied by server/db.py migrate() after the Phase 2-4 schema files. See docs/tenancy/01_database_schema.md.
-- The organisation is the tenant (organisations / organisation_members are extended, not duplicated).
-- users and organisation_members are rebuilt by db._upgrade_tenancy() from the two CREATE TABLE statements marked
-- "rebuilt" below; every other statement here is idempotent.

-- ---------------------------------------------------------------- rebuilt: users (no passwords)
CREATE TABLE IF NOT EXISTS users (
  id                TEXT PRIMARY KEY,
  keycloak_user_id  TEXT UNIQUE,                         -- the token's "sub"; NULL until the first Keycloak sign-in
  email             TEXT NOT NULL UNIQUE,                -- lower case; refreshed from the token at sign-in
  email_verified    INTEGER NOT NULL DEFAULT 0 CHECK (email_verified IN (0,1)),
  name              TEXT NOT NULL,
  status            TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended','deactivated')),
  platform_roles    TEXT NOT NULL DEFAULT '',            -- space separated realm roles from the last verified token
  last_login_at     TEXT,
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);

-- ---------------------------------------------------------------- rebuilt: tenant memberships
CREATE TABLE IF NOT EXISTS organisation_members (
  id               TEXT NOT NULL UNIQUE,
  organisation_id  TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  user_id          TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  access_role      TEXT NOT NULL REFERENCES roles(id),
  company_scope    TEXT NOT NULL DEFAULT 'assigned' CHECK (company_scope IN ('all','assigned')),
  status           TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
  invited_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,                      -- joined_at
  updated_at       TEXT NOT NULL,
  PRIMARY KEY (organisation_id, user_id),
  CHECK (access_role NOT IN ('tenant_owner','tenant_admin') OR company_scope = 'all')
);
CREATE INDEX IF NOT EXISTS ix_members_user ON organisation_members(user_id);

-- ---------------------------------------------------------------- roles and permissions
CREATE TABLE IF NOT EXISTS roles (
  id           TEXT PRIMARY KEY,
  label        TEXT NOT NULL,
  description  TEXT NOT NULL,
  scope        TEXT NOT NULL CHECK (scope IN ('platform','tenant','company')),
  rank         INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
  id                   TEXT PRIMARY KEY,
  label                TEXT NOT NULL,
  module               TEXT NOT NULL,
  tenant_configurable  INTEGER NOT NULL CHECK (tenant_configurable IN (0,1))
);

-- platform defaults, rewritten from server/rbac.py at every migrate()
CREATE TABLE IF NOT EXISTS role_permissions (
  role_id        TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission_id  TEXT NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
  PRIMARY KEY (role_id, permission_id)
);

-- per-tenant changes to the defaults (only tenant_configurable permissions; never owner/admin roles)
CREATE TABLE IF NOT EXISTS tenant_role_permissions (
  organisation_id  TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  role_id          TEXT NOT NULL REFERENCES roles(id),
  permission_id    TEXT NOT NULL REFERENCES permissions(id),
  effect           TEXT NOT NULL CHECK (effect IN ('grant','revoke')),
  updated_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  updated_at       TEXT NOT NULL,
  PRIMARY KEY (organisation_id, role_id, permission_id)
);

-- ---------------------------------------------------------------- company access
-- target of the composite foreign keys below: a company can only be referenced together with its own tenant
CREATE UNIQUE INDEX IF NOT EXISTS ux_companies_org_id ON companies(organisation_id, id);

CREATE TABLE IF NOT EXISTS company_memberships (
  id               TEXT PRIMARY KEY,
  organisation_id  TEXT NOT NULL,
  company_id       TEXT NOT NULL,
  user_id          TEXT NOT NULL,
  role_id          TEXT REFERENCES roles(id),          -- NULL = the member's organisation role
  created_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,
  UNIQUE (company_id, user_id),
  FOREIGN KEY (organisation_id, company_id) REFERENCES companies(organisation_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organisation_id, user_id) REFERENCES organisation_members(organisation_id, user_id) ON DELETE CASCADE,
  CHECK (role_id IS NULL OR role_id NOT IN ('tenant_owner','tenant_admin'))
);
CREATE INDEX IF NOT EXISTS ix_company_members_user ON company_memberships(user_id, organisation_id);

-- ---------------------------------------------------------------- invitations
CREATE TABLE IF NOT EXISTS tenant_invitations (
  id               TEXT PRIMARY KEY,
  organisation_id  TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  email            TEXT NOT NULL,                      -- lower case
  role_id          TEXT NOT NULL REFERENCES roles(id),
  company_scope    TEXT NOT NULL CHECK (company_scope IN ('all','assigned')),
  token_hash       TEXT NOT NULL UNIQUE,               -- sha256 of the emailed token; the token is never stored
  status           TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','cancelled','declined')),
  invited_by       TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL,
  expires_at       TEXT NOT NULL,
  last_sent_at     TEXT,
  send_count       INTEGER NOT NULL DEFAULT 0,
  accepted_by      TEXT REFERENCES users(id) ON DELETE SET NULL,
  accepted_at      TEXT,
  closed_by        TEXT REFERENCES users(id) ON DELETE SET NULL,
  closed_at        TEXT,
  CHECK (role_id NOT IN ('tenant_owner','tenant_admin') OR company_scope = 'all')
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_invitation_pending ON tenant_invitations(organisation_id, email) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS ix_invitation_email ON tenant_invitations(email, status);

CREATE TABLE IF NOT EXISTS invitation_companies (
  invitation_id    TEXT NOT NULL REFERENCES tenant_invitations(id) ON DELETE CASCADE,
  organisation_id  TEXT NOT NULL,
  company_id       TEXT NOT NULL,
  role_id          TEXT REFERENCES roles(id),
  PRIMARY KEY (invitation_id, company_id),
  FOREIGN KEY (organisation_id, company_id) REFERENCES companies(organisation_id, id) ON DELETE CASCADE,
  CHECK (role_id IS NULL OR role_id NOT IN ('tenant_owner','tenant_admin'))
);

-- ---------------------------------------------------------------- OIDC sign-in in progress (10 minutes)
CREATE TABLE IF NOT EXISTS oidc_login_states (
  id             TEXT PRIMARY KEY,                     -- sha256 of the state parameter
  nonce          TEXT NOT NULL,
  code_verifier  TEXT NOT NULL,
  binding_hash   TEXT NOT NULL,                        -- sha256 of the browser-binding cookie set with the redirect
  return_to      TEXT,
  created_at     TEXT NOT NULL,
  expires_at     TEXT NOT NULL
);

-- ---------------------------------------------------------------- audit log is append-only
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE INDEX IF NOT EXISTS ix_audit_org ON audit_log(organisation_id, at);
