# HealthGrid Database Design

> **Status:** `users` and `patients` are implemented (Stage 2, migration `0002`). Every
> other table below is still a plan and is created by the stage that needs it, through
> Alembic. Alembic (`backend/alembic/versions/`) is the single source of truth;
> `database/schema.sql` is generated from it (`database/generate_schema.py`).

## 1. Conventions

- PostgreSQL 16 + PostGIS 3.5 (Docker image `postgis/postgis:16-3.5`).
- Primary keys: `uuid` (generated in Python, with `gen_random_uuid()` as the database
  default). Append-only tables use `bigint identity`.
- Emails are `citext` (case-insensitive) with a unique constraint.
- Timestamps: `timestamptz`; `created_at`, `updated_at` on mutable tables.
- Soft delete (`deleted_at`) on users, hospitals, departments, specialists, ambulances.
  History and audit tables are append-only, never deleted.
- Coordinates: `geography(Point, 4326)` with a GIST index.
- Constraint names follow `app/database/base.py::NAMING_CONVENTION`
  (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`) so migrations can be reversed reliably.
- Over-allocation is prevented with `SELECT … FOR UPDATE` row locks inside a transaction,
  plus `CHECK` constraints and an optimistic-lock `version` column.

## 2. ER diagram

```mermaid
erDiagram
  users ||--o| patients : "has profile"
  users }o--o| hospitals : "hospital_admin of"
  hospitals ||--o{ hospital_verifications : reviewed_by
  hospitals ||--o{ departments : has
  departments ||--o{ specialists : employs
  hospitals ||--o{ specialists : has
  hospitals ||--o{ resources : owns
  resources ||--o{ resource_history : logs
  patients ||--o{ emergency_requests : submits
  emergency_requests ||--o{ hospital_recommendations : produces
  hospitals ||--o{ hospital_recommendations : ranked_in
  emergency_requests ||--o{ hospital_emergency_responses : sent_to
  hospitals ||--o{ hospital_emergency_responses : answers
  users |o--o| ambulances : operates
  hospitals |o--o{ ambulances : owns
  ambulances ||--o{ ambulance_assignments : serves
  emergency_requests ||--o{ ambulance_assignments : fulfilled_by
  hospitals ||--o{ ambulance_assignments : destination
  ambulances ||--o{ ambulance_locations : tracks
  users ||--o{ audit_logs : performs
```

## 3. Enumerations

| Enum | Values |
|---|---|
| `user_role` | patient, hospital_admin, ambulance_operator, verification_staff (implemented) |
| `patient_sex` | female, male, intersex, unknown (implemented) |
| `blood_group` | A+, A-, B+, B-, AB+, AB-, O+, O- (implemented) |
| `hospital_type` | government, private |
| `hospital_verification_status` | pending, verified, rejected, suspended |
| `resource_type` | general_bed, icu_bed, ventilator, oxygen_support, diagnostic_equipment, emergency_facility, other_equipment |
| `data_verification` | hospital_reported, pending_verification, verified, disputed |
| `update_source` | hospital_portal, system_reservation, verification_staff, seed_simulated, external_api |
| `emergency_status` | submitted, matched, hospital_requested, accepted, ambulance_assigned, in_transit, arrived, completed, cancelled |
| `response_status` | pending, accepted, rejected, expired, withdrawn |
| `ambulance_status` | available, assigned, en_route_to_patient, patient_picked_up, en_route_to_hospital, arrived, out_of_service |
| `assignment_status` | proposed, accepted, declined, en_route_to_patient, patient_picked_up, en_route_to_hospital, arrived, completed, cancelled |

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

### hospitals (Stage 3)
`id uuid PK` · `name` · `registration_number UNIQUE` · `hospital_type` · `address_line` · `city` ·
`state` · `postal_code` · `phone` · `email` · `location geography(Point) NOT NULL [GIST]` ·
`has_emergency_service` · `is_24x7` · `operating_hours jsonb` ·
`verification_status DEFAULT 'pending'` · `is_simulated DEFAULT true` · `external_id` (FHIR, future) ·
timestamps · `deleted_at`.

### hospital_verifications (Stage 3)
`id uuid PK` · `hospital_id FK` · `status (pending/approved/rejected)` · `submitted_at` ·
`reviewed_by FK→users NULL` · `reviewed_at` · `notes` · `documents_ref`.

### departments (Stage 3)
`id uuid PK` · `hospital_id FK` · `code` · `name` · `is_emergency_capable` · `is_active` ·
timestamps · `deleted_at` · `UNIQUE (hospital_id, code)`.

### specialists (Stage 3)
`id uuid PK` · `hospital_id FK` · `department_id FK` · `full_name` · `specialization_code` ·
`registration_number` · `duty_status (on_duty/on_call/off_duty)` · `schedule jsonb` ·
timestamps · `deleted_at` · `INDEX (hospital_id, specialization_code, duty_status)`.

### resources (Stage 3)
`id uuid PK` · `hospital_id FK` · `department_id FK NULL` · `resource_type` · `name` ·
`total` · `occupied` · `reserved` · `out_of_service` ·
`available GENERATED ALWAYS AS (total - occupied - reserved - out_of_service) STORED` ·
`last_updated_at` · `last_updated_by FK→users` · `update_source` · `verification_status` ·
`verified_at` · `verified_by FK→users` · `version int NOT NULL` ·
`CHECK (all ≥ 0 AND occupied + reserved + out_of_service ≤ total)` ·
`UNIQUE (hospital_id, resource_type, name)` · `INDEX (resource_type, available)`.

### resource_history (Stage 3, append-only)
`id bigint PK` · `resource_id FK` · `hospital_id FK` · `changed_by FK→users` · `update_source` ·
`old jsonb` · `new jsonb` · `reason` · `changed_at` · `INDEX (resource_id, changed_at DESC)`.

### emergency_requests (Stage 4)
`id uuid PK` · `patient_id FK` · `location geography(Point) [GIST]` · `location_source (gps/manual)` ·
`address_text` · `category` · `required_department_code` · `required_specialization` ·
`needs_icu` · `needs_ventilator` · `needs_oxygen` · `other_requirements jsonb` ·
`requirement_source (category_mapping/patient_reported/clinician)` · `status` ·
`selected_hospital_id FK NULL` · `is_simulated` · timestamps · `completed_at` · `cancelled_at` ·
`INDEX (status)`.

### hospital_recommendations (Stage 6)
`id uuid PK` · `emergency_request_id FK` · `hospital_id FK` · `run_id uuid` · `rank` ·
`total_score` · `capability_score` · `availability_score` · `travel_time_score` ·
`reliability_score` · `distance_m` · `eta_seconds` · `eta_source (osrm/estimated)` ·
`is_eligible` · `rejection_reasons jsonb` · `explanation jsonb` · `weights_used jsonb` ·
`created_at` · `UNIQUE (emergency_request_id, run_id, hospital_id)`.

### hospital_emergency_responses (Stage 4/5)
`id uuid PK` · `emergency_request_id FK` · `hospital_id FK` · `status` · `responded_by FK→users` ·
`reason` · `reserved_resource_id FK→resources NULL` · `requested_at` · `responded_at` · `expires_at` ·
partial `UNIQUE (emergency_request_id, hospital_id) WHERE status IN ('pending','accepted')`.

### ambulances (Stage 7)
`id uuid PK` · `registration_number UNIQUE` · `vehicle_type (BLS/ALS)` · `owner_hospital_id FK NULL` ·
`operator_user_id FK→users UNIQUE NULL` · `status` · `current_location geography(Point) [GIST]` ·
`location_updated_at` · `has_oxygen` · `has_ventilator` · `is_simulated` · timestamps · `deleted_at`.

### ambulance_assignments (Stage 7)
`id uuid PK` · `ambulance_id FK` · `emergency_request_id FK` · `destination_hospital_id FK` ·
`status` · `route_geojson jsonb` · `eta_seconds` · `destination_change_count` ·
`proposed_at` · `accepted_at` · `picked_up_at` · `arrived_at` · `completed_at` ·
partial `UNIQUE (ambulance_id)` and `UNIQUE (emergency_request_id)` while active.

### ambulance_locations (Stage 7, append-only)
`id bigint PK` · `ambulance_id FK` · `assignment_id FK NULL` · `location geography(Point)` ·
`speed_mps` · `heading` · `accuracy_m` · `recorded_at` · `received_at` ·
`INDEX (ambulance_id, recorded_at DESC)`.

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

Session state (refresh-token families, one-time tokens, rate-limit counters) lives in
Redis, not PostgreSQL. See `docs/architecture.md` §8.4.

### PostGIS image notes

The `postgis/postgis` image also installs `postgis_topology`, `fuzzystrmatch` and
`postgis_tiger_geocoder` on first start, and adds the `tiger` and `topology` schemas to the
database `search_path`. Alembic connects with `search_path=public` and filters
`spatial_ref_sys`, so autogenerate never proposes dropping PostGIS-owned tables.
