# HealthGrid: project completion report (Stages 8, 9, 10 and 11)

Date: 2026-12-20 · Branch: `feat/part-11-system-audit` (based on `fef6cc7`, Part 10).
This report states what was **observed**. Nothing here is a claim of a public deployment,
of a GitHub CI run, or of a penetration test. None of those has happened.

## 1. What HealthGrid is

A modular-monolith healthcare coordination platform:
- **Patient Portal:** discovery, emergency requests, matching, ambulance tracking.
- **Hospital Portal:** profile, departments, specialists, resources, requests, fleet and dispatch.
- **Ambulance operator view:** role-protected screens inside the same SPA.
- **Verification staff area:** limited to verification, not an admin portal.

Stack: FastAPI (Python 3.12, SQLAlchemy 2, Alembic), PostgreSQL 16 + PostGIS 3.5, Redis 7
(sessions, rate limits, Pub/Sub), React 19 + TypeScript + Vite + Tailwind v4, Leaflet,
Recharts, nginx, Docker Compose. All data is synthetic.

## 2. Implementation status

Per-module detail: [FINAL_IMPLEMENTATION_AUDIT.md](FINAL_IMPLEMENTATION_AUDIT.md).

| Stage | Module | Status |
|---|---|---|
| 1 | Foundation | Complete and verified |
| 2 | Authentication and user management | Complete and verified |
| 3 | Hospital and resource management, verification | Complete and verified |
| 4 | Patient portal and emergency requests | Complete and verified |
| 5 | Real-time synchronisation | Complete and verified |
| 6 | Intelligent hospital matching | Complete and verified (live OSRM not tested) |
| 7 | Ambulance coordination and GPS tracking | Complete and verified (destination change added in Stage 9) |
| 8 | Production readiness | Implemented and verified locally; not deployed |
| 9 | Destination changes, audit log, matching review | Complete and verified locally |
| 10 | Automatic nearby hospital discovery (OpenStreetMap), deduplication, discovery ranking | Complete and verified locally; live Overpass integration verified |

## 3. Stage 8 changes

- **Operations:**
  - `/api/health/live` and `/api/health/ready`
  - `X-Request-ID` end to end (nginx → API → error bodies)
  - JSON logs (`LOG_FORMAT`)
  - access log without query strings
  - 1 MiB body limit (413)
  - graceful shutdown (20 s)
- **Configuration safety:**
  - staging/production refuse `DEBUG`, empty or non-HTTPS CORS and placeholder secrets
  - API docs off in production
  - Redis password support
  - Compose refuses empty secrets
- **Production stack** (`docker-compose.prod.yml`):
  - nginx web image: SPA, API and WebSocket proxy, CSP and security headers
  - backend image: non-root, read-only, health check
  - one-shot `migrate` service
  - internal data network with no DB or Redis ports
- **Backups:** `scripts/backup-db.{sh,ps1}`, `scripts/restore-db.{sh,ps1}`. Restores go only
  into a new database.
- **CI** (`.github/workflows/ci.yml`):
  - backend: lint and format, including `database/`; migrations; `alembic check`; tests
  - frontend: lint, typecheck, test, build
  - backend image build
  - production-stack job: compose up, smoke tests, backup and restore
- **Tests:** 6 end-to-end journey tests (`test_journeys.py`), 11 operations tests
  (`test_operations.py`), 7 new configuration tests, 1 landing-page regression test.
- **Demo:** `database/seed_demo.py` (four synthetic demo accounts, two ambulances, one
  request; idempotent; refuses staging and production) and `docs/DEMO_SETUP.md`.
- **Frontend:** map tiles configurable (`VITE_MAP_TILE_URL`). The landing page no longer shows
  delivered stages 5–7 as "Planned". The routing text now mentions the straight-line fallback.
- **Docs:**
  - `DEPLOYMENT.md`, `DATABASE_BACKUP_AND_RECOVERY.md`, `LOGGING_AND_MONITORING.md`
  - `SECURITY_REVIEW.md`, `PERFORMANCE_REVIEW.md`, `FINAL_IMPLEMENTATION_AUDIT.md`
  - `DEMO_SETUP.md`, this report
  - architecture runtime view and AD-66…72, README, PROGRESS, CLAUDE.md

### Bugs found and fixed during Stage 8

