# Part 9 — Implementation plan (final feature completion)

Written on 2026-12-18 after inspecting the repository on branch
`feat/part-8-production-readiness` (tip `cb8b0b1`, clean working tree). Part 9 work is on
`feat/part-9-final-completion`, branched from that tip. Nothing in this plan was assumed
from earlier reports: each "existing" statement below was checked in the code.

## 1. What exists today (verified in code)

| Area | Where | Relevant facts |
|---|---|---|
| Assignments | `app/modules/ambulances/assignments.py` | `TRANSITIONS` state machine; `_transition` locks assignment, ambulance and operator rows (`FOR UPDATE`) and writes an `ambulance_assignment_history` row; events published after commit (`publish_change`). |
| Assignment ownership | `assignments._find` | Operator = own assignment, hospital admin = `assignment.hospital_id`, patient = own request; anything else 404. |
| Destination | `ambulance_assignments.destination_location` | Set once at dispatch to the dispatching hospital's location. `hospital_id` is both the dispatching hospital (fleet owner) and the destination. **No way to change it.** |
| Route / ETA | `tracking.route_for` | Computed on every `GET …/route` from the stored pickup and destination (OSRM when configured, cached ~60 s per rounded point set; otherwise straight line, ETA `null`). Nothing route-related is stored. |
| Realtime | `app/realtime/events.py`, `channels.py`, `authorization.py` | Redis Pub/Sub, ticket-authenticated WebSocket, default-deny channel rules. `assignment:{id}` channel allowed for the trip's hospital, operator and patient. |
| Append-only audit tables | trigger `reject_audit_modification()` (migration 0003) | Used by the `*_history`, `*_reviews` tables and `hospital_matching_runs`. |
| Generic audit log | — | **Missing.** Accountability is spread over per-domain history tables; authentication events exist only in application logs. |
| Request context | `app/core/request_context.py` | Request id in a ContextVar (`current_request_id()`); no client IP / user agent in context. |
| Matching | `app/modules/matching/` | Pure engine: hard filters → six 0–100 dimension scores → weighted mean over applicable dimensions → deterministic ranking → explanations. Weights from settings (`MATCHING_WEIGHT_*`, each 0–100). `ALGORITHM_VERSION = "1.0"` stored with each run. |
| Frontend trip UI | `src/components/ambulance/TripPanel.tsx` | Shared by patient, operator and hospital pages; reloads on assignment events. |

## 2. Gaps found during the audit

1. Destination-change workflow: not implemented (no model, endpoint, UI or event).
2. Generic audit log: not implemented.
3. Matching review findings:
   - M-1: the six weights are each validated (0–100) but their **sum is not**. All zeros
     silently give every hospital a score of 0; a sum of, say, 180 still works because the
     weights are re-normalised, but nothing documents or enforces one rule.
   - M-2: a hospital without a distance is scored "not applicable" on distance and its
     other weights are re-normalised. If other hospitals in the same run do have a
     distance, the missing value can raise the hospital's score above what any real
     distance would give. With today's data this cannot happen (hospital location and
     request location are both required), but the pure engine allows it.
   - M-3: runs record only `ALGORITHM_VERSION`, not the weights in force, so a tuned
     `.env` produces the same version string as the defaults.
   - Checked and found correct: hard filters run before scoring; missing/unavailable
     requirements exclude; stale/unknown/disputed become provisional and are listed
     separately; tie-breaking ends on name and id (fully deterministic).

## 3. Proposed changes

### 3.1 Destination change (Feature 1)

**Model** `destination_change_requests` (new) and two new columns on
`ambulance_assignments`:

- `destination_hospital_id` (NOT NULL, backfilled from `hospital_id`) — the hospital the
  ambulance is going to. `hospital_id` keeps its meaning: the dispatching hospital that
  owns the ambulance and the trip.
- `destination_changed_at` (nullable).

