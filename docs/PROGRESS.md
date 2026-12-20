# HealthGrid — Development Progress

_Last updated: 2026-12-20_

## Current position

- **Completed stages:** Stage 1 ✅ · Stage 2 ✅ · Stage 3 ✅ · Stage 4 ✅ · Stage 5 ✅ · Stage 6 ✅ · Stage 7 ✅ · Stage 8 — Production readiness ✅ (verified locally; not deployed) · Stage 9 — Final feature completion ✅ · Part 10 — Automatic hospital discovery ✅ (local) · Part 11 — System audit ✅ (local)
- **Branches (stacked, none merged into `main` yet):** `main` (`af0a2ef`) ←
  `feat/stage-2-auth` (`e37434a`) ← `feat/stage-3-hospitals` (`7716b5c`) ←
  `feat/stage-4-patient-portal` (`10e555a`) ← `feat/stage-5-realtime` (`b163a9d`) ←
  `feat/stage-6-matching` (`489ad58`) ← `feat/stage-7-ambulance` (`6f64ccc`) ←
  `feat/part-8-production-readiness` (Stage 8 commits) ← `feat/part-9-final-completion` (Stage 9 commits) ← `feat/part-10-hospital-discovery` (Part 10 commits) ← `feat/part-11-system-audit` (Part 11 commits)
- **Next:** owner decisions (push to GitHub, first CI run, deployment target, audit retention period, matching weights review with qualified personnel). Nothing is deployed; no external action without approval.

## STAGE 1 — PROJECT FOUNDATION ✅

- [✓] 1.1 WSL2 and Docker installed and verified
- [✓] 1.2 Project structure and GitHub setup (local repo; remote not connected yet)
- [✓] 1.3 Docker Compose: PostgreSQL + PostGIS + Redis
- [✓] 1.4 FastAPI backend foundation
- [✓] 1.5 Alembic and PostGIS migration
- [✓] 1.6 React frontend foundation
- [✓] 1.7 Frontend-backend integration

### Verified results (2026-12-17)

| Area | Check | Result |
|---|---|---|
| Tools | Python 3.12.10 (`py -3.12`), Node 24.13.0, npm 11.6.2, Git 2.50.1, Docker 29.10.2, Compose v5.8.1, WSL2 (Ubuntu + docker-desktop) | ✅ |
| Docker | `healthgrid-db` and `healthgrid-redis` start and report `(healthy)` | ✅ |
| Docker | `pg_isready` accepting connections; `redis-cli ping` → `PONG` | ✅ |
| Docker | Volumes persist: Redis key and `alembic_version` survived `docker compose down` + `up` | ✅ |
| Database | `alembic upgrade head` → `0001`; downgrade/upgrade cycle; `alembic check` clean | ✅ |
| Database | `SELECT PostGIS_Full_Version()` → PostGIS 3.5.2; `ST_Distance` geography query works | ✅ |
| Backend | `GET /` → welcome message; `GET /api/health` → 200 healthy with real versions | ✅ |
| Backend | Redis stopped → 503 `degraded` in ~1.2 s; PostgreSQL stopped → 503 `degraded` in ~1.1 s | ✅ |
| Backend | Swagger UI at `/docs`; `X-API-Version: 1` header | ✅ |
| Backend | pytest 13/13 passed (incl. live PostGIS/Redis integration test); Ruff clean | ✅ |
| Backend | Docker image builds; `--profile app` waits for healthy db/redis, runs migrations, serves healthy | ✅ |
| Frontend | Vitest 11/11 passed; oxlint clean; `tsc -b` clean; production build OK | ✅ |
| Integration | Browser at http://localhost:5173 shows live status from `/api/health` via Vite proxy (PostgreSQL 16.9, PostGIS 3.5.2, Redis 7.4.12) | ✅ |
| Integration | Degraded state rendered when Redis was stopped; routes `/patient`, `/hospital`, `/operator`, 404 work; mobile layout OK | ✅ |

## STAGE 2 — AUTHENTICATION AND USER MANAGEMENT ✅

- [✓] 2.1 Inspect Part 1 codebase and verify existing services
- [✓] 2.2 Design authentication and user database models (`users`, `patients`)
- [✓] 2.3 Alembic migration `0002` (up → down → up tested; `alembic check` clean)
- [✓] 2.4 Password hashing (Argon2id) and security utilities
- [✓] 2.5 JWT access tokens (15 min) and verification
- [✓] 2.6 Redis refresh-token sessions: rotation, reuse detection, revocation
- [✓] 2.7 Patient registration (user + patient profile in one transaction)
- [✓] 2.8 Login, refresh and logout APIs (HttpOnly cookie, CSRF checks, rate limits)
- [✓] 2.9 Current-user and profile APIs
- [✓] 2.10 RBAC and ownership foundations (permission matrix, dependencies)
- [✓] 2.11 Password change and password-reset foundation (dev-only token exposure)
- [✓] 2.12 Authentication integrated into React (`api.ts`, `auth.service.ts`)
- [✓] 2.13 Login, registration, operator sign-up, password reset and account pages
- [✓] 2.14 AuthContext and Axios interceptors (single-flight refresh)
- [✓] 2.15 Protected routes and role redirection
- [✓] 2.16 Backend and frontend tests
- [✓] 2.17 Debug and resolve issues (B-6 … B-11)
- [✓] 2.18 Documentation and tracker updated
- [✓] 2.19 Git commit on `feat/stage-2-auth`

Deferred by design: `POST /api/auth/register/hospital` → Stage 3. A hospital admin must
belong to a hospital, the `hospitals` table is a Stage 3 table, and placeholder hospitals
are not allowed (see `docs/database_design.md`, users table).

### Verified results (2026-12-17)

| Area | Check | Result |
|---|---|---|
| Database | Migration `0002` up → down (enums and tables removed) → up; `alembic check` clean; `\d users` shows both CHECK constraints | ✅ |
| Backend | pytest **140/140** passed (42 unit + 98 integration against `healthgrid_test_db` and Redis DB 1 / `hgtest`); Ruff check + format clean | ✅ |
| Backend | Concurrency: 16 threads rotating one refresh token → exactly 1 success, 15 conflicts; 6 parallel HTTP refreshes → 1×200, 5×409 | ✅ |
| Frontend | Vitest **68/68** passed (route guards for all 4 roles, login/registration validation, loading and error states, role redirects, session restore, logout, session expiry, password change and reset, Axios interceptor single-flight/retry/no-loop); oxlint clean; `tsc -b` clean; production build OK | ✅ |
| E2E (browser) | Patient registers → lands on `/patient/dashboard`; reload restores the session; `document.cookie` empty (HttpOnly) and no Web Storage keys; `/hospital/dashboard` → 403 page | ✅ |
| E2E (browser) | Sign out → reload of a protected page goes to sign-in; wrong password → generic error; sign in with "keep me signed in" returns to the requested page | ✅ |
| E2E (browser) | Profile update saved; password change signs out every session with a notice; dev password reset: link labelled "no email was sent", token removed from the address bar, new password works | ✅ |
| E2E (browser) | Operator invitation from CLI → sign-up → `/operator/dashboard`; the same invitation link is refused afterwards | ✅ |
| E2E (browser) | Verification staff (CLI) → `/hospital/verify`; `/hospital/dashboard` → 403; mobile layouts of sign-in and hospital onboarding pages OK | ✅ |
| Live API | Used reset token → 400; old password → 401; no CSRF header / foreign Origin → 403; cookie `HttpOnly; Path=/api/auth; SameSite=strict`; `Cache-Control: no-store`; no `password_hash` in responses; `expires_in` 900 | ✅ |
| Live API | Rotation changes the cookie; old cookie within 10 s → 409; after 10 s → 401 `refresh_token_reused`, newest cookie and access token then revoked; logout revokes refresh and access tokens | ✅ |
| Live API | Deactivated account: correct password → 403 `account_inactive`, wrong password → 401 (status not revealed); reactivation works | ✅ |

