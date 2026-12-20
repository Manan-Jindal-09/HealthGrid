# HealthGrid — Hospital Matching Engine (Stage 6)

_Algorithm version 1.0 · last updated 2026-12-18_

The matching engine ranks the approved hospitals that can serve one of a patient's emergency
requests, explains every rank, and lets the **patient** choose where to send the request.
It is deterministic, rule-based and fully explainable. It is **not** a clinical tool.

> **Clinical safety.** Matching never diagnoses, never triages and never reads the free-text
> description or symptoms. Its score measures how well a hospital's *reported data* fits the
> request; it does not predict outcomes and does not guarantee admission or a bed on arrival.
> No hospital is assigned or accepted automatically. Every result carries the emergency notice
> ("For life-threatening emergencies, contact your local emergency services immediately…").

All weights and thresholds below are **initial engineering assumptions**, not medically
validated parameters. They live in configuration so they can be reviewed and tuned.

---

## 1. Architecture

```
POST /api/matching/recommendations          (patient, own request only)
  router.py ── thin, permission matching:run_own
    └─ service.run_matching
         1. rate limit (20 runs / 10 min / user)
         2. load own request (else 404), must be active (else 409)
         3. criteria = requirements.extract_requirements(request type, categories, extras)
         4. candidate query: approved + active hospitals, PostGIS ST_DWithin(radius),
            ownership / type filters, ordered by distance, capped at 200
         5. batch-load resources, departments, specialists for all candidates (3 queries)
         6. engine.match(criteria, facts, config, now)   ← pure Python, no I/O
              filters.check_eligibility → scoring.dimension_scores → overall_score
              → ranking_key → explanations.explain
         7. distance.estimate_routes (optional OSRM ETA for the top 5 only)
         8. store snapshot in hospital_matching_runs (append-only), log ids only
         9. return MatchingResult
```

| File (`backend/app/modules/matching/`) | Responsibility |
|---|---|
| `config.py` | Algorithm version, score tables, `MatchingConfig` loaded from settings |
| `requirements.py` | Centralised requirement mapping and aliases |
| `types.py` | Plain dataclasses: hospital/resource facts, requirement states, evaluation |
| `filters.py` | Mandatory eligibility rules |
| `scoring.py` | Dimension scores, weight renormalisation, overall score |
| `engine.py` | Orchestration of one run, ranking and tie-breaking |
| `explanations.py` | Human-readable reasons and warnings built from structured facts |
| `distance.py` | PostGIS distance expression; optional OSRM table lookup with Redis cache |
| `schemas.py` | Pydantic request/response models |
| `service.py` | Database access, authorisation, persistence, logging |
| `router.py` | Three endpoints |

The engine (`engine.py`, `filters.py`, `scoring.py`, `explanations.py`) has no database or
network access: given the same facts and the same `now`, it always returns the same result.
That is what the 37 unit tests exercise.

## 2. Input data

| Source | Used |
|---|---|
| Emergency request | `request_type`, `required_resources` (categories the patient ticked), `patient_location` (required on every request), status |
| Run options (`MatchingRequest`) | radius, hospital types, ownership types, department, specialization, extra resource types, emergency-services-only, result limit |
| Hospitals | id, name, type, ownership, city, location, `emergency_services_available`, verification status (must be `approved`), `is_active` |
| Resources (Stage 3) | type, tracking mode, `available_quantity` (generated column), total, `operational_status`, verification status, `last_updated_at`, `version`, `is_active` |
| Departments / specialists | active departments; active specialists with `availability_status` and department |

Not used: description, symptoms, additional info, contact phone, medical snapshot, patient
profile. The location comes from the request (the patient confirmed it when creating the
request); a hospital's location is public.

## 3. Requirement mapping (`requirements.py`)

1. **Request type → category** (one centralised table):

| Request type | Category added |
|---|---|
| `general_emergency` | `emergency_facilities` |
| `icu_requirement` | `icu_beds` |
| `hospital_admission` | `general_beds` |
| `oxygen_support` | `oxygen_support` |
| `ventilator_support` | `ventilators` |
| `diagnostic_assistance` | `diagnostic_equipment` |
| `other` | none (a note says no specific resource was required) |

2. **Categories ticked on the request** are added (de-duplicated).
3. **Category → resource types that satisfy it** (any one is enough):

