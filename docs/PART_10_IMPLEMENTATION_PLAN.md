# Part 10: Implementation plan (automatic nearby hospital discovery)

Branch `feat/part-10-hospital-discovery`, based on `a481926` (Part 9). Written after reading
the code listed below. Everything here describes the real code, not the prompt.

## 1. What exists today (verified in code)

| Area | Where | What it does |
|---|---|---|
| Hospital records | `database/models/hospital.py` (`hospitals`) | Only registered hospitals. Each has a `registration_number`, an admin, a PostGIS `location` (geography Point 4326, GiST) and `verification_status`. |
| Patient discovery | `hospitals.service.list_public_hospitals`, `GET /api/hospitals` and `/api/hospitals/nearest` | **Only `approved` + active hospitals.** Radius filter `ST_DWithin`, distance `ST_Distance`, plus filters for department, specialist and resource category. |
| Patient map | `frontend/src/pages/patient/HospitalMapPage.tsx` | Calls the same search with a fixed 50 km radius. That is why a patient in Noida (28.631, 77.374) sees "No approved hospitals in this area": the only (synthetic) hospitals are in Pune. |
| Location | `LocationPicker`, `context/patient-location` | Device location (on a button press), manual coordinates, or the saved profile location. Coordinates are rounded to 3 decimals before any request (`approximate`). |
| Matching | `modules/matching/*` | Pure engine (filters, then scoring, then explanations). The service loads approved hospitals in the radius. ETA comes from optional OSRM (`matching/distance.estimate_routes`, Redis-cached, never scored). |
| External calls | `matching/distance.py`, `ambulances/tracking.py` | OSRM only. Uses `urllib` with a short timeout; a failure means "no data". No other external provider exists. |
| Redis | `core/redis_client`, `core/redis_keys.redis_key`, `core/rate_limit.hit` | Prefixed keys, fixed-window rate limits. |
| Audit | `modules/audit` | `audit.record` in the business transaction (Part 9). |

## 2. The gap

Patients can only find hospitals that registered and were approved. Registration exists for
**operational** participation (resources, requests, ambulances). It should not decide whether
a hospital exists on the map.

## 3. Design

### 3.1 Two categories, one listing

| Category | Stored in | Shown as | Can receive HealthGrid requests |
|---|---|---|---|
| A. Discovered | new table `discovered_hospitals` (source + external id) | `discovered_unverified` (or `registered_pending_verification` when linked to a registered hospital that is still pending; `disputed` when staff flag the record) | No |
| B. Verified partner | existing `hospitals` (`approved`, active) | `verified_partner` | Yes (existing workflow) |

The two are joined by `discovered_hospitals.linked_hospital_id`. A discovered record linked to
an approved partner is **not listed twice**. It is shown once, as the partner, with the OSM
source attached as extra provenance.

Registration and verification stay unchanged. A pending hospital is still never public through
its own record. If an external record exists for it, the public sees only that external,
public data, labelled "registered, verification pending".

### 3.2 Backend modules

New module `app/modules/discovery/`. It follows the project layout of router, schemas and
service, rather than the prompt's `app/services/` example, so it matches CLAUDE.md:

- `overpass.py`: builds the query from validated numbers only, POSTs to `OVERPASS_API_URL` with
  a timeout, a User-Agent and limited retries with exponential backoff (429/5xx/timeouts only).
  It never raises into the request; it returns a result object or a failure reason.
- `normalization.py`: pure. Converts OSM elements (node lat/lon; way/relation `center`) into
  `NormalizedHospital`, with the external id `osm:<type>:<id>`. Only tags on a whitelist are
  kept. Missing values stay `None`. Elements without coordinates are dropped.
- `deduplication.py`: pure scoring of name and distance, used by `linking.py` (DB) to link
  discovered records to registered hospitals conservatively (§3.4).
- `cache.py`: area tiles and freshness markers in Redis, a per-area single-flight lock, and a
  global upstream budget (requests per minute).
- `service.py`: `nearby()` (refresh if needed, then a PostGIS query that merges partners and
  discovered records, with optional OSRM for a shortlist), `get_discovered()`, the review
  actions, and discovered hospitals for matching.
- `router.py`: `GET /api/discovery/hospitals/nearby`, `GET /api/discovery/hospitals/{id}`, and
  verification-staff endpoints for link review.

### 3.3 Caching (the database is the long-term cache)

- A search point is mapped to a **tile**: 0.05° (~5.5 km) cells. Overpass is queried for the
  tile centre with radius = requested radius + the tile's half-diagonal. So **the patient's
  exact location is never sent to Overpass**, and nearby patients share one upstream request.
- Results are upserted into `discovered_hospitals`. They are public facility data, not patient
  data.
- Redis keeps `discovery:area:<tile>:<radius>` = fetched-at, with a TTL of
  `HOSPITAL_DISCOVERY_CACHE_TTL` (default 24 h). A fresh marker for an equal or larger radius
  means "no upstream call". The listing then comes from PostGIS.
- Concurrency: `SET NX` lock per tile (single flight), plus a global budget of
  `OVERPASS_MAX_REQUESTS_PER_MINUTE`. A caller that cannot refresh uses the stored data.