| # | Bug | Fix |
|---|---|---|
| B-39 | Streamed oversized bodies answered 400 (FastAPI wrapped the limit error) | Middleware discards the app's reply and sends its own 413 |
| B-40 | Unhandled errors lost the request id (Starlette's error handler runs outside the middleware) | Id kept in the request context; `internal_error` body and header carry it |
| B-41 | nginx `log_format` inside `server {}`: the web container crash-looped | Moved to http level; `nginx -t` in the image |
| B-42 | PowerShell 5.1 strips embedded double quotes, so the restore guard's SQL was split and the "already exists" check never ran | SQL on stdin, no embedded quotes; retested |
| B-43 | Landing page showed Stages 5–7 as "Planned" (`LATEST_COMPLETED_STAGE` stuck at 4) | Set to 8; regression test |
| B-44 | `API_DOCS_ENABLED=` (empty) in an env file is not a valid boolean | Example leaves it commented out |

## 4. Test results (actual runs, 2026-12-18)

### Part 11 system audit (current)

| Test category | Total | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Backend (pytest, final) | 568 | 568 | 0 | 0 |
| Frontend (vitest) | 178 | 178 | 0 | 0 |
| Integration journeys (in backend total) | 8 | 8 | 0 | 0 |
| Live E2E checks (isolated + nginx, per run) | 80 | 80 | 0 | 0 |
| Security checks | 20 | 20 | 0 | 0 |
| Production smoke | 11 | 11 | 0 | 0 |

Six defects fixed (B-51 … B-56, none P0/P1): `PART_11_BUG_REGISTER.md`. Details and load test:
`PART_11_TEST_RESULTS.md`.

### Part 10

| Test category | Total | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Backend (pytest, all suites) | 565 | 565 | 0 | 0 |
| Frontend (Vitest, 22 files) | 178 | 178 | 0 | 0 |
| Integration (API journeys 1-6 in `test_discovery.py`, also counted in Backend) | 6 | 6 | 0 | 0 |
| E2E: production stack discovery smoke | 7 | 7 | 0 | 0 |
| E2E: browser (dev build, live Overpass) | 4 | 4 | 0 | 0 |

Journeys:
1. `test_patient_discovers_hospitals_that_never_registered`
2. `test_radius_filter_and_name_search`
3. `test_discovered_detail_shows_public_data_only`
4. `test_registration_links_existing_record_and_approval_merges_it`
5. `test_provider_error_retries_then_serves_stale_data`
6. `test_matching_lists_unregistered_hospitals_separately`

Production smoke:
- migrate 0007→0008, healthy
- 422 bad radius, 401 anonymous
- `refreshing` in 0.06 s, then `cached` with 226 hospitals
- detail endpoint
- no coordinates in logs
- backup/restore at 0008

Browser checks:
- auto location prompt / denied message
- manual search with live refresh
- partners kept in the limited list
- discovered detail page

### Stage 9

| Test category | Total | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Backend (pytest, all suites incl. journeys) | 536 | 536 | 0 | 0 |
| Frontend (Vitest, 21 files) | 167 | 167 | 0 | 0 |
| Integration (cross-module journeys; also counted in Backend) | 8 | 8 | 0 | 0 |
| E2E: production stack smoke (Part 9 code, upgraded Part 8 data) | 12 | 12 | 0 | 0 |
| E2E: browser (dev build, disposable database: approve change, trip page, activity log) | 3 | 3 | 0 | 0 |

Production smoke: migrate 0006→0007, all services healthy, `/nginx-health`, `/api/health/live`,
`/api/health/ready`, SPA `/`, SPA deep link `/hospital/destination-requests`, security
headers, `/api/audit-logs` 401 anonymous and 403 patient, register 201 + audit row, failed
login 401 + audit row (fingerprint only), WebSocket `connection.ready` via nginx, foreign
Origin 403. Backup/restore (PowerShell) restored revision 0007 with equal audit row counts.
Static checks: ruff clean (145 files), `alembic check` clean, frontend lint/typecheck clean,
build succeeded.

### Stage 8 (for reference)

| Test category | Total | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Backend (pytest, unit + API + integration, incl. journeys and operations) | 479 | 479 | 0 | 0 |
| Frontend (Vitest, 20 files) | 158 | 158 | 0 | 0 |
| Integration (cross-module journey tests; also counted in Backend) | 6 | 6 | 0 | 0 |
| E2E: production stack smoke (manual run of the CI job's checks) | 13 | 13 | 0 | 0 |
| E2E: browser (prod build: login, dashboard live badge, map page, sign out) | 4 | 4 | 0 | 0 |

The 13 smoke checks:
1. `/nginx-health`
2. `/api/health/live`
3. `/api/health/ready`
4. SPA `/`
5. SPA deep link
6. CSP header present
7. `/docs` 404
8. `/openapi.json` 404
9. register 201
10. login 200 with `HttpOnly`+`Secure` refresh cookie
11. 1.1 MB body 413
12. WebSocket via nginx (101, accepted)
13. ticket reuse rejected

Backup and restore were tested separately with bash and PowerShell: the restore reached
revision 0006 with matching row counts, the overwrite guard refused, and name validation
refused. Graceful restart took 2.3 s.

Static checks:
- `ruff check` / `ruff format --check` (app + database): clean
- `alembic check`: no pending operations
- `npm run lint`: clean
- `npm run typecheck`: clean
- `npm run build`: succeeded (main chunk 477.64 kB / 149.98 kB gzip)
- `docker compose -f docker-compose.prod.yml config`: valid
- both images built: web 75.1 MB, backend 318 MB

**CI:** the workflow was validated as YAML and its steps were run by hand. It has **never run
on GitHub**, because nothing has been pushed yet (authentication blocked).

## 5. Final status classification

| Status | Met? | Evidence |
|---|---|---|
| Development complete | **Yes.** All spec modules are built, including the destination-change workflow and the audit log (Stage 9). | Audit §1, §5 |
| Integration complete | **Yes** | Journey tests, browser E2E, prod-stack smoke |
| Locally production-ready | **Yes** | Prod stack built, migrated, healthy, smoke-tested, backups restored |
| Deployment-ready | **Yes, conditionally.** Needs a host, domain, TLS and a filled `.env.production`. | DEPLOYMENT.md |
| Deployed and verified | **No** | No public deployment has been made |

## 6. Remaining work

- Owner decisions:
  - audit-log retention period
  - matching weights review with qualified personnel (no clinical validation exists)
- GitHub: authenticate, push `main` and the stacked branches, observe the first CI run,
  then merge the stages in order.
- Deployment: choose a provider and host, domain, TLS, off-site backup storage, and a
  schedule for backups and `purge-locations`.
- Security before real users (SECURITY_REVIEW.md §8):
  - dependency and image scanning
  - MFA for privileged roles
  - email delivery
  - external pen test
  - legal and privacy review
- Performance: a modest local load test was run in Part 11 (20 users, 0 errors); a load test
  on staging hardware is still needed before any capacity claim; optional bundle split;
  optional OSRM.