| Category | Satisfied by |
|---|---|
| `general_beds` | `general_bed` |
| `icu_beds` | `icu_bed` (only; NICU and isolation beds are *not* substitutes) |
| `ventilators` | `ventilator` |
| `oxygen_support` | `oxygen_bed`, `oxygen_cylinder`, `oxygen_concentrator` |
| `diagnostic_equipment` | `ct_scanner`, `mri_scanner`, `x_ray`, `ultrasound` |
| `emergency_facilities` | `emergency_department` |
| `other` | nothing matchable (note added) |

4. **Extra resource types** from the run options are normalised through aliases
   (`"CT scan"`, `"computed tomography"` → `ct_scanner`; `"intensive care bed"` → `icu_bed`;
   `"mechanical ventilator"` → `ventilator`; `"ER"` → `emergency_department`, …). A specific
   type **replaces** its broader category (asking for an MRI makes "any diagnostic
   equipment" too weak). Unknown names, `ambulance_service` and `other_equipment` are
   rejected with **422** — matching never guesses.

Every requirement keeps its `source` (`request_type`, `request_resources`, `filter`) so the UI
can show where it came from.

## 4. Eligibility (`filters.py`)

Hard rules are applied before any score. A high score can never compensate for a failed rule.

**Hospital level** (in SQL): `verification_status = 'approved'`, `is_active`, inside the
radius, matching ownership/type filters.

**Each required resource** is evaluated against the hospital's active resources of a
satisfying type (the best one wins: confirmed before provisional, then larger availability):

| State | Rule | Effect |
|---|---|---|
| `confirmed` | usable (count ≥ 1 available, or status `operational`/`limited`) **and** freshness `fresh`/`aging` **and** not `disputed` | eligible |
| `provisional` | usable, but freshness `stale`/`unknown` or verification `disputed` | listed separately as "Unconfirmed availability" |
| `unavailable` | record exists, nothing usable (0 available or status `unavailable`) | excluded (`resource_none_available`) |
| `missing` | no active record of a satisfying type | excluded (`resource_no_record`) |

Missing data is **never** treated as zero and never as available: "no record" and "unknown
freshness" are separate states with separate wording.

**Stale policy** (`MATCHING_STALE_POLICY`): `provisional` (default) shows such hospitals in
their own clearly labelled list; `exclude` treats them as unavailable
(`resource_stale_excluded`, `resource_unknown_excluded`, `resource_disputed_excluded`).

**Department / specialist** (only when requested): an active department whose name contains
the text; a specialist whose specialization contains the text and whose status is `on_duty`
or `on_call` (`off_duty` does not count). When both are given, the specialist must work in
that department. Failures: `department_missing`, `specialist_unavailable`.

**Emergency services**: if an emergency-department requirement exists or
"only hospitals listing emergency services" is ticked, the hospital must list emergency
services (`no_emergency_services`). Hospital *type* is never used to infer this.

## 5. Scoring (`scoring.py`)

Six dimensions, each 0–100:

| Dimension | Default weight | Score |
|---|---:|---|
| Resource availability | 35 | Per requirement: count resource `60 + 40 × min(available, 5) / 5`; status resource `operational` 100 / `limited` 70; provisional 25. Mean over requirements. |
| Distance | 25 | `100` up to 5 km, then `100 × e^(−(d − 5) / 15)`. 20 km → 36.8, 50 km → 5.0. `null` without a location. |
| Data freshness | 15 | Per matched resource: fresh 100, aging 70, stale 20, unknown 0. Mean. |
| Verification confidence | 10 | Per matched resource: verified 100, hospital-reported 60, pending 50, disputed 0. Mean. |
| Department / specialist | 10 | Department 100 (or 0); specialist on duty 100, on call 75; mean of what was requested. `null` if nothing requested. |
| Emergency capability | 5 | Only when emergency care is required: ED operational 100 / limited 60 / provisional 30; 100 when only the "emergency services listed" filter applied. Otherwise `null`. |

**Freshness and verification are scored independently**: a fresh hospital-reported figure
is not "verified", and a verified figure can still be stale.

**Missing dimensions are renormalised**, not scored as zero:

```
overall = Σ (weight_i × score_i) / Σ weight_i      over dimensions whose score is not null
```

The response shows both the configured weight and the effective weight of every dimension.

**Ranking** (stable, deterministic): overall score ↓, availability ↓, freshness ↓,
distance ↑ (unknown last), verification ↓, name (case-insensitive), hospital id.
Confirmed and provisional hospitals are ranked separately; excluded hospitals are listed
(up to 20, nearest first) with their reasons.

### Worked examples (real run, synthetic data, ICU + oxygen request at 18.5204, 73.8567)

Department and emergency were not requested, so their weights (10 + 5) drop out and the
remaining weights become 35/85 = 0.4118, 25/85 = 0.2941, 15/85 = 0.1765, 10/85 = 0.1176.

**Rank 1 — Riverside Multispecialty (synthetic)**: ICU 6 available, oxygen beds 9, both
fresh and hospital-reported, 2.54 km.

| Dimension | Score | × effective weight |
|---|---:|---:|
| Availability: ICU min(6,5) → 100, oxygen 100 → mean 100 | 100 | 41.18 |
| Distance 2.54 km (≤ 5 km) | 100 | 29.41 |
| Freshness fresh, fresh | 100 | 17.65 |
| Verification reported, reported | 60 | 7.06 |
| **Overall** | | **95.3** |

**Riverside Care Hospital (synthetic E2E)** after its oxygen beds were added: ICU 3 available
(`60 + 40 × 3/5 = 84`), oxygen 12 (100) → availability 92; 6.71 km →
`100 × e^(−1.71/15) = 89.2`; freshness fresh + aging → 85; verification 60.
`0.4118×92 + 0.2941×89.2 + 0.1765×85 + 0.1176×60 = 37.9 + 26.2 + 15.0 + 7.1 =` **86.2**.

**Old Town Hospital (synthetic)** — provisional: both resources stale (5 h).
Availability 25 (provisional), distance 6.01 km → 93.5, freshness 20, verification 60:
`10.3 + 27.5 + 3.5 + 7.1 =` **48.4**, shown only under "Unconfirmed availability" with
"data is stale … Contact the hospital to confirm."

## 6. Distance and ETA (`distance.py`)

- **Distance**: PostGIS `ST_Distance(geography, geography)` in metres, rounded to 0.01 km,
  labelled *straight line*. Radius filter `ST_DWithin` uses the GIST index. Default radius
  50 km, capped at `MATCHING_MAX_RADIUS_KM` (200).
- **ETA** (optional): if `OSRM_BASE_URL` is set, **one** OSRM `table` request for the top
  `OSRM_MAX_ROUTES` (5) shortlisted hospitals, 2 s timeout, origin rounded to 3 decimals
  (~100 m), results cached in Redis for 300 s. Any failure, timeout or unroutable pair gives
  `eta: null` and "Travel time not available".
- ETA is **informational only and never scored** (only some hospitals get one, which would
  make scores incomparable). It is never fabricated and always labelled "no live traffic"
  (`traffic_aware: false`). Without OSRM the limitations list says routing is not
  configured. Ambulance routing remains Stage 7.

## 7. Explanations (`explanations.py`)

Generated only from the structured evaluation; every sentence maps to a fact.

- Reasons: "ICU beds: 6 beds reported available (updated 6 min ago)", "2.5 km away (straight
  line), within the preferred distance", department / specialist matches, emergency services,
  "verified by HealthGrid staff" (only if **every** matched resource is verified).
