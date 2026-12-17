# HealthGrid API Documentation

Interactive docs (generated from code) when the backend is running:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json

## Conventions

- Base path: `/api` (API version 1, announced in the `X-API-Version: 1` response header).
- JSON request and response bodies. Registration and profile-update requests reject
  unknown fields (`extra = forbid`), so a client cannot slip in `role`, `hospital_id` or
  `is_active`.
- **Authentication:** `Authorization: Bearer <access token>` (15 minutes). The refresh
  token travels only in the `hg_refresh` HttpOnly cookie (`Path=/api/auth`).
- **Anti-CSRF:** `POST /api/auth/login`, `/refresh` and `/logout` require the header
  `X-Requested-With: XMLHttpRequest`. If an `Origin` header is sent it must be an allowed
  frontend origin (`BACKEND_CORS_ORIGINS`, `FRONTEND_URL`) or the API's own origin.
- **Rate limits** answer `429 too_many_requests` with a `Retry-After` header and
  `details.retry_after_seconds`.
- Errors always use this envelope (validation messages never echo the submitted value):

```json
{ "error": { "code": "validation_error", "message": "Request validation failed.", "details": [ { "field": "body.email", "message": "..." } ] } }
```

| HTTP | Generic `code` | When |
|---|---|---|
| 400 | `bad_request` | Business rule violated (specific codes below) |
| 401 | `unauthorized` | Missing/invalid/expired credentials (specific codes below) |
| 403 | `permission_denied` | Authenticated but not allowed (specific codes below) |
| 404 | `not_found` | Unknown route or entity |
| 409 | `conflict` | Duplicate or concurrent change |
| 422 | `validation_error` | Request body/query invalid |
| 429 | `too_many_requests` | Rate limit hit |
| 500 | `internal_error` | Unexpected server error (details logged, never returned) |
| 503 | `service_unavailable` / `session_store_unavailable` | A dependency (Redis) is down; `/api/health` returns 503 with its normal body |

### Authentication error codes

| HTTP | `code` | Meaning |
|---|---|---|
| 401 | `not_authenticated` | No bearer token sent |
| 401 | `token_expired` | Access token expired: call `/api/auth/refresh` and retry once |
| 401 | `invalid_token` | Bad signature/claims, or the account changed (password, role, deletion) |
| 401 | `session_revoked` | The session was signed out, revoked or replaced |
| 401 | `invalid_credentials` | Wrong email or password (same answer for unknown emails) |
| 401 | `refresh_token_missing` / `refresh_token_expired` / `refresh_token_invalid` / `session_invalid` | Refresh not possible; sign in again |
| 401 | `refresh_token_reused` | An old refresh token was replayed; the whole session family is revoked |
| 403 | `account_inactive` | Deactivated account (login says so only after a correct password) |
| 403 | `role_not_allowed` / `permission_denied` / `not_hospital_owner` | RBAC or ownership check failed |
| 403 | `csrf_check_failed` | Missing `X-Requested-With` header or foreign `Origin` |
| 409 | `refresh_conflict` | The refresh token was rotated seconds ago (another tab). Retry once; the browser already holds the new cookie |
| 409 | `email_already_registered` | Registration with an existing email |
| 409 | `registration_number_taken` / `resource_version_conflict` / `invalid_status_transition` / `hospital_under_review` / `identity_fields_locked` / `department_name_taken` / `department_has_active_specialists` / `resource_already_exists` / `resource_inactive` / `hospital_not_approved` | Stage 3 state and duplicate rules |
| 403 | `hospital_rejected` / `hospital_inactive` | The hospital can no longer change data |
| 400 | `invalid_department` | Specialist department missing, inactive or of another hospital |
| 400 | `invalid_invitation` / `invalid_reset_token` / `invalid_current_password` | One-time token unusable, or wrong current password |

## Implemented endpoints

