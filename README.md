# HealthGrid

**Unified Healthcare Resource Intelligence & Emergency Coordination Platform**

HealthGrid connects patients with government and private hospitals through one platform.
Hospitals publish live healthcare resource availability (beds, ICU, ventilators, oxygen,
specialists). Patients discover suitable nearby hospitals during emergencies. Ambulance
crews coordinate pickups and hospital arrivals with live GPS tracking.

> **Status:** Stage 4 (Patient Portal) complete: hospital discovery with distance and map,
> emergency requests with a tracked status timeline, and hospital-side review. Hospital
> Portal (Stage 3) and authentication (Stage 2) are complete. Real-time updates, matching and
> ambulances arrive in later stages. All hospital, patient and
> ambulance data will be **synthetic** and clearly labelled. HealthGrid has no real hospital
> integrations and is not a medical device or a diagnostic system.

## Objectives

- Reduce the time needed to find a suitable hospital in an emergency.
- Give patients reliable, clearly labelled (fresh / stale / verified) resource availability.
- Recommend hospitals with an explainable algorithm, not just "nearest first".
- Coordinate patient, hospital and ambulance in real time.

## Main features by stage

| Feature | Stage |
|---|---|
| ✅ JWT access tokens, rotating HttpOnly refresh cookies with reuse detection, role-based access (patient, hospital admin, ambulance operator, verification staff), profile and password management, password-reset workflow | 2 |
| ✅ Hospital registration, verification workflow, departments, specialists | 3 |
| ✅ Resource management (beds, ICU, ventilators, oxygen, diagnostics, facilities) with history, freshness and verification, concurrency-safe updates | 3 |
| ✅ Patient profile, location, emergency requests and tracking, hospital discovery with filters, distance and map, hospital request review | 4 |
| ✅ WebSocket real-time sync (resources, emergency requests, verification) with reconnect and state recovery | 5 |
| ✅ Intelligent hospital matching: hard filters, scoring, ranking, explanations, re-evaluation | 6 |
| ✅ Ambulance fleet, explicit dispatch, operator accept/reject, trip state machine, live GPS tracking, route and ETA (OSRM or straight-line fallback) | 7 |
| ✅ Production readiness: liveness/readiness probes, request ids and JSON logs, production Docker stack (nginx, non-root, internal data network), backups, CI pipeline, demo seed, security/performance reviews — verified locally, not deployed publicly | 8 |
| ✅ Ambulance destination-change workflow (request → proposed hospital approves), centralized append-only audit log with role-scoped activity pages, matching algorithm review (weights validated, config version, synthetic sensitivity analysis) | 9 |
| ✅ Automatic nearby hospital discovery from OpenStreetMap (no registration needed to be found), conservative deduplication with registered hospitals, partner vs. discovered labelling, background refresh with stale fallback | 10 |

## Two-portal architecture

```
 Patient Portal      Hospital Portal      Ambulance Operator View (role-protected, same app)
        \                  |                  /
         \                 |                 /
          ──────── React + TypeScript SPA ───
                           │  REST /api  ·  WebSocket /ws
                           ▼
              FastAPI modular monolith (one backend)
                           │
         PostgreSQL 16 + PostGIS 3.5      Redis 7      OSRM (Stage 7)
```

There is no admin command center, no forecasting engine and no separate notification
engine. See [docs/architecture.md](docs/architecture.md).

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS v4, React Router, Axios, React Leaflet, Recharts, Lucide React |
| Backend | Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2, psycopg 3, GeoAlchemy2, Pydantic v2, pydantic-settings, Alembic |
| Data | PostgreSQL 16 + PostGIS 3.5, Redis 7 |
| Maps & routing | OpenStreetMap, Leaflet, OSRM (Stage 7) |
| DevOps | Docker, Docker Compose, GitHub Actions |
| Quality | pytest, Ruff, Vitest, Testing Library, oxlint |

## Folder structure

