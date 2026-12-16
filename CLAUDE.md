# CLAUDE.md — HealthGrid working agreement

Read these before any change:

1. `docs/SPEC.md` — full project scope (source of truth for what to build).
2. `docs/PROGRESS.md` — current stage, completed work, bugs, decisions, next task.
3. `docs/architecture.md` — architecture and decisions (AD-1…).
4. `docs/database_design.md` / `docs/api_documentation.md` — planned schema and endpoints.

## Scope guardrails (do not change without the owner's explicit approval)

- Exactly two portals: **Patient Portal** and **Hospital Portal**. The **Ambulance Operator
  View** is a role-protected screen set inside the same SPA, not a separate portal.
- Never build: an admin command center, occupancy/ICU/ventilator forecasting, ML shortage
  prediction, a separate notification engine, government/district dashboards.
- No microservices, Kubernetes, Kafka or unnecessary AI. Modular monolith only.
- ML (`ml/`) is reserved: propose purpose, data, evaluation and value before any ML work.
- The platform is **not diagnostic**. Patients choose non-diagnostic categories; clinical
  requirements come from a qualified-personnel-approved mapping. No autonomous clinical
  destination decisions.
- All demo data is **synthetic** and must be labelled as such (`is_simulated`). Never claim
  real hospital integrations or verified live capacity.

## Workflow

- Work stage by stage, task by task: explain → implement → run → test → fix → update
  `docs/PROGRESS.md` → commit. Do not start the next stage until the current one is tested.
- Update `docs/PROGRESS.md` at the end of every task (completed, pending, bugs, decisions,
  next task).
- Do not rewrite working code without a reason; check dependants before modifying a module.

## Environment

- Windows + PowerShell. Python **3.12 only** (`py -3.12`; the venv is `backend/venv`).
- Infrastructure: `docker compose up -d` (PostgreSQL 16 + PostGIS 3.5 on 5432, Redis 7 on
  host port **6380**; a native Redis already occupies 6379).
- Root `.env` (git-ignored) feeds Docker Compose and the backend. `.env.example` holds
  placeholders only. Never commit secrets.

## Backend conventions (`backend/`)

- Run: `.\venv\Scripts\python.exe -m uvicorn app.main:app --reload` from `backend/`.
- Module layout: `app/modules/<name>/{router.py, schemas.py, service.py}`; models in
  `app/database/models/` and imported in `app/database/models/__init__.py`.
- Register each module router once in `app/api_router.py` (mounted at `/api`).
- Routers stay thin; business rules and transactions live in services.
- Raise `AppError` subclasses from `app/core/exceptions.py`; never return ad-hoc error JSON.
- Settings only via `get_settings()` (`app/core/config.py`); no hard-coded config or secrets.
- Synchronous SQLAlchemy 2.x sessions via `get_db`; use `SELECT … FOR UPDATE` for resource
  reservations; coordinates are `geography(Point, 4326)` with GIST indexes.
- Schema changes **only** through Alembic:
  `.\venv\Scripts\alembic.exe revision --autogenerate -m "..."` then review, then
  `alembic upgrade head`; regenerate `database/schema.sql` afterwards.
- Type hints everywhere. Lint/format: `.\venv\Scripts\ruff.exe check app` and `ruff format app`.
- Tests: `.\venv\Scripts\python.exe -m pytest` (integration tests marked `integration`
  need the containers).

## Frontend conventions (`frontend/`)

- React 19 + TypeScript (strict) + Vite + Tailwind v4 + React Router + Axios.
- All HTTP goes through `src/services/apiClient.ts` (`apiClient`, `toApiError`); one
  `<feature>Service.ts` per backend module; response types in `src/types/` mirror the
  Pydantic schemas.
- Pages: `src/pages/patient/`, `src/pages/hospital/`, operator view in
  `src/ambulance/OperatorView/`. Shared UI in `src/components/` (`ui/` for primitives).
- Every data view handles loading, error and empty states. Never hard-code a success state.
- Accessibility: semantic HTML, labelled controls, status not conveyed by colour alone.
- Checks: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.

## Git

- Small commits per task with Conventional Commit messages (`feat:`, `fix:`, `docs:`...).
- Never commit `.env`, `venv/`, `node_modules/`, `dist/`.
