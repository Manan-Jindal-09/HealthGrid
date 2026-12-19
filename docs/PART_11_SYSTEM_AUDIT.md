# Part 11 — Complete system audit

Date: 2026-12-20 · Branch: `feat/part-11-system-audit` (from Part 10 tip `fef6cc7`) ·
Companion documents: `PART_11_BUG_REGISTER.md`, `PART_11_TEST_RESULTS.md`,
`PART_11_REGRESSION_REPORT.md`.

Method: every claim below was checked by running something (tests, live HTTP/WebSocket
scripts, browser sessions, database queries, container inspection). Where a check could not
be run, the row says so. "Live" means against running servers; "mock" means a controlled stub.

## 1. Documents requested by the brief

| Document | Present |
|---|---|
| README.md, CLAUDE.md | yes |
| PROGRESS.md | yes, at `docs/PROGRESS.md` (there is no root-level copy) |
| docs/architecture.md, FINAL_IMPLEMENTATION_AUDIT.md, PROJECT_COMPLETION_REPORT.md | yes |
| docs/DEPLOYMENT.md, SECURITY_REVIEW.md, MATCHING_ALGORITHM.md | yes |
| docs/HOSPITAL_DISCOVERY.md, DESTINATION_CHANGE_WORKFLOW.md, AUDIT_LOGGING.md | yes |

Documentation that did not match reality: `SECURITY_REVIEW.md` §6 claimed `cap_drop: ALL`
on all services (false for db, redis, web; B-56). No feature documented as complete was found
missing.

## 2. Environment (measured)

| Item | Value |
|---|---|
| OS | Windows 11, PowerShell 5.1 + Git Bash |
| Python | 3.12.10 (`backend\venv`), `pip check`: no broken requirements |
| Key backend packages | FastAPI 0.168.1, SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.10, Pydantic 2.14.4, redis-py 8.2.1, uvicorn 0.58.0 |
| Node / npm | 24.13.0 / 11.6.2 |
| Docker / Compose | 29.10.2 / v5.8.1 |
| PostgreSQL / PostGIS | 16.9 / 3.5.2 (container `healthgrid-db`, port 5432) |
| Redis | 7.4.12 (container `healthgrid-redis`, host port 6380; native Redis on 6379 untouched) |
| Dev DB migration | `0008 (head)`; `alembic heads` single head; `alembic check`: no pending model changes |
| Health | `/api/health/live` 200 `alive`; `/api/health/ready` 200 `database: up, redis: up` (dev, isolated and prod stacks). The 503 path when a dependency is down is covered by `test_health.py` / `test_operations.py` (mocked failures) |
| Startup | Backend and frontend start without errors. At the start of this part neither dev server was running (machine restart); they were started in the app's terminal. |

## 3. Implementation inventory

Status legend: **Verified** = implemented and exercised in Part 11 · **Verified (mock)** =
exercised only against a controlled stub · **Not verifiable here** = needs something this
environment lacks.

