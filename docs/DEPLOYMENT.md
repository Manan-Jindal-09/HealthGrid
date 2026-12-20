# Deployment guide (provider-neutral)

HealthGrid deploys as one Docker Compose stack on a single Linux host (or Windows with Docker
Desktop for a trial). No cloud provider is selected yet. This guide covers everything up to
"the stack runs behind HTTPS on your domain". Provider-specific steps (VM, DNS, firewall,
managed TLS) are listed in section 11.

> **Status:** the production stack has been built and started **locally**
> (`docker-compose.prod.yml`, see docs/PROJECT_COMPLETION_REPORT.md for the recorded run). It
> has **not** been deployed to a public server.

## 1. Architecture of the stack

```
Internet ─HTTPS─► TLS terminator (Caddy / nginx / cloud LB, yours)
                     │ HTTP, X-Forwarded-Proto: https
                     ▼
               web  (nginx-unprivileged :8080)  ── static SPA (React build)
                     │  /api/*, /api/ws (WebSocket)
                     ▼
               backend (uvicorn, N workers, read-only FS, non-root)
                     │                    │
                     ▼                    ▼
               db (PostGIS 16)      redis (7, password, AOF)      ← "data" network: internal, no ports
               migrate (one-shot: alembic upgrade head, then exits)
```

- Only `web` publishes a port, bound to `127.0.0.1:8080` by default, so the TLS terminator on
  the same host reaches it but the internet does not.
- `db` and `redis` sit on an `internal: true` network. They have no published ports and no
  route out.
- `backend` reaches the data network and, through `egress`, only OSRM if one is configured.
- The browser talks to one origin. The refresh cookie stays `SameSite=Strict` and `Secure`, and
  no CORS round trips are needed.

## 2. Prerequisites

| Item | Version / note |
|---|---|
| Docker Engine + Compose plugin | Docker 24+, Compose v2.20+ (`--wait`, `service_completed_successfully`) |
| Host | 2 vCPU, 4 GB RAM, 20 GB disk is enough for a pilot |
| Domain + TLS | A DNS name pointing at the host; a TLS terminator (section 6) |
| Outbound | Docker Hub (images), npm registry and PyPI during builds, tile server for browsers |

## 3. Configure

```sh
git clone https://github.com/Manan-Jindal-09/HealthGrid.git && cd HealthGrid
cp .env.production.example .env.production
```

PowerShell: `Copy-Item .env.production.example .env.production`.

Fill **every** value. Generate each secret separately:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

| Variable | Required | Notes |
|---|---|---|
| `SECRET_KEY` | yes | JWT signing key, ≥ 32 chars. Rotating it signs everyone out. |
| `POSTGRES_PASSWORD`, `REDIS_PASSWORD` | yes | Only used inside the stack. |
| `FRONTEND_URL`, `BACKEND_CORS_ORIGINS` | yes | Your public origin, `https://…`. Plain `http://` is accepted only for `localhost`. |
| `HTTP_BIND` / `HTTP_PORT` | no | Where `web` listens on the host (default `127.0.0.1:8080`). |
| `BACKEND_WORKERS` | no | uvicorn processes (default 2). Each has its own DB pool (5 + 10 overflow). |
| `BACKEND_WORKER_HEALTHCHECK_TIMEOUT` | no | Seconds uvicorn waits for a worker health ping before killing it (default 30; uvicorn default 5 dropped in-flight requests on a busy host, B-52). |
| `LOG_FORMAT` / `LOG_LEVEL` | no | `json` / `INFO` by default in production. |
| `API_DOCS_ENABLED` | no | Swagger/ReDoc, off by default in production. |
| `OSRM_BASE_URL` | no | Self-hosted OSRM for road routes and ETA. Empty means straight-line distances and no ETA. |
| `VITE_MAP_TILE_URL` | no | Tile server baked into the frontend build (see the OSM tile usage policy). |

**Fail-safe startup.** Compose refuses to start when a required variable is empty
(`SECRET_KEY is required`). The backend refuses to start in `staging`/`production` when:
- a secret still has a placeholder value;
- the refresh cookie is not `Secure`;
- `DEBUG` is on;
- rate limiting is off;
- the dev password-reset shortcut is on;
- `BACKEND_CORS_ORIGINS` is empty or not HTTPS.

`.env.production` is git-ignored. Keep it readable only by the deploy user (`chmod 600`).

## 4. Build and start

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --wait
```

Order (enforced by `depends_on`):
1. `db` and `redis` become healthy.
2. `migrate` runs `alembic upgrade head` once and exits 0.
3. `backend` starts and becomes healthy (`/api/health/ready`).
4. `web` starts.

`--wait` returns only when everything is healthy.

Check:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production ps
curl -fsS http://127.0.0.1:8080/api/health/ready     # {"status":"ready",...}
```

PowerShell uses the same commands. Use `curl.exe` instead of the `curl` alias.

## 5. First accounts

There is no admin portal. Privileged accounts come from the CLI inside the backend container:

```sh
C="docker compose -f docker-compose.prod.yml --env-file .env.production"
$C run --rm backend python -m app.cli create-verification-staff --email staff@yourorg.example --full-name "Name"
$C run --rm backend python -m app.cli invite-operator --email crew@yourorg.example --hospital <registration-no>
```

Hospitals register themselves at `/register/hospital` and wait for verification staff.
Patients self-register. **Do not run `database/seed_demo.py` or `seed_data.py` in
production.** They refuse to, and demo data does not belong there.