### Stage 1

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/` | public | Welcome message `{ "message": "Welcome to HealthGrid API", "status": "running" }` |
| GET | `/api/health` | public | PostgreSQL/PostGIS and Redis connectivity; 200 `healthy` or 503 `degraded` |

Health example:

```json
{
  "status": "healthy",
  "service": "HealthGrid API",
  "version": "0.1.0",
  "environment": "development",
  "timestamp": "2026-12-16T23:09:08.490627Z",
  "dependencies": {
    "database": { "status": "up", "latency_ms": 3.33, "details": { "postgres_version": "16.9", "postgis_version": "3.5.2" }, "error": null },
    "redis":    { "status": "up", "latency_ms": 0.96, "details": { "redis_version": "7.4.12" }, "error": null }
  }
}
```

### Stage 2: authentication and user management

| Method | Path | Auth | Rate limit | Purpose |
|---|---|---|---|---|
| POST | `/api/auth/register` | public | 10/h per IP | Register a **patient** (only public role). 201 → user |
| POST | `/api/auth/invitations/verify` | public | 30/h per IP | Check an operator invitation without using it |
| POST | `/api/auth/register/ambulance-operator` | invitation token | 10/h per IP | Create an operator account from a single-use invitation. 201 → user |
| POST | `/api/auth/login` | public + CSRF header | 30/5 min per IP, 10/15 min per email | Sign in. Sets the refresh cookie |
| POST | `/api/auth/refresh` | refresh cookie + CSRF header | 60/min per IP | Rotate the cookie, get a new access token |
| POST | `/api/auth/logout` | refresh cookie + CSRF header | — | Revoke the session family, clear the cookie (idempotent) |
| GET | `/api/auth/me` | bearer | — | Current user plus permission list |
| POST | `/api/auth/change-password` | bearer | 5/15 min per user | Change password; signs out every session |
| POST | `/api/auth/password-reset/request` | public | 10/h per IP, 3/h per email | Request a reset (always 202, same message) |
| POST | `/api/auth/password-reset/confirm` | reset token | 20/h per IP | Set a new password; signs out every session |
| GET | `/api/users/me` | bearer | — | Own account profile |
| PATCH | `/api/users/me` | bearer | — | Update `full_name` and/or `phone` only |
| GET | `/api/patients/me` | bearer, role `patient` | — | Own patient profile |

`POST /api/auth/register/hospital` was deferred to Stage 3 and is documented below.

#### `POST /api/auth/register`

```json
{ "full_name": "Asha Verma", "email": "asha@example.com", "password": "Example-Passphrase-2026",
  "role": "patient", "accept_terms": true }
```

`role` is optional and may only be `"patient"`. Password policy: 12-128 characters, at
least one letter and one digit, not a common password. Response `201`:

```json
{ "id": "1c9e…", "email": "asha@example.com", "full_name": "Asha Verma", "phone": null,
  "role": "patient", "hospital_id": null, "is_active": true, "is_email_verified": false,
  "last_login_at": null, "created_at": "2026-12-17T00:10:00Z" }
```

#### `POST /api/auth/login`

Headers: `X-Requested-With: XMLHttpRequest`.

```json
{ "email": "asha@example.com", "password": "Example-Passphrase-2026", "remember_me": false }
```

Response `200` (also `Cache-Control: no-store` and `Set-Cookie: hg_refresh=…; HttpOnly;
Path=/api/auth; SameSite=strict`, plus `Secure` outside development; `Max-Age` only with
`remember_me`):

```json
{ "access_token": "eyJ…", "token_type": "bearer", "expires_in": 900, "user": { "…": "UserPublic" } }
```

#### `POST /api/auth/refresh`

No body. Headers: `X-Requested-With`. Cookie: `hg_refresh`. Response `200` is the same
shape as login, with a new cookie. On `401` the cookie is cleared; on `409
refresh_conflict` it is kept (retry once).

#### `GET /api/auth/me`

```json
{ "id": "…", "email": "asha@example.com", "full_name": "Asha Verma", "phone": null,
  "role": "patient", "hospital_id": null, "is_active": true, "is_email_verified": false,
  "last_login_at": "…", "created_at": "…",
  "permissions": ["ambulance:request", "emergency:create", "emergency:read_own", "hospital:search",
                  "password:change_own", "patient_profile:read_own", "profile:read_own",
                  "profile:update_own", "resource:read_public"] }
```

#### `PATCH /api/users/me`

```json
{ "full_name": "Asha V.", "phone": "+91 98765 43210" }
```

Only these two fields exist; `role`, `email`, `hospital_id`, `is_active` and verification
flags are rejected with `422`.

#### `POST /api/auth/change-password`

```json
{ "current_password": "…", "new_password": "…", "new_password_confirm": "…" }
```

`200` → every session (all devices) is revoked and the refresh cookie cleared; sign in again.

#### Password reset

`POST /api/auth/password-reset/request` with `{ "email": "…" }` always answers `202`:

```json
{ "message": "If an account exists for this email, password reset instructions have been issued.",
  "delivery": "development_response", "dev_reset_token": "…", "dev_reset_url": "http://localhost:5173/reset-password#token=…" }
