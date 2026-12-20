# HealthGrid matching algorithm (version 1.1)

This document describes the hospital recommendation engine exactly as it is implemented
in `backend/app/modules/matching/` (Stage 6, reviewed in Stage 9). It is **not** a
clinical decision tool. The engine does not diagnose and does not triage. It never
assigns a patient to a hospital: the patient chooses, and the hospital accepts or
declines.

The weights and score tables are **engineering assumptions**. Nobody has validated them
clinically or measured them against real outcomes. The Stage 9 sensitivity analysis
below uses synthetic scenarios only. It checks the *properties* of the rules (missing
data never helps, hard filters cannot be outscored, ties are deterministic). It does
**not** show that the weights are medically optimal.

## 1. Pipeline

```
emergency request (non-diagnostic category + patient-selected resource categories)
  -> requirements          requirements.py   (category/type -> resource types)
  -> candidate hospitals   service.py        (approved + active, within radius, PostGIS)
  -> hard filters          filters.py        (eligible / provisional / excluded)
  -> dimension scores      scoring.py        (0-100 per dimension, or "not applicable")
  -> weighted mean         scoring.py        (re-normalised over applicable dimensions)
  -> ranking               engine.py         (score, then deterministic tie-breaks)
  -> explanations          explanations.py   (each sentence backed by a structured fact)
  -> stored run            hospital_matching_runs (append-only; no coordinates/phone/text)
```

The engine (`engine.py`, `filters.py`, `scoring.py`, `explanations.py`) is pure: no
database, network or clock access. `now` is passed in. All I/O happens in `service.py`
(database, PostGIS distance) and `distance.py` (optional OSRM ETA).

## 2. Hard eligibility filters (before any scoring)

A hospital is a candidate only if `verification_status = approved` and `is_active`,
and it lies within the search radius (`ST_DWithin` on `geography`). The default radius
is 50 km and the maximum is 200 km.

For each candidate, `filters.check_eligibility` classifies every requirement:

| State | Meaning | Effect |
|---|---|---|
| `confirmed` | Usable, updated recently (fresh or aging), not disputed | Can be eligible |
| `provisional` | Usable, but the data is stale, has an unknown age, or is disputed | Listed separately as **provisional**, never "confirmed" |
| `unavailable` | Records exist, but none reports availability | **Excluded** (`resource_none_available`, …) |
| `missing` | No record of that resource at the hospital | **Excluded** (`resource_missing`) |

Further exclusions:
- `no_emergency_services`: the request needs emergency care, but the hospital does not
  list emergency services.
- `department_missing`: a department was requested, but the hospital has none that
  matches.
- `specialist_unavailable`: a specialisation was requested, but no specialist is on duty
  or on call.

Hospitals that pass are put in one of three groups: eligible, provisional or excluded.
Scores are computed for eligible and provisional hospitals only. An excluded hospital
never receives a score, so a high score can never override a failed mandatory
requirement. `MATCHING_STALE_POLICY=exclude` turns provisional into excluded.

Missing data is **never** treated as zero availability and **never** as available.

## 3. Dimension scores (each 0–100, higher is better)

| Dimension | Formula | Not applicable when |
|---|---|---|
| Resource availability | Mean over the requirements. Confirmed count resource: `60 + 40 × min(available, target) / target` (target `MATCHING_QUANTITY_TARGET`, default 5). Confirmed facility: operational 100, limited 70, unavailable 0. Provisional: 25 | never (there is always at least one requirement) |
| Distance | `100` up to the preferred distance (5 km), then `100 × exp(-(d − 5) / 15)`: 10 km → 71.7, 20 km → 36.8, 50 km → 5.0 | **only** when no hospital in the run has a distance (see §5) |
| Freshness | Mean over the matched resources: fresh 100, aging 70, stale 20, unknown 0 | no matched resource has a timestamp |
| Verification | Mean over the matched resources: verified 100, hospital-reported 60, pending verification 50, disputed 0 | no matched resource |
| Department / specialist | Mean of: department matched (100/0); specialist on duty 100, on call 75, otherwise 0 | neither a department nor a specialisation was requested |
| Emergency capability | ED operational 100, limited 60, unavailable 0, provisional 30. 100 if only the "emergency services" filter was set | the request does not need emergency care |

Freshness and verification are separate fields and separate dimensions. Neither is
derived from the other.

## 4. Weights and the weighted mean

| Dimension | Setting | Default weight |
|---|---|---:|
| Resource availability | `MATCHING_WEIGHT_RESOURCE_AVAILABILITY` | 35 |
| Distance | `MATCHING_WEIGHT_DISTANCE` | 25 |
| Freshness | `MATCHING_WEIGHT_FRESHNESS` | 15 |
| Verification | `MATCHING_WEIGHT_VERIFICATION` | 10 |
| Department / specialist | `MATCHING_WEIGHT_DEPARTMENT` | 10 |
| Emergency capability | `MATCHING_WEIGHT_EMERGENCY` | 5 |
| **Total** | | **100** |

