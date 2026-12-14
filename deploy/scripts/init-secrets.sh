#!/usr/bin/env bash
# Creates deploy/secrets/* and deploy/.env with fresh random values (never overwrites existing files).
# Fill in domains and SMTP settings in deploy/.env afterwards.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p secrets
rnd() { python3 -c "import secrets,sys; print(secrets.token_urlsafe(int(sys.argv[1])))" "$1"; }
[ -e secrets/session_key ] || rnd 48 > secrets/session_key
[ -e secrets/oidc_client_secret ] || rnd 32 > secrets/oidc_client_secret
[ -e secrets/postgres_password ] || rnd 24 > secrets/postgres_password
if [ ! -e .env ]; then
  sed -e "s|^KC_BOOTSTRAP_ADMIN_PASSWORD=.*|KC_BOOTSTRAP_ADMIN_PASSWORD=$(rnd 24)|" \
      -e "s|^KC_DB_PASSWORD=.*|KC_DB_PASSWORD=$(cat secrets/postgres_password)|" \
      -e "s|^LEGALOPS_CLIENT_SECRET=.*|LEGALOPS_CLIENT_SECRET=$(cat secrets/oidc_client_secret)|" \
      -e "s|=<secret>.*|=|" .env.example > .env
  echo "wrote deploy/.env: set APP_DOMAIN, AUTH_DOMAIN, ACME_EMAIL and SMTP values"
fi
chmod 600 secrets/* .env
echo "secrets ready in deploy/secrets (mode 600)"
