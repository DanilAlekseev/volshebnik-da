#!/bin/sh
# Restore into a NEW throwaway database, never overwrite production.
set -eu
umask 077
cd "$(dirname "$0")/.."
VOLSH_BACKUP=$(realpath "${1:?Supply a backup directory}")
VOLSH_RESTORE_DB="volshebnik_restore_$$"
VOLSH_CHECK_DIR=$(mktemp -d "$PWD/.runtime/restore-XXXXXX")
VOLSH_PG_BIN=/usr/lib/postgresql/16/bin
export PGHOST="$PWD/.runtime/pg-socket" PGPORT=18436
trap '"$VOLSH_PG_BIN/dropdb" --if-exists "$VOLSH_RESTORE_DB" >/dev/null; rm -rf "$VOLSH_CHECK_DIR"' EXIT
(cd "$VOLSH_BACKUP" && sha256sum -c SHA256SUMS)
"$VOLSH_PG_BIN/createdb" "$VOLSH_RESTORE_DB"
"$VOLSH_PG_BIN/pg_restore" --exit-on-error -d "$VOLSH_RESTORE_DB" "$VOLSH_BACKUP/database.dump"
"$VOLSH_PG_BIN/psql" -d "$VOLSH_RESTORE_DB" -c 'SELECT count(*) AS products FROM shop_product; SELECT count(*) AS inquiries FROM shop_inquiry;'
tar -xzf "$VOLSH_BACKUP/media.tar.gz" -C "$VOLSH_CHECK_DIR"
if [ -f "$VOLSH_BACKUP/config.tar.gz" ]; then
  tar -xzf "$VOLSH_BACKUP/config.tar.gz" -C "$VOLSH_CHECK_DIR"
  test -s "$VOLSH_CHECK_DIR/.runtime/site.env"
  test -s "$VOLSH_CHECK_DIR/.runtime/secret-key"
fi
PGDATABASE="$VOLSH_RESTORE_DB" .venv/bin/python - "$VOLSH_CHECK_DIR" <<'PY'
import hashlib,json,pathlib,sys
p=pathlib.Path(sys.argv[1]);m=json.loads((p/'.runtime/media-manifest.json').read_text())
for entry in m.values():
 assert hashlib.sha256((p/'media'/entry['path']).read_bytes()).hexdigest()==entry['sha256']
 if entry.get('source_path'):
  assert hashlib.sha256((p/entry['source_path']).read_bytes()).hexdigest()==entry['source_sha256']
import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from shop.models import ClientDocument,EditorialMaterial
private_files=list(ClientDocument.objects.exclude(file='').values_list('file',flat=True))
for row in EditorialMaterial.objects.values_list('image','second_image'):
 private_files.extend(name for name in row if name)
for name in private_files:
 assert (p/'.runtime/private'/name).is_file(), 'A protected file is missing from the restored archive.'
if (p/'.runtime/secret-key').is_file():
 import shlex
 from django.utils.crypto import salted_hmac
 from shop.models import AccessLink
 key=(p/'.runtime/secret-key').read_text().strip()
 for raw in (p/'.runtime/site.env').read_text().splitlines():
  if raw.strip().startswith('DJANGO_SECRET_KEY='):
   value=raw.strip().partition('=')[2].strip()
   if value[:1] in {'"', "'"}: value=' '.join(shlex.split(value))
   if value:key=value
 links=0
 for identifier,token_hash in AccessLink.objects.values_list('id','token_hash'):
  candidate=salted_hmac('davolshebnik.portal.access.v1',str(identifier),secret=key,algorithm='sha256').hexdigest()
  assert hashlib.sha256(candidate.encode()).hexdigest()==token_hash, 'Restored key does not reproduce access-link signatures.'
  links+=1
 print('PASS: archived configuration key reproduces restored access-link signatures:',links)
print('PASS: restored database, original media checksums and protected files:',len(private_files))
PY
