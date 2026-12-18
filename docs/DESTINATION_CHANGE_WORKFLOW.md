# Ambulance destination-change workflow (Stage 9)

During an ambulance trip, an authorised participant can ask for the destination hospital
to change. The change happens only when the **proposed hospital approves** it. It never
happens automatically, and it never silently overwrites history.

Code: `backend/app/modules/ambulances/destinations.py` (service),
`ambulances/router.py` (endpoints), `ambulances/assignments.py` (trip state machine,
which stays the only place that changes the trip status). Migration `0007`.

## 1. Data model

`ambulance_assignments` (extended):

| Column | Meaning |
|---|---|
| `hospital_id` | The **dispatching** hospital. It owns the ambulance and the trip. It never changes. |
| `destination_hospital_id` | Where the trip goes. Equals `hospital_id` at dispatch (backfilled for old rows) and changes only on an approved request. |
| `destination_location` | The destination point (geography). It is updated together with `destination_hospital_id`. |
| `destination_changed_at` | Time of the last approved change. |

`destination_change_requests` (new table, one row per request; rows are never deleted):

| Column | Meaning |
|---|---|
| `assignment_id`, `emergency_request_id` | The trip and its emergency request |
| `current_hospital_id` | The destination at the moment of the request. It is preserved for history. |
| `proposed_hospital_id` | The requested new destination |
| `requested_by`, `requester_role`, `reason` | Who asked, and why (5–500 characters) |
| `status` | `pending` → `approved` \| `rejected` \| `cancelled` \| `superseded` |
| `reviewed_by`, `reviewer_role`, `review_reason`, `reviewed_at` | The decision |
| `version` | Incremented on every change |

Constraints:
- A partial unique index allows **one pending request per trip**.
- The proposed hospital must differ from the current one.
- A rejection needs a reason.
- A decision needs a time.

The old destination survives in three places:
- `current_hospital_id` of the request,
- an `ambulance_assignment_history` row ("Destination changed from A to B."), which is
  append-only by trigger,
- the `ambulance.destination_updated` audit event.

### Why five states and not six

The suggested `requested` and `pending_approval` states would be the same thing here.
A request is always waiting for exactly one reviewer, the proposed hospital, so it has
one waiting state, `pending`. `superseded` closes a pending request automatically when
it can no longer apply: the trip finished, was cancelled, or its destination changed
in the meantime.

## 2. Permission matrix

| Actor | Request | View | Approve | Reject | Withdraw |
|---|---|---|---|---|---|
| Patient of the trip | ✔ | ✔ | ✘ | ✘ | own request |
| Assigned operator | ✔ | ✔ | ✘ | ✘ | own request |
| Dispatching hospital admin | ✔ | ✔ | ✘ | ✔ (veto a change someone else asked for) | own request |
| Current destination hospital admin (after an earlier change) | ✔ | ✔ | ✘ | ✘ | own request |
| **Proposed** hospital admin | ✘ | ✔ (trip brief only) | ✔ | ✔ | ✘ |
| Verification staff, other hospitals, other patients/operators | ✘ (404) | ✘ (404) | ✘ | ✘ | ✘ |

- Everything is enforced in the backend. The React UI only shows the `can_approve`,
  `can_reject` and `can_cancel` flags that the server computes for the viewer.
- No new permission was introduced. The existing `ambulance_trip` participant rules and
  hospital ownership apply. A suspended or rejected hospital cannot act
  (`ensure_hospital_writable`).
- **Privacy.** The proposed hospital sees a *trip brief*: ambulance number and type,
  trip status, request number, request type, patient-reported priority, requested
  equipment, and straight-line distance. It does not see the patient's name, phone,
  pickup coordinates or medical text.
- After approval, the new destination hospital becomes a **receiving** hospital. It can
  view the trip and record `arrive_hospital`/`complete`. It sees no patient contact
  details and cannot cancel, dispatch or otherwise act for the dispatching hospital
  (`assignments.is_receiving_only`).

## 3. Validation and concurrency

On request (`POST /api/ambulance-assignments/{id}/destination-change-requests`):
1. The requester's role is patient, operator or hospital admin, and the requester is a
   participant of the trip (`assignments._find`, 404 otherwise). The trip row is locked
   `FOR UPDATE`.
2. The trip status is in `DESTINATION_CHANGE_STATUSES`: from pending acceptance to en
   route to hospital. A trip that has arrived, is completed, cancelled or rejected gets
   409 `destination_change_not_possible`.
3. The proposed hospital is not the current destination (409 `destination_unchanged`).
4. The proposed hospital exists, is **approved** and **active** (404 `hospital_not_found`).
5. No other request is pending. A pre-check returns 409 `destination_change_pending`.
   The partial unique index decides races, and an `IntegrityError` maps to the same 409.

On approval (`POST /api/destination-change-requests/{id}/approve`):
1. The caller is the admin of the proposed hospital (403 otherwise). The service locks
   the trip row first, then the request row (fixed order, no deadlock).
2. The request is still `pending` (409 `destination_change_not_pending`). With the row
   lock, four parallel approvals produce exactly one 200 and three 409
   (`test_concurrent_approvals_change_destination_once`).
3. The trip can still change its destination. Otherwise the request becomes
   `superseded` and the call returns 409.
4. The trip's destination still equals the request's `current_hospital_id`. Otherwise
   the request becomes `superseded` (409 `destination_change_superseded`), so a stale
   request can never override a newer destination.