| Feature | Status | Evidence (Part 11) |
|---|---|---|
| Authentication (register, login, refresh rotation + reuse detection, logout, password change/reset foundation, CSRF header, rate limits) | Verified | backend suites; live E2E (wrong password 401, missing CSRF 403, HttpOnly cookie, logout ends access + refresh); prod rate limit 429 observed. Logout gap fixed (B-51) |
| RBAC and ownership (4 roles) | Verified | route inventory §5; live E2E denials (patient/crew/admin/staff); cross-hospital request, trip, resource and destination-change ids answer 404; browser guards redirect to `/forbidden` |
| Patient portal | Verified | browser sweep of 7 pages at 3 widths; live E2E request → match → select → track → history |
| Hospital portal | Verified | browser sweep of 11 pages + request detail at 3 widths; live E2E accept, dispatch, complete, resource update (409 stale, 422 over capacity) |
| Hospital verification | Verified | prod bootstrap: hospitals register pending, staff approve via API; admin cannot approve (403, backend suite) |
| Resource management | Verified | DB constraint rejects occupied > total; optimistic lock 409; append-only history |
| Emergency requests | Verified | state machine via live E2E + suites; no "accepted" before review; priority labelled patient-reported (suite) |
| Matching engine | Verified | backend matching suites (engine, API, sensitivity incl. the 8 brief scenarios — see test results); live E2E: ranked, algorithm version present, no medical text |
| Hospital discovery (OSM/Overpass) | Verified live + mock | dev DB holds 281 OSM records loaded by the user's own search on 2026-12-20; isolated stack and prod stack served 100+ hospitals from cache; parsing, dedup, timeout, unavailable, cache paths with the stub server (29 tests) |
| Ambulance coordination | Verified | live E2E dispatch → accept → start → pickup → onboard → depart → arrive → complete, through Vite and through nginx |
| Live GPS | Verified (API level) | fixes refused before acceptance and after completion (409), invalid latitude 422, patient cannot post, patient gets no trail. Browser geolocation itself was not driven (no real device GPS in the test browser) |
| Route / ETA (OSRM) | Not verifiable here (live); verified fallback | no OSRM instance configured; route endpoint answers with straight-line distance, `traffic_aware` false, no invented ETA |
| Destination changes | Verified | live E2E: crew proposes, second pending refused 409, dispatching hospital cannot approve, proposed hospital approves, receiving hospital sees trip without patient contact |
| WebSockets / Redis Pub/Sub | Verified | live: ticket auth, single-use ticket, foreign Origin refused, `emergency_request.accepted` delivered after commit, payload without medical text/phone; suites cover channels, reconnection, resync |
| Audit logging | Verified | append-only trigger blocks UPDATE/DELETE (SQL test on throwaway DB); hospital admin sees only own hospital entries and no IPs/`auth.*`; patients and crews 403; CLI `audit-log` available |
| Production Docker stack | Verified (local) | built images, migrate job, non-root + zero capabilities after B-55/B-56, internal data network, only web published (127.0.0.1), API docs 404, security headers, 413 body limit, request-id propagation |
| Backup and restore | Verified | PowerShell and sh scripts: backup non-empty with SHA-256, restore into a NEW database, revision 0008, PostGIS 3.5.2, 24 tables, 8 triggers, identical row counts, app engine connects; restore refuses an existing database |
| CI (GitHub Actions) | Not verifiable here | `.github/workflows/ci.yml` exists; nothing is pushed, so no run could be observed |
| Email delivery, MFA | Not implemented (documented) | SECURITY_REVIEW R-4, R-5 |

## 4. Database audit

- Revision `0008` everywhere checked (dev, isolated E2E DB, prod-test DB, restored copies).
- 8 migrations, single head, `alembic check` clean: models and migrations agree.
- Read-only integrity queries on the **development** database (no writes): 0 negative
  availability, 0 occupied > total, 0 out-of-range coordinates (hospitals and discovered),
  0 duplicate `(source, external_id)`, 0 hospital admins without a hospital, 0 requests or
  trips without history, 0 trips with more than one pending destination change, 0 ambulances
  with more than one active trip.
- Constraints proven on a throwaway DB: `ck_healthcare_resources_allocations_within_total`,
  enum `ambulance_assignment_status`, `reject_audit_modification()` trigger.
- Migration upgrade from scratch: done for the throwaway `hg_e2e` database (0001 → 0008 then
  demo seed). Upgrade 0007 → 0008 with data and downgrade were verified in Part 10 and not
  repeated.

## 5. API inventory (generated from the running application)

112 routes: 57 GET, 44 POST, 8 PATCH, 2 DELETE, 1 WebSocket. Guards as wired in FastAPI
dependencies ("permission + own hospital" = `require_own_hospital`; "signed in" routes do
their object check in the service and answer 404 to non-participants, verified live).

