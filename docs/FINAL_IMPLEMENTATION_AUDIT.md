# Final implementation audit (Stage 8, updated in Stages 9, 10 and 11)

Audit date: 2026-12-18. Branch `feat/part-8-production-readiness`, based on `6f64ccc`
(Stage 7). Method:
1. Read the code of every module.
2. Run the full automated suites.
3. Run the cross-module journey tests (`backend/app/tests/test_journeys.py`).
4. Use the browser E2E from Stages 3–7 (recorded in docs/PROGRESS.md).
5. Build and start the production stack locally (`docker-compose.prod.yml`).

A module is "Complete and verified" only if automated tests **and** a run-time check cover it.
Files existing is not enough.

Statuses: **Complete and verified** · **Implemented but not fully tested** · **Partially
implemented** · **Missing** · **Broken**.

## 1. Module audit

| Module | Expected functionality | Actual implementation | Status |
|---|---|---|---|
| Project foundation | FastAPI, React, PostgreSQL+PostGIS, Redis, Alembic, Docker | Modular monolith (`backend/app/modules/*`), Vite React 19 SPA, PostGIS 16-3.5, Redis 7, Alembic 0001–0006, dev compose. Health and readiness endpoints. | Complete and verified |
| Authentication | Register, login, JWT, refresh rotation, logout, RBAC, profile, password reset | Argon2id, 15-min JWT in memory, HttpOnly rotated refresh cookie with reuse detection (Redis families), CSRF header, rate limits, `token_version` revocation, reset and invitation tokens hashed, CLI for privileged accounts | Complete and verified |
| Hospital management | Onboarding, verification, profile, departments, specialists | Atomic hospital + first admin registration. Verification state machine (staff only, history). Own-hospital scoping; foreign ids answer 404. Department and specialist CRUD, public read APIs. | Complete and verified |
| Resource management | Availability, history, freshness, verification, concurrency | Generated `available_quantity`, row lock + version (409), append-only history (DB trigger), freshness separate from verification, resource verification and dispute | Complete and verified |
| Patient portal | Dashboard, discovery, details, map, emergency requests, tracking, cancel, hospital accept/decline | All pages on real APIs. Request state machine with history. Consent snapshot. Location rounding. Idempotency key. | Complete and verified |
| Real-time system | WebSockets + Redis Pub/Sub, authorization, reconnection | Ticket auth, Origin check, channel grammar + default-deny authorization, per-worker manager, post-commit publishing, resync, frontend hooks | Complete and verified (single host; multi-worker delivery tested through Redis) |
| Matching engine | Deterministic, explainable hospital recommendations | Pure engine (filters, then scoring, then explanations), PostGIS distance, optional OSRM ETA (never fabricated), append-only `hospital_matching_runs`, patient selection via `select-hospital` | Complete and verified (OSRM ETA not tested against a live OSRM) |
| Ambulance coordination | Fleet, dispatch, operator acceptance, GPS, route/ETA, trip lifecycle | Fleet and crew, explicit dispatch by the destination hospital, assignment state machine with row locks, consented GPS sharing, thinned history, `assignment:` events, rounded patient view, purge CLI | Complete and verified. The destination-change workflow (spec 7.9) was added in Stage 9 (see §5). |
| Deployment | Production configuration, containers, CI, backups, docs | Stage 8: prod compose (non-root, read-only, internal data network, migrate job), nginx image (CSP, WS proxy), startup validators, JSON logs and request ids, backup/restore scripts, CI production-stack job, deployment guide | Implemented and verified **locally**. Not deployed to a public host. CI never observed running on GitHub. |

## 2. Integration verification (cross-module)

