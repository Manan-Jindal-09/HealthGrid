# Automatic nearby hospital discovery (Part 10)

Patients find hospitals near them **whether or not those hospitals registered with
HealthGrid**. Registration and verification still exist, but they now decide whether a
hospital can take part in HealthGrid operations (resource updates, emergency requests,
ambulance coordination). They no longer decide whether it appears on the map.

Code: `backend/app/modules/discovery/` (overpass, normalization, deduplication, linking,
cache, service, router), `backend/app/modules/matching/discovery_mode.py`,
`frontend/src/pages/patient/HospitalMapPage.tsx` ("Nearby hospitals"),
`DiscoveredHospitalPage.tsx`, `components/discovery/`. Migration `0008`.

## 1. Two categories

| | Discovered hospital | HealthGrid verified partner |
|---|---|---|
| Comes from | Public map data (OpenStreetMap via Overpass), or the synthetic demo source | Registration + verification (`hospitals`) |
| Needs registration to be listed | No | Yes |
| `discovery_status` | `discovered_unverified`, `registered_pending_verification` (linked to a registered hospital still under review), `disputed` (flagged by staff) | `verified_partner` |
| Resource availability | **Unknown** (`resources_known = false`), always shown as unknown | Hospital-reported figures with freshness and verification labels |
| Can receive a HealthGrid emergency request | No | Yes |
| Contact details shown | Only what the map data records, labelled "as mapped, not checked" | The approved public profile |

`discovery_status` is about HealthGrid participation. `data_quality` (0–100) only says how
complete the external record is (name, address, contact, emergency tag). The two are never
mixed, and an external record never gets a "verified" badge.

## 2. How a search works

```
browser: location (device, manual coordinates or a click on the map), rounded to 3 decimals
  -> GET /api/discovery/hospitals/nearby?latitude&longitude&radius_km(5|10|25|50)&q&facility_type&emergency_only&sort
backend:
  1. validate (lat, lon, radius), rate limit per user (HOSPITAL_DISCOVERY_SEARCHES_PER_MINUTE)
  2. refresh_area(): tile of the point (0.05 degrees, about 5.5 km)
       fresh marker in Redis for this tile and an equal or larger radius -> "cached"
       otherwise take the tile lock and start a BACKGROUND refresh -> "refreshing"
         (another worker already refreshing -> "refreshing" as well)
  3. PostGIS: approved partners + visible discovered records within the radius (ST_DWithin, GiST)
  4. merge: a record linked to an approved partner is shown once, as the partner
  5. collapse two external objects with the same name within 150 m (keep the more complete one)
  6. sort by distance, or by the discovery suitability mode (§5)
  7. cut to HOSPITAL_DISCOVERY_MAX_RESULTS, always keeping every partner
  8. optional OSRM road distance and ETA for a short list (never invented, no live traffic)
browser: while provider.status == "refreshing", ask again every 5 s (at most 2 minutes)
```

Background refresh (`_run_refresh`, two threads per process):
1. Take the upstream budget.
2. Make one Overpass POST for the tile centre, with radius + the tile's half-diagonal.
3. Parse and normalise, then upsert on `(source, external_id)`.
4. Records in the circle that the source no longer returns get `removed_from_source_at`
   and are hidden.
5. Link new records to registered hospitals.
6. Commit, mark the tile fresh for `HOSPITAL_DISCOVERY_CACHE_TTL`, release the lock.

The public Overpass instance regularly needs 20–60 s for a city area. That is why the
refresh never runs inside the patient's request (measured during development: 41 s for a
5 km query).

## 3. Provider status (`provider.status`)

| Status | Meaning | Patient sees |
|---|---|---|
| `fresh` | Refreshed in this request (synchronous mode only; used by tests) | "Hospital data refreshed just now" |
| `cached` | The area was refreshed within the cache period | "Hospital data from an earlier refresh" + time |
| `refreshing` | A background refresh is running | "Looking for hospitals in public map data…", stored records meanwhile, automatic reload |
| `stale` | The provider failed; older stored data is shown | Warning: "may be out of date", with the last refresh time |
| `unavailable` | The provider failed and nothing is stored for the area | Warning; partners are still listed |
| `disabled` | `HOSPITAL_DISCOVERY_ENABLED=false` | Partners and previously stored records only |

The response never says "fresh" unless a refresh actually succeeded.

## 4. Location and privacy

- The location comes from the browser (asked **once when the page opens**, unless the browser
  permission is already denied), from manual coordinates, or from a click on the map. This
  replaces the earlier rule "only on a button press", at the owner's request in Part 10.
  If the permission is denied, the page says so and offers the manual options. Discovery
  still works.
- The point is rounded to 3 decimals (about 100 m) in the browser and again on the server.
  It is used for this request only. It is **never stored, never logged** (logs contain the
  tile index and counts), and **never sent to Overpass**: Overpass only receives the tile
  centre.
- Redis keys contain tile indexes and radius buckets, never coordinates.
- Overpass receives no identity, no account data and no medical data. Its User-Agent names
  the software only.