```

`delivery` is `development_response` only when `PASSWORD_RESET_DEV_EXPOSE_TOKEN=true` in
development/test (refused by settings validation in staging/production). Otherwise it is
`not_configured` and no token is returned, because no email service exists yet. Tokens are
single use, expire after 15 minutes and become invalid if the password changes first.

`POST /api/auth/password-reset/confirm` with
`{ "token": "…", "new_password": "…", "new_password_confirm": "…" }` → `200`.

#### Operator invitations

Created by an operator of the platform with the CLI (no public endpoint):

```powershell
.\venv\Scripts\python.exe -m app.cli invite-operator --email crew@example.com
```

The printed link `http://localhost:5173/register/operator#invite=<token>` is single use and
valid for 72 hours. `POST /api/auth/invitations/verify` `{ "invitation_token": "…" }` returns
`{ "email": "…", "role": "ambulance_operator", "expires_in_seconds": 259190 }`;
`POST /api/auth/register/ambulance-operator` takes
`{ "invitation_token", "full_name", "phone", "password", "accept_terms" }`. The email and
role come from the invitation, never from the request.

### Stage 3: hospitals, verification, departments, specialists, resources

Hospital-scoped routes use `/hospitals/me/...` or a record id; the hospital is always taken
from the signed-in admin's account, never from the URL or body. Another hospital's
department, specialist or resource answers `404` (ids cannot be probed). Every
hospital-admin route needs the matching `*:manage_own` permission (only `hospital_admin`
holds it).

#### Onboarding

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/register/hospital` | public, 10/h per IP | New hospital (`pending`) + first `hospital_admin` in one transaction. 201 |

Body: `{ "hospital": {name, registration_number, hospital_type, ownership_type, description?,
email, phone, emergency_phone?, website?, address_line, city, state, postal_code, country?,
latitude, longitude, open_24_hours?, operating_hours?, emergency_services_available?},
"admin": {full_name, email, phone?, password, password_confirm}, "accept_terms": true,
"authorized_representative": true }`. Unknown fields (e.g. `role`, `verification_status`,
`hospital_id`) are 422. Errors: `409 registration_number_taken`,
`409 email_already_registered` (an existing account cannot become a hospital admin; use a
separate work email).

#### Hospital administrators (own hospital)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/hospitals/me` | Full profile incl. private fields, `identity_editable`, `profile_editable`, counts |
| PATCH | `/api/hospitals/me` | Partial update. 409 `hospital_under_review`, 409 `identity_fields_locked` (name/type/ownership after approval), 403 `hospital_rejected` |
| POST | `/api/hospitals/me/resubmit` | `changes_requested → pending` (optional `note`) |
| GET | `/api/hospitals/me/verification` | Status, next step, timeline (staff names hidden) |
| GET, POST | `/api/hospitals/me/departments` | List (`q`, `include_inactive`) / create (409 `department_name_taken`) |
| GET, PATCH, DELETE | `/api/departments/{id}` | Read / update or (de)activate / soft delete; 409 `department_has_active_specialists` |
| GET, POST | `/api/hospitals/me/specialists` | Paginated list (`department_id`, `availability_status`, `q`) / create (400 `invalid_department`) |
| GET, PATCH, DELETE | `/api/specialists/{id}` | Read / update (department, availability, activity...) / soft delete |
| GET, POST | `/api/hospitals/me/resources` | List (`category`, `verification_status`, `freshness`) / create |
| GET | `/api/hospitals/me/resources/summary` | Dashboard summary: per-category totals, freshness and verification counts, resources needing an update, 5 recent changes |
| GET | `/api/hospitals/me/resources/history` | Paginated history (`resource_id`, `change_type`, `from`, `to` as dates) |
| GET, PATCH | `/api/resources/{id}` | Read / edit name, description, unit, `is_active` (needs `version` + `change_reason`) |
| POST | `/api/resources/{id}/update-availability` | Quantities or facility status (needs `version` + `change_reason`) |
| POST | `/api/resources/{id}/request-verification` | `hospital_reported|disputed → pending_verification` (hospital must be approved) |
| GET | `/api/resources/{id}/history` | Paginated history of one resource |

Availability update (the ICU example from the specification):

```json
POST /api/resources/{id}/update-availability
{ "version": 3, "total_quantity": 20, "occupied_quantity": 15, "reserved_quantity": 2,
  "out_of_service_quantity": 1, "change_reason": "Shift handover" }
→ 200 { "...": "...", "available_quantity": 2, "version": 4, "freshness_status": "fresh",
        "verification_status": "hospital_reported" }
```