| Flow | Evidence | Result |
|---|---|---|
| Patient registers → profile → discovery → emergency request → hospital sees it live → accepts → patient sees it live | `test_journey_patient_emergency_request` | pass |
| Patient cancels; a late accept answers 409; a hospital declines | `test_journey_patient_cancels_and_hospital_declines` | pass |
| Hospital registers → pending (not public) → staff review → approved → resources → live update → stale version 409 → history | `test_journey_hospital_onboarding_and_resources` | pass |
| Request → matching (filters, score, reasons, no "verified" claims, deterministic) → patient selects | `test_journey_matching_and_selection` | pass |
| Accepted request → dispatch → operator accepts → GPS (live event to patient, rounded, no trail) → pickup → arrival → complete → GPS refused | `test_journey_ambulance_coordination` | pass |
| Cross-tenant and IDOR: foreign patient, request, resource → 404; non-staff verification → 403; anonymous → 401; self-registering as hospital_admin → 422; foreign WS channels rejected | `test_journey_cross_tenant_access_is_denied` | pass |
| Browser E2E per stage (patient, hospital, staff, operator) | docs/PROGRESS.md, Stages 3–7 | pass (recorded then) |
| Production stack: build, migrate 0001→0006, health, SPA deep link, CSP, docs hidden, register, login (Secure cookie), 413, WS through nginx, ticket reuse rejected, backup + restore (bash and PowerShell) | Run on 2026-12-18, see PROJECT_COMPLETION_REPORT.md | pass |

## 3. Gaps found in this audit and what happened to them

| Gap | Severity | Resolution |
|---|---|---|
| No liveness/readiness split | High (deploy) | `GET /api/health/live`, `GET /api/health/ready` (503 when not ready); tests |
| No request correlation ids; text-only logs | Medium | `RequestContextMiddleware`, `X-Request-ID` (nginx → backend), JSON logs (`LOG_FORMAT`), request id in `internal_error` |
| No request-body limit | Medium | 1 MiB default (`MAX_REQUEST_BODY_BYTES`), Content-Length and streamed bodies; nginx `client_max_body_size 1m` |
| API docs public in production | Low | Off in production unless `API_DOCS_ENABLED=true` |
| Production settings accepted empty or HTTP CORS and `DEBUG` | Medium | Startup validator; tests |
| No Redis password support | Medium | `REDIS_PASSWORD` in sync, async and probe clients |
| Migrations ran in every API container start | Medium | One-shot `migrate` service; image CMD runs uvicorn only |
| DB and Redis ports exposed; dev-only compose; no frontend image | High (deploy) | `docker-compose.prod.yml`, `frontend/Dockerfile`, nginx config |
| CI: no Docker build or stack smoke test | Medium | `backend-image` and `production-stack` jobs (not yet run on GitHub) |
| No backup tooling | High (ops) | `scripts/backup-db.*`, `scripts/restore-db.*` (restore only into a new database), tested |
| PowerShell restore guard broken by PS 5.1 argument quoting | Medium | Found while testing; fixed (SQL on stdin, no embedded quotes) |
| nginx `log_format` in the server block (container crash-looped) | High (deploy) | Found while testing; moved to http level |
| No demo accounts | Low | `database/seed_demo.py` (synthetic, idempotent, refuses staging and production) |
| Map tile URL hard-coded | Low | `VITE_MAP_TILE_URL` |
| `.env.production.example` ignored by git | Low | `.gitignore` exception; `backups/` and `*.dump` ignored |

## 4. Still open (not built)

| Item | Why not | Where tracked |
|---|---|---|
| Live OSRM routing | No OSRM instance configured; straight-line distance and ETA are labelled as unavailable | DEPLOYMENT.md §11 |
| Email delivery (reset, invitations) | No provider; tokens go out of band via CLI | SECURITY_REVIEW.md R-5 |
| MFA for privileged roles | Not in scope so far | SECURITY_REVIEW.md R-4 |
| Dependency and image scanning in CI | Not added | SECURITY_REVIEW.md R-2 |
| Load testing | No staging environment | PERFORMANCE_REVIEW.md §6 |
| Public deployment | Needs provider, domain and authorization | DEPLOYMENT.md §11 |

## 5. Stage 9 update (2026-12-18, branch `feat/part-9-final-completion`)