```
HealthGrid/
├── backend/                 FastAPI application
│   ├── alembic/             migrations (source of truth for the schema)
│   ├── app/
│   │   ├── main.py          app factory, middleware, routers
│   │   ├── api_router.py    mounts module routers under /api
│   │   ├── cli.py           admin commands: staff accounts, operator invitations
│   │   ├── core/            config, exceptions, logging, redis, security (hashing, JWT),
│   │   │                    permissions (RBAC matrix), rate limiting
│   │   ├── database/        engine/session, declarative base, models/ (users, patients)
│   │   ├── modules/         health, auth, users, patients (hospitals, ... in later stages)
│   │   ├── websocket/       real-time infrastructure (Stage 5)
│   │   └── tests/           pytest suite (separate test database and Redis namespace)
│   ├── Dockerfile
│   └── requirements*.txt
├── frontend/                React SPA
│   └── src/
│       ├── components/      shared UI (ui/ primitives, form/ fields, auth/ route guards)
│       ├── pages/           auth/, account/, patient/, hospital/, HomePage
│       ├── ambulance/       OperatorView/
│       ├── context/         AuthContext (signed-in user, session restore)
│       ├── services/        api.ts (Axios + token refresh), auth.service.ts, ...
│       ├── layouts/  hooks/  types/  utils/
│       └── App.tsx, routes.tsx
├── database/                schema.sql (generated by generate_schema.py), seed data (later)
├── docs/                    SPEC, architecture, database design, API docs, PROGRESS
├── ml/                      reserved (no ML without an approved proposal)
├── .github/workflows/       CI
├── docker-compose.yml
├── .env.example
└── CLAUDE.md                working agreement for AI-assisted development
```

## Prerequisites

- Windows 10/11 with WSL2 and Docker Desktop (WSL2 backend)
- Python **3.12** (use `py -3.12`; do not use 3.14)
- Node.js 24 and npm 11
- Git

## Installation (first time)

Run from PowerShell in the repository root.

