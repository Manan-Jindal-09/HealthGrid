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
- User-typed search text in `LIKE`/`ILIKE` goes through `app/core/search.py` (`contains`,
  `exact`) with `escape=LIKE_ESCAPE`; never build `f"%{q}%"` by hand.
- Tests: `.\venv\Scripts\python.exe -m pytest` (integration tests marked `integration`
  need the containers). Tests run against `healthgrid_test_db` and Redis DB 1 / prefix
  `hgtest` (set in `app/tests/conftest.py`); never point tests at development data. Shared
  test helpers live in `app/tests/helpers.py`.
- Regenerate `database/schema.sql` after a migration with
  `.\venv\Scripts\python.exe ..\database\generate_schema.py` (never `>` redirection: PowerShell
  5.1 writes UTF-16).

## Authentication and authorization rules (Stage 2)

- Protect endpoints with the dependencies in `app/modules/auth/dependencies.py`:
  `CurrentUser` (signed in + active), `require_role(...)`, `require_permission(...)`, and an
  ownership check such as `require_hospital_ownership(hospital_id, user)`. Every hospital- or
  ambulance-scoped endpoint needs BOTH a permission check and an ownership check.
- New permissions go into `app/core/permissions.py` (`Permission`, `ROLE_PERMISSIONS`); keep
  the matrix in `docs/architecture.md` §8.5 in sync (generated table; regenerate it from `ROLE_PERMISSIONS`).
- Public self-registration is for patients only. Never add an endpoint that lets a user set
  their own `role`, `hospital_id`, `is_active` or verification status.
- Never log or return passwords, password hashes, refresh tokens or one-time tokens. Store
  only hashes (Argon2id for passwords, SHA-256 for one-time tokens).
- Redis keys always go through `app/core/redis_keys.redis_key(...)` (prefix per environment).
- Anything that must end a user's sessions calls `sessions.revoke_all_for_user` and bumps
  `users.token_version`.
- Logout revokes the session named by the refresh cookie and by a valid bearer token (`sid`);
  keep both paths (a `Secure` cookie is not sent over plain HTTP).
- Account administration that has no portal (staff accounts, operator invitations,
  activation) goes into `app/cli.py`, not into an admin UI (no admin command center).

## Hospital and resource rules (Stage 3)

- Hospital-admin endpoints act on `user.hospital_id` (`require_own_hospital(permission)`);
  child records are always filtered by that hospital and other hospitals' ids answer 404.
- Hospital verification status changes only through `modules/verification` (state machine,
  `SELECT … FOR UPDATE`, history row). Never add a generic field update that touches it.
- Resource quantities change only through `resources.service.update_availability`: row lock,
  `version` check (409), history row in the same transaction. Never accept
  `available_quantity` from a client (it is a generated column).
- Freshness (`resources/freshness.py`) and verification status are separate fields; never
  derive one from the other.
- Audit tables (`*_history`, `*_reviews`) are append-only (DB trigger); add rows, never edit.
- New resource types go into the PostgreSQL enum (migration) and `resources/catalogue.py`.

## Patient and emergency request rules (Stage 4)

- Emergency request status changes only through `modules/emergencies/service.py`
  (`TRANSITIONS`, row lock, history row). Never set `status` elsewhere; never show
  "submitted"/"pending review" as accepted; label priority as patient-reported.
- Patients reach only `patient_id` = own profile; hospitals only `hospital_id` = own and
  never unassigned (`submitted`) requests; everything else is 404.
- Never log request descriptions, symptoms or medical notes (ids only). Medical details go
  to a hospital only through the consent snapshot.
- Patient location: request browser location only from a user action, round to 3 decimals
  for searches (`approximate()`), never persist unless the patient saves it. Exception
  (owner decision, Part 10): the Nearby hospitals page asks once on opening unless the
  browser permission is already denied.
- No automatic matching, ranking or triage here (Stage 6 owns matching).

## Real-time rules (Stage 5)

- Publish events only from services, after `db.commit()`, via `app/realtime/events.py`
  (never from routers or WebSocket handlers). Publishing is best effort and must never fail
  the request.
- Event payloads are minimal per audience: never medical text, phone numbers, coordinates,
  notes or reasons; public resource events only for approved, active hospitals. New event
  types go into `realtime/schemas.py` and `services/realtime/realtime.types.ts`.
- New channels need a grammar entry in `realtime/channels.py` and a rule in
  `realtime/authorization.py` (default deny). Clients never name Redis channels.
- WebSocket auth only via `POST /api/realtime/ticket`; never put tokens in URLs.
- Frontend: never open sockets in components; use `useLiveReload` / `useRealtimeEvents` /
  `useRealtimeChannel` from `hooks/useRealtime.ts`. REST is the source of truth: reload on
  events and on resync; patch rows only for a newer `version`.
- Tests mock the socket globally (`src/test/realtime.ts`); drive events with `realtime.emit`.

## Matching rules (Stage 6)

- The engine (`modules/matching/engine.py`, `filters.py`, `scoring.py`, `explanations.py`)
  stays pure: no database, network or clock access (pass `now`). I/O lives in `service.py`
  and `distance.py`.
