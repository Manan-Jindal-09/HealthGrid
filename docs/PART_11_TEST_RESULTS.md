# Part 11 — Test results

All numbers are from runs in this part (2026-12-20, Windows 11 host, Docker Desktop). Nothing
here is copied from earlier parts unless marked. Synthetic data only.

## 1. Environments used

| Name | What | Data |
|---|---|---|
| **Dev** | the user's servers: uvicorn :8000 (`--reload`), Vite :5173, `healthgrid_db` | the user's dev data: **read-only** checks only (health, migration state, integrity queries) |
| **Isolated** | uvicorn :8001 + Vite :5174 (proxy → 8001), throwaway DB `hg_e2e`, Redis prefix `hge2e` | `database/seed_demo.py` synthetic demo set |
| **Prod-test** | `docker-compose.prod.yml`, project `healthgrid-prodtest`, nginx on `127.0.0.1:8088`, its own db/redis volumes | bootstrapped with `scripts/e2e_prod_bootstrap.py` (API + CLI, synthetic) |
| **Test DB** | `healthgrid_test_db`, Redis DB 1, prefix `hgtest` (pytest) | created per test |

## 2. Summary

| Test category | Total | Passed | Failed | Skipped | Notes |
|---|---:|---:|---:|---:|---|
| Backend (pytest, baseline before fixes) | 565 | 565 | 0 | 0 | 55 min 39 s (IO-bound host, see bug register) |
| Backend (pytest, final after fixes) | 568 | 568 | 0 | 0 | 14 min 49 s; 565 + 3 new tests |
| Backend affected suites after fixes | 175 | 175 | 0 | 0 | 174 + the corrected wildcard test (its first version asserted the wrong thing; fixed, rerun) |
| Frontend (vitest) | 178 | 178 | 0 | 0 | 22 files, `--maxWorkers=4`, 81.6 s. A first run under full CPU load hit worker start-up timeouts (11 files not started; 87/87 that ran passed) |
| Frontend lint / typecheck / build | 3 | 3 | 0 | 0 | oxlint clean, `tsc -b` clean, `vite build` ok |
| Backend lint / format | 2 | 2 | 0 | 0 | ruff check + format --check |
| Integration journeys (pytest `test_journeys.py`, also counted in Backend) | 8 | 8 | 0 | 0 | |
| Live E2E, isolated stack via Vite (`scripts/e2e_live_smoke.py`) | 79 | 79 | 0 | 0 | after fixing two checks in my own script (see bug register) |
| Live E2E, prod-test via nginx | 80 | 80 | 0 | 0 | run 3× (after B-51 image, after B-55/B-56 hardening): 80/80 each |
| Browser sweep (in-app browser, isolated stack) | 4 roles | all pages | 0 | — | see §5 |
| Security checks (manual/scripted, §6) | 20 | 20 | 0 | 0 | after fixes B-51, B-55, B-56 |
| Production smoke (§7) | 11 | 11 | 0 | 0 | |
| Backup/restore (§8) | 7 | 7 | 0 | 0 | steps of §8, PowerShell and sh |

Overlap: the 8 journey tests are part of the backend total; the live E2E checks and the
browser sweep are separate runs against running servers and are not in the pytest numbers.

## 3. Final backend regression

568 passed, 0 failed, 0 skipped in 14 min 49 s (see `PART_11_REGRESSION_REPORT.md` §1).

## 4. Live end-to-end checks (`scripts/e2e_live_smoke.py`)

One run drives all four roles over real HTTP and WebSocket:

- health live/ready; anonymous `/api/auth/me` 401; wrong password 401; login without the CSRF
  header 403; refresh cookie `HttpOnly`;
- role denials: patient → verification queue / hospital queue / audit log 403; crew → hospital
  endpoints / audit log 403; admin → verification 403; staff → verification 200;
- patient profile update; discovery near Pune (OSM attribution present, verified partners and
  unregistered hospitals both listed, unregistered ones carry no resources); invalid radius 422;
- emergency request (`submitted`, not accepted), another hospital cannot see it (404);
  matching (ranked, algorithm version, no medical text); select hospital →
  `pending_hospital_review`; outsider hospital read/accept 404; crew cannot read the request;
- WebSocket: foreign Origin refused; ticket single use; patient receives
  `emergency_request.accepted` after the hospital accepts; events carry no medical text or phone;