**One normalisation rule.** Each weight is a percentage between 0 and 100, and the six
must add up to 100 (±0.01). `Settings._validate_matching_weights` enforces this, and the
application refuses to start otherwise (Stage 9, finding M-1). For one hospital, the
overall score is the weighted mean over the dimensions that apply:

```
overall = Σ (w_d × s_d) / Σ w_d      for every applicable dimension d
```

This re-normalisation is fair because "not applicable" means the request did not ask
for that dimension. For example, nothing was asked about departments, so no hospital
gets a department score. The dimension is then left out for every hospital in the run
in the same way. A dimension that is constant across hospitals (for example emergency
capability = 100 when only the filter was set) shifts every score by the same weighted
amount. It never changes the order.

## 5. Stage 9 review findings and changes

| Id | Finding | Decision |
|---|---|---|
| M-1 | The weights were each limited to 0–100, but nothing checked their sum. Weights adding up to 130 would still rank, but the explanation percentages would be wrong. | **Fixed.** The sum must be 100, enforced at startup (`test_config.py`). |
| M-2 | A hospital without a distance (missing coordinates) was scored without the distance dimension. That raised its score above nearer hospitals in the same run, so missing data *helped*. | **Fixed (algorithm 1.1).** When at least one hospital in the run has a distance, a missing distance scores 0. Distance is "not applicable" only if nobody has one. Test: `test_missing_distance_never_beats_a_known_one`. |
| M-3 | A stored run recorded only the algorithm version, not the weights in force, so two runs with different `.env` weights could not be told apart. | **Fixed.** `config_version = "<ALGORITHM_VERSION>+<8-hex sha256 of weights, parameters and score tables>"`. It is stored in `hospital_matching_runs.config_version`, returned by the API, shown in the patient UI and recorded in the `matching.run_generated` audit event. |
| R-1 | A provisional requirement lowers availability (25) and, if stale, freshness (20). Is that double counting? | **Kept on purpose.** The two dimensions measure different things: *is it usable?* and *how old is the figure?* Provisional hospitals are also listed apart from eligible ones, so they never outrank a confirmed hospital. |
| R-2 | A department/emergency dimension that is constant across a run. | **No change.** It is a monotone shift and the order is unchanged (§4). |
| R-3 | Tie-breaking. | **Correct.** Order: score ↓, availability ↓, freshness ↓, distance ↑ (missing last), verification ↓, name (case-insensitive), id. Fully deterministic (`test_identical_hospitals_tie_break_deterministically`). |

The default weights were **kept**:
- In every synthetic scenario the nearest confirmed hospital ranks first under all four
  weight sets.
- Changing the weights moves the expected cases in the expected direction.
- No alternative set fixed a problem the defaults had.
- Without outcome data there is no evidence that would justify another choice.

## 6. Synthetic sensitivity analysis

`backend/app/modules/matching/sensitivity.py` (pure, fixed ids and clock). Run it with:

```powershell
cd backend
.\venv\Scripts\python.exe -m app.cli matching-sensitivity
```

The report output is saved in `docs/matching_sensitivity_report.txt`. Request: ICU care +
Cardiology department + Cardiologist. Nine synthetic hospitals:

| Id | Scenario |
|---|---|
| A | Near (2 km), confirmed, fresh, verified |
| B | Distant (25 km), fresher, more beds |
| C | Near (1.5 km), stale data (5 h) |
| D | Near (1 km), **no cardiology department** |
| E | Partial availability (1 ICU bed), aging data |
| F | Hospital-reported only (no verification) |
| G | Stronger capability (10 beds, specialist on duty) but 18 km |
| H1/H2 | Identical facts (tie) |

Results with the four weight sets (eligible ranking, score):

| Rank | default 35/25/15/10/10/5 | distance-heavy 25/40/15/10/5/5 | availability-heavy 50/15/15/10/5/5 | data-quality-heavy 30/20/25/15/5/5 |
|---:|---|---|---|---|
| 1 | A 92.8 | A 95.1 | A 90.9 | A 94.3 |
| 2 | F 88.6 | F 90.9 | G 90.8 | H1 90.5 |
| 3 | H1 88.0 | H1 87.5 | H1 88.1 | H2 90.5 |
| 4 | H2 88.0 | H2 87.5 | H2 88.1 | F 88.0 |
| 5 | G 84.7 | E 83.5 | B 87.7 | G 87.8 |
| 6 | E 80.5 | G 75.6 | F 86.7 | B 83.8 |
| 7 | B 79.3 | B 68.3 | E 76.7 | E 80.0 |
| Provisional | C 58.4 | C 67.0 | C 47.2 | C 54.6 |
| Excluded | D (`department_missing`) | D | D | D |