- Requirement names map only through `modules/matching/requirements.py`; never compare
  resource names elsewhere. New resource types must be added there and in `catalogue.py`.
- Hard filters always run before scoring. Never treat missing data as zero or as available;
  stale/unknown/disputed data is provisional (or excluded), never "confirmed".
- Weights come from settings (`MATCHING_*`); score tables live in `matching/config.py` and
  change only together with `ALGORITHM_VERSION`.
- Explanations must be backed by a structured fact; never say "verified" unless every matched
  resource is verified; never clinical wording; never use the description or symptoms.
- ETA is optional (OSRM), never fabricated, never scored, labelled "no live traffic".
- Patients match only their own active requests (404 otherwise). Never assign or accept a
  hospital automatically; selection goes through `select-hospital`.
- `hospital_matching_runs` is append-only; it must not contain patient coordinates, phone
  or medical text.
- Synthetic demo data: `database/seed_data.py` (refuses staging/production, never at startup).

## Ambulance rules (Stage 7)

- Assignment status changes only through `modules/ambulances/assignments.py` (`TRANSITIONS`,
  row locks on assignment, ambulance and operator, history row). Ambulance and operator
  statuses follow the assignment; never set them elsewhere (except out of service / duty).
- Never dispatch automatically. Dispatch = hospital admin of the destination hospital, accepted
  request, explicit `POST …/ambulance-assignments`. A patient may only *ask*
  (`ambulance_requested_at`). Operators never pick their own ambulance or assignment.
- Trip endpoints answer 404 to anyone who is not the trip's operator, hospital or patient
  (`assignments._find`). Patients get a rounded ambulance position, no trail, no crew phone;
  operators get the patient contact needed for pickup, never medical text.
- GPS: only the assigned operator, only in `TRACKING_STATUSES`, only after the operator starts
  sharing in the UI (`useLocationSharing`). Validate, order by the stored fix (row lock),
  thin history, never log coordinates. Location events go only to `assignment:{id}`.
- Never invent an ETA: OSRM or straight-line with `eta_* = null`; `traffic_aware` stays false.
  Never show a fix older than `GPS_STALE_AFTER_SECONDS` as live.
- Build geography points from the `latitude`/`longitude` column properties with `point()`;
  copying a loaded WKB element needs Shapely, which is not installed.
- Account administration for operators stays in `app/cli.py` (`invite-operator --hospital`,
  `affiliate-operator`, `suspend-operator`, `reinstate-operator`, `purge-locations`).

## Operations and deployment rules (Stage 8)

- Probes: `/api/health/live` (no dependencies) and `/api/health/ready` (DB + PostGIS + Redis,
  503). Keep `live` dependency-free.
- `RequestContextMiddleware` (`app/core/request_context.py`) stays the outermost middleware
  (added last in `create_app`). Never log query strings, tickets or request bodies; log via
  `logging.getLogger("healthgrid.<area>")` so the request id and JSON format apply.
- New settings: add them to `config.py`, `.env.example` and `.env.production.example`
  (placeholders only). Required production secrets use `${VAR:?…}` in
  `docker-compose.prod.yml`. Unsafe staging/production values must fail in
  `_enforce_safe_deployment_settings`, with a test in `test_config.py`.
