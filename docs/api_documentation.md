# HealthGrid API Documentation

Interactive docs (generated from code) when the backend is running:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json

## Conventions

- Base path: `/api` (API version 1, announced in the `X-API-Version: 1` response header).
- JSON request and response bodies.
- Authentication (from Stage 2): `Authorization: Bearer <access token>`; refresh token in an
  httpOnly cookie.
- Errors always use this envelope:

```json
{ "error": { "code": "validation_error", "message": "Request validation failed.", "details": [ { "field": "body.email", "message": "..." } ] } }
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `bad_request` | Business rule violated |
| 401 | `unauthorized` | Missing/invalid token (Stage 2) |
| 403 | `permission_denied` | Authenticated but not allowed |
| 404 | `not_found` | Unknown route or entity |
| 409 | `conflict` | Version conflict, double booking |
| 422 | `validation_error` | Request body/query invalid |
| 500 | `internal_error` | Unexpected server error (details logged, never returned) |
| 503 | — | `/api/health` when a dependency is down |

## Implemented endpoints (Stage 1)

### `GET /`

```json
{ "message": "Welcome to HealthGrid API", "status": "running" }
```

### `GET /api/health`

Checks real connectivity to PostgreSQL/PostGIS and Redis. Returns **200** when every
dependency is up, **503** when any is down. The body has the same shape in both cases.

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

Degraded example (Redis stopped):

```json
{ "status": "degraded", "dependencies": { "redis": { "status": "down", "latency_ms": 1016.47, "details": {}, "error": "Cannot reach Redis (TimeoutError)." } } }
```

## Planned endpoints

| Module (stage) | Endpoints | Roles |
|---|---|---|
| Auth (2) | `POST /api/auth/register` · `POST /api/auth/login` · `POST /api/auth/refresh` · `POST /api/auth/logout` · `GET /api/auth/me` | public / any |
| Patients (4) | `GET, PATCH /api/patients/me` | patient |
| Hospitals (3) | `POST /api/hospitals/register` · `GET /api/hospitals?lat&lng&radius_km&dept&resource` · `GET, PATCH /api/hospitals/{id}` | public read; owner admin write |
| Departments (3) | `POST, GET /api/hospitals/{id}/departments` · `PATCH, DELETE /api/hospitals/{id}/departments/{dept_id}` | owner admin |
| Specialists (3) | `POST, GET /api/hospitals/{id}/specialists` · `PATCH /api/specialists/{id}` | owner admin |
| Verification (3) | `GET /api/verification/hospitals?status=pending` · `POST /api/verification/hospitals/{id}/decision` · `POST /api/verification/resources/{id}` | verification_staff |
| Resources (3) | `POST /api/resources` · `GET /api/resources/{hospital_id}` · `PATCH /api/resources/{resource_id}` (requires `version`) · `GET /api/resources/{hospital_id}/history` · `GET /api/resources/{hospital_id}/availability` | owner admin write; authenticated read |
| Emergencies (4) | `GET /api/emergencies/categories` · `POST /api/emergencies` · `GET /api/emergencies/mine` · `GET /api/emergencies/{id}` · `POST /api/emergencies/{id}/select-hospital` · `POST /api/emergencies/{id}/cancel` | patient (own) |
| Hospital responses (4/5) | `GET /api/hospitals/{id}/emergency-requests?status=pending` · `POST /api/hospital-responses/{id}/accept` · `POST /api/hospital-responses/{id}/reject` · `POST /api/emergencies/{id}/arrival-confirm` | owner admin |
| Matching (6) | `POST /api/matching/emergencies/{id}/run` · `GET /api/matching/emergencies/{id}/recommendations` | patient (own) / target hospital |
| Ambulances (7) | `POST /api/ambulances` · `GET /api/ambulances/me` · `PATCH /api/ambulances/me/status` · `POST /api/ambulances/me/location` | operator (own) |
| Assignments (7) | `POST /api/emergencies/{id}/ambulance-request` · `GET /api/assignments/{id}` · `POST /api/assignments/{id}/accept` · `POST /api/assignments/{id}/decline` · `PATCH /api/assignments/{id}/status` · `POST /api/assignments/{id}/destination-change/propose` · `POST /api/assignments/{id}/destination-change/confirm` | per action |
| Routing (7) | `GET /api/routing/route?from=lat,lng&to=lat,lng` | authenticated |
| Audit (5) | `GET /api/audit?entity_type&entity_id` | hospital_admin (own), verification_staff |
| Real-time (5) | `WS /ws` → `auth`, `subscribe {channel}`; channels `hospital:{id}`, `emergency:{id}`, `ambulance:{id}`; events `resource.updated`, `emergency.status_changed`, `response.updated`, `ambulance.location`, `assignment.status_changed`, `recommendation.invalidated` | channel ACL server-side |