- Warnings: aging or stale data, unknown freshness, "Only 1 bed reported available for ICU
  beds; it may be taken before arrival", limited status, disputed figures, hospital-reported
  ("not independently verified"), pending verification, missing distance.
- Never: "verified" for reported data, "available now", "guaranteed", clinical language.

## 8. API

| Method | Path | Who | Result |
|---|---|---|---|
| `POST` | `/api/matching/recommendations` | patient (`matching:run_own`), own active request | 200 `MatchingResult` (new stored run) |
| `GET` | `/api/matching/recommendations/{recommendation_id}` | patient, own run | 200 stored snapshot (status refreshed) |
| `GET` | `/api/matching/requests/{emergency_request_id}` | patient, own request | 200 latest snapshot, 404 `no_matching_run` |

Errors: 401 unauthenticated; 403 other roles; 404 for another patient's request/run (never
403, so ids cannot be probed); 409 `matching_not_available` for closed requests; 422 invalid
input or unknown resource type; 429 rate limited. The snapshot response refreshes
`request_status` and `selectable` so an old run cannot be used to re-send a request.

Selecting a hospital uses the **existing** `POST /api/emergency-requests/{id}/select-hospital`
(Stage 4 state machine: `submitted → pending_hospital_review`, row lock, history, events). The
hospital still decides; nothing is accepted automatically.

## 9. Matching history

