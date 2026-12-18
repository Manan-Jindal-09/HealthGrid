# HealthGrid Architecture

## 1. Overview

HealthGrid is a **modular monolith**: one React single-page application and one FastAPI
backend process sharing one PostgreSQL/PostGIS database and one Redis instance.

```
┌──────────────────────── React + TypeScript SPA (Vite) ────────────────────────┐
│  Patient Portal        Hospital Portal        Ambulance Operator View          │
│  /patient/*            /hospital/*            /operator/*  (mobile-first)      │
│  route guards per role (Stage 2); the backend enforces the same rules          │
└──────────┬─────────────────────┬─────────────────────────┬────────────────────┘
           │ REST (Axios, JWT)   │ WebSocket /ws (Stage 5) │ GPS (Stage 7)
           ▼                     ▼                         ▼
┌──────────────────── FastAPI modular monolith (one process) ───────────────────┐
│ core:     config · exceptions · logging · redis_client · security · perms     │
│ modules:  health · auth · patients · hospitals · specialists · resources      │
│           emergencies · matching · ambulances · routing · audit               │
│ websocket: connection manager ◄──► Redis pub/sub                              │
│ each module = router.py → service.py → database models                        │
└──────┬───────────────────────────┬───────────────────────────┬────────────────┘
       ▼                           ▼                           ▼
 PostgreSQL 16 + PostGIS 3.5   Redis 7                     OSRM (Stage 7)
 source of truth, geo queries  refresh tokens, pub/sub,    routes + ETA matrix
 transactions                  caches                      (haversine fallback)
```

## 2. Portals

| Portal | Users | Route prefix | Delivered |
|---|---|---|---|
| Patient Portal | patients, families | `/patient` | Stage 4 ✅ (+6, +7) |
| Hospital Portal | hospital admins | `/hospital` | Stage 3 ✅ |
| Verification area (limited, not a portal) | verification staff | `/verification` | Stage 3 ✅ |
| Ambulance Operator View | ambulance crews | `/operator` | Stage 7 |

The operator view is part of the same SPA with its own role and screens. It is not a
separate portal. There is no admin command center.

## 3. Module dependencies

```
                 M1 Auth & Users  (every module depends on it)
                         │
         ┌───────────────┼──────────────────┐
         ▼               ▼                  ▼
   M2 Hospitals     patients           ambulances registry (M6)
   + specialists        │
         │              │
         ▼              ▼
   M3 Resources ──► M4 Emergency Requests
   + verification       │
         │              ▼
         └──────► M5 Matching Engine ◄── routing (OSRM / haversine)
                        │                    ▲
                        ▼                    │
                 M6 Ambulance Coordination ──┘

   M7 Real-time + Audit: cross-cutting.
     Publishers:  M3 resource.updated · M4 emergency.status_changed · M6 ambulance.location
     Subscribers: the three frontends; M5 listens to resource.updated (re-evaluation)
```

Rule: dependencies point one way. Lower modules never import higher ones; they publish
events instead (e.g. M3 never imports M5).

## 4. Backend layering

Each module under `backend/app/modules/<name>/` contains:

| File | Responsibility |
|---|---|
| `router.py` | HTTP layer: path, request/response schemas, status codes, auth dependencies. No business logic. |
| `schemas.py` | Pydantic request/response models (validation + OpenAPI docs). |
| `service.py` | Business rules, transactions, permission checks on data ownership. |
| models | SQLAlchemy models live in `app/database/models/`, imported by `models/__init__.py` so Alembic sees them. |

`app/api_router.py` mounts every module router under `/api`.

## 5. Key architectural decisions

