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
| AD-9 | System *proposes* nearest available ambulance; operator accepts; destination changes need operator + receiving hospital confirmation | No admin role exists; no autonomous clinical decisions. |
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

## 6. Request flow (Stage 1)

```
Browser ──GET /api/health──► Vite dev server (5173) ──proxy──► FastAPI (8000)
                                                              ├─► PostgreSQL: SHOW server_version, pg_extension
                                                              └─► Redis: PING, INFO server
FastAPI ◄── 200 {"status":"healthy", ...}  or  503 {"status":"degraded", ...}
```

## 7. Error contract

Every error response has the same shape:

```json
{ "error": { "code": "not_found", "message": "Human-readable text", "details": null } }
```

Modules raise `AppError` subclasses (`NotFoundError`, `ConflictError`,
`PermissionDeniedError`) from `app/core/exceptions.py`. Unexpected exceptions are logged
server-side and returned as `internal_error` without internals.

## 8. Authentication and authorization (Stage 2)

### 8.1 Roles and onboarding

| Role | How the account is created | Home route |
|---|---|---|
| `patient` | Public sign-up `POST /api/auth/register` (patient profile row created in the same transaction) | `/patient/dashboard` |
| `hospital_admin` | Stage 3: created together with a new hospital record, then approved by verification staff. Never self-assigned; can never claim an existing hospital | `/hospital/dashboard` |
| `ambulance_operator` | Single-use invitation (`python -m app.cli invite-operator`), then `POST /api/auth/register/ambulance-operator` | `/operator/dashboard` |
| `verification_staff` | CLI only (`python -m app.cli create-verification-staff`); no public sign-up | `/hospital/verify` |

### 8.2 Tokens

| | Access token | Refresh token |
|---|---|---|
| Format | JWT HS256 (key derived from `SECRET_KEY`, separate from the refresh key) | JWT HS256 (own derived key) |
| Lifetime | 15 minutes | 7 days, rotated on every use; whole session capped at 30 days ("keep me signed in") or 12 hours |
| Claims | `sub, role, ver, sid, jti, iat, exp, typ=access, iss, aud` | `sub, fam, jti, ver, iat, exp, typ=refresh` |
| Stored | Browser memory only (`services/api.ts`) | `hg_refresh` cookie: `HttpOnly; SameSite=Strict; Path=/api/auth`; `Secure` outside development. Persistent cookie only with "keep me signed in" |
| Server state | none (checked: signature, expiry, `ver`, active family) | Redis: family + current `jti` |

### 8.3 Session lifecycle

```
login ──► start_session(): new family F, refresh jti J1 ──► Set-Cookie hg_refresh=RT(F,J1)
          access token AT(sid=F)

API call with AT ──► verify JWT ──► Redis: family F active? ──► DB: user active, token_version matches

POST /auth/refresh with RT(F,J1)          (atomic Lua script)
   J1 is current            ──► J1 = rotated, J2 = current ──► new AT + Set-Cookie RT(F,J2)
   J1 rotated < 10 s ago    ──► 409 refresh_conflict (another tab won the race; retry once)
   J1 rotated ≥ 10 s ago    ──► REUSE: family F revoked ──► 401 refresh_token_reused
   family revoked / expired ──► 401 session_revoked / refresh_token_expired, cookie cleared

logout / password change / reset / deactivation ──► family (or all families) revoked
```

### 8.4 Redis layout (prefix `hg`, tests use `hgtest` on Redis DB 1)

| Key | Type | Content | Expiry |
|---|---|---|---|
| `hg:auth:family:{family_id}` | hash | `user_id, status, current_jti, remember, created_at_ms, absolute_expires_at_ms` | absolute session lifetime |
| `hg:auth:refresh:{jti}` | hash | `user_id, family_id, status (active/rotated), issued_at_ms, expires_at_ms, rotated_at_ms` | refresh-token lifetime |
| `hg:auth:user-families:{user_id}` | set | family ids (used by "sign out everywhere") | 30 days, renewed at each login |
| `hg:auth:ott:{purpose}:{sha256(token)}` | hash | one-time token payload (reset: `user_id, token_version`; invitation: `email, role`) | 15 min (reset) / 72 h (invitation) |
| `hg:auth:ott:{purpose}:subject:{sha256(subject)}` | string | pointer to the newest token for that user/email; issuing a new token deletes the old one | same as the token |
| `hg:ratelimit:{scope}:{sha256}` | string | attempt counter | window length |