- Discovered hospital data is public facility data and is stored without any patient link.

## 5. Ranking

- **Distance** (default): straight-line distance (PostGIS geography, metres along the WGS84
  spheroid).
- **Suitability**: the discovery mode in `matching/discovery_mode.py` (version
  `discovery-1`). It uses distance and listed emergency capability only, with the configured
  matching weights. Unknown emergency data scores 0. Resources are not part of it. Details
  are in docs/MATCHING_ALGORITHM.md §10.
- **Emergency matching** (`/api/matching/recommendations`) is unchanged for partners. The
  result also lists `nearby_not_on_healthgrid`: unscored and not selectable, with no contact
  details stored in the run.

## 6. API

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/api/discovery/hospitals/nearby` | `hospital:search` (patients, hospital admins, verification staff) | See §2; 422 for invalid coordinates or radius; 429 when rate limited |
| GET | `/api/discovery/hospitals/{id}` | `hospital:search` | One discovered record; `partner_hospital_id` when it is linked to an approved partner (the UI redirects there) |
| GET | `/api/discovery/link-reviews` | `verification:hospital_review` | Possible duplicates (docs/HOSPITAL_DEDUPLICATION.md) |
| POST | `/api/discovery/link-reviews/{id}` | `verification:hospital_review` | `{"decision": "link" \| "keep_separate"}`; 409 if not pending |
| POST | `/api/discovery/hospitals/{id}/dispute` | `verification:hospital_review` | `{"disputed": true \| false}` |

Every review action is written to `audit_logs` (`discovery.*`).

## 7. Configuration (backend only, nothing is exposed to React)

| Setting | Default | Purpose |
|---|---|---|
| `HOSPITAL_DISCOVERY_ENABLED` | `true` | Master switch |
| `OVERPASS_API_URL` | `https://overpass-api.de/api/interpreter` | Provider endpoint (self-host for production volume) |
| `OVERPASS_TIMEOUT_SECONDS` | `60` | Server-side query limit; the client waits 1.25× |
| `OVERPASS_MAX_RETRIES` | `1` | Retries on timeouts, connection errors, 429 and 5xx (backoff 1 s, 2 s, …) |
| `OVERPASS_USER_AGENT` | `HealthGrid/0.1 (hospital discovery; self-hosted)` | Identifies the client (usage policy) |
| `OVERPASS_MAX_REQUESTS_PER_MINUTE` | `6` | Upstream budget for the whole deployment |
| `HOSPITAL_DISCOVERY_CACHE_TTL` | `86400` | Seconds an area is reused before the next refresh |
| `HOSPITAL_DISCOVERY_BACKGROUND_REFRESH` | `true` | `false` refreshes inside the request (tests) |
| `HOSPITAL_DISCOVERY_DEFAULT_RADIUS_KM` / `_MAX_RADIUS_KM` | `25` / `50` | Allowed radii: 5, 10, 25, 50 |
| `HOSPITAL_DISCOVERY_MAX_RESULTS` | `100` | Items per response (all partners are always kept) |
| `HOSPITAL_DISCOVERY_SEARCHES_PER_MINUTE` | `30` | Per-user rate limit |

## 8. Testing

- Backend `app/tests/test_discovery.py` (29 tests). Overpass is a local HTTP stub; tests can
  never reach the real service (`conftest.py` points `OVERPASS_API_URL` at a closed port and
  disables discovery by default). It covers:
  - parsing of nodes, ways and relations; missing names and coordinates; non-hospitals;
    editor identities dropped; query building
  - tiles; duplicate decisions; the discovery mode
  - discovery without registration; validation and access
  - radius, name, emergency and facility filters
  - cache hit, reuse and expiry; provider error with retries and stale fallback; timeout;
    invalid response
  - single flight and upstream budget; background refresh never blocks; disabled mode;
    removed records
  - partner merge; the result limit keeps partners; branches stay separate
  - possible duplicate and staff review; pending names never shown; registration links an
    existing record; disputed records
  - detail page; suitability sort; matching list; no coordinates in server logs
- Frontend `NearbyHospitals.test.tsx` (11) and `Matching.test.tsx` (unregistered section).
- Live check (2026-12-19, Pune city centre, public coordinates): the background refresh
  stored 454 OpenStreetMap hospitals for the area tile, and 226 were within 5 km. The page
  showed them next to the 3 synthetic partners. A discovered detail page (an OSM `way`)
  showed its public data and source.

## 9. Limitations

- OpenStreetMap coverage and accuracy vary. Records can be outdated, mis-tagged (a clinic
  tagged as a hospital) or missing. HealthGrid shows the source and does not verify them.
- The public Overpass instance is slow and rate limited. A production deployment with real
  traffic should self-host Overpass or import an OSM extract (`OVERPASS_API_URL`).
- No city or PIN-code search: the project has no geocoder. Manual coordinates and map
  clicks are offered instead.
- Background refresh threads run inside the API process. A restart during a refresh loses
  that refresh; the next search starts a new one.
- Contact details of discovered hospitals are as mapped and are not checked.