`destination_change_requests`: `id, assignment_id, emergency_request_id,
current_hospital_id, proposed_hospital_id, requested_by, requester_role, reason, status,
reviewed_by, reviewer_role, review_reason, requested_at, reviewed_at, created_at,
updated_at, version`. A partial unique index allows one `pending` request per assignment.
Rows keep both hospital ids forever, so the destination history is never overwritten.

**States (simplified from the suggested list):** `pending → approved | rejected |
cancelled | superseded`. The suggested `requested` and `pending_approval` states would be
the same state here: a request is waiting for a review from the moment it is created,
so one `pending` state is enough.

**Permission matrix**

| Actor | Request | Approve | Reject | Cancel |
|---|---|---|---|---|
| Patient of the request | yes | no | no | own request, while pending |
| Assigned operator | yes | no | no | own request, while pending |
| Dispatching hospital admin (`hospital_id`) | yes | only when it is the proposed hospital | yes (fleet owner veto) | own request |
| Current destination hospital admin (if different) | yes | no | no | own request |
| Proposed hospital admin | no | **yes** (receiving hospital consent) | yes | no |
| Verification staff | no | no | no | no (no dispatch permissions exist) |

A request never changes the destination. Only the approval by the proposed hospital does.

**Validation:** assignment exists and is visible to the caller (404 otherwise); status in
`pending_operator_acceptance … en_route_to_hospital` (not after arrival, not closed);
proposed hospital exists, is approved and active, and is not the current destination;
one pending request per assignment (409 `destination_change_pending`).

**Concurrency:** every write locks the assignment row first, then the change request
(`FOR UPDATE`, same order everywhere). A second approval sees a non-pending request and
gets 409. An approval also re-checks that the assignment's destination still equals the
request's `current_hospital_id`; otherwise the request becomes `superseded`. When an
assignment closes, its pending request becomes `superseded` in the same transaction.

**Approval transaction:** update `destination_hospital_id`, `destination_location`,
`destination_changed_at`, `version`; append an assignment history row ("Destination
changed from A to B"); set the request `approved`; write audit rows; commit; then publish
events and recalculate the route.

**Route:** routes are computed on demand from the stored destination, so the next
`GET …/route` uses the new destination. After approval the service computes the route
once and publishes `ambulance.route_updated` with `available` true/false only (no
geometry). If OSRM is unavailable the destination change still stands, the route reports
`available: false` with straight-line distances and no ETA, and the UI offers a
"Retry route" button (a new `GET …/route`). No ETA is ever invented.

**Endpoints** (registered before the generic `/{assignment_id}/{action}` route):

- `GET  /api/ambulance-assignments/{id}/destination-options?q=` — approved, active
  hospitals other than the current destination, nearest first (straight line).
- `GET  /api/ambulance-assignments/{id}/destination-change-requests`
- `POST /api/ambulance-assignments/{id}/destination-change-requests`
- `GET  /api/destination-change-requests/{id}` (participants and the proposed hospital)
- `POST /api/destination-change-requests/{id}/approve | reject | cancel`
- `GET  /api/hospitals/me/destination-change-requests` (reviews for the hospital)

**Visibility after approval:** the new destination hospital's admins see the trip (and can
confirm arrival and completion) because `_find`, the trip list and the `assignment:{id}`
channel rule also accept `destination_hospital_id`. The emergency request itself stays
with the hospital that accepted it; its medical consent snapshot is **not** shared with
the new destination (documented limitation; a full transfer is out of scope).

**Events:** `destination_change.requested | approved | rejected | cancelled | superseded`,
`ambulance.destination_updated`, `ambulance.route_updated`. Ids, statuses and hospital
names only; never the reason text, coordinates or patient data.

### 3.2 Audit logging (Feature 2)