`available_quantity` in a request is a 422. Allocations above the total are a 422. A stale
`version` is `409 resource_version_conflict` with
`details: {"current_version", "your_version"}`. Facilities (`tracking_mode: "status"`) send
`operational_status` instead of quantities.

#### Verification staff (`/api/verification`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/hospitals?status=…&q=` | Queue, oldest first. Default `status`: pending + under_review (repeatable) |
| GET | `/hospitals/{id}` | Submitted details, administrator contacts, `allowed_actions` |
| POST | `/hospitals/{id}/review` | `{"action": "start_review"|"approve"|"reject"|"request_changes", "notes"?, "rejection_reason"?}` |
| GET | `/hospitals/{id}/history` | Full timeline with reviewer names |
| GET | `/resources?status=pending_verification` | Resource queue |
| GET | `/resources/{id}` | Values, review history, `allowed_decisions` |
| POST | `/resources/{id}/review` | `{"decision": "verify"|"dispute", "version", "notes"?, "reason"?}` |

Transitions: `pending → under_review` (start_review); `under_review → approved | rejected
(rejection_reason ≥ 10 chars) | changes_requested (notes required)`. Anything else is
`409 invalid_status_transition`. Resources: `pending_verification → verified`;
`pending_verification | verified → disputed (reason)`; the reviewed `version` must be current.

#### Public (approved, active hospitals only)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/hospitals` | Paginated search: `q`, `city`, `state`, `hospital_type`, `ownership_type`, `emergency_services`, `sort` |
| GET | `/api/hospitals/{id}` | Public profile (no registration number, e-mail or notes); 404 if not approved |
| GET | `/api/hospitals/{id}/departments` | Active departments with specialist counts |
| GET | `/api/hospitals/{id}/specialists` | Paginated; no phone numbers |
| GET | `/api/hospitals/{id}/resources` | `total_quantity`, `available_quantity` (null for facilities), `verification_status`, `freshness_status`, timestamps |
| GET | `/api/resources/catalogue` | Resource types with category, unit and tracking mode |
| GET | `/api/resources/public/search` | Availability across approved hospitals: `resource_type`, `category`, `city`, `state`, `min_available`, `verified_only`, `exclude_stale` |

`freshness_status`: `fresh` (≤ 30 min), `aging` (≤ 120 min), `stale`, `unknown` (never
reported); thresholds from `RESOURCE_FRESH_MAX_MINUTES` / `RESOURCE_AGING_MAX_MINUTES`.
Freshness never implies verification.

## Planned endpoints

| Module (stage) | Endpoints | Roles |
|---|---|---|
| Patients (4) | `PATCH /api/patients/me` (profile fields, default location) | patient |
| Emergencies (4) | `GET /api/emergencies/categories` · `POST /api/emergencies` · `GET /api/emergencies/mine` · `GET /api/emergencies/{id}` · `POST /api/emergencies/{id}/select-hospital` · `POST /api/emergencies/{id}/cancel` | patient (own) |
| Hospital responses (4/5) | `GET /api/hospitals/{id}/emergency-requests?status=pending` · `POST /api/hospital-responses/{id}/accept` · `POST /api/hospital-responses/{id}/reject` · `POST /api/emergencies/{id}/arrival-confirm` | owner admin |
| Matching (6) | `POST /api/matching/emergencies/{id}/run` · `GET /api/matching/emergencies/{id}/recommendations` | patient (own) / target hospital |
| Ambulances (7) | `POST /api/ambulances` · `GET /api/ambulances/me` · `PATCH /api/ambulances/me/status` · `POST /api/ambulances/me/location` | operator (own) |
| Assignments (7) | `POST /api/emergencies/{id}/ambulance-request` · `GET /api/assignments/{id}` · `POST /api/assignments/{id}/accept` · `POST /api/assignments/{id}/decline` · `PATCH /api/assignments/{id}/status` · `POST /api/assignments/{id}/destination-change/propose` · `POST /api/assignments/{id}/destination-change/confirm` | per action |
| Routing (7) | `GET /api/routing/route?from=lat,lng&to=lat,lng` | authenticated |
| Audit (5) | `GET /api/audit?entity_type&entity_id` | hospital_admin (own), verification_staff |
| Real-time (5) | `WS /ws` → `auth`, `subscribe {channel}`; channels `hospital:{id}`, `emergency:{id}`, `ambulance:{id}`; events `resource.updated`, `emergency.status_changed`, `response.updated`, `ambulance.location`, `assignment.status_changed`, `recommendation.invalidated` | channel ACL server-side |
