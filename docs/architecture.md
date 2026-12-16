# HealthGrid Architecture

## 1. Overview

HealthGrid is a **modular monolith**: one React single-page application and one FastAPI
backend process sharing one PostgreSQL/PostGIS database and one Redis instance.

```
┌──────────────────────── React + TypeScript SPA (Vite) ────────────────────────┐
│  Patient Portal        Hospital Portal        Ambulance Operator View          │
│  /patient/*            /hospital/*            /operator/*  (mobile-first)      │
│  (role guards arrive in Stage 2)                                               │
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
| Patient Portal | patients, families | `/patient` | Stage 4 (+6, +7) |
| Hospital Portal | hospital admins, verification staff (limited routes) | `/hospital` | Stage 3 |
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

## 8. Interoperability (future)

Tables keep `external_id` columns so hospitals, departments, specialists and resources
can later map to HL7 FHIR `Organization`, `HealthcareService`, `PractitionerRole` and
`Location`/`Device`. An adapter boundary will be added when a real integration exists.
No real hospital integration exists today; all data is synthetic.