| # | Decision | Reason |
|---|---|---|
| AD-1 | Modular monolith, no microservices | Spec rule 9; one deployable, simple transactions. |
| AD-2 | Synchronous SQLAlchemy 2.x + psycopg 3 | Easier to learn and debug; FastAPI runs `def` endpoints in a thread pool. WebSockets/Redis pub/sub stay async. |
| AD-3 | Alembic migrations are the only schema source | `database/schema.sql` is generated (`alembic upgrade head --sql`), never hand-edited. |
| AD-4 | `geography(Point, 4326)` for all coordinates, GIST indexes | Distances in metres; correct on a sphere. |
| AD-5 | REST is the source of truth; WebSocket events only announce changes (with a version) | After reconnect the client re-fetches via REST, so it can never drift. |
| AD-6 | Access token 15 min in memory; refresh token in httpOnly cookie, rotated, `jti` in Redis | XSS cannot read the refresh token; logout revokes it. (Stage 2) |
| AD-7 | Data freshness ≠ verification | Freshness is computed from `last_updated_at`; only verification staff set `verified`. Every hospital edit resets to `hospital_reported`. |
| AD-8 | Non-diagnostic emergency categories mapped to requirements by a configurable table | Patients never self-diagnose; mapping marked "not clinically validated". |
| AD-9 | Ambulance dispatch is an explicit hospital decision (eligible list sorted by suitability and distance, never automatic); the operator accepts or rejects | No admin role exists; no autonomous dispatch or clinical decisions. Superseded in detail by AD-59. |
| AD-10 | Infrastructure (Postgres, Redis, later OSRM) in Docker Compose; backend and frontend run natively in development | Hot reload; identical DB versions everywhere. Backend also has a Dockerfile (`--profile app`). |
| AD-11 | API served at `/api/*` as version 1, announced via `X-API-Version` header | Matches the spec's endpoint paths; a breaking change would mount `/api/v2` alongside. |
| AD-12 | Dev frontend calls same-origin `/api` through the Vite proxy; CORS allow-list also configured | No CORS preflights in development; direct calls still work. |
| AD-13 | Redis on host port **6380** | A Windows Redis service already uses 6379 on the development machine. |
| AD-14 | Python 3.12 pinned (`py -3.12`) | Avoid wheel gaps on 3.14. |
| AD-15 | Health checks use single-attempt clients with 1 s timeouts | redis-py's default retry policy stalled `/api/health` for ~47 s when Redis was down. |
| AD-16 | Access tokens carry `sid` (the refresh-token family). Every authenticated request checks in Redis that the family is still active | Logout, reuse detection and deactivation take effect immediately instead of after up to 15 minutes. Cost: one Redis read per request. |
| AD-17 | `users.token_version` "security stamp" in every token; bumped on password change, password reset and deactivation | Invalidates every access and refresh token of a user at once, even if Redis were wiped. |
| AD-18 | Refresh rotation is one atomic Redis Lua script; a rotated token replayed within 10 s gets `409 refresh_conflict`, after that it is reuse and the whole family is revoked | Two tabs refreshing at the same moment is normal and must not sign the user out; real replay attacks still revoke the session. |
| AD-19 | CSRF defence for cookie endpoints: `SameSite=Strict` cookie scoped to `Path=/api/auth`, mandatory `X-Requested-With: XMLHttpRequest`, `Origin` allow-list | A cross-site form cannot set custom headers; the cookie is never sent to other API paths. |
| AD-20 | Rate limits: Redis fixed-window counters per IP, per email and per user (identifiers hashed in key names) | Slows password guessing and sign-up abuse without new infrastructure. |
| AD-21 | Only patients self-register. Operators join with a single-use invitation; verification staff are created with the CLI; hospital admins are created together with their hospital in Stage 3 | Prevents privilege escalation by sign-up; no placeholder hospitals. |
| AD-22 | One-time tokens (password reset, invitations) are stored only as SHA-256 hashes in Redis with a TTL, consumed atomically, and delivered in URL fragments (`#token=`) | A database/Redis leak does not reveal usable tokens; fragments never reach server logs. |
| AD-23 | No email service yet: in development the reset link is returned in the response and labelled "no email was sent"; settings validation forbids this outside development/test | Honest about delivery; the workflow is testable now and email can be plugged in later. |
| AD-24 | Argon2id password hashing (argon2-cffi defaults) with transparent rehash at login | Memory-hard modern default; parameters can be raised without a migration. |
| AD-25 | Frontend: access token in a module variable (never Web Storage); single-flight refresh; a 401 triggers one refresh and one retry; route guards are UX only | Reload restores the session from the HttpOnly cookie; parallel 401s never trip reuse detection. |
| AD-26 | Hospital and first admin created in ONE transaction; registration number unique; status always starts `pending` | No placeholder hospitals, no claiming an existing hospital, no self-approval. |
| AD-27 | An existing account cannot become a hospital admin (409); admins use a separate e-mail | One role per account; avoids role escalation of patient accounts. |
| AD-28 | Hospital verification is an explicit state machine (pending → under_review → approved / rejected / changes_requested; resubmit → pending) with row locks and an append-only review table | Every decision is attributable; two reviewers cannot both decide. |
| AD-29 | `available_quantity` is a PostgreSQL generated column; CHECK constraints keep quantities non-negative and within the total | Inconsistent availability is impossible even outside the API. |
| AD-30 | Resource writes: `SELECT … FOR UPDATE` + mandatory `version` (409 on mismatch) + history row in the same transaction | No lost updates, no over-allocation, no missing or duplicate history. |
| AD-31 | Freshness (from `last_updated_at`, configurable thresholds) is computed separately from verification status | Fresh data is never presented as verified; verified data can become stale. |
| AD-32 | Resource verification covers *capacity*; occupancy updates keep the status, a new total resets verified/disputed to hospital_reported | Verification stays meaningful while occupancy changes all day. |
| AD-33 | Fixed resource catalogue (type → category, unit, tracking mode); facilities tracked by operational status, not fake bed counts | Comparable data across hospitals for Stage 6 matching. |
| AD-34 | Audit tables are append-only: no API routes plus a database trigger rejecting UPDATE/DELETE | History cannot be rewritten through the app or by accident. |
| AD-35 | Other hospitals' child records answer 404, not 403 | Ids of other hospitals' records cannot be probed. |
| AD-36 | Hospital Portal and verification pages are lazy-loaded routes | Keeps the first download small (main chunk under 500 kB). |
| AD-37 | Emergency request state machine (submitted → pending_hospital_review → accepted/declined; accepted → completed; cancel; expire) with row locks and an append-only history | A submitted request is never shown as accepted; simultaneous cancel/decline cannot both win. |
| AD-38 | Client-generated `Idempotency-Key` with `UNIQUE (patient_id, idempotency_key)` | Double clicks and network retries never create duplicate requests. |
| AD-39 | Lazy expiry: overdue open requests are expired (with history) when their scope is read or changed | No background worker needed yet; Stage 5 may add a scheduler. |
| AD-40 | Medical details reach a hospital only as a per-request snapshot with explicit consent | Data minimisation; what was shared stays auditable. |
| AD-41 | Unassigned requests are visible to no hospital; the patient chooses (no automatic matching) | Matching and recommendations are Stage 6; no uncontrolled broadcast of patient data. |
| AD-42 | Discovery extends `GET /api/hospitals` (filters, PostGIS distance, per-category summaries in grouped queries) | One public API, no N+1 queries, no patient data stored. |
| AD-43 | Patient location: asked only on a button press, kept in memory for the session, rounded to ~100 m for searches, stored only if saved in the profile | Location privacy without blocking use. |
| AD-44 | Polling (20–30 s, only while visible and active) instead of WebSockets | Reliable status updates now; replaced by WebSockets in Stage 5 (polling remains only as the fallback while live updates are unavailable). |
| AD-45 | FastAPI WebSockets + Redis Pub/Sub (one bus channel `hg:rt:events`) inside the monolith; per-worker connection manager and subscriber | Multi-worker delivery without a broker or a separate service. |
| AD-46 | Events are published only after `db.commit()`, best effort; no transactional outbox | A rolled-back change never produces an event; REST resync covers lost hints. Outbox is the extension point if guarantees are needed. |
| AD-47 | WebSocket auth by single-use 30 s ticket (`POST /api/realtime/ticket`, SHA-256 in Redis, bound to session + `token_version`) | Browsers cannot send headers on WebSockets; access/refresh tokens never appear in URLs or logs. |
| AD-48 | Logical channels with a fixed grammar, every subscription checked against the database; default channels joined on connect | No client-chosen Redis channels; ownership rules identical to REST. |
| AD-49 | Minimal per-audience payloads: no medical text, phone, coordinates, notes or reasons; public resource events only for approved hospitals | Events can reach many sockets; details stay behind authorised REST. |
| AD-50 | REST is the source of truth: pages re-read after events and after every reconnect; resource rows patched only for a newer `version` | Pub/Sub is not durable; stale events never overwrite newer data. |
| AD-51 | One `RealtimeClient` per tab (context), exponential backoff with jitter, heartbeat, `offline`/`online` handling, event de-duplication | No socket per component; no reconnect storms. |
| AD-52 | Freshness labels age on the client from `last_updated_at` using the server's thresholds, never fresher than the server's label | Data becomes stale without any event; clock-skew safe. |
| AD-53 | Matching is a deterministic, rule-based engine (hard filters, then a weighted 0–100 score over six dimensions, renormalised when a dimension does not apply); no ML | Explainable and testable; no defensible dataset exists for a learned model (spec §5, ML reserved). |
| AD-54 | Pure engine core (no I/O, `now` passed in) behind a service that batch-loads facts in a fixed number of queries | Unit-testable without a database; no N+1 (8 queries for 5 or 80 hospitals). |
| AD-55 | Requirement states confirmed / provisional / unavailable / missing; stale, unknown or disputed data is provisional (separate list) or excluded by `MATCHING_STALE_POLICY` | Unknown is never shown as available or as zero; the patient sees the uncertainty. |
| AD-56 | ETA from OSRM only for the top 5, one `table` call, cached 300 s, rounded origin; informational, never scored; absent when unavailable | Bounded external calls; no fabricated travel times; scores stay comparable. |
| AD-57 | Each run stored as one append-only JSON snapshot (`hospital_matching_runs`) with `algorithm_version` | Reproducible and auditable recommendations; reload without recomputation. |
| AD-58 | The patient selects via the Stage 4 `select-hospital` transition; live resource events mark a result "may be outdated" and offer a refresh, never an automatic re-run | Patient stays in control; no automatic assignment; no surprise re-ranking; rate limit respected. |
| AD-59 | Dispatch only by the destination hospital's admin, only for an accepted request; the patient may *ask*, never assign; one active assignment per ambulance/operator/request via partial unique indexes plus row locks | Authorised and recorded dispatch; concurrent dispatches cannot double-book (409). |
| AD-60 | Assignment state machine in `assignments.py` (`TRANSITIONS`: action → sources, target, roles), append-only history (DB trigger), ambulance and operator statuses derived from it | One place for the rules; auditable trail; no hand-set fleet status during a trip. |
| AD-61 | GPS from the browser Geolocation API, started only by the operator on an accepted active assignment; server validates range, age, accuracy, clock skew and order (row lock, `recorded_at` monotonic) and rate-limits | No tracking outside trips; stale or reordered fixes cannot move the ambulance back. |
| AD-62 | Latest fix on the ambulance row; history thinned (25 m / 30 s) and purged after 30 days by a CLI command | Enough for a trail and audit without storing every point forever. |
| AD-63 | Positions only on the `assignment:{id}` channel (participants only), rounded to 4 decimals; status events carry ids/status only; patients get an approximate position and no trail | Location is sensitive; no broad broadcast. |
| AD-64 | Route/ETA from OSRM `route` on demand, cached 60 s in Redis; otherwise straight-line distance with no ETA; `traffic_aware` always false | No fabricated ETA; bounded external calls. |
| AD-65 | Positions older than 60 s are shown as "last known" (grey marker, warning), never as live; clients order GPS events by `server_received_at` | Never present an outdated location as live. |
| AD-66 | Liveness (`/api/health/live`, no dependencies) separate from readiness (`/api/health/ready`, DB + PostGIS + Redis, 503) | Restart probes must not kill a healthy process during a database blip; traffic probes must stop routing to a process that cannot serve. |
| AD-67 | One pure-ASGI `RequestContextMiddleware` (outermost): `X-Request-ID` (validated, from nginx or generated), body limit (413), access log without query strings | Correlates nginx, API and error responses; WebSocket tickets and search text never reach logs. |
| AD-68 | Logs to stdout, `LOG_FORMAT=json` in production; no log shipping built in | Twelve-factor; any collector (Docker driver, Loki, CloudWatch) can consume it without code changes. |
| AD-69 | Production = one Compose stack: `web` (nginx: SPA + reverse proxy) is the only published port; `db`/`redis` on an internal network; one-shot `migrate` service | Same-origin SPA and API (strict cookie, no CORS round trips); no data ports exposed; migrations never race. |
| AD-70 | TLS terminated outside the stack (Caddy, host nginx or a cloud load balancer) | Provider-neutral; certificate automation belongs to the edge. |
| AD-71 | Startup refuses unsafe staging/production settings (placeholder secrets, `DEBUG`, empty or non-HTTPS CORS, insecure cookie, rate limiting off) and Compose refuses empty secrets | Misconfiguration fails at deploy time instead of running insecurely. |
| AD-72 | Backups with `pg_dump -Fc` from the db container; restores only into a new database | A restore can never overwrite live data by accident; switching over stays a deliberate manual step. |
| AD-73 | Destination changes are requests reviewed by the **proposed** hospital; the trip keeps `hospital_id` (dispatcher) and gains `destination_hospital_id` | Nobody can push a patient onto another hospital, and the dispatcher keeps ownership of its ambulance; history is preserved on the request, the trip timeline and the audit log (docs/DESTINATION_CHANGE_WORKFLOW.md). |
| AD-74 | One pending destination change per trip (partial unique index); approval locks trip then request and supersedes stale requests | Concurrent or outdated approvals cannot produce inconsistent destinations. |
| AD-75 | Route recalculation after a destination change is best effort; failures are not cached and the trip view offers "Retry route" | The approved destination never depends on OSRM availability; no ETA is invented. |
| AD-76 | Central `audit_logs` written in the caller's transaction (`audit.record`); only failed logins, logout and token reuse use their own transaction | A rolled-back change never leaves a success event; failed attempts are still recorded (docs/AUDIT_LOGGING.md). |
| AD-77 | `audit_logs.actor_user_id` has no foreign key; `hospital_ids uuid[]` (GIN) scopes hospital reads; append-only trigger | History survives account deletion; one event can concern several hospitals (destination changes); database-level protection against application mistakes, not against a database owner. |
| AD-78 | Matching weights must add up to 100; a missing distance scores 0 when others have one (algorithm 1.1); `config_version` = version + hash of weights and tables | One documented normalisation rule; missing data never helps; every stored run says which rules scored it (docs/MATCHING_ALGORITHM.md). |
| AD-79 | External discovered hospitals live in their own table (`discovered_hospitals`, unique `source` + `external_id`), linked to `hospitals` only when identity is clear | Registration stays the gate for operations, not for being found; external data never mixes into verified records (docs/HOSPITAL_DISCOVERY.md). |
| AD-80 | Overpass is called with area tile centres, refreshed in background threads, cached per tile in Redis, stored in PostGIS as the long-term cache | The patient's point never leaves HealthGrid; the slow public provider never blocks a request; outages fall back to stored data labelled stale. |
| AD-81 | Deduplication is conservative: automatic link only for identical normalised names within 150 m; similar names within 500 m go to verification staff | A wrong merge is worse than a duplicate (docs/HOSPITAL_DEDUPLICATION.md). |
| AD-82 | Discovered hospitals are not scored by the matching engine; matching lists them separately, and the discovery page uses a two-dimension mode (distance, listed emergency) | No resource data must never look like confirmed or scored availability (docs/MATCHING_ALGORITHM.md §10). |

