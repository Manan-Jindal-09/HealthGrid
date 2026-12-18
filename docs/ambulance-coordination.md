# Ambulance coordination, dispatch and live GPS tracking (Stage 7)

This document describes what is implemented in Stage 7. All demo data is synthetic. HealthGrid
does not integrate with a real ambulance service, a real fleet, or a traffic-aware routing
provider.

## 1. Architecture

Ambulance coordination is one module of the modular monolith:

```
backend/app/modules/ambulances/
    schemas.py      request/response models (Pydantic)
    fleet.py        hospital fleet management + operator self-service
    assignments.py  dispatch, assignment state machine, participant views
    tracking.py     GPS ingestion, location history, retention, routing/ETA
    router.py       thin FastAPI routers (fleet, operator, patient, trip)
backend/app/database/models/ambulance.py
    AmbulanceOperator, Ambulance, AmbulanceAssignment,
    AmbulanceAssignmentHistory (append-only), AmbulanceLocationHistory
```

It reuses the existing building blocks:

- authentication, roles and permissions (Stage 2);
- hospitals and the emergency request state machine (Stages 3–4);
- WebSockets + Redis Pub/Sub (Stage 5). One new channel kind, `assignment:{id}`, and the
  `ambulance.*` event types were added;
- PostGIS `geography(Point, 4326)` for every location, and the optional OSRM integration from
  Stage 6.

The frontend has no separate app or portal. The operator view is a role-protected area of the
same SPA (`/operator/*`). Hospital dispatch lives in the Hospital Portal. Patient tracking
lives in the Patient Portal.

## 2. Operator onboarding

- There is no public operator registration. HealthGrid staff create a single-use invitation:
  `python -m app.cli invite-operator --email … --hospital <registration number>`.
  The operator registers through the link (`/register/operator#invite=…`). The
  `ambulance_operators` profile row is created in the same transaction and attached to that
  hospital's fleet.
- `affiliate-operator --email --hospital` attaches an existing operator to a fleet.
- `suspend-operator --email --reason` and `reinstate-operator --email` exist in the CLI. A
  hospital admin can also suspend or reinstate operators of its own fleet. A suspended operator
  is removed from their ambulance, receives no assignments and cannot accept one.
- Operators edit only their phone and licence number. Role, fleet, ambulance and status are
  set by authorised workflows (`extra="forbid"` on the update schema).
- HealthGrid does not verify medical qualifications. The UI never presents operators as
  medical professionals.

Operator statuses: `available` (on duty), `assigned`, `on_trip`, `offline` (off duty),
`suspended`. Operators switch on duty / off duty themselves, except while on a trip or when
suspended.

## 3. Ambulance management

Hospital admins manage their own fleet (`ambulance:fleet_manage_own`):

- ambulance number and vehicle registration, both normalised to upper case and unique;
- type (`bls`, `als`, `patient_transport`, `other`) and capacity (1–10);
- recorded equipment (`basic_first_aid`, `oxygen`, `stretcher`, `cardiac_monitor`,
  `defibrillator`, `advanced_life_support`, `wheelchair_access`). The UI labels it as
  "recorded by the hospital, not independently verified";
- an optional station location, used for distance when there is no recent GPS fix;
- a crew operator from the same fleet (others answer 404; a suspended operator gives 409);
- out of service / back in service, deactivate / reactivate.

While an ambulance is on a trip, its type, capacity, equipment, crew and service status
cannot change (409 `ambulance_busy`). Every fleet change publishes `ambulance.updated` (ids and
status only) to the owning hospital's channel. An operator's duty change does the same, for
the ambulance they crew.

Ambulance statuses: `available`, `assigned`, `en_route_to_pickup`, `at_pickup`,
`transporting`, `at_hospital`, `out_of_service`. They follow the assignment status
automatically; nobody sets them by hand, except out of service.

## 4. Dispatch (no automatic dispatch)

1. The patient may **ask** for an ambulance on their own open request
   (`POST /api/emergency-requests/{id}/ambulance`). This only records `ambulance_requested_at`
   and notifies the hospital (`ambulance.requested`). It never assigns anything.
2. The hospital admin opens an **accepted** request that is assigned to its hospital. Requests
   of other hospitals and unassigned requests answer 404; a request that is not accepted
   answers 409.
3. `GET …/eligible-ambulances` lists the whole fleet. Each ambulance is marked eligible or
   not, with reasons: out of service, deactivated, already on a trip, no crew, crew off duty,
   suspended or busy, missing requested equipment, smaller type. Rows are sorted eligible
   first, then by straight-line distance to the pickup. Distance uses a GPS fix younger than
   15 minutes, otherwise the station. Unknown distance is shown as unknown.
