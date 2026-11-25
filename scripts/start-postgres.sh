#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .runtime/pg-socket
chmod 700 .runtime .runtime/pg-socket
PG_BIN=/usr/lib/postgresql/16/bin
PG_DATA="$PWD/.runtime/postgres"
if [ ! -f "$PG_DATA/PG_VERSION" ]; then
    "$PG_BIN/initdb" -D "$PG_DATA" --encoding=UTF8 --locale=C.UTF-8 --auth-local=trust --auth-host=reject > .runtime/pg-init.log
fi
if ! "$PG_BIN/pg_ctl" -D "$PG_DATA" status > /dev/null 2>&1; then
    "$PG_BIN/pg_ctl" -D "$PG_DATA" -l "$PWD/.runtime/postgres.log" -o "-k $PWD/.runtime/pg-socket -p 18436 -h '' -c unix_socket_permissions=0700" start
fi
if ! "$PG_BIN/psql" -h "$PWD/.runtime/pg-socket" -p 18436 -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='volshebnik'" | grep -q 1; then
    "$PG_BIN/createdb" -h "$PWD/.runtime/pg-socket" -p 18436 volshebnik
fi