5. The proposed hospital is still approved and active (409 `hospital_not_available`).
6. **One transaction:** request → `approved`; trip destination, location,
   `destination_changed_at` and `version` updated; history row; two audit rows. Events
   are published after the commit.

When a trip closes (complete, cancel, reject, expiry), `_transition` marks a pending
request `superseded` in the same transaction.

## 4. Route and ETA after approval

After the commit, the service recalculates the route once through the existing
`tracking.route_for` (OSRM if configured, cached by rounded points) and publishes
`ambulance.route_updated` with `available` and `provider` only.

- **OSRM available:** road route and ETA, labelled "no live traffic"
  (`traffic_aware: false`).
- **OSRM not configured or failing:** the approved destination **stays**. The route is
  reported as unavailable: straight-line distances only, `eta_minutes_* = null`. No ETA
  is ever invented. The approval response says `route_available: false`, and the UI
  says that no arrival time is shown.
- **Retry:** failed routes are not cached. The trip view offers a **Retry route**
  button. It calls `GET /api/ambulance-assignments/{id}/route` again, and that call
  recalculates (`test_osrm_failure_keeps_approved_destination`).

## 5. API

| Method | Path | Who |
|---|---|---|
| GET | `/api/ambulance-assignments/{id}/destination-options?q=` | trip participants: approved and active hospitals other than the current destination, nearest first (max 25) |
| GET | `/api/ambulance-assignments/{id}/destination-change-requests` | trip participants |
| POST | `/api/ambulance-assignments/{id}/destination-change-requests` | patient, operator, dispatching or current destination hospital |
| GET | `/api/hospitals/me/destination-change-requests?pending=true` | hospital admin: proposed to it, or about its trips |
| GET | `/api/destination-change-requests/{id}` | participants and the proposed hospital |
| POST | `/api/destination-change-requests/{id}/approve` | proposed hospital admin |
| POST | `/api/destination-change-requests/{id}/reject` (`{"reason"}`) | proposed hospital, or the dispatching hospital as a veto |
| POST | `/api/destination-change-requests/{id}/cancel` | the requester |

`AssignmentDetail` gains `dispatching_hospital`, `destination_changed_at` and
`can_request_destination_change`. `hospital` now means the **destination**.

## 6. Real-time events

They are published only after the commit, through the existing Redis Pub/Sub bus.

| Event | Channels | Payload |
|---|---|---|
| `destination_change.requested` / `.approved` / `.rejected` / `.cancelled` / `.superseded` | `assignment:{id}`, the dispatching, current and proposed hospitals, the patient's and operator's user channels | change id, trip id, status, current/proposed hospital id and name, version |
| `ambulance.destination_updated` | the same | trip id, new and previous destination id, new destination name, version |
| `ambulance.route_updated` | `assignment:{id}` | trip id, `available`, `provider` |

- Payloads never contain the reason text, coordinates, phone numbers or patient details.
- The `assignment:{id}` channel rule allows the dispatching hospital and the current
  destination hospital. A hospital that is only *proposed* cannot subscribe. It gets
  events on its own hospital channel.
- Clients treat events as "reload" signals. REST stays the source of truth.

## 7. Frontend

- **Patient and operator** (`components/ambulance/DestinationChangeCard.tsx` inside
  `TripPanel`):
  - current destination and the dispatching hospital
  - "Request a different hospital" dialog, with a hospital select (approved hospitals,
    synthetic ones labelled) and a reason; validated
  - status badges (icon + text)
  - withdraw with confirmation
  - live reload
  - "Retry route" when no road route is available
- **Hospital** (`/hospital/destination-requests`):
  - requests proposed to the hospital and changes to its trips
  - trip brief
  - Approve (confirmation dialog), Reject (reason required)
  - live reload
  - "Open trip"
- **Receiving hospital:** the trip appears under its ambulance trips and can be opened.
  Only arrival/complete actions are offered.

## 8. Audit

Each event is written to `audit_logs` in the same transaction as the change, with all
three hospital ids in `hospital_ids`:
- `destination_change.requested`
- `destination_change.approved`, `.rejected`, `.cancelled`, `.superseded`
- `ambulance.destination_updated`

Metadata: ids, status and requester role. The reason text is **not** copied into the
audit log; it stays on the request row.

## 9. Tests

- `backend/app/tests/test_destination_changes.py` (21 tests):
  - a valid request
  - unauthorised users; invalid and unapproved hospitals
  - an unchanged destination; a duplicate pending request
  - an arrived, completed or cancelled trip
  - reject with a reason; dispatcher veto; requester-only withdrawal
  - the proposed hospital no longer approved
  - concurrent approvals
  - supersede on trip close
  - receiving-hospital privacy; destination options
  - route recalculation with OSRM; OSRM failure and retry
  - events without private data; channel authorisation
  - audit rows and append-only history
- `test_journeys.py::test_journey_destination_change`: the complete HTTP + WebSocket
  journey, with arrival recorded by the new hospital.
- `frontend/src/pages/hospital/DestinationAudit.test.tsx`:
  - request form validation
  - withdrawal confirmation and live reload
  - route retry
  - hospital approve and reject flows, and the empty state

## 10. Limitations

- The proposed hospital alone decides. There is no clinical review step and no
  automatic redirection.
- Distances in the dialog and trip brief are straight lines. A road ETA exists only
  when OSRM is configured, and it has no live traffic.
- A receiving hospital cannot dispatch a second ambulance for the trip. That stays with
  the dispatching hospital.