### Stage 2 definition of done

- [✓] User database model · [✓] Patient profile model · [✓] Migration successful
- [✓] Password hashing · [✓] JWT authentication · [✓] Access-token expiration
- [✓] Refresh-token rotation · [✓] Redis session management
- [✓] Patient registration · [✓] Login · [✓] Logout · [✓] Token refresh
- [✓] Current-user API · [✓] Profile management · [✓] Password change
- [✓] Password-reset foundation · [✓] Role-based access control
- [✓] Protected frontend routes · [✓] React auth context · [✓] Axios interceptors
- [✓] Backend tests pass · [✓] Frontend tests pass
- [✓] Documentation updated · [✓] PROGRESS.md updated · [✓] Git commit created

## STAGE 3 — HOSPITAL PORTAL ✅

- [✓] 3.1 Inspect repository, branch `feat/stage-3-hospitals` created on top of Stage 2
- [✓] 3.2 Models + migration `0003` (9 tables, 13 enums, FK `users.hospital_id`, append-only trigger); up → down → up and `alembic check` clean
- [✓] 3.3 Hospital onboarding: hospital + first admin + first history row in one transaction
- [✓] 3.4 Verification workflow (hospitals and resources) with append-only audit trails
- [✓] 3.5 Hospital profile, departments, specialists (owner-only, soft delete, same-hospital composite FK)
- [✓] 3.6 Resources: catalogue, generated availability, CHECK constraints, history, freshness, row lock + version
- [✓] 3.7 Public read APIs for approved hospitals (no private fields)
- [✓] 3.8 Hospital Portal UI (dashboard, profile, departments, specialists, resources, history, verification) and staff verification area
- [✓] 3.9 Backend, frontend and browser tests; docs; commit

### Verified results (2026-12-17)

| Area | Check | Result |
|---|---|---|
| Database | `0003` up → down (types, tables, trigger function removed) → up on `healthgrid_test_db`; dev DB upgraded with its 3 users kept; `alembic check` clean | ✅ |
| Backend | pytest **251/251** (140 Stage 1–2 + 111 Stage 3); Ruff check + format clean | ✅ |
| Backend | Concurrency: 2 admins on version 1 → one 200, one 409, available 0 not −2; 8 writers with a stale version → 1×200, 7×409; 8 retrying admissions into 2 free ICU beds → exactly 2 admitted, 6 refused, history versions [1, 2, 3] | ✅ |
| Backend | Security: 401 for all 20 management/verification endpoints without a token; 403 for patient/operator/staff on management; cross-hospital ids → 404; `hospital_id`/`role`/`available_quantity` in payloads → 422; public endpoints crawled for private strings: none found | ✅ |
| Frontend | Vitest **100/100** (68 Stage 1–2 + 32 Stage 3); oxlint clean; `tsc -b` clean; production build OK, main chunk 462 kB (portal pages lazy-loaded) | ✅ |
| E2E (browser) | Synthetic hospital registered → auto sign-in → pending dashboard with empty states; departments (case-insensitive duplicate refused), specialist, ICU beds 20/15/2/1 (live "2 available"), emergency department by status | ✅ |
| E2E (browser) | Two tabs edited the same ICU resource: second save got the 409 conflict message, "Load the latest values" showed the other tab's change; history has exactly 3 rows | ✅ |
| E2E (browser) | Verification staff (CLI) → `/verification` queue → start review → approve; timeline names the reviewer; public API then serves the hospital without registration number, e-mails or specialist phone | ✅ |
| E2E (browser) | 375 px viewport: no horizontal overflow on the verification area | ✅ |

Not covered in the browser (covered by backend integration and frontend tests instead):
resource verification request/verify/dispute, rejection and changes-requested flows.

## STAGE 4 — PATIENT PORTAL AND EMERGENCY REQUESTS ✅

- [✓] 4.1 Inspection: Part 3 verified (251 backend + 100 frontend tests green, committed `7716b5c`); branch `feat/stage-4-patient-portal`
- [✓] 4.2 Migration `0004` (patient address/medical notes; `emergency_requests`, `emergency_request_history`); up → down → up, `alembic check` clean
- [✓] 4.3 Patient profile GET/PATCH with completion indicator
- [✓] 4.4 Discovery: filters (department, specialization, resource category, verified resources), PostGIS distance, radius, `/hospitals/nearby`, per-category summaries
- [✓] 4.5 Emergency requests: state machine, history, idempotency, rate limit and open-request cap, lazy expiry, consent-based medical snapshot, hospital accept/decline/complete
- [✓] 4.6 Patient Portal UI: dashboard, profile, discovery, hospital details, map, 7-step request form, my requests, request tracking (polling + refresh), cancellation
- [✓] 4.7 Hospital Portal: incoming requests list and detail with accept/decline/complete; dashboard banner for waiting requests
- [✓] 4.8 Tests, browser E2E, docs, commit

### Verified results (2026-12-17)

| Area | Check | Result |
|---|---|---|
| Database | `0004` up → down (tables, 3 enums, patient columns removed) → up on the test DB; dev DB upgraded; `alembic check` clean | ✅ |
| Backend | pytest **321/321** (251 Stage 1–3 + 70 Stage 4); Ruff check + format clean | ✅ |
| Backend | Idempotency: 4 parallel submissions with one key → one 201, three 200, one request, one history row | ✅ |
| Backend | Simultaneous patient cancel and hospital decline → one 200, one 409, exactly 3 history rows (stable over 3 runs) | ✅ |
| Backend | Security: unauthenticated 401; wrong roles 403; another patient's / hospital's request 404; `patient_id`, `status`, `hospital_id` in bodies 422; malformed ids 422; public endpoints contain no patient notes or phone | ✅ |
| Backend | Distance: matches a haversine reference within 1 %; radius and nearest-first sorting; invalid/partial coordinates 422 | ✅ |
| Frontend | Vitest **118/118** (100 earlier + 18 Stage 4); oxlint, `tsc -b`, production build clean (main chunk 467 kB, portal pages lazy) | ✅ |
| E2E (browser) | Synthetic patient registered → dashboard (0 % profile, honest empty states) → discovery with manual location (2.19 km, request sent with coordinates rounded to 3 decimals) → hospital details (stale + hospital-reported labels, no private phone) | ✅ |
| E2E (browser) | 7-step request to the approved synthetic hospital → "Waiting for hospital review" (not accepted) with 2-entry timeline → hospital admin dashboard banner "1 emergency request waiting" → accept with note → patient sees "Accepted by …", note and 3-entry timeline (staff name hidden) | ✅ |
| E2E (browser) | Second, unassigned request ("Submitted · no hospital selected") cancelled with a reason; 375 px viewport: no horizontal overflow on the form and discovery pages | ✅ |
| E2E (browser) | Map page renders the hospital marker; OpenStreetMap tiles were blocked in this browser pane by `ERR_CERT_AUTHORITY_INVALID` (local network/certificate setup, not app code) | ⚠️ environment |

