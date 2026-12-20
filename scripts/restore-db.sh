#!/usr/bin/env sh
# Restore a HealthGrid backup into a NEW database, side by side with the live one.
#
#   ./scripts/restore-db.sh <backup.dump> [target_db]      (default target: healthgrid_restore_check)
#
# The script refuses to touch an existing database, including the live one. To switch the
# application to a restored copy, follow docs/DATABASE_BACKUP_AND_RECOVERY.md (manual,
# deliberate steps with the API stopped).
set -eu

COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml --env-file .env.production}"
DUMP="${1:?usage: restore-db.sh <backup.dump> [target_db]}"
TARGET="${2:-healthgrid_restore_check}"

case "$TARGET" in
  *[!a-z0-9_]*|"") echo "Target database name may contain only a-z, 0-9 and _." >&2; exit 1 ;;
esac
[ -f "$DUMP" ] || { echo "No such file: $DUMP" >&2; exit 1; }

CID=$($COMPOSE ps -q db)
[ -n "$CID" ] || { echo "The db service is not running for: $COMPOSE" >&2; exit 1; }

EXISTS=$(docker exec "$CID" sh -c 'psql -U "$POSTGRES_USER" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '"'$TARGET'"'"')
if [ "$EXISTS" = "1" ]; then
  echo "Database $TARGET already exists. Refusing to overwrite it; choose another name." >&2
  exit 1
fi

docker cp "$DUMP" "$CID:/tmp/healthgrid_restore.dump"
docker exec "$CID" sh -c 'createdb -U "$POSTGRES_USER" "$1" && pg_restore -U "$POSTGRES_USER" -d "$1" --no-owner --exit-on-error /tmp/healthgrid_restore.dump' _ "$TARGET"
docker exec "$CID" rm -f /tmp/healthgrid_restore.dump

echo "Restored into database: $TARGET"
docker exec "$CID" sh -c 'psql -U "$POSTGRES_USER" -d "$1" -tAc "SELECT '"'alembic revision: '"' || version_num FROM alembic_version"' _ "$TARGET"
