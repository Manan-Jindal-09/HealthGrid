# HealthGrid Real-Time Synchronisation (Stage 5)

Live updates between the Patient Portal, the Hospital Portal and the limited verification
area, using FastAPI WebSockets and Redis Pub/Sub inside the existing modular monolith. There
is no separate real-time service and no notification engine.

**Principle: REST is the source of truth, WebSocket events are hints.** An event tells a
page that something changed. The page patches one row with server-calculated values, or it
re-reads the REST endpoint. Redis Pub/Sub does not store messages, so nothing here promises
guaranteed delivery. Every client re-reads its data after a reconnect.

## 1. Flow

```
Hospital admin / patient / staff action (REST)
        │
        ▼
Business service (resources, emergencies, verification)
  validate → row lock → change → history row → db.commit()
        │  only after a successful commit
        ▼
app/realtime/events.py      decides audiences + minimal payload per audience
        │
        ▼
app/realtime/publisher.py   PUBLISH hg:rt:events {channels: [...], envelope}
        │  Redis Pub/Sub (one bus channel, every worker subscribes)
        ▼
app/realtime/subscriber.py  per worker: validate schema, drop duplicates
        │
        ▼
app/realtime/manager.py     this worker's connections subscribed to those channels
        │  bounded queue per connection
        ▼
Browser: services/realtime/websocket.ts → hooks/useRealtime.ts → page reload / row patch
```

- **Publish after commit only.** Services call `events.*` after `db.commit()`. A failed
  transaction (409 version conflict, 422 over-allocation, any exception) publishes nothing.
  Tests check this.
- **Best effort.** If Redis is down, `publish()` logs a warning and returns `False`. The
  HTTP request still succeeds, so REST keeps working.
- **No outbox (yet).** A crash between commit and publish loses that one hint. Clients
  recover on their next reload or reconnect. If guaranteed delivery is ever needed, add a
  transactional outbox table written in the same transaction and relayed to Redis. This is
  the documented extension point.

## 2. Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /api/realtime/ticket` | Bearer access token | Returns `{ticket, expires_in: 30, websocket_path: "/api/ws"}`. Rate-limited to 30 per user per minute. |
| `WS /api/ws?ticket=…` | single-use ticket | Event stream. |

### Authentication: single-use tickets

Browsers cannot set an `Authorization` header on a WebSocket, and tokens must not appear in
URLs, because proxies and servers log URLs. The client therefore exchanges its normal Bearer
token for a **ticket**. The ticket:

- is random and valid for **30 s**;
- works **once**: an atomic Lua get-and-delete, the same mechanism as password-reset tokens;
- is stored in Redis only as a SHA-256 hash;
- is bound to the user, the login session (`sid`) and the account's `token_version`.

Tickets are not a second authentication system. They prove that a valid session asked for
this connection moments ago. Uvicorn's handshake log line is redacted to `ticket=[redacted]`
(`core/logging_config.py`).

### Checks on connect

1. **Origin** must be in `BACKEND_CORS_ORIGINS` or `FRONTEND_URL`. Otherwise the handshake is
   refused before it is accepted (HTTP 403, close code 4403).
2. The **ticket** is consumed. Missing, unknown, used or expired → `connection.error`
   followed by close **4401**.
3. The **account** is still active and not deleted, `token_version` is unchanged, the role is
   unchanged, and the **login session** is still active in Redis.
4. The open connection re-checks step 3 at most every `WS_SESSION_CHECK_SECONDS` (60 s),
   triggered by client messages. After logout everywhere, a password change or
   deactivation, the next check sends `connection.error` (`session_ended`) and closes 4401.

### Close codes

| Code | Meaning | Client behaviour |
|---|---|---|
| 1000 | Normal close | – |
| 1001 | Server shutting down | Reconnect with backoff |
| 1009 | Message too big (> 4 KiB) or not text | Reconnect |
| 1011 | Internal error (details only in server logs) | Reconnect |
| 1013 | Slow consumer (outgoing queue of 100 full) | Reconnect, then re-read REST |
| 4000 | Client heartbeat timeout (no message for 2.5 × heartbeat) | Reconnect |
| 4400 | Five malformed messages | Reconnect |
| 4401 | Authentication required or session ended | New ticket; if the ticket request returns 401, stop (sign-in needed) |
| 4403 | Origin not allowed | Stop (`error`) |
| 4408 | Idle: no client message for 75 s | Reconnect |
| 4409 | Replaced: more than 5 connections for this user | Stop (`disconnected`), manual reconnect |
| 4429 | More than 30 subscription attempts per minute | Reconnect |

