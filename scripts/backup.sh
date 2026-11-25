#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
mkdir -p .runtime/backups
VOLSH_BACKUP_ID=$(date -u +%Y%m%dT%H%M%SZ)
VOLSH_BACKUP_PATH="$PWD/.runtime/backups/$VOLSH_BACKUP_ID"
mkdir "$VOLSH_BACKUP_PATH"
/usr/lib/postgresql/16/bin/pg_dump -h "$PWD/.runtime/pg-socket" -p 18436 -Fc volshebnik -f "$VOLSH_BACKUP_PATH/database.dump"
mkdir -p .runtime/private
tar -czf "$VOLSH_BACKUP_PATH/media.tar.gz" media .runtime/media-manifest.json .runtime/media-originals .runtime/private
tar -czf "$VOLSH_BACKUP_PATH/config.tar.gz" .runtime/site.env .runtime/secret-key
(cd "$VOLSH_BACKUP_PATH" && sha256sum database.dump media.tar.gz config.tar.gz > SHA256SUMS)
printf 'Backup created: %s\n' "$VOLSH_BACKUP_PATH"