`hospital_matching_runs` (migration `0005`) stores each run: request, patient, algorithm
version, normalised criteria, the full result JSON, counts and `generated_at`. Rows are
append-only (trigger `trg_hospital_matching_runs_append_only`). This makes every
recommendation reproducible and auditable ("what did the patient see, and why"), and lets
the page reload the last result without recomputing. No coordinates of the patient, phone,
or medical text are stored in it.

## 10. Real-time awareness

The page subscribes to `public:hospital:{id}` for every listed **and excluded** hospital
(Stage 5 channels; only approved hospitals). A `resource.*` event for one of them, or a
reconnect resync, shows "Recommendations may be outdated — Availability at X changed…".
Matching is **not** re-run automatically (rate limit, and the patient should see what
changed); the patient presses "Refresh recommendations".

## 11. Security and privacy

- Patients match only their own requests; ownership checked in the service (404 otherwise).
- Responses contain public hospital data only: no description, symptoms, phone, address or
  coordinates of the patient; the stored run contains none either (tested).
- Hospital admins have no matching endpoint and cannot influence ranking beyond their own
  reported data, which is labelled with its freshness and verification.
- Inputs validated (`extra="forbid"`, bounded lengths, radius ≤ 1000 then capped, ≤ 10 extra
  types, limit 1–100 then capped at 25).
- Logs contain ids and counts only.
- Rate limit 20 runs / 10 min / user; OSRM at most one call per run, cached.

## 12. Configuration (`.env`)

| Setting | Default |
|---|---|
| `MATCHING_WEIGHT_RESOURCE_AVAILABILITY` / `_DISTANCE` / `_FRESHNESS` / `_VERIFICATION` / `_DEPARTMENT` / `_EMERGENCY` | 35 / 25 / 15 / 10 / 10 / 5 |
| `MATCHING_PREFERRED_DISTANCE_KM`, `MATCHING_DISTANCE_DECAY_KM` | 5, 15 |
| `MATCHING_DEFAULT_RADIUS_KM`, `MATCHING_MAX_RADIUS_KM` | 50, 200 |
| `MATCHING_DEFAULT_RESULTS`, `MATCHING_MAX_RESULTS`, `MATCHING_CANDIDATE_LIMIT` | 10, 25, 200 |
| `MATCHING_QUANTITY_TARGET` | 5 |
| `MATCHING_STALE_POLICY` | `provisional` (or `exclude`) |
| `MATCHING_RUNS_PER_10_MINUTES` | 20 |
| `OSRM_BASE_URL`, `OSRM_TIMEOUT_SECONDS`, `OSRM_MAX_ROUTES`, `OSRM_CACHE_SECONDS` | empty (off), 2.0, 5, 300 |

Score tables (freshness, verification, operational, provisional) are part of the algorithm
and change only together with `ALGORITHM_VERSION`.

## 13. Tests and measurements

- `app/tests/test_matching_engine.py` — 37 unit tests: mapping and aliases, every eligibility
  rule, stale/unknown/disputed handling under both policies, each dimension, the weighted
  formula, renormalisation, mandatory filters beating scores, tie-breaking, determinism,
  explanation wording (no false "verified").
- `app/tests/test_matching_api.py` — 14 integration tests: real PostGIS ranking, selection
  through the existing workflow, radius and filters, ownership (404), roles (403), 401,
  validation (422), closed request (409), privacy of response and stored run, append-only,
  rate limit, OSRM stub (one table call, cache, rounded origin), routing slow/down/unroutable,
  query count.
- `frontend/src/pages/patient/Matching.test.tsx` — 7 tests: run with filters, cards, score
  breakdown, provisional and excluded lists, map markers, comparison, send through the
  confirm dialog, live outdated banner (and no automatic re-run), empty/error/closed states.

**Performance** (local Docker PostgreSQL 16 + PostGIS, synthetic data, one run, routing off):

| Hospitals within radius | Resources | SQL queries | Time | Response |
|---:|---:|---:|---:|---:|
| 5 | 10 | 8 | — | — |
| 80 | 160 | 8 | 171 ms | 29,099 bytes |

The query count does not grow with the number of hospitals (no N+1). Timing includes the
snapshot insert; it is a single local measurement, not a benchmark.

## 14. Known limitations

- Weights and score tables are engineering assumptions; no clinical validation.
- Distance is straight-line; road ETA only when an OSRM server is configured (none is
  bundled), and without live traffic.
- Department/specialist matching is a case-insensitive text match, not a taxonomy.
- Availability can change between matching and arrival; the result is a snapshot.
- No load-awareness beyond reported availability (no forecasting, by scope).
- Candidates are capped at the 200 nearest approved hospitals within the radius.
