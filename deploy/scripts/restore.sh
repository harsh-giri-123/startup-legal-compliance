#!/usr/bin/env bash
# Restore a backup made by backup.sh. Usage: deploy/scripts/restore.sh BACKUP_DIR [--keycloak]
# The application restore keeps the replaced database and evidence as *.pre-restore-<time> inside the app volume.
# --keycloak also restores Keycloak's database (replaces all Keycloak users and settings with the backup's).
set -euo pipefail
cd "$(dirname "$0")/.."
B=${1:?backup directory}; KC=${2:-}
DC="docker compose -f docker-compose.prod.yml --env-file .env"
(cd "$B" && sha256sum -c SHA256SUMS)
read -r -p "Stop the application and restore from $B? Type RESTORE: " ok; [ "$ok" = RESTORE ] || exit 1
$DC stop app
$DC run --rm --no-deps -v "$(cd "$B/app" && pwd):/restore:ro" app python3 -m server restore /restore
if [ "$KC" = "--keycloak" ]; then
  $DC stop keycloak
  $DC exec -T postgres pg_restore -U keycloak -d keycloak --clean --if-exists < "$B/keycloak.pgdump"
  $DC start keycloak
fi
$DC start app
echo "restored; check the app, then remove the *.pre-restore-* copies when satisfied"
