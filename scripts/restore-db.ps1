# Restore a HealthGrid backup into a NEW database, side by side with the live one.
#
#   .\scripts\restore-db.ps1 -Dump backups\healthgrid_20261218T120000Z.dump
#   .\scripts\restore-db.ps1 -Dump <file> -Target healthgrid_restore_check -Dev
#
# Refuses to touch an existing database, including the live one. Switching the application
# to a restored copy is a deliberate manual procedure: docs/DATABASE_BACKUP_AND_RECOVERY.md.
param(
    [Parameter(Mandatory = $true)][string]$Dump,
    [string]$Target = "healthgrid_restore_check",
    [switch]$Dev,
    [string]$EnvFile = ".env.production"
)
$ErrorActionPreference = "Stop"

if ($Target -notmatch '^[a-z0-9_]+$') { throw "Target database name may contain only a-z, 0-9 and _." }
if (-not (Test-Path $Dump)) { throw "No such file: $Dump" }

if ($Dev) { $compose = @("compose") }
else { $compose = @("compose", "-f", "docker-compose.prod.yml", "--env-file", $EnvFile) }

$cid = (& docker @compose ps -q db)
if (-not $cid) { throw "The db service is not running." }

# Windows PowerShell 5.1 strips double quotes inside arguments to native programs, so the
# sh snippets below use none: every value is a validated identifier, and SQL goes on stdin.
$exists = "SELECT 1 FROM pg_database WHERE datname = '$Target';" | docker exec -i $cid sh -c 'exec psql -U $POSTGRES_USER -d postgres -tA'
if ($LASTEXITCODE -ne 0) { throw "Could not query the server." }
if ("$exists".Trim() -eq "1") { throw "Database $Target already exists. Refusing to overwrite it; choose another name." }

docker cp $Dump "${cid}:/tmp/healthgrid_restore.dump"
if ($LASTEXITCODE -ne 0) { throw "docker cp failed." }
docker exec $cid sh -c 'createdb -U $POSTGRES_USER $1 && pg_restore -U $POSTGRES_USER -d $1 --no-owner --exit-on-error /tmp/healthgrid_restore.dump' _ $Target
if ($LASTEXITCODE -ne 0) { throw "Restore failed." }
docker exec $cid rm -f /tmp/healthgrid_restore.dump

Write-Output "Restored into database: $Target"
$revision = "SELECT version_num FROM alembic_version;" | docker exec -i $cid sh -c 'exec psql -U $POSTGRES_USER -d $1 -tA' _ $Target
Write-Output "alembic revision: $("$revision".Trim())"