Refresh tokens and one-time tokens are never stored in plain text. Passwords are stored only
as Argon2id hashes in PostgreSQL.

### 8.5 Authorization (two layers, both on the backend)

1. **Role / permission**: `require_role(...)` or `require_permission(...)`, checked against
   the matrix in `app/core/permissions.py` (`ROLE_PERMISSIONS`). `GET /api/auth/me` returns
   the caller's permission list so the UI can adapt.
2. **Ownership**: `require_hospital_ownership(hospital_id, user)` (and, from Stage 7, the
   operator's own ambulance). A hospital admin holds `resource:manage_own` only for the one
   hospital in `users.hospital_id`.

| Permission group | patient | hospital_admin | ambulance_operator | verification_staff |
|---|:-:|:-:|:-:|:-:|
| Own account: profile, password | ✓ | ✓ | ✓ | ✓ |
| Patient profile, emergencies, ambulance request | ✓ | | | |
| Hospital matching for own requests (`matching:run_own`) | ✓ | | | |
| Hospital search, public resource view | ✓ | ✓ | | ✓ |
| Manage own hospital, departments, specialists, resources | | ✓ (own) | | |
| Read/respond to emergencies sent to own hospital | | ✓ (own) | | |
| Own ambulance status, GPS, assignments | | | ✓ (own) | |
| Review hospital registrations and resource verification | | | | ✓ |

Frontend route guards (`ProtectedRoute`, `RoleGuard`, `GuestOnlyRoute`) mirror these rules
for usability only; hiding a page is never the security boundary.

### 8.6 Frontend flow

```
App start ──► AuthProvider: POST /auth/refresh (cookie) ──► GET /auth/me ──► authenticated
                                └─ 401 ──► unauthenticated (visitor)
Axios request interceptor ──► Authorization: Bearer <in-memory token>, X-Requested-With
Axios response interceptor on 401 (not for /auth/login|refresh|logout|register):
   one shared refresh (single flight) ──► retry the request once
   refresh rejected (401/403) ──► session-expired handler ──► /login with a notice
```

### 8.7 Security limitations (known and accepted for now)

- **XSS** can still act as the user while the page is open (it can call the API with the
  in-memory token), although it cannot steal the refresh cookie. A Content-Security-Policy
  is planned for deployment (Stage 8).
- **SameSite is per site, not per origin.** Other `localhost` ports count as same-site in
  development. The custom header and `Origin` allow-list cover this; in production serve
  the SPA and API from one site.
- **Registration reveals whether an email exists** (`409 email_already_registered`) for
  usability; it is rate-limited. Login and password reset never reveal it.
- **10-second grace window:** a stolen refresh token replayed within 10 s of a legitimate
  rotation gets `409` instead of triggering reuse detection.
- **Redis is required for authentication** (fail closed): if Redis is down, auth endpoints
  return `503` and authenticated requests fail; if Redis data is lost, everyone is signed out.
- **Rate limiting by IP** uses the socket peer address. Behind a reverse proxy, run uvicorn
  with `--proxy-headers --forwarded-allow-ips=<proxy>`. Per-email login limits can be used
  to lock someone out for 15 minutes (trade-off against password guessing).
- **No email delivery, email verification or MFA yet.** `is_email_verified` stays `false`;
  password reset tokens are only shown in development.
- **Changing `SECRET_KEY` signs everyone out** (all JWTs become invalid).

## 9. Hospitals, verification and resources (Stage 3)

### 9.1 Hospital verification

```
register (public) ──► pending ──start_review──► under_review ──approve──► approved (public)
                         ▲                            ├──reject (reason ≥ 10)──► rejected (read-only)
                         └──resubmit (hospital)── changes_requested ◄──request_changes (notes)──┘
```

- While `under_review`, profile editing is paused (409). After approval, name, type and
  ownership are locked (409); contact details, address and location stay editable.
- Pending hospitals can already prepare departments, specialists and resources; nothing is
  public until approval. Rejected hospitals keep read access but cannot change data.

### 9.2 Resource update transaction

```
BEGIN
  SELECT … FROM healthcare_resources WHERE id = :id AND hospital_id = :own FOR UPDATE
  version check  → 409 resource_version_conflict
  validate       → 422 (allocations > total, wrong tracking mode)
  UPDATE … SET quantities, version = version + 1, last_updated_at = now()
           RETURNING available_quantity               -- generated by PostgreSQL
  INSERT INTO healthcare_resource_history (old values, new values, who, why, version)
  [INSERT INTO resource_verification_reviews (action = reset) if the total changed after a decision]
COMMIT
```

### 9.3 Labels shown to patients

| Field | Values | Meaning |
|---|---|---|
| `freshness_status` | fresh ≤ 30 min, aging ≤ 120 min, stale, unknown | When availability was last reported |
| `verification_status` | hospital_reported, pending_verification, verified, disputed | Whether staff checked the capacity |

The UI uses clock icons for freshness and shield icons for verification, with spoken
prefixes ("Data freshness:", "Verification:"), so the two are never confused.

## 10. Patient portal and emergency requests (Stage 4)

```
create (patient) ──► submitted ──select hospital──► pending_hospital_review ──accept──► accepted ──complete──► completed
   (with hospital_id: both steps     │                     ├──decline (reason)──► declined
    in the same transaction)         │                     └──(no answer in time)──► expired
                                     └──(no hospital in time)──► expired
cancel (patient): submitted | pending_hospital_review | accepted ──► cancelled
```

- Every change: `SELECT … FOR UPDATE`, transition check (409 otherwise), history row, commit.
- Patients see only their own requests (`patient_id` from the account); hospitals only
  requests sent to them; other ids are 404. Verification staff and operators have no access.
- The hospital sees the patient's name, contact phone, exact location and distance, and
  medical details only if shared. Public endpoints never include patient data.
- Request creation is rate-limited (10/h) and capped at 3 open requests per patient.

## 11. Real-time synchronisation (Stage 5)

```
REST action → service (lock, change, history) → db.commit()
   → realtime/events.py (audiences, payloads) → Redis PUBLISH hg:rt:events
   → every worker: subscriber (validate, de-dup) → manager → authorised sockets
   → browser RealtimeClient → useLiveReload / row patch → REST re-read
```

- `POST /api/realtime/ticket` (Bearer) → `WS /api/ws?ticket=…`. Origin allow-list, single-use
  ticket, account + session checks on connect and every 60 s.
- Channels: `user:{id}`, `hospital:{id}` (admins), `verification` (staff), `request:{id}`
  (owner patient / assigned hospital), `public:hospital:{id}` and `public:resources`
  (approved hospitals only).
- Events: `resource.*`, `emergency_request.*`, `hospital.verification_changed`, plus
  `connection.*`, `subscription.*`, `pong`.
- Redis outage: REST unaffected, publishing logs a warning, subscriber reconnects with backoff,
  clients show "Reconnecting…/Offline" and resync afterwards.
- Redis keys added: `hg:auth:ott:ws-ticket:*` (ticket hashes, 30 s) and the Pub/Sub channel
  `hg:rt:events` (no stored data).

Full design, event catalogue, close codes and limits: `docs/realtime.md`.

## 12. Hospital matching (Stage 6)

```
patient → POST /api/matching/recommendations
  → own active request → requirements (mapping + aliases)
  → approved hospitals within radius (PostGIS, GIST) → batch facts
  → engine: filters → scores → rank → explanations   (pure, deterministic)
  → optional OSRM ETA (top 5, cached) → append-only snapshot → response
patient compares → select-hospital (Stage 4 state machine) → hospital reviews
```

Weights: availability 35, distance 25, freshness 15, verification 10, department/specialist
10, emergency 5 (settings `MATCHING_*`). The recommendation page subscribes to the public
channels of listed and excluded hospitals and shows "may be outdated" on changes.
Full design, formulas and worked examples: `docs/matching-engine.md`.

## 13. Interoperability (future)

Tables keep `external_id` columns so hospitals, departments, specialists and resources
can later map to HL7 FHIR `Organization`, `HealthcareService`, `PractitionerRole` and
`Location`/`Device`. An adapter boundary will be added when a real integration exists.
No real hospital integration exists today; all data is synthetic.