## STAGE 5 — REAL-TIME INFRASTRUCTURE ✅

- [✓] 5.1 Inspection: Parts 3 and 4 verified (321 backend + 118 frontend tests, committed `10e555a`); branch `feat/stage-5-realtime`; no migration needed
- [✓] 5.2 Backend `app/realtime/`: event envelope + catalogue, logical channels, publisher (after commit, best effort), per-worker Redis subscriber (validation, de-duplication, reconnect), connection manager (bounded queues, per-user limit, slow-consumer close)
- [✓] 5.3 Authentication: single-use 30 s tickets (`POST /api/realtime/ticket`, hashed in Redis, bound to session + `token_version`), Origin check, periodic session re-check, close codes; tickets redacted from Uvicorn logs
- [✓] 5.4 Subscription authorisation per role (own user / own hospital / own or assigned request / approved hospitals' public channels / staff verification channel); unknown names denied
- [✓] 5.5 Events from resources (create, details, availability, verification), emergency requests (created, accepted, declined, cancelled, completed, status_changed incl. send-to-hospital and expiry) and hospital verification; minimal per-audience payloads
- [✓] 5.6 Frontend: `RealtimeClient` (backoff + jitter, heartbeat, offline/online, de-dup, ref-counted subscriptions, resync), `RealtimeProvider`, hooks, header status indicator, freshness labels that age in real time
- [✓] 5.7 Live pages: hospital resources (row patch by version), hospital dashboard, hospital requests (+ new-request banner), request details (both sides), patient dashboard / my requests / discovery / hospital details / map, verification pages; polling only as fallback
- [✓] 5.8 Tests, browser E2E, docs (`docs/realtime.md`), commit

Audit logging: the per-domain append-only audit tables from Stages 3–4
(`healthcare_resource_history`, `resource_verification_reviews`,
`hospital_verification_reviews`, `emergency_request_history`) record every change with
actor and reason. A generic `audit_logs` table was not added (no migration in Stage 5);
see the open items.

### Verified results (2026-12-18)

| Area | Check | Result |
|---|---|---|
| Backend | pytest **353/353** (321 earlier + 32 Stage 5); Ruff check + format clean | ✅ |
| Backend | WebSocket auth: no/invalid/used ticket 4401, access token rejected as ticket, bad or missing Origin 4403, revoked session and deactivated user rejected, open socket closed 4401 after revocation | ✅ |
| Backend | Subscriptions: own request ✓; other patient's request, other hospital, private hospital channel, `verification` as patient/admin, unapproved hospital's public channel, raw Redis names, `*` all rejected | ✅ |
| Backend | Delivery: patient + assigned hospital only; unrelated patient/hospital receive nothing; no description, phone, coordinates, notes or reasons in events; public payload has no reserved/out-of-service counts; pending hospitals not broadcast publicly | ✅ |
| Backend | 409 stale version and 422 over-allocation publish nothing; REST still 201 when Redis publish fails | ✅ |
| Backend | Two managers (= two workers) both receive a published event; subscriber reconnects after a Redis outage; malformed and duplicate bus messages dropped; slow consumer closed 1013 | ✅ |
| Frontend | Vitest **138/138** (118 earlier + 20 Stage 5); oxlint, `tsc -b`, production build clean (main chunk 477 kB) | ✅ |
| E2E (browser) | Admin on `127.0.0.1:5173` and patient on `localhost:5173` (separate cookies), both "Live updates on". Admin ICU 15→11 occupied: patient details page (not reloaded) shows 5 available, Fresh | ✅ |
| E2E (browser) | Patient submits ER-261217-C2JZEG: admin requests page shows "New request ER-261217-C2JZEG is waiting for your review" and 2 requests without reload, no medical text. Admin accepts with note: patient tracking page shows "Accepted by hospital", note, 3-entry timeline | ✅ |
| E2E (browser) | Patient goes offline (indicator "Offline — showing latest available data"), admin sets 13 occupied, patient still shows 5; back online → "Live updates on" and 3 available (REST resync) | ✅ |
| E2E (browser) | Admin signs out: server logs `WebSocket closed … code=0`; indicator removed. Handshake log lines show `ticket=[redacted]` | ✅ |

## STAGE 6 — INTELLIGENT HOSPITAL MATCHING ✅

- [✓] 6.1 Inspection: Stages 3–5 verified (353 backend + 138 frontend tests at `b163a9d`); branch `feat/stage-6-matching`; dependencies present (resources with generated availability, freshness, verification, request types/categories, PostGIS locations, `select-hospital`, public hospital channels)
- [✓] 6.2 Engine (`modules/matching/`): centralised requirement mapping + aliases; hard filters (approved/active, required resources, department, on-duty/on-call specialist, emergency services, radius); confirmed / provisional / unavailable / missing states; six weighted dimensions with renormalisation; deterministic ranking; explanations from structured facts
- [✓] 6.3 PostGIS distance + radius; optional OSRM ETA (top 5, one call, cached, never scored, never fabricated)
- [✓] 6.4 API: `POST /api/matching/recommendations`, `GET …/recommendations/{id}`, `GET …/requests/{id}`; permission `matching:run_own`; rate limit; append-only `hospital_matching_runs` (migration `0005`)
- [✓] 6.5 Patient UI `/patient/matching/:requestId`: filters, ranked cards with score breakdown, reasons and warnings, unconfirmed and excluded lists, map with rank markers, comparison (up to 3), confirm-and-send through the existing workflow, live "may be outdated" banner, limitations
- [✓] 6.6 Synthetic seed script `database/seed_data.py` (8 hospitals around Pune, varied distances/freshness/verification; rerunnable; refuses staging/production)
- [✓] 6.7 Tests, performance check, browser E2E, docs (`docs/matching-engine.md`), commit

### Verified results (2026-12-18)

| Area | Check | Result |
|---|---|---|
| Backend | pytest **404/404** (353 earlier + 51 Stage 6: 37 engine unit, 14 API integration); Ruff check + format clean | ✅ |
| Backend | Migration 0005 up → down → up; `alembic check`: "No new upgrade operations detected"; `schema.sql` regenerated | ✅ |
| Backend | Eligibility: pending/rejected/inactive hospitals excluded; missing vs none-available vs stale/unknown/disputed distinguished; off-duty specialist not counted; emergency services required when needed; radius | ✅ |
| Backend | Scoring: formula, quantity cap, distance decay (0/5/20/50 km → 100/100/36.8/5.0), freshness and verification independent, renormalisation without location, mandatory filters beat high scores, stable tie-breaks, identical output for identical input | ✅ |
| Backend | Security: other patient's request/run 404, no token 401, other roles 403, closed request 409, bad input 422, 21st run in 10 min 429; no description, phone, address or patient coordinates in response or stored run; stored runs cannot be updated | ✅ |
| Backend | OSRM stub: one table call for 5 hospitals, second run from cache, origin rounded; slow / down / unroutable routing → no ETA, same scores | ✅ |
| Performance | 80 approved hospitals, 160 resources, routing off, local Docker: **8 SQL queries** (same as with 5 hospitals), **171 ms**, response **29,099 bytes** | ✅ measured |
| Frontend | Vitest **145/145** (138 earlier + 7 Stage 6); oxlint, `tsc -b`, production build clean (MatchingPage chunk 21 kB, main chunk 477 kB) | ✅ |
| E2E (browser) | Patient (localhost) submits ER-261217-8VE6Y7 (ICU + oxygen, no hospital) → "Find suitable hospitals" → 4 confirmed, 2 unconfirmed (stale / unknown), 3 not suitable of 9 within 50 km; rank 1 scored 95.3 as in the worked example; "Travel time not available" (no OSRM) | ✅ |
| E2E (browser) | Comparison of ranks 1 and 3 shows score, distance, per-resource availability, freshness and verification side by side; 375 px viewport: no horizontal overflow | ✅ |
| E2E (browser) | Admin (127.0.0.1) adds oxygen beds to the excluded E2E hospital → patient page (not reloaded) shows "Recommendations may be outdated — Availability at Riverside Care Hospital (synthetic E2E) changed"; no automatic re-run. Refresh → 5 confirmed, that hospital ranked 2 | ✅ |
| E2E (browser) | Send to rank 2 via confirm dialog ("Sending is not an acceptance") → request "Waiting for hospital review"; the hospital's requests page lists ER-261217-8VE6Y7 as waiting | ✅ |

## STAGE 7 — AMBULANCE COORDINATION AND LIVE GPS TRACKING ✅

- [✓] 7.1 Inspection: Stages 1–6 verified (404 backend + 145 frontend tests at `489ad58`); branch `feat/stage-7-ambulance`; operator role, invitations, emergency state machine, WebSocket layer, PostGIS and OSRM settings present
- [✓] 7.2 Models + migration `0006`: `ambulance_operators`, `ambulances`, `ambulance_assignments` (partial unique indexes), append-only `ambulance_assignment_history`, `ambulance_location_history`, `emergency_requests.ambulance_requested_at`
- [✓] 7.3 Fleet management (own hospital), operator self-service and duty, CLI onboarding (`invite-operator --hospital`, `affiliate-operator`, `suspend-operator`, `reinstate-operator`)
- [✓] 7.4 Dispatch: patient may ask; hospital admin dispatches from an eligible list for an accepted request; row locks + unique indexes; assignment state machine with history, lazy 10-minute acceptance expiry, cancel/complete links to the emergency request
- [✓] 7.5 GPS ingestion (validation, ordering, stale/inaccurate/clock-skew, rate limit), thinned history, retention purge, `ambulance.location_updated` on `assignment:{id}` only
- [✓] 7.6 Route/ETA via OSRM `route` (cached 60 s) with straight-line fallback and no invented ETA
- [✓] 7.7 UIs: operator view (dashboard, assignments, trip with accept/reject, status steps, location sharing), hospital fleet/dispatch/trips, patient "ask for an ambulance" + live tracking page; one shared `TripPanel`/`TripMap`
- [✓] 7.8 Tests, browser E2E with a controlled synthetic GPS harness, docs (`docs/ambulance-coordination.md`), commit
- [ ] 7.9 Alternative destination / destination-change workflow (spec Module 6 item 12): **not built**, needs the owner's decision

### Verified results (2026-12-18)

| Check | Result |
|---|---|
| Backend `ruff check app` / `ruff format --check app` | All checks passed / all files formatted |
| `alembic check` | No new upgrade operations detected |
| Backend `pytest` | **455 passed** (12 min 41 s; 51 ambulance tests). One earlier run had 1 flaky failure, fixed as B-38 |
| Frontend `npm run lint` / `npm run typecheck` | 0 warnings, 0 errors / clean |
| Frontend `npm test` | 157 passed (20 files), incl. 12 new ambulance tests |
| Frontend `npm run build` | Succeeded |

**Browser E2E** (in-app browser + controlled synthetic GPS harness; request ER-261217-C2JZEG at
"Riverside Care Hospital (synthetic E2E)"):

1. Patient asked for an ambulance → hospital saw the request live; no promise shown to the patient.
2. Admin registered AMB-E2E-701 (ALS, oxygen + stretcher) in the UI and set an invited operator as crew.
3. Dispatch list showed "Not available: Operator is off duty"; after *Go on duty* it refreshed live (bug B-36 fixed here).
4. Dispatched with a note → operator saw it live, accepted, started.
5. *Start sharing location* in the in-app browser: permission denied → honest error, status "Not sharing".
6. Harness posted synthetic fixes as the operator → patient page "Live · updated 0 s ago", marker moved, straight-line leg shown, no ETA (OSRM not configured).
7. No fixes for > 60 s → "Location is temporarily unavailable", "Last known position", marker labelled last known.
8. Privacy: verification staff 403 on trip and route; patient sees no trail, no crew contact, no dispatcher note, position rounded to 4 decimals.
9. Arrived at pickup → on board → depart → arrived at hospital → completed: each step appeared live on the patient page.
10. GPS after completion → 409 `tracking_not_allowed`; patient page "Tracking has ended for this trip."
11. Hospital then completed the emergency request (`completed`).

## STAGE 8 — FINAL INTEGRATION AND PRODUCTION READINESS ✅ (local)

- [✓] 8.1 Audit of Stages 1–7 against the code and tests: `docs/FINAL_IMPLEMENTATION_AUDIT.md`
- [✓] 8.2 Cross-module journey tests (`test_journeys.py`, 6 journeys incl. cross-tenant/IDOR)
- [✓] 8.3 Operations: `/api/health/live` + `/api/health/ready`, `RequestContextMiddleware` (request id, body limit, access log), JSON logs, request id in `internal_error`
- [✓] 8.4 Configuration hardening: production CORS/HTTPS/DEBUG validator, API docs off in production, Redis password, Compose `:?required` secrets
- [✓] 8.5 Production Docker: `docker-compose.prod.yml` (migrate job, internal data network, non-root, read-only), `frontend/Dockerfile` + nginx (CSP, WS proxy, caching), backend image health check
- [✓] 8.6 Backups: `scripts/backup-db.*`, `scripts/restore-db.*` (new database only), tested bash + PowerShell
- [✓] 8.7 CI: lint/format incl. `database/`, backend image build, production-stack job (compose up, smoke, backup/restore). **Not yet run on GitHub.**
- [✓] 8.8 Demo seed (`database/seed_demo.py`) + `docs/DEMO_SETUP.md`
- [✓] 8.9 UI review: static link check (31 links → routes), landing badges fixed, honest routing text, prod build checked in the browser
- [✓] 8.10 Docs: DEPLOYMENT, DATABASE_BACKUP_AND_RECOVERY, LOGGING_AND_MONITORING, SECURITY_REVIEW, PERFORMANCE_REVIEW, PROJECT_COMPLETION_REPORT, architecture runtime view
- [ ] 8.11 Public deployment — needs provider, domain and the owner's approval

### Verified results (2026-12-18)

| Check | Result |
|---|---|
| Backend `ruff check` / `ruff format --check` (app + database) | All checks passed / 134 files formatted |
| `alembic check` | No new upgrade operations detected |
| Backend `pytest` | **479 passed**, 0 failed, 0 skipped (12 min 47 s): 455 earlier + 6 journeys + 11 operations + 7 configuration |
| Frontend lint / typecheck / build | clean / clean / succeeded |
| Frontend `npm test` | 158 passed (20 files) |
| `docker compose -f docker-compose.prod.yml config` | valid; empty secrets refused |
| Production stack (`healthgrid-prodtest`, 127.0.0.1:8088) | all services healthy; migrations 0001→0006; 13/13 smoke checks; WS through nginx; request id identical in nginx and API logs |
| Backup / restore | bash + PowerShell: revision 0006, equal row counts, overwrite guard and name validation refuse |
| Graceful restart | 2.3 s, lifespan shutdown logged |

## STAGE 9 — FINAL FEATURE COMPLETION ✅ (local)

- [✓] 9.1 Repository audit and plan: `docs/PART_9_IMPLEMENTATION_PLAN.md`
- [✓] 9.2 Destination-change workflow: `destination_change_requests`, `destination_hospital_id`, request → proposed hospital approves/rejects, dispatcher veto, requester withdraws, supersede, row locks, route recalculation with retry, events, patient/operator/hospital UI (`docs/DESTINATION_CHANGE_WORKFLOW.md`)
- [✓] 9.3 Centralized audit log: `audit_logs` (append-only trigger), `modules/audit` (`record`, `record_separately`, metadata guard), hooks in auth, hospitals, verification, resources, emergencies, matching, ambulances; `GET /api/audit-logs`; Activity log pages; CLI `audit-log` (`docs/AUDIT_LOGGING.md`)
- [✓] 9.4 Matching review: weights must add up to 100, algorithm 1.1 (missing distance never helps), `config_version`, synthetic sensitivity analysis, CLI `matching-sensitivity` (`docs/MATCHING_ALGORITHM.md`)
- [✓] 9.5 Migration 0007 (fresh, upgrade from Part 8 data, downgrade, re-upgrade, `alembic check`)
- [✓] 9.6 Demo seed: second synthetic hospital admin (`demo.admin2@example.com`), demo script extended to the 17-step journey (`docs/DEMO_SETUP.md`)
- [✓] 9.7 Regression: backend, frontend, journeys, production stack, backup/restore, browser check
- [ ] 9.8 Push / merge / deploy — owner approval needed

### Verified results (2026-12-18)

| Check | Result |
|---|---|
| Backend `ruff check` / `ruff format --check` (app + database) | All checks passed / 145 files formatted |
| `alembic check` (database at 0007) | No new upgrade operations detected |
| Backend `pytest` | **536 passed**, 0 failed, 0 skipped (15 min 13 s): 479 earlier + 21 destination changes + 1 distance regression + 22 audit + 10 sensitivity + 1 weights + 2 journeys |
| Frontend lint / typecheck / build | clean / clean / succeeded |
| Frontend `npm test` | 167 passed (21 files) |
| Migration 0007 on disposable databases | fresh install OK; upgrade from 0006 with Part 8 seed (backfill 1/1); downgrade; re-upgrade; trigger blocks UPDATE |
| Production stack (`healthgrid-prodtest`, Part 8 data) | images rebuilt; `migrate` ran 0006 → 0007; all services healthy; nginx/live/ready/SPA deep link 200; security headers; `/api/audit-logs` 401 anonymous, 403 patient; register + failed + successful login written to `audit_logs` (fingerprint only); WebSocket via nginx `connection.ready`; foreign Origin 403 |
| Backup / restore (PowerShell) | restored into a new database at revision 0007; audit row count equal; trigger present |
| Browser check (dev servers on a disposable database) | second admin approved a synthetic destination change; patient trip page shows the new destination, history and both changes; hospital Activity log scoped to its hospital |

## PART 10 — AUTOMATIC NEARBY HOSPITAL DISCOVERY ✅ (local)

- [✓] 10.1 Audit and plan: `docs/PART_10_IMPLEMENTATION_PLAN.md`
- [✓] 10.2 `discovered_hospitals` (migration 0008): unique source + external id, GiST location, link to `hospitals`
- [✓] 10.3 Overpass client (tile centres only, timeout, retries with backoff, User-Agent), normalisation (node/way/relation), Redis tile cache, single flight, upstream budget, background refresh, stale fallback
- [✓] 10.4 Conservative deduplication and linking (auto ≤ 150 m identical names; possible duplicates for staff), hooks on hospital registration/profile changes, audit events
- [✓] 10.5 `GET /api/discovery/hospitals/nearby`, detail, staff link review and dispute endpoints; partners always kept within the result limit
- [✓] 10.6 Matching: `nearby_not_on_healthgrid` (unscored); discovery suitability mode (`discovery-1`)
- [✓] 10.7 Frontend: Nearby hospitals page (auto location prompt, manual, map click, radius, name, facility, emergency, sort, provider banner, legend), discovered hospital page, matching section, Possible duplicates page
- [✓] 10.8 Demo seed: synthetic discovered hospitals (two unlinked, one linked to the demo partner)
- [✓] 10.9 Regression, production stack, live Overpass check, docs
- [ ] 10.10 Push / merge / deploy — owner approval needed

### Verified results (2026-12-19)

| Check | Result |
|---|---|
| Backend `ruff check` / `ruff format --check` | All checks passed / 157 files formatted |
| Migration 0008 (disposable `hg_mig10`) | 0007 + Part 9 demo data → 0008 (hospitals preserved), downgrade (types dropped), re-upgrade, `alembic check` clean |
| Backend `pytest` | **565 passed**, 0 failed, 0 skipped (16 min 9 s): 536 earlier + 29 discovery. An earlier full run had 1 failure (B-50), fixed and rerun |
| Frontend lint / typecheck / build | clean / clean / succeeded |
| Frontend `npm test` | 178 passed (22 files) |
| Live Overpass (dev, Pune centre, public coordinates) | background refresh stored 454 OSM hospitals for the tile; 226 within 5 km shown next to 3 synthetic partners; detail page of an OSM `way` |
| Production stack | images rebuilt; `migrate` ran 0007 → 0008; healthy; discovery via nginx: 422 bad radius, 401 anonymous, first answer 0.06 s `refreshing`, then `cached` with 226 hospitals; no coordinates in backend or nginx logs |
| Backup / restore (PowerShell) | revision 0008; 454 discovered records in both |

## PART 11 — COMPLETE SYSTEM AUDIT ✅ (local)

- [✓] 11.1 Repository, documentation and environment audit: `docs/PART_11_SYSTEM_AUDIT.md` (inventory, generated API inventory of 112 routes with their guards, database audit)
- [✓] 11.2 Read-only integrity checks on the development database (no findings); constraints and append-only triggers proven on a throwaway DB
- [✓] 11.3 Live end-to-end script for all four roles (`scripts/e2e_live_smoke.py`) on an isolated stack (throwaway `hg_e2e`) and through nginx on the production test stack; production bootstrap without the demo seeder (`scripts/e2e_prod_bootstrap.py`)
- [✓] 11.4 Browser sweep of every portal page for all four roles at 1024/768/375 px
- [✓] 11.5 Fixes: B-51 logout via bearer token, B-52 uvicorn worker health-check timeout, B-53 LIKE wildcard escaping, B-54 journey test parameter, B-55 Redis as root, B-56 container hardening claims (`docs/PART_11_BUG_REGISTER.md`). No P0/P1 found
- [✓] 11.6 Production stack, backup/restore (PowerShell + sh), modest load test (`scripts/load_test.py`)
- [✓] 11.7 Reports: `PART_11_SYSTEM_AUDIT.md`, `PART_11_BUG_REGISTER.md`, `PART_11_TEST_RESULTS.md`, `PART_11_REGRESSION_REPORT.md`
- [ ] 11.8 Push / merge / deploy — owner approval needed

Results: see `docs/PART_11_TEST_RESULTS.md` (numbers) and `docs/PART_11_REGRESSION_REPORT.md`
(final regression and Part 1–10 comparison).

## Pending

### Later stages
- [ ] Stage 8 follow-ups: public deployment (provider, domain, TLS), dependency/image scanning, MFA, email delivery, load test

### Open items needing the owner
- [ ] Create an empty GitHub repository and connect it (`git remote add origin …`, push `main` and `feat/stage-2-auth`).
- [ ] After the first push, confirm the GitHub Actions CI run passes (written in Stage 1, not yet run on GitHub).
- [ ] Merge `feat/stage-2-auth`, `feat/stage-3-hospitals` and `feat/stage-4-patient-portal` into `main` when satisfied.
- [ ] Optional: the Stage 4 browser test added a synthetic patient (`meena.patient.e2e4@healthgrid.example`) with two requests (one accepted, one cancelled).
- [ ] Decide an audit-log retention period (rows are kept indefinitely; append-only).
- [ ] Optional: the Stage 5 browser test added request ER-261217-C2JZEG (accepted) for the synthetic patient and changed the synthetic hospital's ICU counts.
- [ ] Check whether OpenStreetMap tiles load in your normal browser (they were blocked by a certificate error in the in-app browser).
- [ ] Optional: the Stage 6 browser test seeded 8 synthetic hospitals (`SYN-PUNE-001…008`, approved by `nora.staff.e2e3@`), added an oxygen-bed resource to "Riverside Care Hospital (synthetic E2E)" and sent request ER-261217-8VE6Y7 to it (waiting for review).
- [ ] Decide whether to run a self-hosted OSRM server for travel-time estimates (`OSRM_BASE_URL`); without one Stage 7 shows straight-line distances and no ETA.
- [ ] Schedule `python -m app.cli purge-locations` daily (location history retention, 30 days by default).
- [ ] Optional: the Stage 7 browser test added operator `ravi.operator.e2e7@example.com` and ambulance `AMB-E2E-701` to "Riverside Care Hospital (synthetic E2E)" and ran one synthetic trip for ER-261217-C2JZEG.
- [ ] Existing production deployments created before Part 11: one-time `chown` of the Redis volume before upgrading (DEPLOYMENT.md §9). None exists yet.
- [ ] Optional: drop the throwaway Part 11 databases `hg_e2e` (development container) if no longer wanted; the prod-test stack holds synthetic Part 11 accounts.
- [ ] Review the initial matching weights (35/25/15/10/10/5) with qualified personnel before any real use.
- [ ] Optional: the Stage 3 browser test left a synthetic approved hospital ("Riverside Care
  Hospital (synthetic E2E)") with admin `ritu.admin.e2e3@` and staff `nora.staff.e2e3@healthgrid.example`
  in the development database. Their throwaway passwords are not recorded in the repository.
- [ ] Optional: the E2E check left three synthetic accounts in the development database
  (`asha.verma.e2e@`, `ravi.operator.e2e@`, `vera.staff.e2e@healthgrid.example`) with
  throwaway passwords that are not recorded anywhere. To use one, set a new password with
  "Forgot password?" (development reset link); otherwise deactivate them with
  `app.cli set-active --inactive`.

## Bugs and fixes log

| # | Found | Issue | Fix | Status |
|---|---|---|---|---|
| B-1 | 1.3 | Port 6379 already used by a native Windows `redis-server` | HealthGrid Redis mapped to host port 6380 (`REDIS_PORT`) | Fixed |
| B-2 | 1.5 | `alembic check` proposed dropping ~40 PostGIS TIGER tables (image adds `tiger` to `search_path`) | Alembic connects with `search_path=public`; filters `spatial_ref_sys` and PostGIS schemas | Fixed |
| B-3 | 1.7 | `/api/health` took ~47 s to report Redis down (redis-py default retry/backoff) | Single-attempt probe client, 1 s timeout; app client retries limited to 2 with ≤0.5 s backoff | Fixed |
| B-4 | 1.7 | `localhost` tries IPv6 first on Windows, doubling failure latency | `POSTGRES_HOST`/`REDIS_HOST` default to `127.0.0.1` | Fixed |
| B-5 | 1.4 | Starlette TestClient deprecation warning with `httpx` | Dev dependency switched to `httpx2` | Fixed |
| B-6 | 2.16 | Reuse-detection test passed for the wrong reason: setting a cookie added a second `hg_refresh` to the TestClient jar, so the valid token was sent | `use_refresh_cookie()` test helper clears the jar before setting a cookie | Fixed |
| B-7 | 2.17 | Axios interceptor signed the user out when the request retried after a refresh returned **403** (an ordinary permission error) | Refresh failures and retry failures handled separately; only a rejected refresh (401/403) or a 401 with a brand-new token ends the session | Fixed + tested |
| B-8 | 2.17 | A network error during refresh threw away the in-memory access token, so later requests could not recover | Token cleared only when the server rejects the session (401/403) | Fixed + tested |
| B-9 | 2.17 | Sign-out and password change raced `ProtectedRoute`'s redirect; the "password changed" notice could be lost | Session-end notice carried by `AuthContext` and passed by `ProtectedRoute`; sign-out leaves protected pages before clearing the session | Fixed + verified in browser |
| B-10 | 2.17 | Form errors stayed visible after the user corrected a field | `useFieldErrors` hook clears a field's error on edit (all 6 forms) | Fixed + tested |
| B-11 | 2.18 | `alembic upgrade head --sql > schema.sql` writes UTF-16 in Windows PowerShell 5.1 | `database/generate_schema.py` writes UTF-8 with the generated-file header | Fixed |
| B-12 | 3.2 | Test helper gave hospital admins random hospital ids, which the new FK rejects | `create_hospital()` helper; RBAC fixture creates hospitals A and B first | Fixed |
| B-13 | 3.6 | SQLAlchemy 2.1 deprecates `select().distinct(col)` (DISTINCT ON) and the suite treats deprecations as errors | `.ext(postgresql.distinct_on(...))` | Fixed |
| B-14 | 3.8 | Lint: refs written during render and setState inside effects (`useAsyncData`, `Modal`, profile form) | Loading derived from a request key; refs updated in effects; form state derived from data | Fixed |
| B-15 | 3.8 | Mobile section button read "Hospital Portal ·Dashboard" to screen readers (space trimmed inside a span) | Space moved outside the span; test asserts the accessible name | Fixed + tested |
| B-16 | 3.8 | Main JS chunk passed Vite's 500 kB warning | Portal and verification pages are lazy routes with a loading fallback | Fixed |
| B-17 | 3.9 | `generate_schema.py` (offline `--sql`) crashed on the migration's orphan pre-check query | Pre-check skipped in offline mode only | Fixed |
| B-18 | 3.9 | "1 specialists" in list footers | Singular label for a count of 1 | Fixed |
| B-19 | 4.5 | Test expected cancel vs accept to conflict, but accept-then-cancel is a legal sequence | Race test uses cancel vs decline (mutually exclusive) | Fixed |
| B-20 | 4.6 | Lazy routes on a cold Vitest cache took longer than the 5 s async waits under 12 parallel workers | `maxWorkers: 4`, 15 s async waits; suite stable | Fixed |
| B-21 | 4.8 | Found in the browser: "Next" and "Submit request" were the same reused button in the same place, so a double click on the Contact step could submit without reading the review | Separate button nodes plus an 800 ms guard after the review step appears; regression test | Fixed + tested |
| B-22 | 5.4 | Async Redis subscriber stalled ~7 s per connection attempt (redis-py default retry policy), so outages and recovery were noticed late | Subscriber client uses no library retries; its own capped backoff with jitter | Fixed + tested |
| B-23 | 5.6 | Found by unit test: after a reconnect the client re-sent subscriptions before marking itself connected, so `send()` dropped them | State set to `connected` before re-subscribing | Fixed + tested |
| B-24 | 5.6 | Hospital dashboard would swap to a full-page spinner on every live reload | Spinner only while no data has loaded yet | Fixed |
| B-25 | 5.7 | Status indicator rendered twice (desktop and mobile slots): duplicate live region | One responsive indicator (short text on phones, full text for screen readers) | Fixed + tested |
| B-26 | 5.8 | Found in the browser: Uvicorn logged the full `/api/ws?ticket=…` handshake URL | Logging filter redacts `ticket=` on Uvicorn loggers; regression test | Fixed + verified |
| B-27 | 6.4 | Privacy test flagged `73.8567` in the response: the test hospital shared the patient's longitude (hospital coordinates are public) | Test hospital placed at different coordinates; assertion kept strict | Fixed |
| B-28 | 6.5 | Lint: filters restored from the stored run with `setState` inside an effect | State adjusted during render, once per stored run | Fixed |
| B-29 | 6.7 | Found in the browser: "1 beds reported available" and "Only 1 bed of ICU beds" | Singular units; warning reads "Only 1 bed reported available for ICU beds; it may be taken before arrival" | Fixed + tested |
| B-30 | 6.7 | Found in the browser: adding the missing resource to an *excluded* hospital did not mark results outdated (only listed hospitals were watched) | Page also subscribes to excluded hospitals' public channels | Fixed + tested + verified |
| B-31 | 7.3 | Redis rejected the operator invitation payload: hash values cannot be `None` (no hospital) | Empty string for "no hospital"; parsed back to `None` | Fixed + tested |
| B-32 | 7.3 | Operator registration answered 409: the `ambulance_operators` row was inserted before its `users` row (no ORM relationship to order the inserts) | Flush the user first, then add the profile | Fixed + tested |
| B-33 | 7.4 | Dispatch failed: copying a loaded geography value into another column needs Shapely (not installed) | Points built with `point(lat, lon)` from the column properties | Fixed + tested |
| B-34 | 7.4 | Eligible-ambulance query: "Can't determine which FROM clause to join from" | Pickup point as a scalar subquery, explicit `select_from(Ambulance)` | Fixed + tested |
| B-35 | 7.7 | Lint: `Date.now()` during render in the trip panel; helper functions exported next to components | Ref starts at 0; helpers moved to `utils/location.ts` | Fixed |
| B-36 | 7.8 | Found in the browser: the dispatch list did not refresh when the crew went on duty (duty changes published nothing) | Duty change publishes `ambulance.updated` for the crewed ambulance to its hospital; regression test | Fixed + tested + verified |
| B-37 | 7.8 | Found in the browser: a disabled "Go on duty" button was shown to an operator on a trip | Button hidden while assigned / on a trip | Fixed |
| B-38 | 7.8 | Flaky Stage 3 concurrency test (1 of 455 failed once): each worker thread's `TestClient` ran the app lifespan, and the first shutdown closed the shared Redis pool under the others (`'NoneType' object has no attribute 'readline'`) | Worker threads use `helpers.thread_client()` (no lifespan); 4 test files; re-run twice with thread exceptions as errors | Fixed + tested |
| B-39 | 8.3 | Streamed oversized bodies answered 400 instead of 413 (FastAPI wrapped the limit error) | Middleware discards the app's reply and sends its own 413 | Fixed + tested |
| B-40 | 8.3 | Unhandled errors lost the request id (Starlette's error handler runs outside the middleware) | Id kept in the context; `internal_error` body + header carry it | Fixed + tested |
| B-41 | 8.5 | nginx `log_format` inside `server {}` → web container crash-looped | Moved to http level; `nginx -t` in the image | Fixed + verified |
| B-42 | 8.6 | PowerShell 5.1 strips embedded double quotes → restore guard SQL split, "already exists" check never ran | SQL on stdin, no embedded quotes | Fixed + verified |
| B-43 | 8.9 | Landing page showed Stages 5–7 as "Planned" (`LATEST_COMPLETED_STAGE` stuck at 4) | Set to 8; regression test | Fixed + tested |
| B-44 | 8.4 | Empty `API_DOCS_ENABLED=` is not a valid boolean | Example leaves it commented out | Fixed |
| B-45 | 9.2 | Generic `ARRAY` type on `audit_logs.hospital_ids` raised `NotImplementedError` for `.contains()` | PostgreSQL dialect `ARRAY` | Fixed + tested |
| B-46 | 9.7 | Destination options and trip brief showed "0 km": distance measured from a loaded WKB element, bound as `geometry` (planar degrees) | `geography` points from the coordinate properties | Fixed + regression test |
| B-47 | 9.7 | Trip page repeated the "no road route" message twice | Kept the API note and the Retry button only | Fixed |
| B-48 | 10.9 | Public Overpass needed 41-52 s per area; a synchronous refresh blocked the patient's request past the 8 s client timeout | Refresh moved to background threads; `refreshing` status; the page reloads every 5 s | Fixed + tested |
| B-49 | 10.9 | Result limit (nearest 100 of 229) dropped all verified partners in central Pune | `_limit` always keeps partners | Fixed + regression test |
| B-50 | 10.9 | `test_open_connection_closes_when_session_is_revoked` failed once in the full run: with `WS_SESSION_CHECK_SECONDS=0`, `elapsed > 0` was false within one Windows clock tick (~15.6 ms), so the session check was skipped | `>=` (a threshold of 0 checks every message) | Fixed (Stage 5 code) |
| B-51 | 11.5 | Logout did not end the session when the refresh cookie was not sent (Secure cookie over plain HTTP): the access token stayed valid until expiry | Logout also revokes the session named by a valid bearer token (`sid`) | Fixed (Stage 2 code) |
| B-52 | 11.6 | 502 from nginx on a registration: uvicorn's supervisor killed a busy worker that missed a 5 s health ping on a CPU-starved host | `--timeout-worker-healthcheck=${BACKEND_WORKER_HEALTHCHECK_TIMEOUT:-30}` in the production command | Fixed (Stage 8 config) |
| B-53 | 11.5 | `%` and `_` in search text acted as LIKE wildcards (`q=%` listed everything) | `app/core/search.py`, escaped patterns at all 8 call sites | Fixed (Stages 3–10 code) |
| B-54 | 11.5 | Journey test 1 filtered with `?search=` (unknown parameter), so it never exercised the filter | Uses `q` | Fixed (test) |
| B-55 | 11.6 | Redis in the production stack ran as root with default capabilities (the `sh -c` command skips the entrypoint's step-down) | `user: "999:1000"` + hardening anchor; one-time volume chown documented | Fixed (Stage 8 config) |
| B-56 | 11.6 | SECURITY_REVIEW claimed `cap_drop: ALL` on all services; db, redis and web lacked it | web and redis hardened, db keeps 5 entrypoint capabilities; doc corrected | Fixed (config + docs) |

## Architectural decisions

See `docs/architecture.md` §5 (AD-1 … AD-25) and §8 (authentication). Highlights:
modular monolith · sync SQLAlchemy 2 + psycopg 3 · Alembic is the schema source ·
`geography(Point, 4326)` · REST is truth, WS notifies · freshness ≠ verification ·
non-diagnostic category mapping · system proposes ambulance, operator accepts ·
Python 3.12 pinned · `/api` = v1 with `X-API-Version` header · Vite dev proxy · Redis host port 6380.
Stage 2: access JWT 15 min in memory + `sid` session check · refresh JWT 7 days in an
HttpOnly `SameSite=Strict` cookie, rotated by an atomic Lua script with a 10 s conflict
window and family revocation on reuse · `token_version` security stamp · CSRF header +
Origin allow-list · Redis rate limits · patient-only public sign-up, invitation-only
operators, CLI-only verification staff, hospital admins with their hospital in Stage 3 ·
hashed one-time tokens in URL fragments · Argon2id.
Stage 3: hospital + first admin in one transaction, no self-approval · verification state
machine with row locks · generated `available_quantity` + CHECKs · row lock + version for
resource writes · freshness separate from verification (which covers capacity) · fixed
resource catalogue with status-tracked facilities · append-only audit tables (DB trigger) ·
other hospitals' ids answer 404 · lazy-loaded portal pages (AD-26 … AD-36).
Stage 4: emergency request state machine with row locks and history · idempotency key ·
lazy expiry · consent-based medical snapshot · unassigned requests invisible to hospitals ·
discovery via the existing hospitals API with PostGIS distance · location asked only on
user action, rounded, kept in memory · polling until WebSockets (AD-37 … AD-44).
Stage 5: WebSockets + Redis Pub/Sub in the monolith, REST stays the source of truth ·
publish after commit, best effort, no outbox · single-use 30 s tickets instead of tokens in
URLs · server-side channel ACL · minimal per-audience payloads · resync on reconnect ·
version-guarded row patches · freshness ages on the client from server thresholds
(AD-45 … AD-52). Details: `docs/realtime.md`.
Stage 6: deterministic rule-based matching, no ML · pure engine core with batch-loaded
facts · provisional list for stale/unknown/disputed data · OSRM ETA optional, never scored ·
append-only JSON snapshot per run · patient selects through the existing workflow, live
"outdated" banner without automatic re-run (AD-53 … AD-58). Details: `docs/matching-engine.md`.
Stage 7: explicit hospital dispatch only, one active trip per ambulance/operator/request ·
assignment state machine with append-only history · operator-started browser GPS, validated
and ordered on the server · thinned history with 30-day purge · positions only to trip
participants · OSRM or straight-line, never an invented ETA · stale positions never shown as
live (AD-59 … AD-65). Details: `docs/ambulance-coordination.md`.
Stage 8: liveness vs readiness · one outermost request-context middleware · stdout/JSON logs ·
one Compose stack with nginx as the only exposed service, internal data network, one-shot
migrations · TLS at the edge · fail-fast production settings · restores only into a new
database (AD-66 … AD-72). Details: `docs/architecture.md` §6, `docs/DEPLOYMENT.md`.

## Important configuration

| Item | Value |
|---|---|
| Root `.env` | Used by Docker Compose and backend (git-ignored). Template: `.env.example` |
| Database | `healthgrid_db` / user `healthgrid_user` @ 127.0.0.1:5432 |
| Test database | `healthgrid_test_db` (created and migrated automatically by `app/tests/conftest.py`) |
| Redis | 127.0.0.1:6380 (container 6379); app keys `hg:*` in DB 0; tests `hgtest:*` in DB 1 |
| Backend | http://127.0.0.1:8000 (`/docs`, `/api/health`) |
| Frontend | http://localhost:5173 (proxy `/api` → 8000) |
| Docker volumes | `healthgrid_postgres_data`, `healthgrid_redis_data` |

Authentication settings (`.env`, defaults in `app/core/config.py`):

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | — (required) | Signs JWTs (separate keys per token type are derived from it) |
| `FRONTEND_URL` | `http://localhost:5173` | Used in invitation/reset links and the Origin allow-list |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 15 | |
| `REFRESH_TOKEN_EXPIRE_DAYS` | 7 | Each refresh token; the session is capped at 30 days / 12 hours |
| `REFRESH_COOKIE_SECURE` | auto | `false` in development/test, `true` otherwise; required in staging/production |
| `REFRESH_COOKIE_SAMESITE` | `strict` | `none` is only accepted together with `Secure` |
| `PASSWORD_RESET_DEV_EXPOSE_TOKEN` | `false` | `true` only in development; rejected in staging/production |
| `RATE_LIMIT_ENABLED` | `true` | Must stay on in staging/production |
| `RESOURCE_FRESH_MAX_MINUTES` | 30 | Freshness: "fresh" up to this age |
| `RESOURCE_AGING_MAX_MINUTES` | 120 | "aging" up to this age, then "stale"; must be larger than the fresh threshold |
| `EMERGENCY_REQUEST_EXPIRY_MINUTES` | 60 | Unanswered / unassigned requests expire after this |
| `EMERGENCY_MAX_ACTIVE_REQUESTS` | 3 | Open requests per patient |
| `WS_TICKET_TTL_SECONDS` | 30 | WebSocket ticket lifetime (single use) |
| `WS_MAX_CONNECTIONS_PER_USER` | 5 | Oldest connection closed with 4409 beyond this |
| `WS_HEARTBEAT_SECONDS` / `WS_IDLE_TIMEOUT_SECONDS` | 25 / 75 | Client ping interval / server idle close |
| `WS_SESSION_CHECK_SECONDS` | 60 | Open connections re-check the login session |

## Commands

```powershell
# repo root
docker compose up -d
docker compose ps

# backend/
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
.\venv\Scripts\python.exe -m pytest
.\venv\Scripts\alembic.exe upgrade head
.\venv\Scripts\python.exe ..\database\generate_schema.py
.\venv\Scripts\python.exe -m app.cli invite-operator --email crew@example.com
.\venv\Scripts\python.exe -m app.cli create-verification-staff --email staff@example.com --full-name "Staff Name"
.\venv\Scripts\python.exe -m app.cli set-active --email someone@example.com --inactive

# frontend/
npm run dev
npm test
npm run lint
npm run typecheck
npm run build
```
