# Hospital deduplication and linking (Part 10)

A hospital can exist twice: as an external map record (`discovered_hospitals`) and as a
registered HealthGrid hospital (`hospitals`). Patients must see **one** listing per
facility. A wrong merge is worse than a duplicate: it would hide a real hospital, or show
one hospital's HealthGrid data under another's name. So the rules are conservative, and
anything uncertain goes to a person.

Code: `backend/app/modules/discovery/deduplication.py` (pure decision),
`linking.py` (database), `service.py` (listing merge and staff review).

## 1. Matching hierarchy

| Step | Rule | Result |
|---|---|---|
| 1 | The record already has `linked_hospital_id` | Kept. Never re-decided automatically |
| 2 | A trustworthy official identifier | **Not used today.** OpenStreetMap has no consistently mapped Indian hospital registration number, so matching on `ref` or similar tags would be guesswork. The hook is documented here; nothing links on it |
| 3 | Normalised names **identical** and ≤ **150 m** apart | `linked` automatically (`link_method = automatic`) |
| 4 | Identical names 150–500 m apart, **or** one name's words contained in the other's, **or** word overlap (Jaccard) ≥ 0.5, all within **500 m** | `possible_duplicate`, with `candidate_hospital_id`. Both stay listed, and verification staff decide |
| 5 | Anything else | Different facilities. The same brand farther away is a different branch |

If two registered hospitals both qualify for step 3, the record becomes a
`possible_duplicate` (nearest candidate) instead of being linked.

**Name normalisation** (`normalization.name_tokens`): Unicode accents removed, lower case,
`&` becomes "and", punctuation removed. Only very generic words are dropped: hospital(s),
the, pvt, ltd, private, limited, and. Words such as "medical", "centre", "heart" or a
locality stay, so "Sunrise Hospital" and "Sunrise Heart Institute" are only *possible*
duplicates, never an automatic link.

Distances are PostGIS geography distances built from coordinates (a loaded WKB element
would be bound as geometry and give degrees; see bug B-46).

## 2. When linking runs

- After every successful Overpass refresh, for records that are still `unlinked`.
- When a hospital registers (`hospitals.service.register_hospital`), and when a hospital
  changes its name or location (`update_own_hospital`). Records flagged against that
  hospital are re-checked: if the name no longer matches, the flag is cleared.
- Records a person decided on (`linked` by staff, `not_duplicate`) are never changed
  automatically.

## 3. What patients see

| Discovered record | Linked hospital | Listing |
|---|---|---|
| `linked` | approved and active | **One** item, `kind = partner`, `verified_partner`; `sources` = `healthgrid` + the map record |
| `linked` | pending, under review or changes requested | The map record, `registered_pending_verification`; HealthGrid data stays private until approval |
| `linked` | rejected or inactive | The map record, `discovered_unverified` (the reason stays private) |
| `possible_duplicate` | candidate approved | Both items. The map record says "May be the same hospital as HealthGrid partner X (under review)" |
| `possible_duplicate` | candidate not approved | Both items. **No candidate name** (pending hospitals are never public) |
| any, `is_disputed` | — | `disputed`, still listed, with a warning |

Inside one listing, two external objects with the same normalised name within 150 m (for
example a node and the building outline) are shown once: the more complete record is kept.
Nothing is deleted.

## 4. Staff review

- **Verification → Possible duplicates** (`/verification/duplicates`), API
  `GET /api/discovery/link-reviews`.
- **Same hospital**: the record becomes `linked` (`link_method = verification_staff`,
  `linked_by`, `linked_at`), so it is shown once.
- **Keep separate**: `not_duplicate`. The pair is not suggested again.
- A record can be flagged `disputed` (closed, not a hospital…) with
  `POST /api/discovery/hospitals/{id}/dispute`.
- Every decision is in `audit_logs`: `discovery.hospital_linked` (automatic, system actor),
  `discovery.possible_duplicate`, `discovery.link_confirmed`, `discovery.link_dismissed`,
  `discovery.record_disputed`. Verification staff can read these in *Verification activity*,
  and hospital admins in their own *Activity log* (scoped by `hospital_ids`).

## 5. Tests

`backend/app/tests/test_discovery.py`:
- `test_name_normalisation_and_duplicate_decisions`
- `test_approved_partner_is_listed_once_with_both_sources`
- `test_same_brand_far_away_stays_separate`
- `test_possible_duplicate_is_reviewed_by_staff`
- `test_pending_candidate_names_are_never_shown`
- `test_registration_links_existing_record_and_approval_merges_it`
- `test_disputed_records_are_labelled`

Frontend: `NearbyHospitals.test.tsx` → *Possible duplicate review*.