1. Create your environment file and set real local values for `POSTGRES_PASSWORD` and
   `SECRET_KEY`:

   ```powershell
   Copy-Item .env.example .env
   ```
   ```powershell
   py -3.12 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

2. Start PostgreSQL/PostGIS and Redis:

   ```powershell
   docker compose up -d
   ```
   ```powershell
   docker compose ps
   ```
   Both containers should show `(healthy)`.

3. Create the backend virtual environment and install dependencies:

   ```powershell
   cd backend
   py -3.12 -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```

4. Apply database migrations (still in `backend/`):

   ```powershell
   .\venv\Scripts\alembic.exe upgrade head
   ```

5. Install frontend dependencies:

   ```powershell
   cd ..\frontend
   npm install
   ```

## Development

Use three terminals.

| Terminal | Directory | Command |
|---|---|---|
| 1 Infrastructure | repo root | `docker compose up -d` |
| 2 Backend | `backend/` | `.\venv\Scripts\python.exe -m uvicorn app.main:app --reload` |
| 3 Frontend | `frontend/` | `npm run dev` |

Alternatively activate the venv (`.\venv\Scripts\Activate.ps1`) and run
`uvicorn app.main:app --reload`.

| URL | What |
|---|---|
| http://localhost:5173 | HealthGrid web app (live platform status on the landing page) |
| http://localhost:5173/register | Create a patient account |
| http://localhost:5173/login | Sign in (all roles) |
| http://127.0.0.1:8000/docs | Swagger UI |
| http://127.0.0.1:8000/api/health | Health check: API, PostgreSQL/PostGIS, Redis |

### Accounts and sign-in (Stage 2)

Only patients can sign up publicly. The other roles are created in controlled ways:

| Role | How to create one (from `backend/`) |
|---|---|
| Patient | Open http://localhost:5173/register |
| Ambulance operator | `.\venv\Scripts\python.exe -m app.cli invite-operator --email crew@example.com --hospital <registration number>`, then open the printed link (single use, 72 hours); the operator joins that hospital's fleet |
| Verification staff | `.\venv\Scripts\python.exe -m app.cli create-verification-staff --email staff@example.com --full-name "Staff Name"` (prompts for the password) |
| Hospital admin | Open http://localhost:5173/register/hospital: registers the hospital (pending) and its first admin together |

Deactivate or reactivate an account (signs it out everywhere when deactivating):

```powershell
.\venv\Scripts\python.exe -m app.cli set-active --email someone@example.com --inactive
.\venv\Scripts\python.exe -m app.cli set-active --email someone@example.com
```

**Try it:** register a patient → you land on `/patient/dashboard` → reload the page (the
session is restored from the HttpOnly cookie) → open `/hospital/dashboard` (403, not
permitted) → **Sign out** → reload `/patient/dashboard` (you are sent to sign in) → sign in
again. "Forgot password?" works in development without email: the reset link is shown on
screen and clearly labelled (`PASSWORD_RESET_DEV_EXPOSE_TOKEN=true`, development only).

Use synthetic data only, for example `@example.com` addresses.

### Hospital Portal and verification (Stage 3)

1. Register a hospital at http://localhost:5173/register/hospital (synthetic data). You are
   signed in as its administrator and land on `/hospital/dashboard` ("Pending verification").
2. Add departments (`/hospital/departments`), specialists (`/hospital/specialists`) and
   resources (`/hospital/resources`): e.g. ICU beds 20 total, 15 occupied, 2 reserved,
   1 out of service → 2 available (calculated). Use **Update** to report new values; every
   change asks for a reason and appears in `/hospital/resources/history`.
3. Create a verification staff account with the CLI (above), sign in: you land on
   `/verification`. Open the hospital → **Start review** → **Approve** (or request changes /
   reject with a reason).
4. Back as the hospital admin: the hospital is approved and public
   (`GET /api/hospitals/{id}`); **Request verification** on a resource; staff verify or
   dispute it under the **Resources** tab.

### Patient Portal and emergency requests (Stage 4)

1. Register a patient at http://localhost:5173/register → `/patient/dashboard`.
2. **Find hospitals**: set a location (button or manual coordinates), filter, open a hospital.
3. **Request help from this hospital** → the 7-step form → **Submit request**. The request
   shows "Waiting for hospital review" (it is not accepted yet).
4. Sign in as that hospital's administrator → **Emergency requests** → open → **Accept**
   (or **Decline** with a reason).
5. Back as the patient: the request shows "Accepted by hospital" and the full timeline.
   Requests can be cancelled while submitted, waiting or accepted.

Unanswered requests expire after `EMERGENCY_REQUEST_EXPIRY_MINUTES` (default 60).

### Live updates (Stage 5)

Signed-in pages connect to `/api/ws` (through the Vite proxy in development) and show
"Live updates on" in the header. Resource changes, new requests, acceptances and
verification decisions appear without refreshing. To try it, use two browser profiles
(or `localhost:5173` and `127.0.0.1:5173`, which keep separate cookies): one as a hospital
admin, one as a patient. If the connection drops, the header says "Reconnecting…" or
"Offline — showing latest available data", and pages re-read their data after reconnecting.
Design and event catalogue: [docs/realtime.md](docs/realtime.md).

### Hospital recommendations (Stage 6)

From a submitted request, **Find suitable hospitals** opens `/patient/matching/:requestId`.
The engine keeps only approved hospitals that report what the request needs, scores them
(availability 35, distance 25, freshness 15, verification 10, department/specialist 10,
emergency 5, all configurable), ranks them and explains each one. Hospitals with stale or
unknown data are listed separately as "Unconfirmed availability". The page has a map,
side-by-side comparison and a banner when a listed hospital's availability changes. The
patient chooses where to send the request; nothing is assigned or accepted automatically,
and the score is not a medical assessment. Travel time appears only if `OSRM_BASE_URL`
points to an OSRM server. Details: [docs/matching-engine.md](docs/matching-engine.md).

Synthetic hospitals around Pune for trying it (development only, labelled synthetic):

```powershell
cd backend
.\venv\Scripts\python.exe ..\database\seed_data.py --approve-as <verification-staff-email>
```

Rerun with `--refresh` to reset their quantities and update times.

### Ambulance coordination (Stage 7)

1. **Fleet:** as a hospital admin open **Ambulances** → *Register ambulance* (number,
   registration, type, recorded equipment, optional station location). Invite an operator with
   `python -m app.cli invite-operator --email … --hospital <registration number>`, then pick
   them as the ambulance's crew.
2. **Operator on duty:** the operator signs in → `/operator/dashboard` → *Go on duty*.
3. **Dispatch:** a patient may *Ask for an ambulance* on their request (this only notifies the
   hospital). The hospital accepts the request, then *Dispatch an ambulance* lists the fleet
   with reasons why an ambulance can or cannot go. The admin chooses one; nothing is
   dispatched automatically.
4. **Trip:** the operator accepts (or declines with a reason) within 10 minutes, then steps
   through *Start → Arrived at pickup → Patient on board → Depart → Arrived at hospital →
   Complete*. The hospital can cancel before pickup and confirm arrival or completion.
5. **Live tracking:** on an accepted trip the operator presses *Start sharing location* (browser
   permission). The patient (`/patient/ambulance/:id`) and the hospital see the marker move.
   Positions older than 60 s are shown as "last known", never as live. With `OSRM_BASE_URL` set
   the route and an ETA (no live traffic) appear. Otherwise distances are straight-line and no
   ETA is shown.
6. **Retention:** run `python -m app.cli purge-locations` daily (default: keep 30 days).

Details: [docs/ambulance-coordination.md](docs/ambulance-coordination.md).

### Nearby hospital discovery (Part 10)

- *Patient Portal → Nearby hospitals* shows HealthGrid verified partners **and** hospitals
  found in OpenStreetMap that never registered. The page asks for your location once on
  opening; you can also enter coordinates or click the map. Radius 5/10/25/50 km, name
  search, facility filter, sort by distance or suitability.
- Discovered hospitals are labelled "Not registered with HealthGrid" and "Resource
  availability unknown", and they cannot receive requests. Partners keep all their
  operational features.
- The backend asks the Overpass API in the background (only area tile centres are sent) and
  caches areas for a day. If the provider is down, stored data is shown and marked stale.
- Verification staff review possible duplicates under *Verification → Possible duplicates*.
- Details: [docs/HOSPITAL_DISCOVERY.md](docs/HOSPITAL_DISCOVERY.md),
  [docs/HOSPITAL_DEDUPLICATION.md](docs/HOSPITAL_DEDUPLICATION.md),
  [docs/HOSPITAL_DATA_SOURCES.md](docs/HOSPITAL_DATA_SOURCES.md).

### Destination changes, audit log and matching review (Stage 9)

- **Destination change:** during a trip the patient, the crew or the dispatching hospital
  asks for another hospital (*Destination* card on the trip page). Only the **proposed**
  hospital approves it (*Hospital Portal → Destination requests*); the dispatcher can veto.
  Approval redirects the trip, keeps the old destination in the trip history and
  recalculates the route (no ETA is invented; *Retry route* when routing is unavailable).
  See [docs/DESTINATION_CHANGE_WORKFLOW.md](docs/DESTINATION_CHANGE_WORKFLOW.md).
- **Audit log:** important actions are written to the append-only `audit_logs` table in the
  same transaction as the change. Hospital admins see their hospital's events (*Activity
  log*), verification staff see verification events; sign-in events only via
  `python -m app.cli audit-log`. See [docs/AUDIT_LOGGING.md](docs/AUDIT_LOGGING.md).
- **Matching:** `MATCHING_WEIGHT_*` must add up to 100; every result carries a
  `config_version`. Run `python -m app.cli matching-sensitivity` for the synthetic
  scenario report. See [docs/MATCHING_ALGORITHM.md](docs/MATCHING_ALGORITHM.md).

### Tests and checks

Backend tests never touch development data: they use the database `healthgrid_test_db`
(created and migrated automatically on first run) and Redis database 1 with the key
prefix `hgtest`. The containers must be running for the integration tests.

```powershell
# backend/
.\venv\Scripts\python.exe -m pytest
.\venv\Scripts\python.exe -m pytest -m "not integration"   # unit tests only, no containers
.\venv\Scripts\ruff.exe check app
.\venv\Scripts\ruff.exe format --check app
.\venv\Scripts\alembic.exe check

