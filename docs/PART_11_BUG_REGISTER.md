# Part 11 — Bug register

Branch `feat/part-11-system-audit` (from Part 10 tip `fef6cc7`). Every entry was reproduced
before it was fixed; "Test" names the regression test or check that now covers it. Bug ids
continue the project log in `docs/PROGRESS.md` (B-1 … B-50 are earlier stages).

Severity scale (Part 11 brief): **P0** critical (data loss, auth bypass, patient data exposure,
broken emergency/ambulance workflow, corruption) · **P1** high (major feature broken, wrong
availability/eligibility/assignment, broken migrations) · **P2** medium (UI errors, caching,
missing validation, non-critical API failures) · **P3** low (cosmetic, docs, test quality).

**No P0 or P1 defect was found.** The audit found no authentication bypass, no cross-tenant
or cross-patient access, no broken workflow and no migration defect (see
`PART_11_TEST_RESULTS.md`).

| Bug | Sev. | Description | Root cause | Fix | Test |
|---|---|---|---|---|---|
| B-51 | P2 | Signing out did not end the session when the browser did not send the refresh cookie: the access token kept working until it expired (≤ 15 min). Reproduced on the production stack served over plain HTTP, where the `Secure` refresh cookie is never sent. | `POST /api/auth/logout` identified the session only from the refresh cookie and ignored the bearer token, although the token's `sid` names the same session. | Logout revokes the session named by the refresh cookie **and** by a valid bearer token (`auth/service.logout`, router passes the optional bearer credentials). Other sessions of the user are untouched; invalid tokens are ignored (idempotent). | `test_logout_without_cookie_revokes_the_bearer_tokens_session`, `test_logout_with_an_invalid_bearer_token_is_harmless`; live E2E "access after logout refused" through nginx |
| B-52 | P2 | A hospital registration through the production stack answered **502** after 10.5 s; nginx logged "upstream prematurely closed connection" and uvicorn "Child process died". Retrying succeeded. | uvicorn's multi-worker supervisor kills a worker that misses one health ping (`--timeout-worker-healthcheck`, default 5 s) and drops its in-flight requests. On a CPU-starved host (here: the 55-minute test suite running alongside) an Argon2id hash plus request handling delayed the ping reply past 5 s. | `docker-compose.prod.yml` passes `--timeout-worker-healthcheck=${BACKEND_WORKER_HEALTHCHECK_TIMEOUT:-30}`; documented in `.env.production.example` and `DEPLOYMENT.md`. | Prod stack recreated with the flag; live E2E + load test through nginx without 502 (see test results). Not deterministically reproducible on demand: it depends on host load. |
| B-53 | P3 | `%` and `_` typed into search boxes acted as SQL LIKE wildcards: `GET /api/hospitals?q=%` listed every hospital, `city=P%` matched any city starting with P. Not SQL injection (values were always bound parameters) and only over data the caller may already list. | Search patterns were built as `f"%{q}%"` without escaping LIKE metacharacters (8 call sites in 7 modules; one site stripped them instead). | New `app/core/search.py` (`escape_like`, `contains`, `exact`, `LIKE_ESCAPE`); every `ilike` on user text uses it with `escape=`. | `test_search_text_wildcards_match_literally` |
| B-54 | P3 | Journey test 1 filtered the hospital list with `?search=Journey`, a parameter the API does not have (it is `q`), so the assertion passed without exercising the filter. | Wrong parameter name in the test; FastAPI ignores unknown query parameters. | Test uses `q`. A cross-check of every frontend query parameter against the OpenAPI schema found no such mismatch in the application. | `test_journey_patient_emergency_request` |
| B-55 | P2 | Redis in the production stack ran as **root** with Docker's default capability set (`CapEff a80425fb`), on the internal data network. | The compose `command: ["sh", "-c", "exec redis-server …"]` (used to keep the password out of `docker inspect`) bypasses the image entrypoint's privilege drop, which only triggers when the first argument is `redis-server`; the hardening anchor was not applied to the service. | `user: "999:1000"` and the `*hardening` anchor (`no-new-privileges`, `cap_drop: ALL`) on redis; one-time volume `chown` documented in `DEPLOYMENT.md` §9. | Prod stack: redis uid 999, CapEff 0; AOF rewrite `ok`; live E2E 80/80 afterwards |
| B-56 | P3 | `SECURITY_REVIEW.md` said "All services: `no-new-privileges`, `cap_drop: ALL`", but db, redis and web had no `cap_drop` (web had only `no-new-privileges`). | Documentation ahead of configuration. | web gets the `*hardening` anchor (CapEff 0, nginx-unprivileged needs none); db gets `no-new-privileges` + `cap_drop: ALL` + the five capabilities its entrypoint needs; review text corrected. | `/proc/1/status` in all four containers; stack healthy; live E2E 80/80 |

## Investigated, not defects

| Observation | Finding |
|---|---|
| Live E2E flagged the patient's phone digits in a receiving hospital's trip view | The match was the **crew's** synthetic phone (`operator.phone`), which hospitals may see. `patient_contact` is `null` for receiving-only hospitals, as required. The check was tightened to the field itself. |
| Second WebSocket connection with the same ticket "opened" | The server accepts the TCP/WebSocket handshake, sends `connection.error` and closes with 4401: the ticket is single use. The check now reads the first event. |
| WebSocket through nginx hung in the E2E script | The script sent `Origin: http://127.0.0.1:8088`; production only allows the configured `FRONTEND_URL` (`http://localhost:8088`) and refuses the handshake — correct behaviour. A foreign-origin refusal check was added. |
| Registration answered 429 during repeated prod bootstrap runs | Registration rate limit per IP (correct). Keys were cleared only on the throwaway prod-test Redis. |
| Full backend suite took 55 min (16 min in Part 10) | Each test truncates ~40 tables; on this host every `TRUNCATE` waited on `DataFileImmediateSync` (fsync of new relation files) while Docker Desktop's disk was busy. Test infrastructure only; no product impact. Recorded as a recommendation. |
| Frontend test run reported "Failed to start threads worker" for 11 files | Worker start-up timeouts while the backend suite saturated the CPU; the 87 tests that ran passed. Rerun when the host was idle: see test results. |
