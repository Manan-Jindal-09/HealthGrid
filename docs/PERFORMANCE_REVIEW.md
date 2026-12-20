# Performance review (Stage 8)

All numbers below were **measured on 2026-12-18** on the development laptop (Windows 11,
Docker Desktop with the WSL2 backend). They are latency samples from one client, **not load
tests**. Treat them as a baseline for regressions, not as capacity figures.

## 1. API latency

Probe: 50 sequential GETs per endpoint after one warm-up, Python `urllib`, a new TCP
connection each time, which adds ~10–25 ms on Windows. The script is read-only and touches
public endpoints only.

### Development server (native uvicorn `--reload`, one process, dev DB with 9 approved synthetic hospitals)

| Endpoint | median | p95 | max |
|---|---:|---:|---:|
| `GET /api/health/live` | 30.3 ms | 31.9 ms | 33.4 ms |
| `GET /api/health/ready` (DB + PostGIS + Redis) | 47.5 ms | 63.9 ms | 70.4 ms |
| `GET /api/hospitals?page_size=20` | 59.5 ms | 78.5 ms | 91.0 ms |
| `GET /api/hospitals?lat&lng&page_size=20` (PostGIS distance) | 57.5 ms | 71.5 ms | 81.5 ms |
| `GET /api/hospitals/nearby?radius_km=25` (`ST_DWithin`) | 54.3 ms | 69.1 ms | 72.4 ms |
| `GET /api/hospitals/{id}` | 48.4 ms | 60.8 ms | 65.5 ms |
| `GET /api/hospitals/{id}/resources` | 40.8 ms | 49.1 ms | 52.0 ms |

### Production stack (`docker-compose.prod.yml`: nginx, then 2 uvicorn workers; empty database)

| Endpoint | median | p95 | max |
|---|---:|---:|---:|
| `GET /api/health/live` | 24.3 ms | 34.2 ms | 36.7 ms |
| `GET /api/health/ready` | 21.9 ms | 36.9 ms | 41.5 ms |
| `GET /api/hospitals?page_size=20` | 14.4 ms | 39.2 ms | 413.4 ms\* |
| `GET /api/hospitals?lat&lng&page_size=20` | 13.4 ms | 38.8 ms | 43.2 ms |
| `GET /api/hospitals/nearby?radius_km=25` | 13.9 ms | 38.7 ms | 41.0 ms |

\* One outlier: the first request on the second worker (cold connection pool). The production
database had no hospitals (demo seeding is refused there by design), so these lists are empty
and **not comparable** with the development figures. They show the proxy and worker overhead.

**Windows note:** a client that resolves `localhost` to `::1` first waited ~2 s per request,
because the stack binds IPv4 `127.0.0.1` only. Use `127.0.0.1` locally. Behind a TLS
terminator this does not apply.

## 2. Database access patterns (verified by tests)

- **Matching does not issue a query per hospital.** `test_matching_api.py::
  test_query_count_does_not_grow_with_hospitals` seeds 5 hospitals, counts SQL statements
  for one matching run, seeds 75 more (80 candidates), and asserts the statement count does not
  grow. Resources, departments and specialists are loaded in bulk.
- **Geospatial queries** use `geography(Point, 4326)` columns with GIST indexes.
  `ST_DWithin` and `ST_Distance` are used for search radius and ordering (migrations
  0002–0004 and 0006).
- **Resource updates** lock one row (`SELECT … FOR UPDATE`) plus a version check. The
  concurrency tests run 8 concurrent writers / admissions against the same row with no lost updates
  (`test_resource_concurrency.py`).
- **Connection pool:** 5 + 10 overflow per worker process, `pool_pre_ping`. With
  `BACKEND_WORKERS=2` that is ≤ 30 connections, well below PostgreSQL's default of 100.

## 3. Frontend bundle (`npm run build`, Vite)

| Asset | Size | gzip |
|---|---:|---:|
| `index-*.js` (React, router, axios, auth, layouts) | 477.64 kB | 149.98 kB |
| `Tooltip-*.js` (Leaflet + react-leaflet + Recharts, shared lazy chunk) | 152.60 kB | 44.66 kB |
| `index-*.css` | 38.05 kB | 7.51 kB |
| Largest page chunk (`MatchingPage`) | 21.23 kB | 6.69 kB |
| Whole `dist/` | 1.1 MB, 76 assets | |

- Portal pages are lazy routes. Maps and charts load only on pages that use them.
- nginx serves `/assets/*` (content-hashed) with `Cache-Control: public, immutable` for 1 year.
  `index.html` is `no-cache`, so a deploy takes effect on the next navigation.
- Images: web 75.1 MB (nginx-unprivileged + static files), backend 318 MB (python:3.12-slim
  + dependencies).

## 4. Real-time

- One Redis Pub/Sub subscriber per worker process, using pattern subscriptions. Fan-out to
  sockets happens in-process (`ConnectionManager`).
- Clients ping every 25 s (`WS_HEARTBEAT_SECONDS`). nginx `proxy_read_timeout` is 120 s.
- GPS ingestion: rate-limited per operator (`GPS_UPDATES_PER_MINUTE`), validated and ordered
  under a row lock. History is thinned, and only `assignment:{id}` receives location events.
- Not measured: the maximum number of concurrent sockets per worker.

## 5. Caching policy

There is **no response caching of availability data**, on purpose. Resource counts and
freshness must always come from PostgreSQL ("Do not introduce caching that risks showing
misleading healthcare resource availability"). Redis holds sessions, rate-limit counters,
WS tickets and Pub/Sub only.

## 6. Not done / recommended next

| Item | Why |
|---|---|
| Load test (k6 or Locust) against a staging stack: login, discovery, matching, WS fan-out | Capacity figures; none exist yet |
| `pg_stat_statements` review under load | Find slow queries with real data volumes |
| Split the 478 kB main chunk (vendor chunk, lazy auth pages) | First-load time on slow mobile networks |
| Measure WS capacity per worker | Sizing `BACKEND_WORKERS` |
| Self-hosted OSRM (`OSRM_BASE_URL`) | Road ETA. Without it, distances are straight-line and ETA is shown as unavailable. |