| Item | Before Stage 9 | Now | Status |
|---|---|---|---|
| Ambulance destination change | Destination fixed at dispatch (`hospital_id` = dispatcher = destination) | `destination_change_requests` + `destination_hospital_id`; request → proposed hospital approves/rejects; row locks, one pending per trip, supersede; route recalculation with retry; events; patient, operator and hospital UI (docs/DESTINATION_CHANGE_WORKFLOW.md) | Complete and verified (21+1 API tests, journey, frontend tests, browser check) |
| Centralized audit log | Per-domain history tables only | `audit_logs` (append-only trigger, no FK on actor, `hospital_ids` scope); `audit.record` in the business transaction across auth, hospitals, verification, resources, emergencies, matching, ambulances, destination changes; `GET /api/audit-logs`; hospital and verification activity pages; CLI (docs/AUDIT_LOGGING.md) | Complete and verified (22 tests, journey, frontend tests, prod-stack check) |
| Matching review | Weights 0–100 each, unchecked sum; missing distance could raise a score; runs recorded only the algorithm version | Sum-100 validation, algorithm 1.1 (missing distance scores 0 when others have one), `config_version`; sensitivity analysis on 9 synthetic hospitals × 4 weight sets; weights kept (docs/MATCHING_ALGORITHM.md) | Complete and verified (10 sensitivity tests + engine/API tests). Not clinically validated. |
| Migration 0007 | — | Fresh install, upgrade from Part 8 data (dev copy and prod-test stack), downgrade, re-upgrade, `alembic check` | Verified |

Bug found during the Stage 9 browser check: the destination options and trip brief
measured the distance from a loaded WKB element, which PostGIS received as `geometry` and
answered in planar degrees (shown as "0 km"). Fixed by building `geography` points from
the coordinate properties; regression test `test_distances_are_geodesic_metres`.

## 6. Part 10 update (2026-12-19, branch `feat/part-10-hospital-discovery`)

| Item | Before | Now | Status |
|---|---|---|---|
| Patient hospital discovery | Approved, registered hospitals only ("No approved hospitals in this area" outside the synthetic Pune data) | Partners + hospitals discovered in OpenStreetMap (Overpass), labelled by HealthGrid participation, resources unknown for non-partners | Complete and verified (29 API tests, 12 UI tests, live and prod-stack checks) |
| Deduplication | — | Conservative auto-link, staff review of possible duplicates, one listing per facility | Complete and verified |
| Matching | Partners only | Unchanged scoring; unscored `nearby_not_on_healthgrid`; discovery suitability mode | Complete and verified |
| External provider | None (OSRM optional) | Overpass with tile cache, background refresh, stale fallback | Live integration verified against the public instance (slow: 41-52 s per area) |

Not built: city/PIN-code search (no geocoder), self-hosted Overpass.

## 7. Part 11 update (2026-12-20, branch `feat/part-11-system-audit`)

A full system audit re-verified every module by running it (details:
`PART_11_SYSTEM_AUDIT.md`, numbers: `PART_11_TEST_RESULTS.md`). Every module in §1 stays
**Complete and verified**; no P0 or P1 defect was found. Fixed in Part 11:

| Item | Finding | Now | Status |
|---|---|---|---|
| Logout (B-51) | Session survived when the refresh cookie was not sent | Bearer token's session revoked too | Complete and verified |
| Production backend (B-52) | Busy worker killed by uvicorn's 5 s health ping → 502 | 30 s, configurable | Complete and verified (load-dependent, not reproducible on demand) |
| Search (B-53) | `%`/`_` acted as wildcards | Escaped everywhere | Complete and verified |
| Redis container (B-55) | Ran as root with default capabilities | uid 999, `cap_drop: ALL` | Complete and verified |
| Container hardening docs (B-56) | Claimed for all services | Matches the configuration | Complete and verified |
| Load testing (§4 "still open") | Not done | Modest local load test (20 users, 60 s, two configurations) | Done locally; no staging environment, not a capacity claim |