# frontend/
npm test
npm run lint
npm run typecheck
npm run build
```

Live end-to-end and load checks (Part 11) run against a **throwaway** stack seeded with
synthetic data, never against real data. They are documented in
`docs/PART_11_TEST_RESULTS.md`:

```powershell
# isolated stack seeded with database/seed_demo.py, frontend dev server on 5174
backend\venv\Scripts\python.exe scripts\e2e_live_smoke.py --base-url http://localhost:5174
# production test stack (nginx on 8088), bootstrapped through the API and the CLI
backend\venv\Scripts\python.exe scripts\e2e_prod_bootstrap.py --base-url http://127.0.0.1:8088
backend\venv\Scripts\python.exe scripts\e2e_live_smoke.py --base-url http://127.0.0.1:8088 --origin http://localhost:8088
backend\venv\Scripts\python.exe scripts\load_test.py --base-url http://127.0.0.1:8088 --users 20 --duration 60
```

### Useful database commands

```powershell
docker exec -it healthgrid-db psql -U healthgrid_user -d healthgrid_db
docker exec healthgrid-db psql -U healthgrid_user -d healthgrid_db -c "SELECT PostGIS_Full_Version();"
docker exec healthgrid-redis redis-cli ping
```

New migration (from `backend/`), then regenerate the reference SQL:

```powershell
.\venv\Scripts\alembic.exe revision --autogenerate -m "describe change"
.\venv\Scripts\alembic.exe upgrade head
.\venv\Scripts\python.exe ..\database\generate_schema.py
```

### Containerised backend (optional)

```powershell
docker compose --profile app up -d --build
```

The backend container waits for healthy `db` and `redis`, runs `alembic upgrade head`, and
serves on port 8000 (`BACKEND_PORT` overrides the host port). Stop the native uvicorn
first, or set `BACKEND_PORT=8001`.

### Demo environment (Stage 8)

```powershell
cd backend
.\venv\Scripts\python.exe ..\database\seed_demo.py
```

Creates synthetic hospitals plus four demo accounts (verification staff, hospital admin,
patient, ambulance operator), two ambulances and one open request. It is safe to rerun and
refuses staging/production. Accounts and a walkthrough: [docs/DEMO_SETUP.md](docs/DEMO_SETUP.md).

### Health, logs and request ids (Stage 8)

| Endpoint | Meaning |
|---|---|
| `GET /api/health/live` | Process is serving (no dependency checks) |
| `GET /api/health/ready` | PostgreSQL + PostGIS + Redis reachable; **503** otherwise |
| `GET /api/health` | Detailed status for the landing page |

Every response carries `X-Request-ID`; log lines carry the same id. `LOG_FORMAT=json` switches
to one JSON object per line. Details: [docs/LOGGING_AND_MONITORING.md](docs/LOGGING_AND_MONITORING.md).

### Production deployment (Stage 8)

```powershell
Copy-Item .env.production.example .env.production   # then fill in every secret
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --wait
```

Only the `web` container (nginx: SPA + API/WebSocket proxy) publishes a port, by default on
`127.0.0.1:8080`, behind your TLS terminator. A one-shot `migrate` service applies Alembic
migrations first. Read [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (HTTPS, first accounts,
updates, rollback), [docs/DATABASE_BACKUP_AND_RECOVERY.md](docs/DATABASE_BACKUP_AND_RECOVERY.md),
[docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md) and
[docs/PERFORMANCE_REVIEW.md](docs/PERFORMANCE_REVIEW.md). Status of every module:
[docs/FINAL_IMPLEMENTATION_AUDIT.md](docs/FINAL_IMPLEMENTATION_AUDIT.md) and
[docs/PROJECT_COMPLETION_REPORT.md](docs/PROJECT_COMPLETION_REPORT.md).

### Ports

| Service | Host port |
|---|---|
| Frontend (Vite) | 5173 |
| Backend (FastAPI) | 8000 |
| PostgreSQL | 5432 |
| Redis | **6380** (host) → 6379 (container); 6380 avoids an existing Windows Redis on 6379 |

### Troubleshooting

| Symptom | Fix |
|---|---|
| Landing page shows "Backend unavailable" | Start the backend (terminal 2). |
| Health shows PostgreSQL or Redis "Down" | `docker compose up -d`, then `docker compose ps`. |
| `port is already allocated` | Another service uses the port; change `POSTGRES_PORT` / `REDIS_PORT` in `.env`. |
| `ModuleNotFoundError: app` | Run uvicorn from `backend/`, not the repo root. |
| Wrong Python version in venv | Delete `backend/venv` and recreate with `py -3.12 -m venv venv`. |
| `403 csrf_check_failed` when calling login/refresh/logout by hand | Send the header `X-Requested-With: XMLHttpRequest`. In Swagger UI, type `XMLHttpRequest` into the `x-requested-with` field. |
| `429 too_many_requests` | Rate limit reached; wait for the time in `Retry-After`. |
| "Could not load this data" on Nearby hospitals after pulling Part 10 | The database is behind: run `.\venv\Scripts\alembic.exe upgrade head` in `backend/`. |
| "Cannot reach the HealthGrid API" | The backend is not running (after a restart, start Docker Desktop, `docker compose up -d`, then uvicorn). |
| Redis unhealthy after upgrading a production stack from before Part 11 | One-time volume ownership fix: DEPLOYMENT.md §9. |
| Signed out after `docker compose down -v` | Sessions live in Redis; deleting the volume signs everyone out (expected). |
| `503 session_store_unavailable` | Redis is down; start it with `docker compose up -d`. |

## Roadmap

1. ✅ Project foundation
2. ✅ Authentication and user management
3. ✅ Hospital portal (profile, departments, specialists, resources, verification)
4. ✅ Patient portal (profile, location, emergency requests, discovery)
5. ✅ Real-time infrastructure (WebSockets, live freshness)
6. ✅ Intelligent hospital matching (explainable scoring, comparison, live outdated banner)
7. ✅ Ambulance coordination (fleet, dispatch, live GPS tracking, route/ETA)
8. ✅ Production readiness (tests, CI pipeline, Docker deployment, backups, docs). A public deployment is still pending.
9. ✅ Final feature completion (destination changes, audit log, matching review)
10. ✅ Automatic nearby hospital discovery (OpenStreetMap), deduplication, discovery ranking
11. ✅ Complete system audit: live E2E for all roles, browser sweep, production stack, backup/restore, load test, 6 fixes (`docs/PART_11_*.md`)

Progress is tracked in [docs/PROGRESS.md](docs/PROGRESS.md).

## Data and safety notice

HealthGrid uses synthetic data during development and demonstrations. It does not
provide medical advice, diagnosis or triage. In a real emergency, call your local
emergency number.