## 6. Runtime and deployment view (Stage 8)

The planned `docs/ARCHITECTURE.md` lives here: Windows file names are case-insensitive, so a
second file next to this one is impossible. Deployment steps: docs/DEPLOYMENT.md.

```
Browser (Patient / Hospital / Verification / Operator screens, one React SPA)
   │ HTTPS (TLS terminator: Caddy / nginx / cloud LB)
   ▼
web: nginx-unprivileged :8080 ── static SPA, CSP + security headers, X-Request-ID
   │  /api/*  /api/ws (upgrade)
   ▼
backend: uvicorn × BACKEND_WORKERS (FastAPI modular monolith, read-only FS, non-root)
   │  sync SQLAlchemy (pool 5+10 per worker)     │ redis-py / redis.asyncio
   ▼                                             ▼
db: PostgreSQL 16 + PostGIS 3.5             redis: sessions, rate limits, WS tickets, Pub/Sub
   (internal network, no published port)      (password, AOF, internal network)
migrate: one-shot `alembic upgrade head` before backend starts
external (optional): OSRM for road routes and ETA; tile server for map images (browser)
```

### Main flows

| Flow | Path |
|---|---|
| Authentication | `POST /api/auth/login` → Argon2id verify → access JWT (memory) + refresh cookie (HttpOnly, rotated). Refresh reuse revokes the session family in Redis. |
| Resource update → live UI | Admin `PATCH` → `resources.service.update_availability` (row lock, version, history) → commit → `realtime.events.publish` → Redis Pub/Sub → every worker's `ConnectionManager` → authorised sockets → `useLiveReload` refetches REST. |
| Emergency request | Patient creates (`submitted`) → matching (`/api/matching/requests/{id}`, pure engine + PostGIS) → patient `select-hospital` → hospital accepts or declines (state machine, history, events on `request:`/`hospital:`/`user:`). |
| Ambulance trip | Hospital dispatches (accepted request only) → operator accepts → starts sharing GPS (browser) → `POST …/location` (validated, ordered, thinned) → `assignment:{id}` events → patient sees a rounded position; route/ETA from OSRM or straight line with `eta = null`. |
| Health | Load balancer → `/api/health/ready`; container restart → `/api/health/live`; nginx → `/nginx-health`. |

