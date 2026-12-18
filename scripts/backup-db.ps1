# Back up the HealthGrid PostgreSQL database (custom format, compressed).
#
#   .\scripts\backup-db.ps1                      # production stack
#   .\scripts\backup-db.ps1 -Dev                 # local development stack (docker-compose.yml)
#   .\scripts\backup-db.ps1 -OutDir D:\backups
#
# The dump is written inside the container and copied out with docker cp: PowerShell
# pipes would re-encode the binary file. Read-only for the database.
param(
    [string]$OutDir = "backups",
    [switch]$Dev,
    [string]$EnvFile = ".env.production"
)
$ErrorActionPreference = "Stop"

if ($Dev) { $compose = @("compose") }
else { $compose = @("compose", "-f", "docker-compose.prod.yml", "--env-file", $EnvFile) }

$cid = (& docker @compose ps -q db)
if (-not $cid) { throw "The db service is not running." }

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$file = Join-Path $OutDir "healthgrid_$stamp.dump"

# Windows PowerShell 5.1 strips double quotes inside arguments to native programs, so the
# sh snippets below use none: every value is a validated identifier, and SQL goes on stdin.
docker exec $cid sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB --format=custom --no-owner --file=/tmp/healthgrid_backup.dump'
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed." }
docker cp "${cid}:/tmp/healthgrid_backup.dump" $file
if ($LASTEXITCODE -ne 0) { throw "docker cp failed." }
docker exec $cid rm -f /tmp/healthgrid_backup.dump

$hash = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLower()
Set-Content -Encoding ascii -Path "$file.sha256" -Value "$hash  $(Split-Path $file -Leaf)"
Write-Output "Backup written: $file"
Write-Output "SHA-256: $hash"
