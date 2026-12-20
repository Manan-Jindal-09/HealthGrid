# Security review (Stage 8, updated in Stage 9)

Scope: the HealthGrid modular monolith as of branch `feat/part-8-production-readiness`. This is
an **internal code and configuration review backed by automated tests**. It is **not** an
external penetration test and not a compliance audit (no HIPAA, DPDP Act or ISO 27001 claim).
Each control below names where it lives and which tests exercise it.

## 1. Threat model (short)

| Asset | Threat | Main controls |
|---|---|---|
| Patient profiles, emergency requests (medical text, phone, location) | Another user reads them by changing ids (IDOR) | Ownership filters in services. Foreign ids answer **404**, not 403. |
| Hospital resources and verification state | A hospital edits another hospital or approves itself | `require_own_hospital`, verification state machine for staff only |
| Accounts | Credential stuffing, token theft, session fixation | Argon2id, rate limits, short JWT, rotated refresh cookie with reuse detection |
| Ambulance GPS | Tracking outside a trip, location leaks | GPS only for the assigned operator on an active, consented trip; events only on `assignment:{id}` |
| Real-time channel | Eavesdropping on other tenants | One-time WS ticket, channel grammar, per-channel authorization (default deny) |
| Platform | Misconfigured production deploy | Startup validators, compose `:?required`, internal data network |

## 2. Authentication and sessions

- **Passwords:** Argon2id with argon2-cffi defaults (RFC 9106: 64 MiB, 3 passes, 4 lanes).
  Strength rules apply on the server (`validate_password_strength`) and are mirrored in the UI.
  Passwords are never logged or returned.
- **Access token:** 15-minute HS256 JWT with `sub`, `role`, `jti`, session id and
  `token_version`. It lives in memory only in the SPA, never in `localStorage`.
- **Refresh token:** HttpOnly cookie, `SameSite=Strict`, `Path=/api/auth`, and `Secure`
  outside dev/test (startup refuses otherwise). Rotated on every use. Reuse of a rotated token
  revokes the whole session family (Redis). Logout revokes the session.
- **CSRF:** cookie-authenticated endpoints (login, refresh, logout) require
  `X-Requested-With`, which a cross-site form cannot send. Everything else uses the Bearer
  header.
- **Mass revocation:** password change, password reset and suspension call
  `revoke_all_for_user` and bump `users.token_version`.
- **One-time tokens** (reset, invitation) are stored only as SHA-256 hashes. The dev shortcut
  that returns the reset token is refused in staging and production.
- **Rate limits** (Redis, per IP and/or per account):
  - login 30/5 min per IP and 10/15 min per email
  - register 10/h per IP
  - refresh 60/min per IP
  - reset request 10/h per IP and 3/h per email
  - reset confirm 20/h per IP
  - change password 5/15 min per user
  - invitation check 30/h per IP
  - hospital registration (per IP)
  - emergency creation 10/h per patient
  - matching runs per 10 min per user (`MATCHING_RUNS_PER_10_MINUTES`)
  - WS tickets per user
  - GPS fixes per minute per operator

  Disabling rate limiting is refused outside dev/test.

  Tests: `test_auth_*`, `test_rate_limit.py`, `test_security.py`, `test_config.py`.

## 3. Authorization

- Every scoped endpoint has **both** a permission check (`require_permission`, matrix in
  `app/core/permissions.py`) and an ownership check (own hospital, own patient profile,
  trip participant).
- Public self-registration creates only patients. `role` other than `patient` gives 422
  (`test_journeys.py::test_journey_cross_tenant_access_is_denied`). There is no endpoint that
  sets one's own role, hospital, active flag or verification status.
- Privileged accounts (verification staff, operator invitations, suspension) exist only via
  `app/cli.py`. There is no admin UI to attack.
- Frontend `RoleGuard` is UX only. Every rule is enforced in the API.
- Tests: `test_rbac.py`, `test_hospital_security.py`, `test_emergency_requests.py`,
  `test_ambulances.py`, and the cross-tenant journey test (404 for foreign patient, request,
  resource; 403 for non-staff verification; 401 anonymous; WS subscription rejected).

## 4. Data protection and privacy

- **Medical text** (request description, symptoms) reaches a hospital only through the consent
  snapshot of an assigned request. It is never in events, matching history or logs (ids only).
- **Patient location:** browser location only on user action, rounded to 3 decimals
  (~110 m) for searches, and not stored unless the patient saves it.
- **Ambulance location:**
  - Patients see a rounded position with no trail.
  - The history table is thinned.
  - `purge-locations` deletes old fixes (schedule it, see DEPLOYMENT.md §8).
  - Fixes older than `GPS_STALE_AFTER_SECONDS` are never shown as live.
- **Public hospital data** excludes change reasons, verification notes and anything about
  patients. Tested in `test_journeys.py`.
- **Synthetic data:** all seeded records are synthetic and carry `is_simulated`. The seed
  scripts refuse staging and production.

## 5. Transport and HTTP hardening (Stage 8)