4. The admin picks an ambulance, optionally filters by equipment, adds a short note for the
   crew, and confirms (`POST …/ambulance-assignments`). The server re-checks everything under
   row locks (`SELECT … FOR UPDATE`). Partial unique indexes allow only one active assignment
   per ambulance, per operator and per request. A concurrent second dispatch gets
   409 `assignment_conflict`.

The assignment records `assigned_by`, the pickup (the request's location) and the destination
(the hospital's location).

## 5. Assignment lifecycle

| Action | From | To | Who |
|---|---|---|---|
| `accept` | pending_operator_acceptance | accepted | assigned operator |
| `reject` (reason) | pending_operator_acceptance | rejected | assigned operator |
| `start` | accepted | en_route_to_pickup | assigned operator |
| `arrive_pickup` | en_route_to_pickup | arrived_at_pickup | assigned operator |
| `onboard` | arrived_at_pickup | patient_onboard | assigned operator |
| `depart` | patient_onboard | en_route_to_hospital | assigned operator |
| `arrive_hospital` | en_route_to_hospital | arrived_at_hospital | operator or hospital |
| `complete` | arrived_at_hospital | completed | operator or hospital |
| `cancel` (reason) | pending … arrived_at_pickup | cancelled | hospital |

- Each transition locks the assignment, ambulance and operator rows, writes an
  `ambulance_assignment_history` row in the same transaction (append-only by DB trigger), and
  publishes the matching event after commit.
- An assignment not accepted within `AMBULANCE_ACCEPT_MINUTES` (default 10) is cancelled the
  next time anyone reads it (lazy expiry, recorded as a system action). Accepting it then gives
  409 `assignment_expired`.
- A rejected or cancelled assignment frees the ambulance and crew. A new ambulance needs a new,
  explicit dispatch.
- Patients cannot change trip statuses. If the patient cancels their request before pickup,
  the trip is cancelled with it. Once the patient is on board, the request cannot be
  cancelled (409 `ambulance_trip_in_progress`). The hospital cannot complete the request while
  a trip is still active (409 `ambulance_trip_active`).
- `allowed_actions` in every trip response lists exactly what the viewer may do now. The UI
  shows only those buttons; the server re-checks every action.

## 6. Who sees what

| Viewer | Trip details |
|---|---|
| Assigned operator | pickup address and coordinates, patient name and contact phone (needed to reach the patient), request type and patient-reported urgency, requested equipment, dispatcher note. No description, symptoms or medical notes. |
| Hospital (own trips) | everything the operator sees, plus the crew's name and phone |
| Patient (own request) | status, ambulance number, type and recorded equipment, destination; no crew contact; ambulance position rounded to 4 decimals (~11 m); no crew trail, no dispatch note, no rejection reason |
| Anyone else | 404 (including other hospitals, other operators, other patients); roles without an ambulance permission get 403 |

## 7. GPS tracking

**Permission model.** The operator's browser reads its position (Geolocation API,
`watchPosition`, high accuracy) only after the operator presses **Start sharing location** on
an accepted, active assignment. Sharing stops when the operator presses Stop, leaves the page,
signs out, or the trip ends, is cancelled or becomes inaccessible (409/404/403). HealthGrid
never tracks an operator without an active assignment. A denied permission is shown as such
("Location permission was denied…"); nothing is faked.

**Location update API.** `POST /api/ambulance-assignments/{id}/location`

```json
{ "latitude": 18.5204, "longitude": 73.8567, "accuracy_meters": 9,
  "heading": 90, "speed_mps": 8.3, "recorded_at": "2026-12-18T07:01:05Z" }
```

Response: `{ "accepted": true, "reason": null, "server_received_at": "…", "next_interval_seconds": 5 }`.

Server rules:

- Only the assigned operator, and only in `accepted` … `arrived_at_hospital`; otherwise
  409 `tracking_not_allowed` (or 404 for non-participants).
- Latitude/longitude ranges, accuracy 0–100 000 m, heading 0–360, speed 0–150 m/s, and a
  time-zone-aware `recorded_at` are validated (422).
- `recorded_at` more than `GPS_MAX_FUTURE_SECONDS` ahead → 409 `gps_clock_skew`. Older than
  `GPS_MAX_AGE_SECONDS` → not used (`reason: "stale"`). Less accurate than
  `GPS_MAX_ACCURACY_M` → not used (`"inaccurate"`).
- Ordering: the ambulance row is locked, and a fix not newer than the stored one is ignored
  (`"out_of_order"`). The client timestamp is not the only signal: every stored fix also
  carries `server_received_at`, and clients order events by it.
- Rate limit: `GPS_UPDATES_PER_MINUTE` per assignment (429).
- The device is asked to report every 5 s while moving and every 15 s while standing still.

**History and retention.** The latest fix is kept on the ambulance row. A point is added to
`ambulance_location_history` only after the ambulance moved `GPS_HISTORY_MIN_DISTANCE_M`
(25 m) or `GPS_HISTORY_MIN_INTERVAL_SECONDS` (30 s) passed. History older than
`LOCATION_HISTORY_RETENTION_DAYS` (30) is deleted by `python -m app.cli purge-locations`.
Run it daily from a scheduler; no in-process scheduler is used. Coordinates are never written
to logs.

**Events.** `ambulance.location_updated` goes only to the `assignment:{id}` channel, which only
trip participants may subscribe to. It is published after commit and only when the position
was accepted:

```json
{ "assignment_id": "…", "ambulance_id": "…", "latitude": 18.5211, "longitude": 73.8571,
  "accuracy_m": 8, "heading": null, "speed_mps": null,
  "recorded_at": "…", "server_received_at": "…" }
```

Positions in events are rounded to 4 decimals. Events never contain patient data.

## 8. WebSocket subscriptions

| Channel | Who may subscribe |
|---|---|
| `assignment:{id}` | the assigned operator, the dispatching hospital's admins, the requesting patient |
| `request:{id}`, `hospital:{id}`, `user:{id}` | unchanged from Stage 5; assignment status events are also sent there so lists refresh |

Event types: `ambulance.requested`, `ambulance.updated`, `ambulance.assignment_created`,
`ambulance.assignment_accepted`, `ambulance.assignment_rejected`, `ambulance.en_route_to_pickup`,
`ambulance.arrived_at_pickup`, `ambulance.patient_onboard`, `ambulance.en_route_to_hospital`,
`ambulance.arrived_at_hospital`, `ambulance.trip_completed`, `ambulance.assignment_cancelled`,
`ambulance.location_updated`. Status events carry ids, ambulance number, status, previous
status and version only.

The frontend reuses the single Stage 5 socket (`useLiveReload`, `useRealtimeEvents`). REST is
the source of truth: pages reload on status events and after every reconnect. GPS events only
move the marker forward. An older fix never replaces a newer one, compared by
`server_received_at`. Without a live connection, an active trip page polls every 15 s.

## 9. Route and ETA

`GET /api/ambulance-assignments/{id}/route`:

- Phase `to_pickup`: Ambulance → Pickup → Hospital (Pickup → Hospital without a fresh fix).
  Phase `to_hospital`: Ambulance → Hospital. Closed trips return no legs.
- With `OSRM_BASE_URL` set, one OSRM `route` call returns road geometry, distance and
  duration. Points are rounded to 3 decimals for the cache key, and the result is cached in
  Redis for `ROUTE_CACHE_SECONDS`. The call times out after `OSRM_TIMEOUT_SECONDS`.
- Without OSRM, or when it is slow, down or finds no route, every leg shows a **straight-line**
  distance, `eta_minutes_* = null`, and the note "Road routing is unavailable. Distances are
  straight-line; no travel time estimate." An ETA is never invented.
- `traffic_aware` is always `false`. The UI says "estimate without live traffic".
- Clients refresh the route at most every 30 s while GPS events arrive.

## 10. Stale and offline location

- A fix older than `GPS_STALE_AFTER_SECONDS` (60) is never shown as live. The map marker
  turns grey and is labelled "Ambulance (last known)". The location card reads "Last known
  position · N min ago". Trip pages show "Location is temporarily unavailable. Showing the last
  reported position."
- When the trip ends or is cancelled, the position is no longer shown ("Tracking has ended for
  this trip.").

## 11. Security and privacy summary

- Every endpoint checks a permission and ownership: own fleet, own operator profile, own
  request, trip participant. Unknown or foreign ids answer 404.
- Patients cannot dispatch, and operators cannot dispatch themselves or pick an ambulance.
  Every dispatch is an explicit, recorded hospital decision.
- Patients see an approximate ambulance position and no crew trail. Operators see only the
  patient contact needed to reach the patient, never medical text.
- Location data: no tracking outside active assignments; thinned history; 30-day retention
  with a purge command; no coordinates in logs; no exact positions in broad events.

## 12. Testing

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest app/tests/test_ambulances.py
cd ..\frontend
npx vitest run src/ambulance
```

The backend tests use a controlled GPS harness: synthetic, clearly labelled fixes posted as the
assigned operator. Routing tests use a local stub that speaks the OSRM route API. Frontend
tests replace `navigator.geolocation` with a test double that reports positions only when the
test says so.

## 13. Known limitations

- No real ambulance service, fleet telematics or traffic data. The demo uses synthetic
  ambulances and a synthetic GPS feed.
- ETA needs an OSRM server (`OSRM_BASE_URL`). None is configured by default.
- Browser geolocation stops when the operator's tab is closed or the phone suspends the page.
  The patient and hospital then see "last known position". A native app would be needed for
  background tracking, and that is out of scope.
- Location history retention depends on running `purge-locations` regularly.
- Expired (unaccepted) assignments are cancelled lazily, when next read, not by a timer.
- Equipment and crew details are hospital-reported and not independently verified.
