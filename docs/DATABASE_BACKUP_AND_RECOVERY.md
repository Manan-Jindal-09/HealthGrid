# Database backup and recovery

HealthGrid keeps all durable state in PostgreSQL 16 + PostGIS. Redis holds sessions (refresh
tokens), rate-limit counters, WebSocket tickets and short route caches: losing Redis signs
everyone out but loses no records.

## 1. What is persistent

| Store | Volume (production compose) | Contents | Backup |
|---|---|---|---|
| PostgreSQL | `postgres_data` | users, hospitals, resources, requests, ambulance trips, all append-only history | **Required** (`pg_dump`) |
| Redis | `redis_data` (AOF on) | sessions, rate limits, tickets, caches | Optional. A restore without it only signs users out. |

Docker volumes survive `docker compose down`. They are deleted only by `docker compose down -v`
or `docker volume rm`. Never run those on a production host without a fresh, verified backup.

## 2. Migrations

- Schema changes go only through Alembic (`backend/alembic/versions`). The production stack runs
  `alembic upgrade head` in the one-shot `migrate` container before the API starts. The API waits
  for `migrate` to finish successfully (`service_completed_successfully`).
- **Before every upgrade, take a backup** (section 3). That backup is the rollback plan.
- Most revisions have a `downgrade()`. A downgrade drops the newer tables or columns and their
  data, for example the ambulance tables in 0006. So recovering by downgrade loses data written
  since the upgrade. Prefer: restore the pre-upgrade backup, then deploy the previous image.
- Check that the database matches the models: `alembic check` (runs in CI).

## 3. Back up

The scripts write the dump inside the container and copy it out with `docker cp`. Shell
pipes are not used, because PowerShell 5.1 re-encodes binary output. The format is
`pg_dump --format=custom`: compressed, and restorable table by table.

Windows PowerShell (from the repository root):

```powershell
.\scripts\backup-db.ps1                 # production stack (docker-compose.prod.yml + .env.production)
.\scripts\backup-db.ps1 -Dev            # local development stack
```

Linux:

```sh
./scripts/backup-db.sh                  # production stack
COMPOSE="docker compose" ./scripts/backup-db.sh   # development stack
```

Output: `backups/healthgrid_<UTC timestamp>.dump` plus a `.sha256` file. The `backups/`
folder is git-ignored. Copy dumps off the host: a backup on the same disk as the database is
not a backup.

Suggested schedule: daily, kept 14 days, plus one before every deployment. Linux cron
example:

```cron
15 2 * * * cd /opt/healthgrid && ./scripts/backup-db.sh /var/backups/healthgrid >> /var/log/healthgrid-backup.log 2>&1
```

Dumps contain personal data (patient profiles, emergency requests, location history). Store
them encrypted, with the same access controls as the database.

## 4. Restore check (non-destructive)

The restore scripts only create a **new** database next to the live one. They refuse any name
that already exists.

```powershell
.\scripts\restore-db.ps1 -Dump backups\healthgrid_20261218T020000Z.dump            # -> healthgrid_restore_check
.\scripts\restore-db.ps1 -Dump backups\<file>.dump -Target healthgrid_restore_0612
```

```sh
./scripts/restore-db.sh backups/healthgrid_20261218T020000Z.dump
```

The script prints the restored Alembic revision. Compare row counts if needed, then drop the
check database **by name**:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production exec db \
  sh -c 'dropdb -U "$POSTGRES_USER" healthgrid_restore_check'
```

Run a restore check after setting up backups, and then regularly (for example monthly).

## 5. Disaster recovery (replacing the live database)

This is deliberate and manual. It replaces the live data. Do it only from a verified dump.

1. Announce downtime. Stop the API and the web container. The database keeps running.
   ```sh
   docker compose -f docker-compose.prod.yml --env-file .env.production stop web backend
   ```
2. Take a backup of the current state, even if it is damaged: `./scripts/backup-db.sh`.
3. Restore the chosen dump into a new database: `./scripts/restore-db.sh <dump> healthgrid_restored`.
4. Swap the names inside PostgreSQL, keeping the old database:
   ```sh
   docker compose -f docker-compose.prod.yml --env-file .env.production exec db sh -c \
     'psql -U "$POSTGRES_USER" -d postgres -c "ALTER DATABASE $POSTGRES_DB RENAME TO healthgrid_before_restore" \
                                           -c "ALTER DATABASE healthgrid_restored RENAME TO $POSTGRES_DB"'
   ```
5. Start the stack again (`up -d`). `migrate` brings an older dump up to the current revision.
6. Check `GET /api/health/ready`, sign in, and spot-check data. Drop `healthgrid_before_restore`
   only after you are sure.
7. Optional: flush Redis to sign everyone out (sessions may refer to users that no longer exist):
   `docker compose ... exec redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli FLUSHDB'`.

## 6. Reliability settings in place

- **Transactions:** synchronous SQLAlchemy sessions. One transaction per request. Row locks
  (`SELECT … FOR UPDATE`) on resource updates, verification decisions, emergency request and
  ambulance transitions. Optimistic `version` checks give 409 on lost updates.
- **Constraints:** quantities are checked in the database. `available_quantity` is a generated
  column. Partial unique indexes allow one active trip per ambulance, operator and request.
  Append-only history tables are protected by triggers.
- **Indexes:** GIST on every `geography` column (hospitals, patients, requests, ambulances,
  location history); B-tree indexes on foreign keys, status filters and history timestamps
  (see `database/schema.sql`).
- **Connection pool:** SQLAlchemy QueuePool, `pool_pre_ping` (connections are checked before
  use), short connect timeout. Each backend worker has its own pool. Keep
  `workers × (pool_size + max_overflow)` below PostgreSQL's `max_connections` (100 by default).
- **Retention:** ambulance location history older than `LOCATION_HISTORY_RETENTION_DAYS`
  (30) is deleted by `python -m app.cli purge-locations`. Schedule it daily:
  ```sh
  docker compose -f docker-compose.prod.yml --env-file .env.production run --rm backend python -m app.cli purge-locations
  ```
