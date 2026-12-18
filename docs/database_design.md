# HealthGrid Database Design

> **Status:** implemented: `users`, `patients` (Stage 2, `0002`), the Stage 3 hospital and
> resource tables (`0003`) and the Stage 4 emergency request tables (`0004`). Tables marked with a later stage are
> still a plan and are created by the stage that needs it, through Alembic. Alembic (`backend/alembic/versions/`) is the single source of truth;
> `database/schema.sql` is generated from it (`database/generate_schema.py`).

## 1. Conventions

- PostgreSQL 16 + PostGIS 3.5 (Docker image `postgis/postgis:16-3.5`).
- Primary keys: `uuid` (generated in Python, with `gen_random_uuid()` as the database
  default). Append-only tables use `bigint identity`.
- Emails are `citext` (case-insensitive) with a unique constraint.
- Timestamps: `timestamptz`; `created_at`, `updated_at` on mutable tables.
- Soft delete (`deleted_at`) on users, departments and specialists (later: ambulances);
  hospitals and resources are deactivated with `is_active` instead.
  History and audit tables are append-only, never deleted.
- Coordinates: `geography(Point, 4326)` with a GIST index.
- Constraint names follow `app/database/base.py::NAMING_CONVENTION`
  (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`) so migrations can be reversed reliably.
- Over-allocation is prevented with `SELECT … FOR UPDATE` row locks inside a transaction,
  plus `CHECK` constraints and an optimistic-lock `version` column.
- Audit/history tables are append-only twice over: the API has no update or delete route,
  and a trigger (`reject_audit_modification()`) rejects `UPDATE` and `DELETE` on them.

## 2. ER diagram

```mermaid
erDiagram
  users ||--o| patients : "has profile"
  users }o--o| hospitals : "hospital_admin of (FK, Stage 3)"
  hospitals ||--o{ hospital_verification_reviews : "verification history"
  users ||--o{ hospital_verification_reviews : "acted (admin or staff)"
  hospitals ||--o{ departments : has
  departments ||--o{ specialists : "employs (same hospital, composite FK)"
  hospitals ||--o{ specialists : has
  hospitals ||--o{ healthcare_resources : owns
  healthcare_resources ||--o{ healthcare_resource_history : "every change"
  healthcare_resources ||--o{ resource_verification_reviews : "verification audit"
  patients ||--o{ emergency_requests : "submits (Stage 4)"
  hospitals |o--o{ emergency_requests : "receives (Stage 4)"
  emergency_requests ||--o{ emergency_request_history : "status timeline"
  emergency_requests ||--o{ hospital_recommendations : "produces (Stage 6)"
  hospitals ||--o{ hospital_recommendations : ranked_in
  users ||--o| ambulance_operators : "operator profile (Stage 7)"
  hospitals ||--o{ ambulance_operators : "fleet crew"
  hospitals ||--o{ ambulances : "owns fleet"
  ambulance_operators |o--o| ambulances : crews
  ambulances ||--o{ ambulance_assignments : serves
  ambulance_operators ||--o{ ambulance_assignments : drives
  emergency_requests ||--o{ ambulance_assignments : fulfilled_by
  ambulance_assignments ||--o{ ambulance_assignment_history : "status timeline"
  ambulance_assignments ||--o{ ambulance_location_history : "thinned GPS trail"
```

## 3. Enumerations

| Enum | Values |
|---|---|
| `user_role` | patient, hospital_admin, ambulance_operator, verification_staff (implemented) |
| `patient_sex` | female, male, intersex, unknown (implemented) |
| `blood_group` | A+, A-, B+, B-, AB+, AB-, O+, O- (implemented) |
| `hospital_type` | general_hospital, multispecialty_hospital, super_specialty_hospital, clinic, medical_college_hospital, government_hospital, other (implemented) |
| `hospital_ownership` | government, private, trust, other (implemented) |
| `hospital_verification_status` | pending, under_review, approved, rejected, changes_requested (implemented) |
| `hospital_review_action` | submitted, review_started, approved, rejected, changes_requested, resubmitted (implemented) |
| `specialist_availability` | on_duty, on_call, off_duty (implemented) |
| `resource_category` | general_beds, icu_beds, ventilators, oxygen_support, diagnostic_equipment, emergency_facilities, other (implemented) |
| `resource_type` | general_bed, isolation_bed, icu_bed, nicu_bed, ventilator, oxygen_bed, oxygen_cylinder, oxygen_concentrator, ct_scanner, mri_scanner, x_ray, ultrasound, emergency_department, trauma_care, cath_lab, blood_bank, ambulance_service, other_equipment (implemented) |
| `resource_tracking_mode` | count, status (implemented) |
| `resource_operational_status` | operational, limited, unavailable (implemented) |
| `resource_verification_status` | hospital_reported, pending_verification, verified, disputed (implemented) |
| `resource_data_source` | hospital_admin, verification_staff, external_integration (implemented) |
| `resource_change_type` | created, availability_updated, details_updated, deactivated, reactivated (implemented) |
| `resource_verification_action` | requested, verified, disputed, reset (implemented) |
| `emergency_request_type` | general_emergency, icu_requirement, hospital_admission, oxygen_support, ventilator_support, diagnostic_assistance, other (implemented) |
| `emergency_priority` | critical, high, medium, low (patient-reported; implemented) |
| `emergency_request_status` | submitted, pending_hospital_review, accepted, declined, cancelled, completed, expired (implemented) |
| `operator_status` | available, assigned, on_trip, offline, suspended (implemented) |
| `ambulance_type` | bls, als, patient_transport, other (implemented) |
| `ambulance_capability` | basic_first_aid, oxygen, stretcher, cardiac_monitor, defibrillator, advanced_life_support, wheelchair_access (implemented; stored as an array) |
| `ambulance_status` | available, assigned, en_route_to_pickup, at_pickup, transporting, at_hospital, out_of_service (implemented) |
| `ambulance_assignment_status` | pending_operator_acceptance, accepted, rejected, en_route_to_pickup, arrived_at_pickup, patient_onboard, en_route_to_hospital, arrived_at_hospital, completed, cancelled (implemented) |

## 4. Tables

### users (implemented, Stage 2)

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | default `gen_random_uuid()` |
| `email` | `citext` NOT NULL | `uq_users_email`; stored lower-case |
| `phone` | `varchar(32)` NULL | optional |
| `password_hash` | `varchar(255)` NOT NULL | Argon2id hash; never returned by any API |
| `full_name` | `varchar(120)` NOT NULL | |
| `role` | `user_role` NOT NULL | not editable through any self-service API |
| `hospital_id` | `uuid` NULL | indexed; FK to `hospitals` is added in Stage 3 (see below) |
| `is_active` | `boolean` NOT NULL default `true` | inactive users cannot sign in or refresh |
| `is_email_verified` | `boolean` NOT NULL default `false` | stays false until email delivery exists |
| `token_version` | `integer` NOT NULL default `0` | security stamp; bumped on password change/reset and deactivation |
| `terms_accepted_at` | `timestamptz` NULL | set at self-registration |
| `last_login_at` | `timestamptz` NULL | |
| `deleted_at` | `timestamptz` NULL | soft delete; deleted users cannot sign in |
| `created_at`, `updated_at` | `timestamptz` NOT NULL default `now()` | |

Constraints: `ck_users_hospital_admin_requires_hospital CHECK ((role = 'hospital_admin') =
(hospital_id IS NOT NULL))` (a hospital admin must have exactly one hospital, other roles
none) and `ck_users_token_version_non_negative`.

**Why `hospital_id` has no foreign key yet:** the `hospitals` table belongs to Stage 3 and
placeholder hospitals are not allowed. Stage 3 adds `fk_users_hospital_id_hospitals` and the
onboarding transaction that inserts the hospital (status `pending`) and its first
administrator together, so the CHECK above is satisfied from the first insert. A
registration always creates a new hospital; it can never attach to an existing one.

### patients (implemented, Stage 2; profile fields used from Stage 4)

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `user_id` | `uuid` NOT NULL | FK → `users.id` `ON DELETE CASCADE`, `uq_patients_user_id` (one profile per user) |
| `date_of_birth` | `date` NULL | |
| `sex` | `patient_sex` NULL | |
| `blood_group` | `blood_group` NULL | |
| `emergency_contact_name` | `varchar(120)` NULL | |
| `emergency_contact_phone` | `varchar(32)` NULL | |
| `default_location` | `geography(Point, 4326)` NULL | GIST index `idx_patients_default_location` |
| `created_at`, `updated_at` | `timestamptz` | |

The row is created in the same transaction as the patient's `users` row at registration.
Only the fields a feature needs are collected; all profile fields stay empty until the
Stage 4 patient profile and location screens use them.

### hospitals (implemented, Stage 3)

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `name` | `varchar(200)` | locked after approval |
| `registration_number` | `varchar(64)` | normalised upper-case, `uq_hospitals_registration_number`; never editable through the API |
| `hospital_type`, `ownership_type` | enums | locked after approval |
| `description` | `text` NULL | |
| `email` | `citext` | private (verification correspondence) |
| `phone`, `emergency_phone`, `website` | | public once approved |
| `address_line`, `city` (indexed), `state`, `postal_code`, `country` | | |
| `location` | `geography(Point, 4326)` NOT NULL | GIST `idx_hospitals_location`; latitude/longitude read back with `ST_Y/ST_X` |
| `open_24_hours`, `operating_hours`, `emergency_services_available` | | |
| `verification_status` | enum, indexed, default `pending` | changed only by the verification workflow |
| `verification_notes`, `rejection_reason` | `text` | shared with the hospital's admins, never public |
| `submitted_at`, `verified_at`, `verified_by → users` | | |
| `is_active`, `is_simulated` | boolean | `is_simulated` labels synthetic demo data |

CHECKs: `ck_hospitals_rejection_has_reason`, `ck_hospitals_approval_has_timestamp`.
`users.hospital_id → hospitals.id` (`fk_users_hospital_id_hospitals`) completes the Stage 2
design: the CHECK `hospital_admin ⇔ hospital_id IS NOT NULL` plus this FK means every
hospital admin belongs to exactly one existing hospital.

### hospital_verification_reviews (implemented, append-only)

`id bigint identity` · `hospital_id → hospitals` · `actor_id → users` · `actor_role` ·
`action` · `previous_status` (NULL for the first submission) · `new_status` ·
`review_notes` · `rejection_reason` · `created_at`. One row for every step: submission,
review start, decision, resubmission.

### departments (implemented)

`id uuid` · `hospital_id → hospitals` (indexed) · `name citext` · `description` ·
`floor_or_location` · `is_active` · `deleted_at` (soft delete) · timestamps.
`uq_departments_id_hospital_id (id, hospital_id)` is the target of the specialists'
composite FK; the partial unique index `uq_departments_hospital_id_name … WHERE deleted_at
IS NULL` allows one live department per name per hospital (case-insensitive).

### specialists (implemented)

`id uuid` · `hospital_id → hospitals` · `department_id` · `full_name` · `specialization` ·
`qualification` · `experience_years smallint CHECK 0..70` ·
`consultation_fee numeric(10,2) CHECK ≥ 0` (INR) · `phone` (private) ·
`availability_status` (on_duty/on_call/off_duty) · `is_active` · `deleted_at` · timestamps.
`fk_specialists_department_same_hospital (department_id, hospital_id) → departments (id,
hospital_id)`: the database refuses a department of another hospital. No weekly schedule
table yet (no appointment booking in scope).

### healthcare_resources (implemented)

| Column | Notes |
|---|---|
| `id`, `hospital_id → hospitals` (indexed) | |
| `resource_type`, `category` (indexed), `tracking_mode` | category and tracking mode derived from the type by the server (catalogue in `app/modules/resources/catalogue.py`) |
| `resource_name citext`, `description`, `unit` | `uq_healthcare_resources_hospital_type_name` |
| `total_quantity`, `occupied_quantity`, `reserved_quantity`, `out_of_service_quantity` | `integer`, default 0 |
| `available_quantity` | `GENERATED ALWAYS AS (total - occupied - reserved - out_of_service) STORED`; clients can never set it |
| `operational_status` | facilities (`tracking_mode = 'status'`) only |
| `verification_status` (indexed), `data_source` | |
| `last_updated_at`, `last_updated_by → users` | drive the freshness status |
| `last_verified_at`, `verified_by → users` | |
| `version` | optimistic lock, `CHECK ≥ 1` |
| `is_active`, `is_simulated`, timestamps | |

CHECKs: every quantity `≥ 0`; `occupied + reserved + out_of_service ≤ total`
(`ck_healthcare_resources_allocations_within_total`); `ck_..._tracking_mode_fields`
(count ⇒ no status; status ⇒ status set and all quantities 0).

### healthcare_resource_history (implemented, append-only)

`id bigint identity` · `resource_id`, `hospital_id`, `changed_by → users` · `change_type` ·
`change_source` · `previous_/new_` total, occupied, reserved, out_of_service, available,
operational_status · `change_reason NOT NULL` · `resource_version` (after the change) ·
`created_at`. Indexes `(resource_id, created_at)` and `(hospital_id, created_at)`. Written in
the same transaction as the change.

### resource_verification_reviews (implemented, append-only)

`id bigint identity` · `resource_id`, `hospital_id` · `actor_id`, `actor_role` · `action`
(requested / verified / disputed / reset) · `previous_status`, `new_status` · `notes` ·
`reason` (required for disputes) · snapshot: `resource_version`, `total_quantity`,
`available_quantity`, `operational_status` · `created_at`.

### patients: Stage 4 additions (migration 0004)

`address_line`, `city`, `state`, `postal_code` and `medical_notes` (voluntary: allergies,
conditions, medication). All nullable; nothing is required to use the platform. Medical
notes are private and reach a hospital only as a per-request snapshot with consent.

### emergency_requests (implemented, Stage 4)

| Column | Notes |
|---|---|
| `id uuid` PK, `request_number varchar(20)` UNIQUE | e.g. `ER-261217-7F3K2Q` (random, unambiguous alphabet) |
| `patient_id → patients` (indexed), `hospital_id → hospitals` NULL | NULL until the patient chooses a hospital |
| `request_type`, `priority`, `status` | enums; `priority` is patient-reported, never triage |
| `description`, `symptoms_summary`, `additional_info` | optional text (≤ 1000 chars, never logged) |
| `required_resources jsonb` | list of `resource_category` values, `CHECK jsonb_typeof = 'array'` |
| `patient_location geography(Point, 4326)` NOT NULL | GIST `idx_emergency_requests_patient_location` |
| `location_address`, `contact_phone` | |
| `shares_medical_info` + `shared_age_years`, `shared_sex`, `shared_blood_group`, `shared_medical_notes` | snapshot copied from the profile only with consent |
| `idempotency_key` | `UNIQUE (patient_id, idempotency_key)`: a retried submission returns the original |
| `hospital_note`, `decline_reason`, `cancellation_reason` | |
| `responded_at`, `responded_by → users`, `expires_at`, `closed_at`, `cancelled_at`, timestamps | |

CHECKs: reviewed statuses require a hospital (`reviewed_requests_have_hospital`), declined
requires a reason, cancelled requires `cancelled_at`, age 0–130. Indexes
`(patient_id, created_at)`, `(hospital_id, status)`, `(status, expires_at)`.

### emergency_request_history (implemented, append-only)

`id bigint identity` · `emergency_request_id` · `previous_status` · `new_status` ·
`changed_by → users` (NULL = system, e.g. expiry) · `actor_role` · `change_reason` ·
`created_at`; index `(emergency_request_id, created_at)`. Protected by the
`reject_audit_modification()` trigger. (The planned separate
`hospital_emergency_responses` table was not needed: a request goes to one hospital at a
time and its decision is part of the status history.)

### hospital_matching_runs (implemented, Stage 6, append-only)
`id uuid PK` · `emergency_request_id FK → emergency_requests (CASCADE)` ·
`patient_id FK → patients (CASCADE)` · `algorithm_version varchar(16)` ·
`criteria jsonb` (normalised requirements and filters) · `result jsonb` (the full response:
ranked, provisional and excluded hospitals with scores, breakdowns, reasons and warnings) ·
`eligible_count`, `provisional_count`, `excluded_count smallint` · `generated_at`.
Indexes `(emergency_request_id, generated_at)` and `(patient_id, generated_at)`. Trigger
`trg_hospital_matching_runs_append_only` (`reject_audit_modification()`).

One row per matching run instead of the planned per-hospital `hospital_recommendations`
table: a run is always read as a whole ("what did the patient see"), the snapshot is
self-describing through `algorithm_version`, and no query needs per-hospital columns. It
holds no patient coordinates, phone or medical text. Details: `docs/matching-engine.md`.

### ambulance_operators (implemented, Stage 7)
`id uuid PK` · `user_id FK→users UNIQUE` · `hospital_id FK→hospitals NULL` (fleet) ·
`license_number` · `status operator_status` · `suspended_reason` · timestamps.
Created with the operator account (invitation registration). No medical qualifications stored.

### ambulances (implemented, Stage 7)
`id uuid PK` · `hospital_id FK` · `ambulance_number UNIQUE` · `vehicle_registration_number UNIQUE` ·
`ambulance_type` · `capacity` (CHECK 1–10) · `capabilities ambulance_capability[]` · `status` ·
`current_operator_id FK→ambulance_operators UNIQUE NULL` · `base_location geography(Point) NULL` ·
`current_location geography(Point) NULL [GIST]` · `location_accuracy_m` · `location_heading` ·
`location_speed_mps` · `location_recorded_at` · `last_location_update` (server receive time) ·
`is_simulated` · `is_active` · `version` · timestamps.

### ambulance_assignments (implemented, Stage 7)
`id uuid PK` · `emergency_request_id FK` · `hospital_id FK` (destination, dispatching hospital) ·
`ambulance_id FK` · `operator_id FK` · `assigned_by FK→users` · `pickup_location geography(Point)` ·
`destination_location geography(Point)` · `required_capabilities[]` · `status` · `dispatch_note` ·
`respond_by` · `assigned_at` · `accepted_at` · `departed_at` · `arrived_at_pickup_at` ·
`pickup_confirmed_at` · `arrived_at` · `completed_at` · `rejected_at` / `rejection_reason` ·
`cancelled_at` / `cancellation_reason` · `version` · timestamps.
Partial unique indexes `WHERE status NOT IN ('rejected','completed','cancelled')` on
`ambulance_id`, `operator_id` and `emergency_request_id`: one active trip per ambulance,
operator and request.

### ambulance_assignment_history (implemented, append-only)
`id bigint identity PK` · `assignment_id FK` · `previous_status` · `new_status` ·
`changed_by FK NULL` (NULL = system, e.g. expiry) · `actor_role` · `reason` · `created_at`.
UPDATE/DELETE blocked by the shared append-only trigger.

### ambulance_location_history (implemented, Stage 7)
`id bigint identity PK` · `ambulance_id FK` · `assignment_id FK` · `location geography(Point)` ·
`accuracy_m` · `speed_mps` · `heading` · `recorded_at` · `server_received_at` ·
`INDEX (assignment_id, recorded_at)` · `INDEX (server_received_at)` (retention purge). Thinned on write (25 m / 30 s); rows older than
`LOCATION_HISTORY_RETENTION_DAYS` are deleted by `python -m app.cli purge-locations`
(retention, the only delete allowed).

### emergency_requests: Stage 7 addition
`ambulance_requested_at timestamptz NULL`: the patient asked for an ambulance (never a dispatch).

### audit_logs (Stage 5, append-only)
`id bigint PK` · `actor_user_id FK NULL` · `actor_role` · `action` · `entity_type` · `entity_id` ·
`before jsonb` · `after jsonb` · `ip inet` · `request_id` · `created_at` ·
`INDEX (entity_type, entity_id)` · `INDEX (actor_user_id, created_at)`.

## 5. Resource reservation transaction (Stage 4/5)

```
BEGIN;
SELECT * FROM resources WHERE id = :id FOR UPDATE;   -- row lock
-- check available > 0, else 409 Conflict
UPDATE resources SET reserved = reserved + 1, version = version + 1, ... WHERE id = :id;
INSERT INTO resource_history (...);
COMMIT;
```

## 6. Migration history

| Revision | File | Purpose |
|---|---|---|
| `0001` | `20261217_0001_enable_postgis.py` | `CREATE EXTENSION IF NOT EXISTS postgis` |
| `0002` | `20261217_0002_users_and_patients.py` | `citext` extension; enums `user_role`, `patient_sex`, `blood_group`; tables `users`, `patients`; GIST index on `patients.default_location`. Downgrade drops them again (tested up → down → up). |

| `0003` | `20261217_0003_hospitals_and_resources.py` | 13 enum types; `hospitals` (GIST), FK `users.hospital_id → hospitals`, `hospital_verification_reviews`, `departments`, `specialists`, `healthcare_resources` (generated column + CHECKs), `healthcare_resource_history`, `resource_verification_reviews`; append-only trigger. Refuses to run if a user references a missing hospital (no data deleted). Tested up → down → up; `alembic check` clean. |
| `0004` | `20261217_0004_patient_portal_and_emergency_requests.py` | Patient address/medical-notes columns; enums `emergency_request_type`, `emergency_priority`, `emergency_request_status`; `emergency_requests` (GIST, idempotency unique key, CHECKs) and append-only `emergency_request_history`. Tested up → down → up; `alembic check` clean. |
| `0005` | `20261218_0005_hospital_matching_runs.py` | `hospital_matching_runs` (two indexes) and its append-only trigger. Tested up → down → up; `alembic check` clean. |
| `0006` | `20261218_0006_ambulance_coordination.py` | Enums `operator_status`, `ambulance_type`, `ambulance_capability`, `ambulance_status`, `ambulance_assignment_status`; tables `ambulance_operators`, `ambulances` (GIST), `ambulance_assignments` (partial unique indexes), append-only `ambulance_assignment_history`, `ambulance_location_history`; `emergency_requests.ambulance_requested_at`. Tested up → down → up; `alembic check` clean. |

Session state (refresh-token families, one-time tokens, rate-limit counters) lives in
Redis, not PostgreSQL. See `docs/architecture.md` §8.4.

### PostGIS image notes

The `postgis/postgis` image also installs `postgis_topology`, `fuzzystrmatch` and
`postgis_tiger_geocoder` on first start, and adds the `tiger` and `topology` schemas to the
database `search_path`. Alembic connects with `search_path=public` and filters
`spatial_ref_sys`, so autogenerate never proposes dropping PostGIS-owned tables.
