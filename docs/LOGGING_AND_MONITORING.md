# Logging, health checks and monitoring

HealthGrid runs without a separate monitoring stack. It writes structured logs to stdout,
which Docker collects. It provides liveness and readiness endpoints for the container
orchestrator, and records a correlation id on every request.

## 1. Health endpoints

| Endpoint | Purpose | Checks | Status codes |
|---|---|---|---|
| `GET /api/health/live` | Liveness: "is the process serving HTTP?" | none (no database or Redis access) | 200 |
| `GET /api/health/ready` | Readiness: "can it serve requests?" | PostgreSQL round trip + PostGIS present, Redis `PING` | 200 ready / 503 not ready |
| `GET /api/health` | Detailed report for people (and the landing page) | same as ready, with versions and latencies | 200 / 503 |
| `GET /nginx-health` (web container) | nginx is up | none | 200 |

- Each dependency check has its own timeout (`HEALTH_CHECK_TIMEOUT_SECONDS`, 1 s by default) and
  never raises. A failure shows as `"status": "down"` with the error class only, never
  connection strings or passwords.
- The production `backend` container's health check calls `/api/health/ready`. The `web`
  container starts only after the backend is ready. Docker restarts a container that keeps
  failing its health check (`restart: unless-stopped`).
- Use `live` for "restart me" probes. Use `ready` for "send me traffic" probes. A database outage
  should take an instance out of rotation, not restart it in a loop.

## 2. Logs

Configuration (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `LOG_LEVEL` | `INFO` | Level for HealthGrid's own loggers (`DEBUG=true` also enables DEBUG). |
| `LOG_FORMAT` | `text` (dev) / `json` (production compose) | `json` writes one JSON object per line, ready for any log shipper. |

Every line carries `request_id`:

```json
{"ts": "2026-12-18T07:41:02.118Z", "level": "INFO", "logger": "healthgrid.access", "request_id": "3f0c…", "message": "request completed", "method": "POST", "path": "/api/emergency-requests", "status": 201, "duration_ms": 41.7}
```

- **Request ids:** the web container generates `X-Request-ID` (nginx `$request_id`) and logs
  it. The backend accepts a well-formed incoming id (8 to 64 characters, letters, digits, `-`
  and `_`); otherwise it creates one. It returns the id in the `X-Request-ID` response header
  and adds it to every log line. The id ties an nginx line, the backend access line and any
  error to one request. Users can quote it from error screens.
- **Access log:** one `healthgrid.access` line per HTTP request: method, path **without the
  query string**, status, duration. It replaces Uvicorn's access log, whose logger is set to
  WARNING, so each request is logged once.
- **Errors:** unexpected exceptions are logged with their stack trace and the request id. The
  client receives a generic `internal_error` body with the same request id, never the trace.
- **WebSocket diagnostics:** connect and close lines (`healthgrid.realtime`) with the
  connection id, role and close code; warnings for slow consumers and failed sends. Ticket values are redacted even if a
  library logs the URL (`RedactTicketFilter`).

### What is never logged

Passwords, password hashes, access/refresh/reset/invitation tokens, WebSocket tickets,
request descriptions, symptoms, medical notes, phone numbers and GPS coordinates. Services log
ids only (request id, user id, assignment id). The access log drops query strings, because
some of them carry search text or the WebSocket ticket. Tests check the redaction
(`test_operations.py`, `test_realtime_bus.py`, `test_security.py`).

## 3. Reading logs

```powershell
docker compose -f docker-compose.prod.yml --env-file .env.production logs -f backend
docker compose -f docker-compose.prod.yml --env-file .env.production logs --since 1h web
```

Find one request across containers:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production logs backend web | grep <request-id>
```

Docker's default `json-file` driver grows without limit. On a server, set rotation in
`/etc/docker/daemon.json` (`"log-opts": {"max-size": "20m", "max-file": "5"}`), or ship the logs
to the host's collector.

## 4. What to watch

Without a metrics stack, alert from logs and health checks:

| Signal | Where | Action |
|---|---|---|
| `ready` returns 503 | health check / uptime monitor | Check `db` / `redis` containers and the error field. |
| Many `status: 5xx` access lines | backend logs | Find the request id, read the error line. |
| `429` spikes on `/api/auth/login` | access log | Possible credential stuffing; rate limits are working. |
| `Real-time event not published (Redis unavailable)` warnings | backend logs | Live updates degraded. REST still works; clients resync on reconnect. |
| Backup job errors | backup log (cron) | See docs/DATABASE_BACKUP_AND_RECOVERY.md. |

An external uptime monitor that calls `https://<domain>/api/health/ready` every minute is the
smallest useful setup. Adding Prometheus or Grafana is possible later, but nothing requires it
yet.

## 5. Graceful shutdown

On `docker compose stop`, uvicorn stops accepting connections and waits up to 20 s
(`--timeout-graceful-shutdown=20`) for in-flight requests. The application lifespan then
closes every WebSocket with code 1001 (clients reconnect and resynchronise), stops the Redis
subscriber, closes the Redis pool and disposes of the database engine. Compose waits
`stop_grace_period: 30s` before killing the process.