- Table `audit_logs` (bigint identity id; `actor_user_id` without a foreign key so rows
  survive account deletion; `hospital_ids` uuid[] (every hospital an event concerns, GIN
  index; changed from a single `hospital_id` during implementation because a destination
  change concerns up to three hospitals); `actor_role`, `action`,
  `resource_type`, `resource_id`, `outcome`, `description`, `metadata` JSONB,
  `request_id`, `ip_address` (INET), `user_agent`, `created_at`). Indexes on `created_at`,
  `(actor_user_id, created_at)`, `(action, created_at)`, `(resource_type, resource_id)`,
  `request_id`, GIN on `hospital_ids`. Same append-only trigger as the other audit
  tables (blocks UPDATE/DELETE from the application; not tamper-proof against a database
  owner).
- `app/modules/audit/`: `actions.py` (catalogue), `service.py` (`record` in the caller's
  transaction; `record_separately` in its own transaction for failed logins and refresh
  token reuse), `router.py` (`GET /api/audit-logs`).
- Metadata guard: keys that look sensitive (password, token, secret, hash, phone, email,
  description, symptom, note, latitude, longitude, location, reason…) raise an error;
  values must be scalars or short lists; total size ≤ 4 KB. The client IP and user agent
  are stored only for authentication events.
- Access: hospital admins see events whose `hospital_ids` contain their hospital; verification
  staff see verification-domain events (hospital and resource reviews, hospital
  registrations); patients and operators get 403. Security events (failed logins, token
  reuse) are read with the CLI (`python -m app.cli audit-log`), not through the web API.
  The API never returns IP addresses or user agents and labels actors by role.
- UI: "Activity log" page in the hospital portal and in the verification area.

### 3.3 Matching review (Feature 3)

- M-1: settings validator — weights must be non-negative and sum to exactly 100
  (startup fails otherwise).
- M-2: when any hospital in a run has a distance, a hospital without one scores 0 on
  distance (worst), never "not applicable". `ALGORITHM_VERSION` becomes `1.1`.
- M-3: `config_version` = `ALGORITHM_VERSION` + 8-character hash of the weights,
  distance and quantity parameters and score tables; returned in every result, shown in
  the UI and stored in a new `hospital_matching_runs.config_version` column.
- Weights stay at 35/25/15/10/10/5 unless the synthetic sensitivity analysis shows a
  defect (documented in `docs/MATCHING_ALGORITHM.md`).
- Sensitivity analysis: eight synthetic scenarios, four weight sets, run by a test and by
  `python -m app.cli matching-sensitivity`.

## 4. Database impact

One migration, `0007`: new enums `destination_change_status`; new tables
`destination_change_requests`, `audit_logs`; new columns
`ambulance_assignments.destination_hospital_id` (backfilled, then NOT NULL),
`ambulance_assignments.destination_changed_at`, `hospital_matching_runs.config_version`;
append-only trigger on `audit_logs`. Downgrade drops exactly these. Tested on a fresh
database, upgrade from 0006 with data, downgrade to 0006 and re-upgrade, all on disposable
databases. The development database is not touched by experiments.

## 5. Security requirements

- All checks on the backend; 404 for records the caller is not part of.
- No medical text, coordinates or phone numbers in events, audit metadata or logs.
- Destination reason text is shown to trip participants and the proposed hospital only.
- Audit rows are written in the same transaction as the business change (a rollback
  leaves no success event).

## 6. Testing plan

- Backend: destination change (valid, unauthorised, unknown/unapproved hospital, closed
  assignment, arrived, duplicate pending, concurrent approvals in two threads, approve,
  reject, veto, cancel, supersede on close, route with OSRM down, events, channel access,
  history kept, privacy); audit (success writes row, rollback writes none, failed login
  safe, sensitive metadata refused, access scopes, filters and pagination, no update or
  delete through the API or SQL, user deletion keeps rows, request id attached);
  matching (weight validation, missing distance, config version, sensitivity scenarios).
- Journeys: destination-change journey and audit-history journey added to
  `test_journeys.py`.
- Frontend: destination change card, review page, audit pages, route retry.
- Production: image builds, compose validation, prod stack smoke, backup/restore.