- **nginx (`frontend/nginx`):**
  - `server_tokens off`, `client_max_body_size 1m`
  - CSP: `default-src 'self'`, `script-src 'self'`, `frame-ancestors 'none'`, images limited
    to self, data and the tile hosts, `connect-src 'self'`
  - `X-Content-Type-Options`, `X-Frame-Options DENY`, Referrer-Policy,
    `Permissions-Policy: geolocation=(self)`
  - access log without query strings
- **API:**
  - `RequestContextMiddleware` enforces the body limit (`MAX_REQUEST_BODY_BYTES`, default
    1 MiB, Content-Length and streamed bodies, 413), `X-Request-ID`, `nosniff`, and an access
    log without query strings.
  - Unexpected errors return `internal_error` with the request id only.
  - Swagger and OpenAPI are off in production unless `API_DOCS_ENABLED=true`.
  - uvicorn runs with `--no-server-header` and `--proxy-headers`.
- **CORS:** explicit origin list. Startup refuses an empty list, `DEBUG`, or non-HTTPS origins
  in staging and production (plain HTTP only for localhost).
- **WebSocket:** Origin checked against the same list. Auth only with a one-time, short-lived
  ticket from `POST /api/realtime/ticket`. Tickets are redacted from uvicorn logs
  (`RedactTicketFilter`).
- **HTTPS and HSTS** are the job of the TLS terminator in front of the stack. See
  DEPLOYMENT.md §6.
- Tests: `test_operations.py`, `test_config.py`, `test_realtime*.py`.

## 6. Infrastructure

- Containers run as non-root (verified in Part 11 from `/proc/1/status` in each container:
  every process non-root, effective capabilities `0`):
  - backend: user `healthgrid` (uid 1000), read-only root filesystem, tmpfs `/tmp`
  - web: `nginx-unprivileged` (uid 101), port 8080
  - redis: the image's `redis` user (uid 999). **Before Part 11 it ran as root** because the
    `sh -c` command skips the entrypoint's step-down (B-55, fixed)
  - db: the entrypoint starts as root only to fix the data directory, then runs as `postgres`
    (uid 999)
- `no-new-privileges` and `cap_drop: ALL` on backend, migrate, web and redis. The db keeps
  only `CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID` for its entrypoint. (Before Part 11 this
  line claimed "all services", which was not true for db, redis and web: B-56.)
- PostgreSQL and Redis publish **no** ports. They sit on an `internal: true` network.
- Redis requires a password (`REDIS_PASSWORD`, `--requirepass`). AOF persistence.
- Secrets come only from `.env.production` (git-ignored). Compose fails fast when one is empty.
  No secret is a `VITE_*` variable, so none reaches the browser bundle.
- Migrations run once in a separate `migrate` container, not in every API process.

## 7. Dependencies and supply chain

- Backend dependencies are pinned in `backend/requirements.txt`. Frontend dependencies are
  locked by `package-lock.json` (`npm ci` in CI and Docker).
- **Not done:** automated vulnerability scanning (`pip-audit`, `npm audit` in CI, Dependabot)
  and image scanning (Trivy). Recommended before a real deployment.
- Base images are pinned to minor versions (`python:3.12-slim`, `node:24-alpine`,
  `nginxinc/nginx-unprivileged:1.27-alpine`, `postgis/postgis:16-3.5`, `redis:7-alpine`).
  Pin digests for reproducible releases.

## 8. Known limitations and residual risks

| # | Risk | Severity | Mitigation / next step |
|---|---|---|---|
| R-1 | No external pen test or DAST | Medium | Run OWASP ZAP baseline against a staging stack; commission a test before real patients |
| R-2 | No dependency or image scanning in CI | Medium | Add `pip-audit`, `npm audit --omit=dev`, Trivy |
| R-3 | ~~No generic `audit_logs` table~~ Implemented in Stage 9 (§9). Remaining: append-only is enforced by a trigger, which is not tamper-proof against a database owner; no retention period decided | Low | External write-once copy or hash chaining if required; owner decides retention |
| R-4 | No MFA for hospital admins or verification staff | Medium | TOTP for privileged roles |
| R-5 | No email delivery: reset and invitation tokens go out of band via CLI | Low | Integrate a mail provider |
| R-6 | Rate limits are per IP behind a proxy; correct only if the proxy sets `X-Forwarded-For` and is the only path in (`--forwarded-allow-ips=*` trusts the `web` container) | Medium | Keep `web` the only exposed service. Restrict `forwarded-allow-ips` to the proxy network if the topology changes. |
| R-7 | CSP `style-src 'unsafe-inline'` (Leaflet sets inline styles) | Low | Acceptable. No inline scripts are allowed. |
| R-8 | JWT signing uses one symmetric key; rotation signs everyone out | Low | Key ids plus overlap if needed |
| R-9 | Location history retention depends on a scheduled `purge-locations` | Low | Schedule it (cron or Task Scheduler) |
| R-10 | No encryption at rest beyond the host or disk | Medium | Encrypted volumes and encrypted off-site backups |
| R-11 | Health and medical data needs legal review (consent, retention, jurisdiction) before real use | High (before go-live) | Legal and privacy review; current data is synthetic |
| R-12 | Public `GET /api/health` shows PostgreSQL, PostGIS and Redis versions (used by the landing-page status card) | Low | Hide version details in production or restrict the endpoint at the proxy; probes use `/api/health/live` and `/ready`, which show none |
| R-13 | The proposed hospital alone approves a destination change; there is no second reviewer | Low | Matches the hospital-acceptance model; the dispatcher can veto pending requests |
| R-14 | Hospital admins see audit events of patients and crews on their trips/requests (role labels only, no names or contact details) | Low | Intended for accountability; review with the privacy assessment (R-11) |