## 3. Channels and authorisation

Channel names are logical names, not Redis channels. They match a fixed grammar
(`realtime/channels.py`), and every subscription is checked against the database
(`realtime/authorization.py`). Anything else is denied. Clients never name a Redis channel.

| Channel | Who may join | Joined automatically |
|---|---|---|
| `user:{user_id}` | that user only | yes |
| `hospital:{hospital_id}` (private) | hospital admins of that hospital | yes, for hospital admins |
| `verification` | verification staff | yes, for staff |
| `request:{request_id}` | the patient who owns it; the assigned hospital's admins once it has been sent (never while `submitted`) | no |
| `public:hospital:{hospital_id}` | any signed-in user; only **approved, active** hospitals | no |
| `public:resources` | any signed-in user (public availability of approved hospitals) | no |
| `assignment:{assignment_id}` (Stage 7) | the trip's operator, the dispatching hospital's admins, the requesting patient | no |

Ambulance operators get their own `user:` channel automatically and may join `assignment:`
channels of their own trips only.

Client messages are `{"type": "subscribe" | "unsubscribe" | "ping", "channel"?: string}`.
Default channels cannot be unsubscribed. Each connection may hold at most 50 channels.

## 4. Event envelope and catalogue

```json
{
  "event_id": "4b0c…",            // unique, used for de-duplication
  "event_type": "resource.availability_changed",
  "event_version": 1,
  "timestamp": "2026-12-18T02:12:33.120Z",
  "data": { }
}
```

Backend: `realtime/schemas.py` (`EventEnvelope`, `EventType`, `BusMessage`). Frontend:
`services/realtime/realtime.types.ts`.

### Connection events (to one client)

| Type | Data |
|---|---|
| `connection.ready` | `connection_id`, `role`, `channels`, `heartbeat_seconds` (25), `freshness` thresholds, `redis_connected` |
| `connection.error` | `code` (`authentication_required`, `session_ended`, `malformed_message`), `message` |
| `subscription.confirmed` / `subscription.rejected` | `channel`, `code` (`not_allowed`) |
| `pong` | – (reply to `ping`) |

### Resource events

`resource.created`, `resource.updated` (details, activation), `resource.availability_changed`,
`resource.verification_changed`.

| Audience | Channel | Payload |
|---|---|---|
| Own hospital admins | `hospital:{id}` | public fields **plus** `reserved_quantity`, `out_of_service_quantity` |
| Everyone viewing the hospital | `public:hospital:{id}`, `public:resources` | public fields only, and **only if the hospital is approved and active** |
| Verification staff | `verification` | `hospital_id`, `resource_id`, `verification_status` (verification changes only) |

Public fields: `hospital_id`, `resource_id`, `resource_type`, `category`, `tracking_mode`,
`resource_name`, `unit`, `total_quantity`, `occupied_quantity`, `available_quantity`
(calculated by PostgreSQL), `operational_status`, `verification_status`,
`freshness_status`, `last_updated_at`, `last_verified_at`, `is_active`, `version`.

```json
{
  "event_type": "resource.availability_changed",
  "data": {
    "hospital_id": "5c0180f3-…", "resource_id": "9e…", "resource_type": "icu_bed",
    "category": "icu_beds", "tracking_mode": "count", "resource_name": "ICU beds", "unit": "beds",
    "total_quantity": 20, "occupied_quantity": 13, "available_quantity": 3,
    "operational_status": null, "verification_status": "hospital_reported",
    "freshness_status": "fresh", "last_updated_at": "2026-12-18T02:13:10Z",
    "last_verified_at": null, "is_active": true, "version": 7
  }
}
```

### Emergency request events

`emergency_request.created`, `.accepted`, `.declined`, `.cancelled`, `.completed`. Each
specific event is followed by a generic `emergency_request.status_changed`, which also covers
`send_to_hospital` and `expire`.

- **Audience:** the patient (`user:{id}` and `request:{id}`). The assigned hospital
  (`hospital:{id}`) is added only once the request has been sent to it. Unrelated patients
  and hospitals receive nothing.
- **Payload:** `request_id`, `request_number`, `status`, `previous_status`,
  `request_type`, `priority` (patient-reported), `hospital_id`, `updated_at`.
- **Never included:** the description, symptoms, phone number, coordinates, address,
  hospital notes and decline reasons. Pages read those through the authorised REST endpoint.

```json
{ "event_type": "emergency_request.accepted",
  "data": { "request_id": "32ffdda7-…", "request_number": "ER-261217-C2JZEG",
            "status": "accepted", "previous_status": "pending_hospital_review",
            "request_type": "icu_requirement", "priority": "high",
            "hospital_id": "5c0180f3-…", "updated_at": "2026-12-18T02:12:58Z" } }
```