- Production stack: `docker-compose.prod.yml`. Only `web` publishes a port; `db`/`redis` stay
  on the internal `data` network. Migrations run only in the one-shot `migrate` service (the
  image CMD never migrates). Containers stay non-root with `cap_drop: ALL` (db keeps only the
  five capabilities its entrypoint needs; Redis runs as uid 999 because its `sh -c` command
  skips the entrypoint's step-down). Verify with `/proc/1/status` after compose changes. Keep
  `--timeout-worker-healthcheck` on the multi-worker uvicorn command.
- Validate nginx changes with `nginx -t` in the `nginxinc/nginx-unprivileged` image. New
  external hosts (tiles, APIs) must be added to the CSP in `frontend/nginx/security-headers.inc`.
- Backups: `scripts/backup-db.*`. Restores go only into a NEW database (`scripts/restore-db.*`).
  In Windows PowerShell 5.1 scripts, never put double quotes inside arguments to native
  commands (they are stripped); pass SQL on stdin.
- Demo data: `database/seed_demo.py` (synthetic, idempotent, refuses staging/production).
- Never deploy, push or create cloud resources without the owner's explicit approval. Never
  claim CI passed or a deployment works without seeing it.
- Live E2E (`scripts/e2e_live_smoke.py`), prod bootstrap and load test (`scripts/load_test.py`)
  write synthetic data: run them only against a throwaway database or the prod-test stack.

## Destination change, audit and matching rules (Stage 9)

- Trip destination changes only through `modules/ambulances/destinations.py`: a
  `destination_change_requests` row (one `pending` per trip), approved only by the
  **proposed** hospital (lock trip, then request; supersede stale requests). Never write
  `destination_hospital_id` elsewhere. `hospital_id` stays the dispatching hospital.
- Receiving-only hospitals (`assignments.is_receiving_only`) may view the trip and run
  `arrive_hospital`/`complete` only, and never see patient contact details.
- After an approved change, route recalculation is best effort; never cache a failed route
  and never invent an ETA.
- Important state changes call `audit.record(db, AuditAction.X, ...)` **before** the
  service's `db.commit()` (same transaction). `record_separately` only for events that
  must survive a failing request (failed login, logout, refresh reuse). New actions go into
  `modules/audit/actions.py` and `frontend/src/types/audit.ts`; see docs/AUDIT_LOGGING.md.
- Audit metadata: ids, enum values, counts and short labels only. Never free text,
  contact details, coordinates, medical data, tokens or passwords (the guard raises).
  Individual GPS fixes are never audit events (tracking start/stop only).
- `audit_logs` is append-only (trigger) and has no update/delete endpoint; `auth.*`
  events, IPs and user agents are never served by the web API (CLI `audit-log` only).
- Matching weights (`MATCHING_WEIGHT_*`) must add up to 100 (startup check). Score
  tables or formulas change only with `ALGORITHM_VERSION`; update
  docs/MATCHING_ALGORITHM.md and `matching/sensitivity.py` tests. A missing dimension
  value must never raise a score.

## Hospital discovery rules (Part 10)

- External hospitals live only in `discovered_hospitals` (`modules/discovery/`); never write
  external data into `hospitals`. Unique `(source, external_id)`; OSM ids keep their type
  (`osm:node|way|relation:<id>`). Synthetic records use `source = synthetic` + `is_simulated`.
- Overpass is called only by `discovery/overpass.py`, only with tile centres from
  `discovery/cache.py` (never a patient's point), never from React, and never inside a
  request when `HOSPITAL_DISCOVERY_BACKGROUND_REFRESH` is on. Tests never reach the real
  service (stub server; `conftest.py` disables discovery by default).
- Never claim fresh data unless a refresh succeeded; fall back to stored data as `stale`.
  Never invent names, contact details, resources, ratings or ETAs; unknown stays `None`.
- A discovered hospital is never "verified", never has known resources, and can never
  receive a HealthGrid request. `discovery_status` (participation) and `data_quality`
  (record completeness) stay separate.
- Linking only through `discovery/linking.py` + `deduplication.decide`: automatic only for
  identical normalised names within 150 m; anything uncertain is `possible_duplicate` for
  verification staff. Never show a pending hospital's name through a candidate link.
- Matching never scores discovered hospitals (`nearby_not_on_healthgrid` list, no contact
  details stored). The discovery sort uses `matching/discovery_mode.py` (distance + listed
  emergency only, unknown scores 0).
- Keep the OpenStreetMap/ODbL attribution on every discovery response and screen.

## Frontend conventions (`frontend/`)

- React 19 + TypeScript (strict) + Vite + Tailwind v4 + React Router + Axios.
- All HTTP goes through `src/services/api.ts` (`apiClient`, `toApiError`, token refresh);
  one `<feature>.service.ts` per backend module (`auth.service.ts`, `users.service.ts`, ...);
  response types in `src/types/` mirror the Pydantic schemas.
- Auth state comes only from `useAuth()` (`src/context/AuthContext.tsx`). The access token
  lives in memory inside `api.ts`; never put tokens in `localStorage`/`sessionStorage`.
- Route protection: wrap routes in `ProtectedRoute` + `RoleGuard allow={[...]}`
  (`src/routes.tsx`); keep `canAccessPath` / `ROLE_HOME` in `src/types/auth.ts` in sync.
  Guards are UX only; the backend must enforce the same rule.
- Forms: `TextField` / `PasswordField` / `Checkbox` from `src/components/form/`, errors via
  `useFieldErrors`, password rules mirrored in `src/utils/validation.ts`.
- Tests render the real routes with `renderApp()` from `src/test/utils.tsx` and mock
  `services/auth.service`.
- Pages: `src/pages/patient/`, `src/pages/hospital/` (inside `HospitalLayout`),
  `src/pages/verification/`, operator view in `src/ambulance/OperatorView/` (inside `OperatorLayout`); shared trip UI in
  `src/components/ambulance/` (`TripPanel`, `TripMap`, `TripActions`). Shared UI in
  `src/components/` (`ui/` primitives such as `Modal`, `ConfirmDialog`, `Badge`,
  `DataStates`, `Pagination`; `hospital/` for portal components). Portal pages are lazy
  routes (`lazyPage` in `routes.tsx`).
- Data loading: `useAsyncData(loader, deps)` (loading/error/reload/setData); status badges
  in `components/hospital/StatusBadges.tsx` (icon + text, never colour alone).
- Every data view handles loading, error and empty states. Never hard-code a success state.
- Accessibility: semantic HTML, labelled controls, status not conveyed by colour alone.
- Checks: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.

## Git

- Small commits per task with Conventional Commit messages (`feat:`, `fix:`, `docs:`...).
- Never commit `.env`, `venv/`, `node_modules/`, `dist/`.
