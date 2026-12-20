# Part 11 — Regression report

Branch `feat/part-11-system-audit`. Regression after the Part 11 fixes (B-51 … B-56), run on
2026-12-20.

## 1. Final runs after all fixes

| Check | Result |
|---|---|
| Backend `pytest` (full suite) | **568 passed**, 0 failed, 0 skipped (14 min 49 s): 565 earlier + 3 new regression tests |
| Backend `ruff check` / `ruff format --check` | clean / clean |
| Frontend `vitest` | 178 passed (22 files) — no frontend code changed in Part 11 |
| Frontend lint / typecheck / build | clean / clean / built (no frontend code changed) |
| Live E2E, isolated stack (fixed code, Vite proxy) | 80 / 80 |
| Live E2E, prod-test stack through nginx (image rebuilt from this branch, hardened containers) | 80 / 80 |
| Prod-test containers | all healthy; every process non-root; CapEff 0 |
| Redis persistence as uid 999 | AOF rewrite `ok` |

## 2. Comparison with Parts 1–10

| Part | Capability | Re-verified in Part 11 by |
|---|---|---|
| 1 Foundation | Compose services, health probes, migrations, frontend ↔ backend | health live/ready on three stacks; `alembic check`; Vite proxy and nginx proxy |
| 2 Authentication | register, login, refresh rotation, reuse detection, logout, CSRF, rate limits, RBAC | suites; live E2E (incl. new logout behaviour); 429 observed |
| 3 Hospitals & resources | onboarding, verification, departments, resources, optimistic locking, history | prod bootstrap (pending → staff approval); live 409/422; append-only trigger |
| 4 Patient portal | requests, tracking, cancel, hospital accept/decline/complete | live E2E; browser sweep |
| 5 Real time | ticket, Origin check, channel authorization, post-commit events | live WebSocket checks through Vite and nginx |
| 6 Matching | filters before scores, determinism, explanations, no private data | suites (scenario map in test results §10); live E2E |
| 7 Ambulances | dispatch, trip lifecycle, GPS rules, route fallback | live E2E through nginx |
| 8 Production | prod compose, nginx, backups, logs, request ids | prod-test smoke; backup/restore PowerShell + sh |
| 9 Destination changes & audit | approval by proposed hospital only, receiving-only view, audit scoping | live E2E; audit visibility checks |
| 10 Discovery | OSM discovery, cache, dedup, partners kept, attribution | live (user's search filled 281 records; E2E saw partners + unregistered); suite with stub |

No previously working behaviour regressed. Behaviour that changed on purpose:

- `POST /api/auth/logout` with a bearer token and no cookie now ends that session (before: the
  token stayed valid until expiry).
- Search text containing `%` or `_` matches those characters literally.
- The production Redis container runs as uid 999; an existing Redis volume needs the one-time
  ownership fix in `DEPLOYMENT.md` §9 (no deployment exists yet).

## 3. Clean-up after the audit

| Item | State |
|---|---|
| Throwaway restore databases `hg_p11_restore`, `hg_p11_restore_sh` (prod-test) | dropped |
| Isolated E2E database `hg_e2e` (development container) and Redis prefix `hge2e` | kept for reruns; synthetic only; safe to drop |
| Prod-test stack `healthgrid-prodtest` | running, synthetic Part 11 accounts and records; volumes not deleted |
| The user's development database `healthgrid_db` | only read (health, migration state, integrity queries); migration 0008 was applied on the user's request before Part 11 |
| The user's dev servers (8000, 5173) | left running |
| Isolated servers (8001, 5174) | stopped at the end of Part 11 |