## 7. Stage 9 additions

### 7.1 Destination change

```
participant (patient / operator / dispatching or current destination hospital)
  -> POST /api/ambulance-assignments/{id}/destination-change-requests   (status pending)
  -> proposed hospital: POST /api/destination-change-requests/{id}/approve | reject
       approve: lock trip -> lock request -> checks -> destination, history, audit -> commit
                -> events (destination_change.approved, ambulance.destination_updated)
                -> route recalculation (OSRM or unavailable) -> ambulance.route_updated
```

### 7.2 Audit log

Every service that changes important state calls `audit.record(db, ...)` before its
`db.commit()`; `GET /api/audit-logs` serves role-scoped, paginated reads; the CLI
`audit-log` command reads everything (operators with server access).

## 8. Authorization

### 8.5 Permission matrix

Generated from `ROLE_PERMISSIONS` in `backend/app/core/permissions.py` (Stage 9). Every
hospital- or ambulance-scoped endpoint also checks ownership (own hospital, own trip,
own request); a permission alone never grants access to another tenant's data.

| Permission | patient | hospital_admin | ambulance_operator | verification_staff |
|---|---|---|---|---|
| `profile:read_own` | ✔ | ✔ | ✔ | ✔ |
| `profile:update_own` | ✔ | ✔ | ✔ | ✔ |
| `password:change_own` | ✔ | ✔ | ✔ | ✔ |
| `patient_profile:read_own` | ✔ |  |  |  |
| `emergency:create` | ✔ |  |  |  |
| `emergency:read_own` | ✔ |  |  |  |
| `hospital:search` | ✔ | ✔ |  | ✔ |
| `resource:read_public` | ✔ | ✔ |  | ✔ |
| `matching:run_own` | ✔ |  |  |  |
| `ambulance:request` | ✔ |  |  |  |
| `hospital:manage_own` |  | ✔ |  |  |
| `department:manage_own` |  | ✔ |  |  |
| `specialist:manage_own` |  | ✔ |  |  |
| `resource:manage_own` |  | ✔ |  |  |
| `emergency:read_hospital` |  | ✔ |  |  |
| `emergency:respond_hospital` |  | ✔ |  |  |
| `ambulance:fleet_manage_own` |  | ✔ |  |  |
| `ambulance:dispatch_own` |  | ✔ |  |  |
| `audit:read_hospital` |  | ✔ |  |  |
| `ambulance:read_own` |  |  | ✔ |  |
| `ambulance:status_update_own` |  |  | ✔ |  |
| `ambulance:location_update_own` |  |  | ✔ |  |
| `assignment:respond_own` |  |  | ✔ |  |
| `assignment:status_update_own` |  |  | ✔ |  |
| `verification:hospital_review` |  |  |  | ✔ |
| `verification:resource_review` |  |  |  | ✔ |
| `audit:read_verification` |  |  |  | ✔ |

## 9. Part 10: automatic hospital discovery

```
patient browser (rounded point) --> GET /api/discovery/hospitals/nearby
  discovery.service: refresh_area (Redis tile cache, lock, budget)
      --background thread--> Overpass (tile centre only) --> normalization --> upsert discovered_hospitals
                                                         --> linking (dedup vs hospitals) --> audit_logs
  PostGIS: approved hospitals + discovered_hospitals within radius --> merge (one listing per facility)
  matching.discovery_mode (optional sort) --> OSRM shortlist (optional) --> response with provider status
```

No new permissions: searching uses `hospital:search`, link review uses
`verification:hospital_review` (matrix in §8.5 unchanged).