Observations (synthetic; they describe the rules, not real-world quality):
- **Hard filters are independent of the weights.** D is excluded and C is provisional
  under every set. C is never listed as confirmed, even with a distance-heavy set.
- **Stable top choice.** A ranks first in all four sets.
- **Expected trade-offs.** G (stronger but farther) moves from 6th to 2nd when
  availability dominates. B (distant) is last when distance dominates.
- **Missing verification costs.** F loses 40 verification points against A; it drops to
  4th–6th when data quality weighs more.
- **Ties** H1/H2 keep the same order under every set and every input order.
- **Missing distance** (separate pool, M-2): the hospital with an unknown distance
  (66.5) now ranks below an identical one 40 km away (69.0).

Run the tests with:

```powershell
.\venv\Scripts\python.exe -m pytest app/tests/test_matching_sensitivity.py app/tests/test_matching_engine.py -q
```

## 7. Explanations and ETA

- Every explanation sentence comes from a structured fact (a requirement state, a
  dimension score, a department match).
- An explanation never says "verified" unless every matched resource is verified.
- Explanations never use clinical wording, the request description or the symptoms.
- The result carries `algorithm_version` and `config_version`. The patient UI shows
  `config_version`.
- ETA is optional. It comes from OSRM road routing when `OSRM_BASE_URL` is set, and only
  for the top results. ETA is never scored and never fabricated. It is labelled
  "no live traffic" (`traffic_aware` is always false).

## 8. Changing the algorithm

1. Weights: change `MATCHING_WEIGHT_*` in `.env`. They must add up to 100.
   `config_version` changes automatically.
2. Score tables or formulas: edit `matching/config.py` / `scoring.py` **and** bump
   `ALGORITHM_VERSION`. Update this document and the sensitivity tests.
3. Requirement mapping: `matching/requirements.py` only, plus `resources/catalogue.py`
   for new resource types.

## 9. Limitations

- The weights and tables are assumptions. They have no clinical validation and no outcome
  data behind them.
- Distance is the straight-line distance in the radius filter and the score. Road ETA is
  shown for information only.
- Hospital data is self-reported unless verification staff verified it. Freshness shows
  its age; it does not show its accuracy.
- All demo hospitals are synthetic (`is_simulated`). There are no real hospital
  integrations.

## 10. Discovered hospitals and the discovery mode (Part 10)

Part 10 lists hospitals found in OpenStreetMap that never registered with HealthGrid
(docs/HOSPITAL_DISCOVERY.md). They have **no resource data**. The weights, score tables and
`ALGORITHM_VERSION` (1.1) of the matching engine are unchanged.

**Emergency matching** (`POST /api/matching/recommendations`):
- Partners are filtered, scored and ranked exactly as before.
- Discovered hospitals are **not** passed through the engine. Its resource hard filters
  could only mark them "missing", which would be misleading. A score built without resources
  would compare them on different dimensions than partners.
- Instead, the result has a separate `nearby_not_on_healthgrid` list: nearest first,
  unscored, not selectable, with no contact details stored in the run. It is explained as
  "resource availability unknown, cannot receive a request through HealthGrid".
- A discovered hospital therefore never appears as eligible and never gets an availability
  score. Missing data never raises anything.

**Discovery page, "sort by suitability"** (`matching/discovery_mode.py`, `discovery-1`):

```
suitability = (w_distance × distance_score + w_emergency × emergency_score) / (w_distance + w_emergency)
```

- `distance_score` is the engine's formula (§3).
- `emergency_score` is 100 when emergency services are listed (a partner's profile, or the
  external `emergency=yes` tag), otherwise 0. **Unknown scores 0**, like the 1.1 missing-data
  rule.
- Only these two dimensions are known for *every* hospital. Using them alone means a
  discovered hospital is neither rewarded nor silently penalised for resource data it cannot
  have. Partners show their hospital-reported availability *beside* the score, not inside it.
- With the default weights (25 and 5), distance dominates. A listed emergency department
  moves a hospital ahead of a slightly nearer one with no or unknown emergency information.
- Every item carries a plain-language explanation, including "Bed, ICU and other resource
  availability is not part of this score."
- Tests: `test_discovery_mode_never_rewards_unknown_data`,
  `test_suitability_sort_uses_distance_and_listed_emergency_only`,
  `test_matching_lists_unregistered_hospitals_separately`.

This mode orders a list; it is not a recommendation and has no clinical validation.