## 9. Stage 9 review (destination changes, audit log, matching)

Same method as above: code review plus automated tests. **No penetration test was performed.**

### Destination changes

| Control | Where | Tests |
|---|---|---|
| Only trip participants can request or read (others 404); verification staff cannot request | `destinations._ensure_requester`, `assignments._find` | `test_unrelated_users_cannot_request_or_read` |
| Only the proposed hospital approves; dispatcher may only veto; requester only withdraws | `destinations.approve/reject/cancel`, `_can_*` flags | `test_dispatcher_may_veto_but_not_approve`, `test_only_requester_cancels` |
| Proposed hospital must be approved and active at request **and** at approval | `_receivable_hospital` | `test_invalid_and_unapproved_hospitals_are_refused`, `test_proposed_hospital_unapproved_before_review` |
| No change after arrival, completion, cancellation | `DESTINATION_CHANGE_STATUSES` | `test_no_change_once_at_hospital_or_completed`, `test_no_change_on_cancelled_trip` |
| Concurrency: row locks (trip, then request), one pending request per trip (partial unique index), stale requests superseded | `destinations.approve`, migration 0007 | `test_concurrent_approvals_change_destination_once`, `test_duplicate_pending_request_is_refused`, `test_trip_closing_supersedes_pending_change` |
| Receiving hospital: no patient contact, only arrival/complete actions, cannot cancel | `assignments.is_receiving_only`, `_detail`, `act` | `test_receiving_hospital_sees_trip_without_patient_contact` |
| Proposed hospital sees a trip brief without patient identity, contact, coordinates or medical text | `DestinationTripBrief` | `test_patient_requests_and_proposed_hospital_approves` |
| Events carry ids, statuses and hospital names only (no reason, coordinates, phone); `assignment:` channel allowed for dispatcher and current destination only | `realtime/events.py`, `realtime/authorization.py` | `test_events_reach_participants_without_private_data`, `test_unrelated_hospital_cannot_subscribe_to_trip` |
| GPS rules unchanged: still only the assigned operator during tracking statuses | `tracking.py` | Stage 7 suite (unchanged, passing) |
| No invented ETA when OSRM fails; destination stays approved | `tracking.route_for` | `test_osrm_failure_keeps_approved_destination` |

### Audit log

| Control | Where | Tests |
|---|---|---|
| No passwords, tokens, contact details, coordinates, free text or medical data in metadata (guard raises) | `audit.sanitize_metadata` | `test_sensitive_metadata_is_refused` (7 cases), `test_login_success_and_failure_are_recorded_safely`, `test_business_actions_are_recorded_with_hospital_scope` |
| Failed logins: e-mail only as a SHA-256 fingerprint; no password; separate transaction | `auth.service._audit_failed_login` | `test_login_success_and_failure_are_recorded_safely` |
| Success events only with a committed change | `audit.record` in the caller's session | `test_failed_business_transaction_writes_no_success_event`, `test_record_rolls_back_with_its_transaction` |
| Role-scoped reads; patients/operators 403; `auth.*` events, IPs and user agents never served by the API | `audit.service._scope`, router | `test_hospital_admin_sees_only_own_hospital`, `test_verification_staff_sees_verification_events_only`, `test_other_roles_cannot_read` |
| Page size ≤ 100 | `core/pagination.py` | `test_filters_and_pagination` |
| Append-only: no API to modify (405); trigger blocks UPDATE/DELETE | migration 0007 trigger | `test_no_update_or_delete_through_the_api`, `test_database_trigger_blocks_update_and_delete` |
| History survives account deletion (no FK) | `audit_logs.actor_user_id` | `test_deleting_an_account_keeps_its_audit_history` |

Not claimed: tamper-proof storage (a database owner can disable the trigger or truncate).

### Matching

- Still non-diagnostic: categories and resource requirements only; explanations never use
  the description or symptoms (unchanged Stage 6 tests).
- Weights validated (sum 100) so a misconfiguration cannot silently distort scores
  (`test_matching_weights_must_add_up_to_100`).
- Missing data can no longer raise a score (M-2, `test_missing_distance_never_beats_a_known_one`).
- Stored runs and the audit event contain the config version and counts, no patient
  coordinates, phone or medical text (`test_end_to_end_ranking_with_real_distances`).
