#!/bin/sh
# Restore a dump created by backup.sh. This overwrites the target database.
set -eu
DUMP=${1:?Path to db-*.dump}
if [ "${CONFIRM_RESTORE:-}" != "yes" ]; then
  echo "Refusing to restore. Re-run with CONFIRM_RESTORE=yes."
  exit 1
fi
pg_restore --clean --if-exists -h "${PGHOST:-127.0.0.1}" -U "${PGUSER:-baav}" -d "${PGDATABASE:-baav}" "$DUMP"
echo "Database restored from $DUMP"
