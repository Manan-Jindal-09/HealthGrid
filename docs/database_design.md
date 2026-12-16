# HealthGrid Database Design

> **Status:** planning document. Only migration `0001` (PostGIS extension) exists in
> Stage 1. Each table below is created by the stage that needs it, through Alembic.
> Alembic (`backend/alembic/versions/`) is the single source of truth.

## 1. Conventions

- PostgreSQL 16 + PostGIS 3.5 (Docker image `postgis/postgis:16-3.5`).
- Primary keys: `uuid` (generated in Python). Append-only tables use `bigint identity`.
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
| `user_role` | patient, hospital_admin, ambulance_operator, verification_staff |
| `hospital_type` | government, private |
| `hospital_verification_status` | pending, verified, rejected, suspended |
| `resource_type` | general_bed, icu_bed, ventilator, oxygen_support, diagnostic_equipment, emergency_facility, other_equipment |
| `data_verification` | hospital_reported, pending_verification, verified, disputed |
| `update_source` | hospital_portal, system_reservation, verification_staff, seed_simulated, external_api |
| `emergency_status` | submitted, matched, hospital_requested, accepted, ambulance_assigned, in_transit, arrived, completed, cancelled |
| `response_status` | pending, accepted, rejected, expired, withdrawn |
| `ambulance_status` | available, assigned, en_route_to_patient, patient_picked_up, en_route_to_hospital, arrived, out_of_service |
| `assignment_status` | proposed, accepted, declined, en_route_to_patient, patient_picked_up, en_route_to_hospital, arrived, completed, cancelled |

## 4. Tables (planned)

### users (Stage 2)
`id uuid PK` · `email citext UNIQUE NOT NULL` · `phone` · `password_hash NOT NULL` · `full_name` ·
`role user_role NOT NULL` · `hospital_id FK→hospitals NULL` · `is_active` · `last_login_at` ·
timestamps · `deleted_at`.
`CHECK ((role = 'hospital_admin') = (hospital_id IS NOT NULL))`.

### patients (Stage 4)
`id uuid PK` · `user_id FK→users UNIQUE` · `date_of_birth` · `sex` · `blood_group` ·
`emergency_contact_name` · `emergency_contact_phone` · `notes` (patient-provided) ·
`default_location geography(Point) NULL`.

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

### PostGIS image notes

The `postgis/postgis` image also installs `postgis_topology`, `fuzzystrmatch` and
`postgis_tiger_geocoder` on first start, and adds the `tiger` and `topology` schemas to the
database `search_path`. Alembic connects with `search_path=public` and filters
`spatial_ref_sys`, so autogenerate never proposes dropping PostGIS-owned tables.
