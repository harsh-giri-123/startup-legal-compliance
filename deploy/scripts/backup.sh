#!/usr/bin/env bash
# Backup of a Docker Compose deployment: application database + evidence (consistent online copy) and Keycloak's
# Postgres database. Usage: deploy/scripts/backup.sh [OUT_DIR]   (default deploy/backups). Keep copies off the server.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-backups}; STAMP=$(date -u +%Y%m%dT%H%M%SZ)
DC="docker compose -f docker-compose.prod.yml --env-file .env"
umask 077; mkdir -p "$OUT/$STAMP"
# 1. application: SQLite backup API inside the container, then copied out
NAME=$($DC exec -T app python3 -m server backup /data/backups | head -1 | tr -d '\r')
$DC cp "app:$NAME" "$OUT/$STAMP/app"
$DC exec -T app rm -rf "$NAME"
# 2. Keycloak: logical dump (users, credentials hashes, realm configuration)
$DC exec -T postgres pg_dump -U keycloak -d keycloak --format=custom > "$OUT/$STAMP/keycloak.pgdump"
# 3. checksums
(cd "$OUT/$STAMP" && find . -type f ! -name SHA256SUMS -exec sha256sum {} + > SHA256SUMS)
echo "backup written to deploy/$OUT/$STAMP"
