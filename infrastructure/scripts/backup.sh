#!/bin/sh
# Daily backup of PostgreSQL and uploaded files.
# A copy on the same server is not protection against losing the server.
set -eu
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT=${BACKUP_DIR:-/var/backups/baav}
mkdir -p "$OUT"
pg_dump -h "${PGHOST:-127.0.0.1}" -U "${PGUSER:-baav}" -d "${PGDATABASE:-baav}" -Fc -f "$OUT/db-$STAMP.dump"
tar -C "${STORAGE_PATH:-./var/storage}" -czf "$OUT/files-$STAMP.tar.gz" .
sha256sum "$OUT/db-$STAMP.dump" "$OUT/files-$STAMP.tar.gz" > "$OUT/$STAMP.sha256"
find "$OUT" -type f -mtime +7 -delete
if [ -n "${BACKUP_RSYNC_TARGET:-}" ]; then
  rsync -a "$OUT/" "$BACKUP_RSYNC_TARGET/"
else
  echo "Backup is stored only on this server: $OUT. Copy it offsite."
fi
pg_restore -l "$OUT/db-$STAMP.dump" >/dev/null
echo "Backup $STAMP verified."