## 6. HTTPS and the domain

TLS is terminated **in front of** the stack. The simplest option is Caddy on the host, with
automatic Let's Encrypt certificates:

```caddyfile
healthgrid.example.org {
    encode gzip
    reverse_proxy 127.0.0.1:8080 {
        header_up X-Forwarded-Proto https
    }
}
```

nginx on the host works too:
- listen 443 ssl;
- `proxy_pass http://127.0.0.1:8080;`
- set `proxy_set_header X-Forwarded-Proto https;`;
- forward WebSocket upgrades: `Upgrade` and `Connection` headers, `proxy_http_version 1.1`,
  `proxy_read_timeout 120s`.

Then:
- Point DNS (`A`/`AAAA`) at the host. Open only 80/443 in the firewall.
- Add HSTS at the TLS terminator once HTTPS works (`Strict-Transport-Security: max-age=31536000`).
- `FRONTEND_URL` and `BACKEND_CORS_ORIGINS` must equal `https://<your domain>`. The WebSocket
  Origin check uses the same list.

Browsers allow geolocation (operator GPS) only on HTTPS origins and `localhost`.

## 7. Health checks and logs

| Check | Use |
|---|---|
| `GET /api/health/live` | process alive (restart probe) |
| `GET /api/health/ready` | DB + PostGIS + Redis reachable (traffic probe, external uptime monitor) |
| `GET /nginx-health` | web container |

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production logs -f backend web
```

Logs are JSON lines with `request_id`. See docs/LOGGING_AND_MONITORING.md, including Docker
log rotation.

## 8. Backups

```sh
./scripts/backup-db.sh /var/backups/healthgrid          # Linux
.\scripts\backup-db.ps1 -OutDir D:\backups\healthgrid   # Windows
```

Schedule daily, copy off the host, and test restores. See
docs/DATABASE_BACKUP_AND_RECOVERY.md. Schedule the location-history purge too:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production run --rm backend python -m app.cli purge-locations
```

## 9. Updating

```sh
git fetch && git checkout <release tag or commit>
./scripts/backup-db.sh                                   # always, before migrations
docker compose -f docker-compose.prod.yml --env-file .env.production build
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --wait
```

`migrate` applies new migrations before the new backend starts. WebSocket clients are closed
with code 1001 during the restart. They reconnect and reload state from REST.

Tag images for rollback: set `BACKEND_IMAGE=healthgrid-backend:<git-sha>` and
`WEB_IMAGE=healthgrid-web:<git-sha>` in `.env.production` for each release, so the previous
tag stays on the host.

**Upgrading a stack created before Part 11.** Redis now runs as the image's `redis` user
(uid 999, gid 1000) instead of root, with `cap_drop: ALL`. Its volume still holds files that
the old root process wrote, so fix their ownership once, with Redis stopped, before `up`:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production stop redis
docker run --rm -v <project>_redis_data:/data redis:7-alpine chown -R 999:1000 /data
```

(`docker volume ls` shows the volume name.) Without this step Redis cannot open its AOF
files and the backend reports `redis: down` on `/api/health/ready`.

## 10. Rollback

1. Code-only change (no new migration): set the image tags back to the previous release and
   run `up -d --wait`.
2. Change with a migration: restore the pre-update backup (docs/DATABASE_BACKUP_AND_RECOVERY.md
   §5), then start the previous images. Running `alembic downgrade` deletes the data in the
   tables and columns the newer migration added, so prefer the restore.
3. Check `/api/health/ready`, sign in, and look at a hospital and a request.

## 11. Automatic hospital discovery (Part 10)

The backend calls the OpenStreetMap Overpass API (`OVERPASS_API_URL`) from the `egress`
network. Nothing changes in nginx or the CSP: the browser never calls Overpass.

- Defaults use the public `overpass-api.de` instance. That is fine for demos and low
  traffic. It is slow (20–60 s per area) and has a usage policy. For real traffic,
  self-host Overpass or import an OSM extract and set `OVERPASS_API_URL`.
- Refreshes run in background threads of the backend (`HOSPITAL_DISCOVERY_BACKGROUND_REFRESH`).
  Patients get stored data immediately. Areas are reused for `HOSPITAL_DISCOVERY_CACHE_TTL`
  (1 day by default).
- To run without the external provider, set `HOSPITAL_DISCOVERY_ENABLED=false`. Partners are
  still listed.
- Discovered data is stored in `discovered_hospitals` (migration 0008) and is included in
  backups. It is public facility data, not patient data.
- See docs/HOSPITAL_DISCOVERY.md and docs/HOSPITAL_DATA_SOURCES.md (licence and attribution).

## 12. Still provider-specific (not done here)

- Create the VM or host, harden SSH, configure the firewall (80/443 only), and set up
  unattended security updates.
- Register the domain, set DNS records, choose the TLS option (section 6).
- Choose off-site backup storage (encrypted object storage) and its retention.
- Optional: a container registry (build images in CI, pull on the host), a deployment
  workflow with registry and SSH credentials stored as GitHub Secrets. `.github/workflows/ci.yml`
  builds and smoke-tests the stack but deploys nothing.
- Optional: a self-hosted OSRM instance (`OSRM_BASE_URL`) and a production tile server.
- A real deployment also needs legal and privacy review (health data, location data,
  retention). The current data is synthetic.