### Verification events

`hospital.verification_changed` goes to the hospital's admins (`hospital:{id}`) and to
`verification`. It carries `hospital_id`, `hospital_name`, `verification_status`,
`previous_status`, `action` and `updated_at`. It **never** carries reviewer notes or
rejection reasons: admins read those on the verification page. Resource verification uses
`resource.verification_changed` (above).

### Ambulance events (Stage 7)

| Event | Channels | Data |
|---|---|---|
| `ambulance.requested` | `hospital:{id}`, `request:{id}`, patient's `user:` | `request_id`, `request_number`, `hospital_id`, `ambulance_requested_at` |
| `ambulance.updated` | `hospital:{id}` (owning hospital only) | `hospital_id`, `ambulance_id`, `status`, `version` |
| `ambulance.assignment_created`, `…_accepted`, `…_rejected`, `ambulance.en_route_to_pickup`, `ambulance.arrived_at_pickup`, `ambulance.patient_onboard`, `ambulance.en_route_to_hospital`, `ambulance.arrived_at_hospital`, `ambulance.trip_completed`, `ambulance.assignment_cancelled` | `assignment:{id}`, `request:{id}`, `hospital:{id}`, patient's and operator's `user:` | `assignment_id`, `request_id`, `hospital_id`, `ambulance_id`, `ambulance_number`, `status`, `previous_status`, `version` |
| `ambulance.location_updated` | `assignment:{id}` only | `assignment_id`, `ambulance_id`, `latitude`/`longitude` (4 decimals), `accuracy_m`, `heading`, `speed_mps`, `recorded_at`, `server_received_at` |

No event carries names, phone numbers, reasons, notes or medical text. Location events are
published after the commit and only for accepted fixes. Clients ignore a fix whose
`server_received_at` is older than the one shown. Details: `docs/ambulance-coordination.md`.

## 5. Backend components

| File | Responsibility |
|---|---|
| `realtime/schemas.py` | Envelope, event types, Redis bus message, client message schema |
| `realtime/channels.py` | Channel grammar and builders |
| `realtime/events.py` | Domain events: audiences and per-audience payloads |
| `realtime/publisher.py` | `publish()` to `redis_key("rt", "events")`; failures are logged, never raised |
| `realtime/subscriber.py` | Per-worker async Redis subscriber; validation, de-duplication (last 2000 ids), reconnect with capped exponential backoff and jitter (no library retries, so outages are noticed quickly) |
| `realtime/manager.py` | Per-worker connection registry, channel index, one bounded queue and writer task per connection, per-user limit, slow-consumer close |
| `realtime/authorization.py` | Ticket issue and consume, account and session validation, subscription rules |
| `realtime/router.py` | `POST /realtime/ticket`, `WS /ws` (Origin, heartbeat, limits, close codes) |

`main.py`'s lifespan creates one `ConnectionManager` and one `RedisSubscriber` per worker
process. Shutdown closes every socket (1001) and the subscriber. With several Uvicorn workers,
each worker receives every event from Redis and delivers it to its own connections.
Connection state lives in memory and Redis, never in PostgreSQL.

### Limits (settings, `.env`)

| Setting | Default |
|---|---|
| `WS_TICKET_TTL_SECONDS` | 30 |
| `WS_MAX_CONNECTIONS_PER_USER` | 5 (the oldest is closed with 4409) |
| `WS_MAX_SUBSCRIPTIONS` | 50 per connection |
| `WS_MAX_MESSAGE_BYTES` | 4096 (client → server) |
| `WS_HEARTBEAT_SECONDS` | 25 (client ping interval) |
| `WS_IDLE_TIMEOUT_SECONDS` | 75 |
| `WS_SESSION_CHECK_SECONDS` | 60 |
| Outgoing queue | 100 messages per connection |

## 6. Frontend