| Route | Guard |
|---|---|
| `GET /` | public |
| `GET /api/health` | public |
| `GET /api/health/live` | public |
| `GET /api/health/ready` | public |
| `POST /api/auth/register` | public |
| `POST /api/auth/invitations/verify` | public |
| `POST /api/auth/register/ambulance-operator` | public |
| `POST /api/auth/register/hospital` | public |
| `POST /api/auth/login` | CSRF header |
| `POST /api/auth/refresh` | CSRF header |
| `POST /api/auth/logout` | CSRF header |
| `GET /api/auth/me` | signed in (ownership checked in service) |
| `POST /api/auth/change-password` | signed in (ownership checked in service) |
| `POST /api/auth/password-reset/request` | public |
| `POST /api/auth/password-reset/confirm` | public |
| `GET /api/users/me` | signed in (ownership checked in service) |
| `PATCH /api/users/me` | signed in (ownership checked in service) |
| `GET /api/patients/me` | role |
| `PATCH /api/patients/me` | role |
| `GET /api/hospitals/me/departments` | permission + own hospital |
| `POST /api/hospitals/me/departments` | permission + own hospital |
| `GET /api/departments/{department_id}` | permission + own hospital |
| `PATCH /api/departments/{department_id}` | permission + own hospital |
| `DELETE /api/departments/{department_id}` | permission + own hospital |
| `GET /api/hospitals/me/requests` | permission + own hospital |
| `GET /api/hospitals/me/requests/{request_id}` | permission + own hospital |
| `POST /api/hospitals/me/requests/{request_id}/accept` | permission + own hospital |
| `POST /api/hospitals/me/requests/{request_id}/decline` | permission + own hospital |
| `POST /api/hospitals/me/requests/{request_id}/complete` | permission + own hospital |
| `GET /api/hospitals/me/ambulances` | permission + own hospital |
| `POST /api/hospitals/me/ambulances` | permission + own hospital |
| `GET /api/hospitals/me/ambulances/{ambulance_id}` | permission + own hospital |
| `PATCH /api/hospitals/me/ambulances/{ambulance_id}` | permission + own hospital |
| `POST /api/hospitals/me/ambulances/{ambulance_id}/crew` | permission + own hospital |
| `POST /api/hospitals/me/ambulances/{ambulance_id}/service-status` | permission + own hospital |
| `POST /api/hospitals/me/ambulances/{ambulance_id}/deactivate` | permission + own hospital |
| `POST /api/hospitals/me/ambulances/{ambulance_id}/reactivate` | permission + own hospital |
| `GET /api/hospitals/me/ambulance-operators` | permission + own hospital |
| `POST /api/hospitals/me/ambulance-operators/{operator_id}/suspend` | permission + own hospital |
| `POST /api/hospitals/me/ambulance-operators/{operator_id}/reinstate` | permission + own hospital |
| `GET /api/hospitals/me/requests/{request_id}/eligible-ambulances` | permission + own hospital |
| `POST /api/hospitals/me/requests/{request_id}/ambulance-assignments` | permission + own hospital |
| `GET /api/hospitals/me/destination-change-requests` | permission + own hospital |
| `GET /api/hospitals/me/ambulance-assignments` | permission + own hospital |
| `GET /api/hospitals/me/specialists` | permission + own hospital |
| `POST /api/hospitals/me/specialists` | permission + own hospital |
| `GET /api/specialists/{specialist_id}` | permission + own hospital |
| `PATCH /api/specialists/{specialist_id}` | permission + own hospital |
| `DELETE /api/specialists/{specialist_id}` | permission + own hospital |
| `GET /api/resources/catalogue` | public |
| `GET /api/resources/public/search` | public |
| `GET /api/hospitals/me/resources` | permission + own hospital |
| `POST /api/hospitals/me/resources` | permission + own hospital |
| `GET /api/hospitals/me/resources/summary` | permission + own hospital |
| `GET /api/hospitals/me/resources/history` | permission + own hospital |
| `GET /api/resources/{resource_id}` | permission + own hospital |
| `PATCH /api/resources/{resource_id}` | permission + own hospital |
| `POST /api/resources/{resource_id}/update-availability` | permission + own hospital |
| `POST /api/resources/{resource_id}/request-verification` | permission + own hospital |
| `GET /api/resources/{resource_id}/history` | permission + own hospital |
| `GET /api/hospitals/me` | permission + own hospital |
| `PATCH /api/hospitals/me` | permission + own hospital |
| `POST /api/hospitals/me/resubmit` | permission + own hospital |
| `GET /api/hospitals/me/verification` | permission + own hospital |
| `GET /api/hospitals` | public |
| `GET /api/hospitals/nearby` | public |
| `GET /api/hospitals/{hospital_id}` | public |
| `GET /api/hospitals/{hospital_id}/departments` | public |
| `GET /api/hospitals/{hospital_id}/specialists` | public |
| `GET /api/hospitals/{hospital_id}/resources` | public |
| `GET /api/verification/hospitals` | permission |
| `GET /api/verification/hospitals/{hospital_id}` | permission |
| `POST /api/verification/hospitals/{hospital_id}/review` | permission |
| `GET /api/verification/hospitals/{hospital_id}/history` | permission |
| `GET /api/verification/resources` | permission |
| `GET /api/verification/resources/{resource_id}` | permission |
| `POST /api/verification/resources/{resource_id}/review` | permission |
| `POST /api/emergency-requests` | permission |
| `GET /api/emergency-requests/me` | permission |
| `GET /api/emergency-requests/{request_id}` | permission |
| `GET /api/emergency-requests/{request_id}/history` | permission |
| `POST /api/emergency-requests/{request_id}/cancel` | permission |
| `POST /api/emergency-requests/{request_id}/select-hospital` | permission |
| `POST /api/realtime/ticket` | signed in (ownership checked in service) |
| `WS /api/ws` | ticket (single use) + Origin check |
| `POST /api/matching/recommendations` | permission |
| `GET /api/matching/recommendations/{recommendation_id}` | permission |
| `GET /api/matching/requests/{emergency_request_id}` | permission |
| `GET /api/operators/me` | permission |
| `PATCH /api/operators/me` | permission |
| `POST /api/operators/me/duty` | permission |
| `GET /api/operators/me/assignments` | permission |
| `GET /api/emergency-requests/{request_id}/ambulance` | permission |
| `POST /api/emergency-requests/{request_id}/ambulance` | permission |
| `GET /api/ambulance-assignments/{assignment_id}` | signed in (ownership checked in service) |
| `POST /api/ambulance-assignments/{assignment_id}/location` | permission |
| `GET /api/ambulance-assignments/{assignment_id}/route` | signed in (ownership checked in service) |
| `GET /api/ambulance-assignments/{assignment_id}/trail` | signed in (ownership checked in service) |
| `GET /api/ambulance-assignments/{assignment_id}/destination-options` | signed in (ownership checked in service) |
| `GET /api/ambulance-assignments/{assignment_id}/destination-change-requests` | signed in (ownership checked in service) |
| `POST /api/ambulance-assignments/{assignment_id}/destination-change-requests` | signed in (ownership checked in service) |
| `POST /api/ambulance-assignments/{assignment_id}/{action}` | signed in (ownership checked in service) |
| `GET /api/destination-change-requests/{change_id}` | signed in (ownership checked in service) |
| `POST /api/destination-change-requests/{change_id}/approve` | permission + own hospital |
| `POST /api/destination-change-requests/{change_id}/reject` | permission + own hospital |
| `POST /api/destination-change-requests/{change_id}/cancel` | signed in (ownership checked in service) |
| `GET /api/audit-logs` | signed in (ownership checked in service) |
| `GET /api/discovery/hospitals/nearby` | permission |
| `GET /api/discovery/hospitals/{record_id}` | permission |
| `GET /api/discovery/link-reviews` | permission |
| `POST /api/discovery/link-reviews/{record_id}` | permission |
| `POST /api/discovery/hospitals/{record_id}/dispute` | permission |

Public routes are the health probes, self-registration (patients; hospital onboarding creates
a *pending* hospital; operator registration needs a CLI invitation), password reset, and the
directory of **approved** hospitals and their public resources (a pending hospital answers 404).
