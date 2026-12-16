# HealthGrid

**Unified Healthcare Resource Intelligence & Emergency Coordination Platform**

HealthGrid connects patients with government and private hospitals through one platform.
Hospitals publish live healthcare resource availability (beds, ICU, ventilators, oxygen,
specialists). Patients discover suitable nearby hospitals during emergencies. Ambulance
crews coordinate pickups and hospital arrivals with live GPS tracking.

> **Status:** Stage 1 (Project Foundation) complete. Portals are placeholders until their
> stages are built. All hospital, patient and ambulance data will be **synthetic** and
> clearly labelled. HealthGrid has no real hospital integrations and is not a medical
> device or a diagnostic system.

## Objectives

- Reduce the time needed to find a suitable hospital in an emergency.
- Give patients reliable, clearly labelled (fresh / stale / verified) resource availability.
- Recommend hospitals with an explainable algorithm, not just "nearest first".
- Coordinate patient, hospital and ambulance in real time.

## Main features (planned by stage)

| Feature | Stage |
|---|---|
| JWT authentication, refresh tokens, role-based access (patient, hospital admin, ambulance operator, verification staff) | 2 |
| Hospital registration, verification, departments, specialists | 3 |
| Resource management (beds, ICU, ventilators, oxygen, diagnostics) with history, freshness and verification | 3 |
| Patient profile, location, emergency requests, hospital discovery map, comparison | 4 |
| WebSocket real-time sync, audit logging | 5 |
| Intelligent hospital matching: hard filters, scoring, ranking, explanations, re-evaluation | 6 |
| Ambulance assignment, GPS tracking, OSRM routing, ETA, alternative destination workflow | 7 |
| Full test suite, CI/CD, deployment, demo | 8 |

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
│   │   ├── core/            config, exceptions, logging, redis client
│   │   ├── database/        engine/session, declarative base, models/
│   │   ├── modules/         feature modules (health; auth, hospitals, ... in later stages)
│   │   ├── websocket/       real-time infrastructure (Stage 5)
│   │   └── tests/           pytest suite
│   ├── Dockerfile
│   └── requirements*.txt
├── frontend/                React SPA
│   └── src/
│       ├── components/      shared UI (ui/ = primitives)
│       ├── pages/           patient/, hospital/, HomePage
│       ├── ambulance/       OperatorView/
│       ├── layouts/  services/  hooks/  context/  types/
│       └── App.tsx, routes.tsx
├── database/                schema.sql (generated), seed data (later)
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
| http://127.0.0.1:8000/docs | Swagger UI |
| http://127.0.0.1:8000/api/health | Health check: API, PostgreSQL/PostGIS, Redis |

### Tests and checks

```powershell
# backend/
.\venv\Scripts\python.exe -m pytest
.\venv\Scripts\ruff.exe check app
.\venv\Scripts\ruff.exe format --check app
.\venv\Scripts\alembic.exe check

# frontend/
npm test
npm run lint
npm run typecheck
npm run build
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
.\venv\Scripts\alembic.exe upgrade head --sql > ..\database\schema.sql
```

### Containerised backend (optional)

```powershell
docker compose --profile app up -d --build
```

The backend container waits for healthy `db` and `redis`, runs `alembic upgrade head`, and
serves on port 8000 (`BACKEND_PORT` overrides the host port). Stop the native uvicorn
first, or set `BACKEND_PORT=8001`.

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

## Roadmap

1. ✅ Project foundation
2. Authentication and user management
3. Hospital portal (profile, departments, specialists, resources, verification)
4. Patient portal (profile, location, emergency requests, discovery)
5. Real-time infrastructure (WebSockets, freshness, audit logging)
6. Intelligent hospital matching
7. Ambulance coordination and routing (OSRM)
8. Testing, CI/CD and deployment

Progress is tracked in [docs/PROGRESS.md](docs/PROGRESS.md).

## Data and safety notice

HealthGrid uses synthetic data during development and demonstrations. It does not
provide medical advice, diagnosis or triage. In a real emergency, call your local
emergency number.