| File | Responsibility |
|---|---|
| `services/realtime/websocket.ts` | `RealtimeClient` (framework-free): ticket → socket, states, reference-counted subscriptions restored on reconnect, de-duplication by `event_id` (last 500), malformed messages ignored, heartbeat with dead-socket detection, backoff `min(30 s, 1 s·2ⁿ)` × jitter(0.5–1), at most 8 attempts then `error` with a manual **Reconnect**, browser `offline`/`online` handling, `resync` after every reconnect |
| `services/realtime/client.ts` | Factory (tests replace it with a fake socket) |
| `services/realtime.service.ts` | `POST /realtime/ticket` through `apiClient` (refreshes an expired access token first) |
| `context/RealtimeContext.tsx` | One client per tab; connects once signed in, stops on sign-out or user change |
| `hooks/useRealtime.ts` | `useRealtime`, `useIsLive`, `useRealtimeChannel(s)`, `useRealtimeEvents`, `useLiveReload` |
| `services/realtime/realtime.events.ts` | `applyResourceEvent`: patches a row only for a newer `version` |
| `components/RealtimeStatus.tsx` | Header indicator: "Live updates on", "Connecting…", "Reconnecting…", "Offline — showing latest available data (last live …)" plus **Reconnect** |
| `utils/freshness.ts`, `hooks/useNow.ts` | Freshness labels age every minute from `last_updated_at`, using the server's thresholds (30 and 120 min) and never shown fresher than the server said |

### Page behaviour

| Page | Live behaviour |
|---|---|
| `/hospital/resources` | Patches the changed row at once (newer `version` only, never an older event over newer data), then re-reads the list after 1.5 s for fields events do not carry |
| `/hospital/dashboard` | Re-reads the resource summary, waiting-request count and verification status |
| `/hospital/requests` | Re-reads the list; banner "New request ER-… is waiting for your review" (number only, never medical details) |
| `/hospital/requests/:id`, `/patient/requests/:id` | Re-read on events for that request; polling only while live updates are unavailable |
| `/patient/dashboard`, `/patient/requests` | Re-read on emergency events from the patient's channel |
| `/patient/hospitals` | Joins `public:hospital:{id}` for the (at most 10) visible hospitals |
| `/patient/hospitals/:id` | Joins that hospital's public channel and re-reads its resources |
| `/patient/map` | Joins `public:resources`, filtered to visible markers |
| `/verification`, `/hospital/verification` | Re-read on verification events |

**Reconnection and recovery:** after every reconnect the client re-sends its subscriptions,
and every page with `useLiveReload` re-reads its REST data, because events sent while the
tab was away are not replayed. Version checks stop an older event from overwriting newer
data. While not connected, open requests fall back to polling, and pages keep showing the
last data with their **Refresh** buttons.

## 7. Testing

```powershell
cd backend; .\venv\Scripts\python.exe -m pytest app/tests/test_realtime.py app/tests/test_realtime_bus.py -v
cd frontend; npx vitest run src/services/realtime src/utils/freshness.test.ts src/pages/Realtime.test.tsx
```

- **Backend tests** use Starlette's `TestClient.websocket_connect` end to end through Redis.
  They cover authentication, Origin, revoked or deactivated sessions, subscription rules
  per role, audiences, payload privacy, no event on a failed transaction, several workers,
  Redis interruption and reconnect, malformed or duplicate bus messages, slow consumers and
  log redaction.
- **Assertions that nothing arrives** first prove delivery to an authorised client, then
  expect `pong` as the next message on the other client.
- **Frontend tests** run the real `RealtimeClient` on a fake socket (`src/test/realtime.ts`).

### Manual check (two browser profiles, or `localhost` and `127.0.0.1`)

1. Sign in as a hospital admin in one profile and as a patient in the other. Both headers
   show "Live updates on".
2. Patient: open the hospital's details page. Admin: update ICU availability. The patient's
   numbers change without a refresh.
3. Patient: submit a request to that hospital. The admin's **Emergency requests** page shows
   the new request and a banner.
4. Admin: accept it. The patient's tracking page shows the acceptance and the timeline.
5. Patient: go offline (DevTools → Network → Offline). Admin: change availability. Patient:
   go online. The indicator returns to "Live" and the page shows the latest numbers.
6. Sign out. The socket closes; the server logs `WebSocket closed`.

## 8. Known limitations

- **Delivery:** Redis Pub/Sub is not durable. No replay, no outbox, no guaranteed delivery.
  REST resynchronisation covers missed events.
- **Short gap after a new subscription:** an event published just before a page joins a
  non-default channel (`public:hospital:…`, `request:…`) can be missed. The page's own REST
  load happens at about the same time, and patient and hospital events also go to the
  default channels.
- **Session check timing:** an open connection notices revocation at its next check (at
  most 60 s, triggered by client messages and pings), not instantly.
- **Single Redis:** no Sentinel or Cluster failover. During an outage REST works, live
  updates stop, and the subscriber reconnects with backoff.
- **Tab limit:** more than 5 tabs per user closes the oldest connection with 4409.
- **Development proxy:** the Vite dev proxy forwards `/api/ws` (`ws: true`). A production
  reverse proxy must forward WebSocket upgrades on `/api/ws` too (Stage 8).
