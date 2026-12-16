# HealthGrid — Development Progress

_Last updated: 2026-12-17_

## Current position

- **Completed stage:** Stage 1 — Project Foundation ✅
- **Next stage:** Stage 2 — Authentication and User Management
- **Next task:** 2.1 — `users` model + Alembic migration, password hashing (explain first, then build)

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

## Pending

### Stage 2 — Authentication and User Management
- [ ] 2.1 `users` model + migration, password hashing
- [ ] 2.2 JWT access tokens + refresh-token rotation (httpOnly cookie, `jti` in Redis)
- [ ] 2.3 RBAC dependencies (`core/security.py`, `core/permissions.py`)
- [ ] 2.4 Auth endpoints: register, login, refresh, logout, me
- [ ] 2.5 Backend tests (unit + integration)
- [ ] 2.6 Frontend: AuthContext, login/register pages, Axios interceptor, RoleGuard routes
- [ ] 2.7 End-to-end test and PROGRESS update

### Later stages
- [ ] Stage 3 — Hospital Portal
- [ ] Stage 4 — Patient Portal
- [ ] Stage 5 — Real-time Infrastructure
- [ ] Stage 6 — Intelligent Hospital Matching
- [ ] Stage 7 — Ambulance Coordination
- [ ] Stage 8 — Testing and Deployment

### Open items needing the owner
- [ ] Create an empty GitHub repository and connect it (`git remote add origin …`, `git push -u origin main`).
- [ ] After the first push, confirm the GitHub Actions CI run passes (written in Stage 1, not yet run on GitHub).

## Bugs and fixes log

| # | Found | Issue | Fix | Status |
|---|---|---|---|---|
| B-1 | 1.3 | Port 6379 already used by a native Windows `redis-server` | HealthGrid Redis mapped to host port 6380 (`REDIS_PORT`) | Fixed |
| B-2 | 1.5 | `alembic check` proposed dropping ~40 PostGIS TIGER tables (image adds `tiger` to `search_path`) | Alembic connects with `search_path=public`; filters `spatial_ref_sys` and PostGIS schemas | Fixed |
| B-3 | 1.7 | `/api/health` took ~47 s to report Redis down (redis-py default retry/backoff) | Single-attempt probe client, 1 s timeout; app client retries limited to 2 with ≤0.5 s backoff | Fixed |
| B-4 | 1.7 | `localhost` tries IPv6 first on Windows, doubling failure latency | `POSTGRES_HOST`/`REDIS_HOST` default to `127.0.0.1` | Fixed |
| B-5 | 1.4 | Starlette TestClient deprecation warning with `httpx` | Dev dependency switched to `httpx2` | Fixed |

## Architectural decisions

See `docs/architecture.md` §5 (AD-1 … AD-15). Highlights:
modular monolith · sync SQLAlchemy 2 + psycopg 3 · Alembic is the schema source ·
`geography(Point, 4326)` · REST is truth, WS notifies · refresh token in httpOnly cookie + Redis ·
freshness ≠ verification · non-diagnostic category mapping · system proposes ambulance,
operator accepts · Python 3.12 pinned · `/api` = v1 with `X-API-Version` header ·
Vite dev proxy · Redis host port 6380.

## Important configuration

| Item | Value |
|---|---|
| Root `.env` | Used by Docker Compose and backend (git-ignored). Template: `.env.example` |
| Database | `healthgrid_db` / user `healthgrid_user` @ 127.0.0.1:5432 |
| Redis | 127.0.0.1:6380 (container 6379) |
| Backend | http://127.0.0.1:8000 (`/docs`, `/api/health`) |
| Frontend | http://localhost:5173 (proxy `/api` → 8000) |
| Docker volumes | `healthgrid_postgres_data`, `healthgrid_redis_data` |

## Commands

```powershell
# repo root
docker compose up -d
docker compose ps

# backend/
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
.\venv\Scripts\python.exe -m pytest
.\venv\Scripts\alembic.exe upgrade head

# frontend/
npm run dev
npm test
```