- request history; ambulance dispatch; GPS refused before acceptance (409); other hospital
  cannot read the trip (404); accept/start; GPS accepted; invalid latitude 422; patient cannot
  post GPS; patient view without crew phone and without trail; route answers without
  traffic-aware ETA;
- destination change: crew proposes; second pending refused 409; dispatching hospital cannot
  approve; proposed hospital approves; receiving hospital sees trip, `patient_contact` null,
  destination updated; trip completes; GPS refused after completion (409); hospital completes
  the request;
- resource update 200; stale version 409; occupied > total 422; outsider update 404;
- audit: admin reads own log (no IPs, no `auth.*`, only own hospital), staff reads log;
- logout 200; access token refused afterwards (401); refresh refused (401).

## 5. Browser sweep (in-app browser, isolated stack)

Signed in through the real login form per role; each page checked for an error block,
blank content and horizontal overflow, at 1024 px (desktop), 768 px (tablet) and 375 px
(mobile):

| Role | Pages | Result |
|---|---|---|
| Patient | dashboard, profile, find hospitals, nearby hospitals (manual location → 117 entries on mobile, map tiles loaded), new request, my requests, account | no errors, no overflow |
| Hospital admin | dashboard, profile, requests, request detail, ambulances, trips, destination requests, activity, departments, specialists, resources, resource history | no errors, no overflow (mobile and desktop) |
| Verification staff | verification queue, activity, possible duplicates, account | no errors (tablet) |
| Operator | dashboard, assignments, assignment detail, profile | no errors (tablet) |
| Cross-role | patient → hospital page, admin → patient/verification, staff → hospital, operator → patient | all redirected to `/forbidden` |

Console: only the expected 401 from the session probe on the sign-in page.
Not covered by the browser sweep: driving real device geolocation, and clicking through every
form submission (form behaviour is covered by the 178 component tests and by the API E2E).

## 6. Security checks

| Check | Result |
|---|---|
| Passwords hashed with Argon2id (argon2-cffi defaults, RFC 9106) | code + suite |
| Refresh cookie `HttpOnly`; CSRF header required on cookie endpoints | live 403 without header |
| Refresh rotation and reuse detection | backend suite (`test_auth_sessions.py`) |
| Logout ends the session (cookie **or** bearer) | fixed B-51, live 401 after logout via nginx |
| Login / registration rate limits | live 429 on prod-test |
| IDOR: request, trip, resource, destination change ids of another tenant | 404 live |
| Patients only reach their own requests; crew cannot read requests | live |
| Audit log: patients/crews 403; admins own hospital only; no IPs / auth events | live |
| SQL injection probes on search (`' OR 1=1--`, `%' OR '1'='1`) | 0 rows, bound parameters |
| LIKE wildcards in search text | fixed B-53 |
| XSS-shaped search input | treated as text (0 rows); React escapes output |
| CORS preflight from a foreign origin | no `Access-Control-Allow-Origin` |
| WebSocket foreign Origin / reused ticket | refused |
| Request body limit | 2 MB body → 413 at nginx |
| API docs in production (`/docs`, `/redoc`, `/openapi.json`, `/api/...`) | 404 |
| Security headers (CSP, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy) | present; `Server: nginx` without version |
| Unknown route / malformed JSON | standard error JSON, no stack trace |
| Containers non-root, zero effective capabilities | fixed B-55/B-56; verified in `/proc/1/status` |
| DB and Redis not published; data network internal | `docker port` empty; `internal=true` |
| Sensitive data in logs | backend logs checked in Part 10 (no coordinates); WebSocket payloads checked live |

This is not a penetration test. HSTS is not sent because the prod-test stack has no TLS
(terminating TLS is a deployment step, DEPLOYMENT.md §6).

## 7. Production smoke (prod-test stack)

Images rebuilt from this branch; `migrate` exited 0 at revision 0008; db, redis, backend, web
healthy; nginx serves the SPA and proxies `/api` and `/api/ws`; request id returned in
`X-Request-ID` and found in both nginx and backend logs; API docs 404; 413 body limit;
uvicorn command carries `--timeout-worker-healthcheck=30`; only `web` publishes a port
(`127.0.0.1:8088`); all containers non-root with CapEff 0; Redis AOF rewrite ok as uid 999;
live E2E 80/80 through nginx.

## 8. Backup and restore (prod-test stack, throwaway target databases)

