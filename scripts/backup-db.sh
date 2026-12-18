#!/usr/bin/env sh
# Back up the HealthGrid PostgreSQL database (custom format, compressed).
#
#   ./scripts/backup-db.sh [output_dir]
#
# COMPOSE selects the stack (default: production). For the development stack:
#   COMPOSE="docker compose" ./scripts/backup-db.sh
# The dump is written inside the container, then copied out (no shell pipes, so the
# binary file is never re-encoded). Read-only for the database.
set -eu

COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml --env-file .env.production}"
OUT_DIR="${1:-backups}"

CID=$($COMPOSE ps -q db)
if [ -z "$CID" ]; then
  echo "The db service is not running for: $COMPOSE" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FILE="$OUT_DIR/healthgrid_${STAMP}.dump"

docker exec "$CID" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --file=/tmp/healthgrid_backup.dump'
docker cp "$CID:/tmp/healthgrid_backup.dump" "$FILE"
docker exec "$CID" rm -f /tmp/healthgrid_backup.dump

echo "Backup written: $FILE"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$FILE" > "$FILE.sha256"
  echo "Checksum: $FILE.sha256"
fi