- Overpass down: stored records are served with `provider_status = stale` (or `unavailable` when
  there is nothing stored), plus the last successful refresh time. "Fresh" is never claimed.
- Records that a successful refresh no longer returns get `removed_from_source_at` and are hidden.

### 3.4 Deduplication (conservative)

1. An existing link (`linked_hospital_id`) wins.
2. Official identifier: OSM in India has no trustworthy, consistently mapped registration id.
   The hook stays in place, but nothing is linked on it (documented).
3. Automatic link only when the normalised names are **equal** (lower-case, punctuation removed,
   generic words like "hospital" removed) **and** the distance is ≤ 150 m.
4. A similar name (token overlap ≥ 0.5 or containment) within 500 m becomes
   `possible_duplicate`. Both stay listed, with a note. Verification staff confirm or dismiss.
5. Anything else, including the same brand farther away (branches), stays separate.

Linking runs after every Overpass upsert and when a hospital registers or changes its
name or location.

### 3.5 Ranking

- Discovery stays separate from recommendation.
- **Matching runs** (emergency requests) are unchanged for partners: same filters, weights and
  `ALGORITHM_VERSION`. The result gains `nearby_not_on_healthgrid`: discovered hospitals in the
  radius, nearest first, **not scored**, labelled "resource availability unknown, cannot
  receive a request through HealthGrid". This is honest: the engine's resource hard filters
  could never confirm a resource for them.
- **Discovery page "Sort by suitability"**: a documented discovery mode in `matching/` that
  reuses `scoring.distance_score` and the configured distance and emergency weights, on the
  dimensions known for *every* hospital:
  - distance
  - listed emergency capability, where unknown scores 0, so missing data never helps
  
  Resources are not part of this score. Partner resource summaries are shown beside it, never
  mixed in. Every row explains its score.

### 3.6 Frontend

- "Hospital map" becomes **"Nearby hospitals"**. On opening, it asks for location once (if the
  browser permission is not already denied). Other inputs: manual coordinates, a click on the
  map, a radius of 5/10/25/50 km, a name search, a facility filter, and sort by distance or
  suitability.
- Different markers (shape, colour and legend text) for discovered, pending and verified
  partner hospitals. Cards show source, status, last refresh and "Resource availability
  unknown". There is a provider status banner (fresh, cached, stale, unavailable).
- A new detail page `/patient/discovered-hospitals/:id`. Partners keep their existing page.
- The matching page lists "Nearby hospitals not on HealthGrid".
- Verification area: "Possible duplicates" page (confirm the link or keep separate).
- City/PIN search is **not** built: the project has no geocoder, and adding Nominatim would be a
  second external dependency with its own usage policy. Map click and manual coordinates
  cover this. It is listed as a limitation.

### 3.7 Database (migration 0008)

`discovered_hospitals`:
- id, source, external_id (unique together), name, normalized_name
- location geography (GiST)
- address, city, state, country, postcode, phone, website
- facility_type, emergency, specialties
- external_metadata JSONB, data_quality
- source_updated_at, first_discovered_at, last_seen_at, removed_from_source_at
- link_status, linked_hospital_id (FK), candidate_hospital_id (FK), linked_at, linked_by
- is_disputed, is_simulated, created_at, updated_at

Plus `hospital_matching_runs` is unchanged. Previous migrations are not touched.

## 4. Settings

`HOSPITAL_DISCOVERY_ENABLED`, `OVERPASS_API_URL`, `OVERPASS_TIMEOUT_SECONDS`,
`OVERPASS_MAX_RETRIES`, `OVERPASS_USER_AGENT`, `OVERPASS_MAX_REQUESTS_PER_MINUTE`,
`HOSPITAL_DISCOVERY_CACHE_TTL`, `HOSPITAL_DISCOVERY_DEFAULT_RADIUS_KM` (25),
`HOSPITAL_DISCOVERY_MAX_RADIUS_KM` (50), `HOSPITAL_DISCOVERY_MAX_RESULTS`. These are backend
only; nothing is exposed to React.

## 5. Security and privacy

- Only rounded tile centres go to Overpass. No identity and no medical data.
- Cache keys contain tile indexes, never the patient's point.
- Logs contain the tile and counts, never coordinates.
- Patient coordinates are not stored.
- The endpoint needs `hospital:search`. It is rate limited per user and validated
  (lat −90..90, lon −180..180, radius one of 5/10/25/50).
- External data is labelled with its source and attribution ("© OpenStreetMap contributors",
  ODbL). It is never shown as verified.

## 6. Testing plan

- Backend: parser (node, way, relation, missing name, missing coordinates), normalisation,
  dedupe scoring, linking (auto, possible, branch kept apart), PostGIS radius and distance,
  cache hit, miss and expiry, single flight, Overpass timeout, error and retry, stale
  fallback, validation, status mapping, the matching `nearby_not_on_healthgrid` list,
  discovery suitability mode, review endpoints, and audit.
- Frontend: permission granted and denied, manual location, radius change, markers and
  legend, discovered vs partner card, unknown resources, provider-unavailable and cached
  banners, detail page.
- Journeys 1–6 from the prompt as API journeys (Overpass mocked), plus a browser check.
- One live Overpass call with a public city-centre point (no patient data), to verify the
  real integration.