| Step | PowerShell (`backup-db.ps1` / `restore-db.ps1`) | sh (`backup-db.sh` / `restore-db.sh`) |
|---|---|---|
| Backup written, non-empty, SHA-256 file | 191 482 bytes + `.sha256` | written + checksum |
| Restore into a NEW database | `hg_p11_restore` | `hg_p11_restore_sh` |
| Alembic revision in the copy | 0008 | 0008 |
| PostGIS / tables / triggers | 3.5.2 / 24 / 8 (same as source) | — |
| Row counts (users, hospitals, requests, discovered, audit) | 10, 3, 2, 454, 82 (same as source) | — |
| Application engine connects to the copy | yes (one-off backend container) | — |
| Refuses an existing database | — | yes |

The throwaway copies were dropped afterwards (see regression report).

## 9. Performance (load test, `scripts/load_test.py`)

| Run | Users | Duration | Requests | Req/s | p50 | p95 | p99 | Errors (5xx/timeouts) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Prod-test via nginx, 2 workers, rate limits **on** | 20 (11 signed in; 9 logins got 429) | 60.2 s | 3 568 | 59.3 | 143 ms | 377 ms | 635 ms | 0 |
| Isolated, 2 workers, rate limits **off** (dev-only setting) | 20 | 60.8 s | 2 261 | 37.2 | 387 ms | 1 245 ms | 1 650 ms | 0 |

Per endpoint (isolated run, p50 / p95): discovery nearby 801 / 1 564 ms (slowest: returns 100+
hospitals with partner merging); emergency list 394 / 894; hospital list 277 / 689; matching
749 / 1 470; resource update 477 / 1 263; login 1 435 / 1 736 (Argon2id by design).
Expected 4xx in the mix: 409 `too_many_active_requests` (cap of 3 open requests per patient,
all threads shared one patient), 409 resource version conflicts (concurrent admins, optimistic
locking working), 422 occupied above the allowed capacity (random test values).

Conditions: a single Windows laptop running the load generator, Docker Desktop, PostgreSQL,
Redis and the API at once; the first run's throughput is higher because most patient calls
were cheap 429s. These are **not** production capacity figures.

## 10. Matching scenarios from the brief → existing tests

| Brief scenario | Test(s) |
|---|---|
| Nearby verified hospital with available resources | `test_required_resource_available_is_eligible`, `test_near_confirmed_hospital_ranks_first_under_every_weight_set` |
| Nearby hospital with unknown resources | `test_missing_and_unavailable_resources_exclude`, `test_unknown_availability_warning` |
| Farther hospital with available resources | `test_distance_score_decay`, `test_end_to_end_ranking_with_real_distances` |
| Missing mandatory department | `test_department_and_specialist_requirements` |
| Stale resources | `test_exclude_policy_drops_stale_data`, `test_weak_data_is_provisional_never_confirmed` |
| Unverified externally discovered hospital | `test_discovery.py` (`nearby_not_on_healthgrid`, never scored) |
| Unknown distance | `test_missing_distance_never_beats_a_known_one`, `test_missing_location_renormalises_and_warns` |
| Disputed resource data | `test_weak_data_is_provisional_never_confirmed` (disputed case) |
| Weights add up to 100 | `test_config.py` ("add up to 100") |
| Hard filters beat high scores | `test_mandatory_filter_beats_a_perfect_score`, `test_hard_filters_do_not_depend_on_weights` |
| Deterministic ties, version stored | `test_ranking_and_stable_tie_breaks`, `test_config_version_tracks_weights` |

The algorithm is not clinically validated (`test_report_states_it_is_not_clinical_validation`).

## 11. External integrations

| Integration | Status |
|---|---|
| OpenStreetMap / Overpass | **Live tested** (the user's own search on 2026-12-20 stored 281 records in the dev DB; Part 10 live run stored 454 for Pune) and **mock tested** (stub server: node/way/relation parsing, timeout, 429/5xx retry, unavailable, cache) |
| OSM map tiles | Live: tiles loaded in the in-app browser on the nearby page |
| OSRM routing / ETA | **Unavailable** (no instance configured); fallback verified (straight line, no ETA, `traffic_aware` false); OSRM client mock tested in the suite |
| GitHub Actions CI | **Not verifiable** (not pushed) |
| Email | **Not implemented** (documented) |
