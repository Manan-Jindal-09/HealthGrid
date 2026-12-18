-- HealthGrid database schema (GENERATED - do not edit by hand).
-- Source of truth: backend/alembic/versions. Regenerate from backend/ with:
--   .\venv\Scripts\python.exe ..\database\generate_schema.py
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE EXTENSION IF NOT EXISTS postgis;

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE EXTENSION IF NOT EXISTS citext;

CREATE TYPE user_role AS ENUM ('patient', 'hospital_admin', 'ambulance_operator', 'verification_staff');

CREATE TABLE users (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    email CITEXT NOT NULL, 
    phone VARCHAR(32), 
    password_hash VARCHAR(255) NOT NULL, 
    full_name VARCHAR(120) NOT NULL, 
    role user_role NOT NULL, 
    hospital_id UUID, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    is_email_verified BOOLEAN DEFAULT false NOT NULL, 
    token_version INTEGER DEFAULT '0' NOT NULL, 
    terms_accepted_at TIMESTAMP WITH TIME ZONE, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_users PRIMARY KEY (id), 
    CONSTRAINT ck_users_hospital_admin_requires_hospital CHECK ((role = 'hospital_admin') = (hospital_id IS NOT NULL)), 
    CONSTRAINT ck_users_token_version_non_negative CHECK (token_version >= 0), 
    CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE INDEX ix_users_hospital_id ON users (hospital_id);

CREATE TYPE patient_sex AS ENUM ('female', 'male', 'intersex', 'unknown');

CREATE TYPE blood_group AS ENUM ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-');

CREATE TABLE patients (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    user_id UUID NOT NULL, 
    date_of_birth DATE, 
    sex patient_sex, 
    blood_group blood_group, 
    emergency_contact_name VARCHAR(120), 
    emergency_contact_phone VARCHAR(32), 
    default_location geography(POINT,4326), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_patients PRIMARY KEY (id), 
    CONSTRAINT fk_patients_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_patients_user_id UNIQUE (user_id)
);

CREATE INDEX idx_patients_default_location ON patients USING gist (default_location);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

CREATE TYPE hospital_type AS ENUM ('general_hospital', 'multispecialty_hospital', 'super_specialty_hospital', 'clinic', 'medical_college_hospital', 'government_hospital', 'other');

CREATE TYPE hospital_ownership AS ENUM ('government', 'private', 'trust', 'other');

CREATE TYPE hospital_verification_status AS ENUM ('pending', 'under_review', 'approved', 'rejected', 'changes_requested');

CREATE TYPE hospital_review_action AS ENUM ('submitted', 'review_started', 'approved', 'rejected', 'changes_requested', 'resubmitted');

CREATE TYPE specialist_availability AS ENUM ('on_duty', 'on_call', 'off_duty');

CREATE TYPE resource_type AS ENUM ('general_bed', 'isolation_bed', 'icu_bed', 'nicu_bed', 'ventilator', 'oxygen_bed', 'oxygen_cylinder', 'oxygen_concentrator', 'ct_scanner', 'mri_scanner', 'x_ray', 'ultrasound', 'emergency_department', 'trauma_care', 'cath_lab', 'blood_bank', 'ambulance_service', 'other_equipment');

CREATE TYPE resource_category AS ENUM ('general_beds', 'icu_beds', 'ventilators', 'oxygen_support', 'diagnostic_equipment', 'emergency_facilities', 'other');

CREATE TYPE resource_tracking_mode AS ENUM ('count', 'status');

CREATE TYPE resource_operational_status AS ENUM ('operational', 'limited', 'unavailable');

CREATE TYPE resource_verification_status AS ENUM ('hospital_reported', 'pending_verification', 'verified', 'disputed');

CREATE TYPE resource_data_source AS ENUM ('hospital_admin', 'verification_staff', 'external_integration');

CREATE TYPE resource_change_type AS ENUM ('created', 'availability_updated', 'details_updated', 'deactivated', 'reactivated');

CREATE TYPE resource_verification_action AS ENUM ('requested', 'verified', 'disputed', 'reset');

CREATE TABLE hospitals (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    registration_number VARCHAR(64) NOT NULL, 
    hospital_type hospital_type NOT NULL, 
    ownership_type hospital_ownership NOT NULL, 
    description TEXT, 
    email CITEXT NOT NULL, 
    phone VARCHAR(32) NOT NULL, 
    emergency_phone VARCHAR(32), 
    website VARCHAR(255), 
    address_line VARCHAR(255) NOT NULL, 
    city VARCHAR(100) NOT NULL, 
    state VARCHAR(100) NOT NULL, 
    postal_code VARCHAR(16) NOT NULL, 
    country VARCHAR(100) DEFAULT 'India' NOT NULL, 
    location geography(POINT,4326) NOT NULL, 
    open_24_hours BOOLEAN DEFAULT true NOT NULL, 
    operating_hours VARCHAR(255), 
    emergency_services_available BOOLEAN DEFAULT false NOT NULL, 
    verification_status hospital_verification_status DEFAULT 'pending' NOT NULL, 
    verification_notes TEXT, 
    rejection_reason TEXT, 
    submitted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    verified_at TIMESTAMP WITH TIME ZONE, 
    verified_by UUID, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    is_simulated BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_hospitals PRIMARY KEY (id), 
    CONSTRAINT ck_hospitals_approval_has_timestamp CHECK (verification_status <> 'approved' OR verified_at IS NOT NULL), 
    CONSTRAINT ck_hospitals_rejection_has_reason CHECK (verification_status <> 'rejected' OR rejection_reason IS NOT NULL), 
    CONSTRAINT fk_hospitals_verified_by_users FOREIGN KEY(verified_by) REFERENCES users (id), 
    CONSTRAINT uq_hospitals_registration_number UNIQUE (registration_number)
);

CREATE INDEX idx_hospitals_location ON hospitals USING gist (location);

CREATE INDEX ix_hospitals_city ON hospitals (city);

CREATE INDEX ix_hospitals_verification_status ON hospitals (verification_status);

ALTER TABLE users ADD CONSTRAINT fk_users_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id);

CREATE TABLE hospital_verification_reviews (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    hospital_id UUID NOT NULL, 
    actor_id UUID NOT NULL, 
    actor_role user_role NOT NULL, 
    action hospital_review_action NOT NULL, 
    previous_status hospital_verification_status, 
    new_status hospital_verification_status NOT NULL, 
    review_notes TEXT, 
    rejection_reason TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_hospital_verification_reviews PRIMARY KEY (id), 
    CONSTRAINT fk_hospital_verification_reviews_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id), 
    CONSTRAINT fk_hospital_verification_reviews_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id)
);

CREATE INDEX ix_hospital_verification_reviews_hospital_id ON hospital_verification_reviews (hospital_id);

CREATE TABLE departments (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    hospital_id UUID NOT NULL, 
    name CITEXT NOT NULL, 
    description TEXT, 
    floor_or_location VARCHAR(120), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_departments PRIMARY KEY (id), 
    CONSTRAINT fk_departments_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT uq_departments_id_hospital_id UNIQUE (id, hospital_id)
);

CREATE INDEX ix_departments_hospital_id ON departments (hospital_id);

CREATE UNIQUE INDEX uq_departments_hospital_id_name ON departments (hospital_id, name) WHERE deleted_at IS NULL;

CREATE TABLE specialists (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    hospital_id UUID NOT NULL, 
    department_id UUID NOT NULL, 
    full_name VARCHAR(120) NOT NULL, 
    specialization VARCHAR(120) NOT NULL, 
    qualification VARCHAR(200) NOT NULL, 
    experience_years SMALLINT NOT NULL, 
    consultation_fee NUMERIC(10, 2), 
    phone VARCHAR(32), 
    availability_status specialist_availability DEFAULT 'off_duty' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_specialists PRIMARY KEY (id), 
    CONSTRAINT ck_specialists_consultation_fee_non_negative CHECK (consultation_fee >= 0), 
    CONSTRAINT ck_specialists_experience_years_range CHECK (experience_years BETWEEN 0 AND 70), 
    CONSTRAINT fk_specialists_department_same_hospital FOREIGN KEY(department_id, hospital_id) REFERENCES departments (id, hospital_id), 
    CONSTRAINT fk_specialists_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id)
);

CREATE INDEX ix_specialists_department_id ON specialists (department_id);

CREATE INDEX ix_specialists_hospital_id ON specialists (hospital_id);

CREATE TABLE healthcare_resources (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    hospital_id UUID NOT NULL, 
    resource_type resource_type NOT NULL, 
    category resource_category NOT NULL, 
    tracking_mode resource_tracking_mode NOT NULL, 
    resource_name CITEXT NOT NULL, 
    description TEXT, 
    unit VARCHAR(32) NOT NULL, 
    total_quantity INTEGER DEFAULT '0' NOT NULL, 
    occupied_quantity INTEGER DEFAULT '0' NOT NULL, 
    reserved_quantity INTEGER DEFAULT '0' NOT NULL, 
    out_of_service_quantity INTEGER DEFAULT '0' NOT NULL, 
    available_quantity INTEGER GENERATED ALWAYS AS (total_quantity - occupied_quantity - reserved_quantity - out_of_service_quantity) STORED NOT NULL, 
    operational_status resource_operational_status, 
    verification_status resource_verification_status DEFAULT 'hospital_reported' NOT NULL, 
    data_source resource_data_source DEFAULT 'hospital_admin' NOT NULL, 
    last_updated_at TIMESTAMP WITH TIME ZONE, 
    last_updated_by UUID, 
    last_verified_at TIMESTAMP WITH TIME ZONE, 
    verified_by UUID, 
    version INTEGER DEFAULT '1' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    is_simulated BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_healthcare_resources PRIMARY KEY (id), 
    CONSTRAINT ck_healthcare_resources_tracking_mode_fields CHECK ((tracking_mode = 'count' AND operational_status IS NULL) OR (tracking_mode = 'status' AND operational_status IS NOT NULL AND total_quantity = 0 AND occupied_quantity = 0 AND reserved_quantity = 0 AND out_of_service_quantity = 0)), 
    CONSTRAINT ck_healthcare_resources_allocations_within_total CHECK (occupied_quantity + reserved_quantity + out_of_service_quantity <= total_quantity), 
    CONSTRAINT ck_healthcare_resources_occupied_non_negative CHECK (occupied_quantity >= 0), 
    CONSTRAINT ck_healthcare_resources_out_of_service_non_negative CHECK (out_of_service_quantity >= 0), 
    CONSTRAINT ck_healthcare_resources_reserved_non_negative CHECK (reserved_quantity >= 0), 
    CONSTRAINT ck_healthcare_resources_total_non_negative CHECK (total_quantity >= 0), 
    CONSTRAINT ck_healthcare_resources_version_positive CHECK (version >= 1), 
    CONSTRAINT fk_healthcare_resources_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_healthcare_resources_last_updated_by_users FOREIGN KEY(last_updated_by) REFERENCES users (id), 
    CONSTRAINT fk_healthcare_resources_verified_by_users FOREIGN KEY(verified_by) REFERENCES users (id), 
    CONSTRAINT uq_healthcare_resources_hospital_type_name UNIQUE (hospital_id, resource_type, resource_name)
);

CREATE INDEX ix_healthcare_resources_category ON healthcare_resources (category);

CREATE INDEX ix_healthcare_resources_hospital_id ON healthcare_resources (hospital_id);

CREATE INDEX ix_healthcare_resources_verification_status ON healthcare_resources (verification_status);

CREATE TABLE healthcare_resource_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    resource_id UUID NOT NULL, 
    hospital_id UUID NOT NULL, 
    changed_by UUID, 
    change_type resource_change_type NOT NULL, 
    change_source resource_data_source NOT NULL, 
    previous_total INTEGER, 
    new_total INTEGER NOT NULL, 
    previous_occupied INTEGER, 
    new_occupied INTEGER NOT NULL, 
    previous_reserved INTEGER, 
    new_reserved INTEGER NOT NULL, 
    previous_out_of_service INTEGER, 
    new_out_of_service INTEGER NOT NULL, 
    previous_available INTEGER, 
    new_available INTEGER NOT NULL, 
    previous_operational_status resource_operational_status, 
    new_operational_status resource_operational_status, 
    change_reason TEXT NOT NULL, 
    resource_version INTEGER NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_healthcare_resource_history PRIMARY KEY (id), 
    CONSTRAINT fk_healthcare_resource_history_changed_by_users FOREIGN KEY(changed_by) REFERENCES users (id), 
    CONSTRAINT fk_healthcare_resource_history_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_healthcare_resource_history_resource_id_healthcare_resources FOREIGN KEY(resource_id) REFERENCES healthcare_resources (id)
);

CREATE INDEX ix_healthcare_resource_history_hospital_created ON healthcare_resource_history (hospital_id, created_at);

CREATE INDEX ix_healthcare_resource_history_resource_created ON healthcare_resource_history (resource_id, created_at);

CREATE TABLE resource_verification_reviews (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    resource_id UUID NOT NULL, 
    hospital_id UUID NOT NULL, 
    actor_id UUID NOT NULL, 
    actor_role user_role NOT NULL, 
    action resource_verification_action NOT NULL, 
    previous_status resource_verification_status NOT NULL, 
    new_status resource_verification_status NOT NULL, 
    notes TEXT, 
    reason TEXT, 
    resource_version INTEGER NOT NULL, 
    total_quantity INTEGER NOT NULL, 
    available_quantity INTEGER NOT NULL, 
    operational_status resource_operational_status, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_resource_verification_reviews PRIMARY KEY (id), 
    CONSTRAINT fk_resource_verification_reviews_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id), 
    CONSTRAINT fk_resource_verification_reviews_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_resource_verification_reviews_resource_id_healthcare_7dc3 FOREIGN KEY(resource_id) REFERENCES healthcare_resources (id)
);

CREATE INDEX ix_resource_verification_reviews_hospital_id ON resource_verification_reviews (hospital_id);

CREATE INDEX ix_resource_verification_reviews_resource_id ON resource_verification_reviews (resource_id);

CREATE FUNCTION reject_audit_modification() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Rows in % are append-only and cannot be changed or deleted.',
                TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END;
        $$;

CREATE TRIGGER trg_hospital_verification_reviews_append_only BEFORE UPDATE OR DELETE ON hospital_verification_reviews FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

CREATE TRIGGER trg_healthcare_resource_history_append_only BEFORE UPDATE OR DELETE ON healthcare_resource_history FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

CREATE TRIGGER trg_resource_verification_reviews_append_only BEFORE UPDATE OR DELETE ON resource_verification_reviews FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

-- Running upgrade 0003 -> 0004

ALTER TABLE patients ADD COLUMN address_line VARCHAR(255);

ALTER TABLE patients ADD COLUMN city VARCHAR(100);

ALTER TABLE patients ADD COLUMN state VARCHAR(100);

ALTER TABLE patients ADD COLUMN postal_code VARCHAR(16);

ALTER TABLE patients ADD COLUMN medical_notes TEXT;

CREATE TYPE emergency_request_type AS ENUM ('general_emergency', 'icu_requirement', 'hospital_admission', 'oxygen_support', 'ventilator_support', 'diagnostic_assistance', 'other');

CREATE TYPE emergency_priority AS ENUM ('critical', 'high', 'medium', 'low');

CREATE TYPE emergency_request_status AS ENUM ('submitted', 'pending_hospital_review', 'accepted', 'declined', 'cancelled', 'completed', 'expired');

CREATE TABLE emergency_requests (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    request_number VARCHAR(20) NOT NULL, 
    patient_id UUID NOT NULL, 
    hospital_id UUID, 
    request_type emergency_request_type NOT NULL, 
    priority emergency_priority NOT NULL, 
    status emergency_request_status DEFAULT 'submitted' NOT NULL, 
    description TEXT, 
    symptoms_summary TEXT, 
    additional_info TEXT, 
    required_resources JSONB DEFAULT '[]'::jsonb NOT NULL, 
    patient_location geography(POINT,4326) NOT NULL, 
    location_address VARCHAR(255), 
    contact_phone VARCHAR(32) NOT NULL, 
    shares_medical_info BOOLEAN DEFAULT false NOT NULL, 
    shared_age_years SMALLINT, 
    shared_sex patient_sex, 
    shared_blood_group blood_group, 
    shared_medical_notes TEXT, 
    idempotency_key VARCHAR(64), 
    hospital_note TEXT, 
    decline_reason TEXT, 
    cancellation_reason TEXT, 
    responded_at TIMESTAMP WITH TIME ZONE, 
    responded_by UUID, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    cancelled_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_emergency_requests PRIMARY KEY (id), 
    CONSTRAINT ck_emergency_requests_reviewed_requests_have_hospital CHECK (status IN ('submitted', 'cancelled', 'expired') OR hospital_id IS NOT NULL), 
    CONSTRAINT ck_emergency_requests_decline_has_reason CHECK (status <> 'declined' OR decline_reason IS NOT NULL), 
    CONSTRAINT ck_emergency_requests_cancel_has_timestamp CHECK (status <> 'cancelled' OR cancelled_at IS NOT NULL), 
    CONSTRAINT ck_emergency_requests_required_resources_is_array CHECK (jsonb_typeof(required_resources) = 'array'), 
    CONSTRAINT ck_emergency_requests_shared_age_range CHECK (shared_age_years IS NULL OR shared_age_years BETWEEN 0 AND 130), 
    CONSTRAINT fk_emergency_requests_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_emergency_requests_patient_id_patients FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT fk_emergency_requests_responded_by_users FOREIGN KEY(responded_by) REFERENCES users (id), 
    CONSTRAINT uq_emergency_requests_request_number UNIQUE (request_number), 
    CONSTRAINT uq_emergency_requests_patient_idempotency UNIQUE (patient_id, idempotency_key)
);

CREATE INDEX idx_emergency_requests_patient_location ON emergency_requests USING gist (patient_location);

CREATE INDEX ix_emergency_requests_patient_id ON emergency_requests (patient_id);

CREATE INDEX ix_emergency_requests_patient_created ON emergency_requests (patient_id, created_at);

CREATE INDEX ix_emergency_requests_hospital_status ON emergency_requests (hospital_id, status);

CREATE INDEX ix_emergency_requests_status_expires ON emergency_requests (status, expires_at);

CREATE TABLE emergency_request_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    emergency_request_id UUID NOT NULL, 
    previous_status emergency_request_status, 
    new_status emergency_request_status NOT NULL, 
    changed_by UUID, 
    actor_role user_role, 
    change_reason TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_emergency_request_history PRIMARY KEY (id), 
    CONSTRAINT fk_emergency_request_history_changed_by_users FOREIGN KEY(changed_by) REFERENCES users (id), 
    CONSTRAINT fk_emergency_request_history_emergency_request_id_emerg_7dee FOREIGN KEY(emergency_request_id) REFERENCES emergency_requests (id)
);

CREATE INDEX ix_emergency_request_history_request_created ON emergency_request_history (emergency_request_id, created_at);

CREATE TRIGGER trg_emergency_request_history_append_only BEFORE UPDATE OR DELETE ON emergency_request_history FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

-- Running upgrade 0004 -> 0005

CREATE TABLE hospital_matching_runs (
    emergency_request_id UUID NOT NULL, 
    patient_id UUID NOT NULL, 
    algorithm_version VARCHAR(16) NOT NULL, 
    criteria JSONB NOT NULL, 
    result JSONB NOT NULL, 
    eligible_count SMALLINT NOT NULL, 
    provisional_count SMALLINT NOT NULL, 
    excluded_count SMALLINT NOT NULL, 
    generated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    CONSTRAINT pk_hospital_matching_runs PRIMARY KEY (id), 
    CONSTRAINT fk_hospital_matching_runs_emergency_request_id_emergenc_dde5 FOREIGN KEY(emergency_request_id) REFERENCES emergency_requests (id), 
    CONSTRAINT fk_hospital_matching_runs_patient_id_patients FOREIGN KEY(patient_id) REFERENCES patients (id)
);

CREATE INDEX ix_hospital_matching_runs_patient_generated ON hospital_matching_runs (patient_id, generated_at);

CREATE INDEX ix_hospital_matching_runs_request_generated ON hospital_matching_runs (emergency_request_id, generated_at);

CREATE TRIGGER trg_hospital_matching_runs_append_only BEFORE UPDATE OR DELETE ON hospital_matching_runs FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

UPDATE alembic_version SET version_num='0005' WHERE alembic_version.version_num = '0004';

-- Running upgrade 0005 -> 0006

CREATE TYPE operator_status AS ENUM ('available', 'assigned', 'on_trip', 'offline', 'suspended');

CREATE TYPE ambulance_type AS ENUM ('bls', 'als', 'patient_transport', 'other');

CREATE TYPE ambulance_status AS ENUM ('available', 'assigned', 'en_route_to_pickup', 'at_pickup', 'transporting', 'at_hospital', 'out_of_service');

CREATE TYPE ambulance_capability AS ENUM ('basic_first_aid', 'oxygen', 'stretcher', 'cardiac_monitor', 'defibrillator', 'advanced_life_support', 'wheelchair_access');

CREATE TYPE ambulance_assignment_status AS ENUM ('pending_operator_acceptance', 'accepted', 'rejected', 'en_route_to_pickup', 'arrived_at_pickup', 'patient_onboard', 'en_route_to_hospital', 'arrived_at_hospital', 'completed', 'cancelled');

CREATE TABLE ambulance_operators (
    user_id UUID NOT NULL, 
    hospital_id UUID, 
    license_number VARCHAR(40), 
    status operator_status DEFAULT 'offline' NOT NULL, 
    suspended_reason TEXT, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_ambulance_operators PRIMARY KEY (id), 
    CONSTRAINT ck_ambulance_operators_suspension_has_reason CHECK (status <> 'suspended' OR suspended_reason IS NOT NULL), 
    CONSTRAINT fk_ambulance_operators_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_ambulance_operators_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_ambulance_operators_user_id UNIQUE (user_id)
);

CREATE INDEX ix_ambulance_operators_hospital_id ON ambulance_operators (hospital_id);

CREATE TABLE ambulances (
    hospital_id UUID NOT NULL, 
    ambulance_number VARCHAR(20) NOT NULL, 
    vehicle_registration_number VARCHAR(20) NOT NULL, 
    ambulance_type ambulance_type NOT NULL, 
    capacity SMALLINT DEFAULT '1' NOT NULL, 
    capabilities ambulance_capability[] DEFAULT '{}' NOT NULL, 
    status ambulance_status DEFAULT 'available' NOT NULL, 
    current_operator_id UUID, 
    base_location geography(POINT,4326), 
    current_location geography(POINT,4326), 
    location_accuracy_m FLOAT, 
    location_heading FLOAT, 
    location_speed_mps FLOAT, 
    location_recorded_at TIMESTAMP WITH TIME ZONE, 
    last_location_update TIMESTAMP WITH TIME ZONE, 
    is_simulated BOOLEAN DEFAULT false NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    version INTEGER DEFAULT '1' NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_ambulances PRIMARY KEY (id), 
    CONSTRAINT ck_ambulances_capacity_range CHECK (capacity BETWEEN 1 AND 10), 
    CONSTRAINT ck_ambulances_accuracy_non_negative CHECK (location_accuracy_m IS NULL OR location_accuracy_m >= 0), 
    CONSTRAINT ck_ambulances_version_positive CHECK (version >= 1), 
    CONSTRAINT fk_ambulances_current_operator_id_ambulance_operators FOREIGN KEY(current_operator_id) REFERENCES ambulance_operators (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ambulances_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT uq_ambulances_ambulance_number UNIQUE (ambulance_number), 
    CONSTRAINT uq_ambulances_current_operator_id UNIQUE (current_operator_id), 
    CONSTRAINT uq_ambulances_vehicle_registration_number UNIQUE (vehicle_registration_number)
);

CREATE INDEX idx_ambulances_current_location ON ambulances USING gist (current_location);

CREATE INDEX ix_ambulances_hospital_status ON ambulances (hospital_id, status);

CREATE TABLE ambulance_assignments (
    emergency_request_id UUID NOT NULL, 
    hospital_id UUID NOT NULL, 
    ambulance_id UUID NOT NULL, 
    operator_id UUID NOT NULL, 
    assigned_by UUID NOT NULL, 
    status ambulance_assignment_status DEFAULT 'pending_operator_acceptance' NOT NULL, 
    pickup_location geography(POINT,4326) NOT NULL, 
    destination_location geography(POINT,4326) NOT NULL, 
    required_capabilities ambulance_capability[] DEFAULT '{}' NOT NULL, 
    dispatch_note TEXT, 
    respond_by TIMESTAMP WITH TIME ZONE NOT NULL, 
    assigned_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    accepted_at TIMESTAMP WITH TIME ZONE, 
    departed_at TIMESTAMP WITH TIME ZONE, 
    arrived_at_pickup_at TIMESTAMP WITH TIME ZONE, 
    pickup_confirmed_at TIMESTAMP WITH TIME ZONE, 
    arrived_at TIMESTAMP WITH TIME ZONE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    rejected_at TIMESTAMP WITH TIME ZONE, 
    rejection_reason TEXT, 
    cancelled_at TIMESTAMP WITH TIME ZONE, 
    cancellation_reason TEXT, 
    version INTEGER DEFAULT '1' NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_ambulance_assignments PRIMARY KEY (id), 
    CONSTRAINT ck_ambulance_assignments_cancellation_has_reason CHECK (status <> 'cancelled' OR cancellation_reason IS NOT NULL), 
    CONSTRAINT ck_ambulance_assignments_rejection_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL), 
    CONSTRAINT ck_ambulance_assignments_version_positive CHECK (version >= 1), 
    CONSTRAINT fk_ambulance_assignments_ambulance_id_ambulances FOREIGN KEY(ambulance_id) REFERENCES ambulances (id), 
    CONSTRAINT fk_ambulance_assignments_assigned_by_users FOREIGN KEY(assigned_by) REFERENCES users (id), 
    CONSTRAINT fk_ambulance_assignments_emergency_request_id_emergency_b332 FOREIGN KEY(emergency_request_id) REFERENCES emergency_requests (id), 
    CONSTRAINT fk_ambulance_assignments_hospital_id_hospitals FOREIGN KEY(hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_ambulance_assignments_operator_id_ambulance_operators FOREIGN KEY(operator_id) REFERENCES ambulance_operators (id)
);

CREATE INDEX ix_ambulance_assignments_hospital_status ON ambulance_assignments (hospital_id, status);

CREATE INDEX ix_ambulance_assignments_request ON ambulance_assignments (emergency_request_id, created_at);

CREATE UNIQUE INDEX uq_ambulance_assignments_active_ambulance ON ambulance_assignments (ambulance_id) WHERE status NOT IN ('rejected', 'completed', 'cancelled');

CREATE UNIQUE INDEX uq_ambulance_assignments_active_operator ON ambulance_assignments (operator_id) WHERE status NOT IN ('rejected', 'completed', 'cancelled');

CREATE UNIQUE INDEX uq_ambulance_assignments_active_request ON ambulance_assignments (emergency_request_id) WHERE status NOT IN ('rejected', 'completed', 'cancelled');

CREATE TABLE ambulance_assignment_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    assignment_id UUID NOT NULL, 
    previous_status ambulance_assignment_status, 
    new_status ambulance_assignment_status NOT NULL, 
    changed_by UUID, 
    actor_role user_role, 
    reason TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_ambulance_assignment_history PRIMARY KEY (id), 
    CONSTRAINT fk_ambulance_assignment_history_assignment_id_ambulance_fcc8 FOREIGN KEY(assignment_id) REFERENCES ambulance_assignments (id), 
    CONSTRAINT fk_ambulance_assignment_history_changed_by_users FOREIGN KEY(changed_by) REFERENCES users (id)
);

CREATE INDEX ix_ambulance_assignment_history_assignment ON ambulance_assignment_history (assignment_id, created_at);

CREATE TABLE ambulance_location_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    ambulance_id UUID NOT NULL, 
    assignment_id UUID NOT NULL, 
    location geography(POINT,4326) NOT NULL, 
    accuracy_m FLOAT, 
    speed_mps FLOAT, 
    heading FLOAT, 
    recorded_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    server_received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_ambulance_location_history PRIMARY KEY (id), 
    CONSTRAINT fk_ambulance_location_history_ambulance_id_ambulances FOREIGN KEY(ambulance_id) REFERENCES ambulances (id) ON DELETE CASCADE, 
    CONSTRAINT fk_ambulance_location_history_assignment_id_ambulance_a_db50 FOREIGN KEY(assignment_id) REFERENCES ambulance_assignments (id) ON DELETE CASCADE
);

CREATE INDEX ix_ambulance_location_history_assignment ON ambulance_location_history (assignment_id, recorded_at);

CREATE INDEX ix_ambulance_location_history_received ON ambulance_location_history (server_received_at);

ALTER TABLE emergency_requests ADD COLUMN ambulance_requested_at TIMESTAMP WITH TIME ZONE;

CREATE TRIGGER trg_ambulance_assignment_history_append_only BEFORE UPDATE OR DELETE ON ambulance_assignment_history FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

UPDATE alembic_version SET version_num='0006' WHERE alembic_version.version_num = '0005';

-- Running upgrade 0006 -> 0007

CREATE TYPE destination_change_status AS ENUM ('pending', 'approved', 'rejected', 'cancelled', 'superseded');

ALTER TABLE ambulance_assignments ADD COLUMN destination_hospital_id UUID;

ALTER TABLE ambulance_assignments ADD COLUMN destination_changed_at TIMESTAMP WITH TIME ZONE;

UPDATE ambulance_assignments SET destination_hospital_id = hospital_id;

ALTER TABLE ambulance_assignments ALTER COLUMN destination_hospital_id SET NOT NULL;

ALTER TABLE ambulance_assignments ADD CONSTRAINT fk_ambulance_assignments_destination_hospital_id_hospitals FOREIGN KEY(destination_hospital_id) REFERENCES hospitals (id);

CREATE INDEX ix_ambulance_assignments_destination_hospital_id ON ambulance_assignments (destination_hospital_id);

CREATE TABLE destination_change_requests (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    assignment_id UUID NOT NULL, 
    emergency_request_id UUID NOT NULL, 
    current_hospital_id UUID NOT NULL, 
    proposed_hospital_id UUID NOT NULL, 
    requested_by UUID NOT NULL, 
    requester_role user_role NOT NULL, 
    reason TEXT NOT NULL, 
    status destination_change_status DEFAULT 'pending' NOT NULL, 
    reviewed_by UUID, 
    reviewer_role user_role, 
    review_reason TEXT, 
    requested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    reviewed_at TIMESTAMP WITH TIME ZONE, 
    version INTEGER DEFAULT '1' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_destination_change_requests PRIMARY KEY (id), 
    CONSTRAINT ck_destination_change_requests_destination_actually_changes CHECK (proposed_hospital_id <> current_hospital_id), 
    CONSTRAINT ck_destination_change_requests_rejection_has_reason CHECK (status <> 'rejected' OR review_reason IS NOT NULL), 
    CONSTRAINT ck_destination_change_requests_review_has_time CHECK (status NOT IN ('approved', 'rejected') OR reviewed_at IS NOT NULL), 
    CONSTRAINT ck_destination_change_requests_version_positive CHECK (version >= 1), 
    CONSTRAINT fk_destination_change_requests_assignment_id_ambulance__6c83 FOREIGN KEY(assignment_id) REFERENCES ambulance_assignments (id), 
    CONSTRAINT fk_destination_change_requests_emergency_request_id_eme_679f FOREIGN KEY(emergency_request_id) REFERENCES emergency_requests (id), 
    CONSTRAINT fk_destination_change_requests_current_hospital_id_hospitals FOREIGN KEY(current_hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_destination_change_requests_proposed_hospital_id_hospitals FOREIGN KEY(proposed_hospital_id) REFERENCES hospitals (id), 
    CONSTRAINT fk_destination_change_requests_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id), 
    CONSTRAINT fk_destination_change_requests_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users (id)
);

CREATE INDEX ix_destination_change_requests_assignment ON destination_change_requests (assignment_id, requested_at);

CREATE INDEX ix_destination_change_requests_proposed_hospital_id ON destination_change_requests (proposed_hospital_id);

CREATE UNIQUE INDEX uq_destination_change_requests_pending ON destination_change_requests (assignment_id) WHERE status = 'pending';

CREATE TABLE audit_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    actor_user_id UUID, 
    actor_role user_role, 
    action VARCHAR(64) NOT NULL, 
    resource_type VARCHAR(40) NOT NULL, 
    resource_id VARCHAR(64), 
    hospital_ids UUID[] DEFAULT '{}' NOT NULL, 
    outcome VARCHAR(16) DEFAULT 'success' NOT NULL, 
    description TEXT NOT NULL, 
    metadata JSONB DEFAULT '{}'::jsonb NOT NULL, 
    request_id VARCHAR(64), 
    ip_address INET, 
    user_agent VARCHAR(200), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_audit_logs PRIMARY KEY (id)
);

CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE INDEX ix_audit_logs_actor_created ON audit_logs (actor_user_id, created_at);

CREATE INDEX ix_audit_logs_action_created ON audit_logs (action, created_at);

CREATE INDEX ix_audit_logs_resource ON audit_logs (resource_type, resource_id);

CREATE INDEX ix_audit_logs_request_id ON audit_logs (request_id);

CREATE INDEX ix_audit_logs_hospital_ids ON audit_logs USING gin (hospital_ids);

CREATE TRIGGER trg_audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION reject_audit_modification();

ALTER TABLE hospital_matching_runs ADD COLUMN config_version VARCHAR(32);

UPDATE alembic_version SET version_num='0007' WHERE alembic_version.version_num = '0006';

-- Running upgrade 0007 -> 0008

CREATE TYPE discovery_source AS ENUM ('openstreetmap', 'synthetic');

CREATE TYPE discovery_link_status AS ENUM ('unlinked', 'linked', 'possible_duplicate', 'not_duplicate');

CREATE TABLE discovered_hospitals (
    source discovery_source NOT NULL, 
    external_id VARCHAR(80) NOT NULL, 
    name VARCHAR(200), 
    normalized_name VARCHAR(200), 
    location geography(POINT,4326) NOT NULL, 
    address VARCHAR(300), 
    city VARCHAR(100), 
    state VARCHAR(100), 
    country VARCHAR(100), 
    postcode VARCHAR(16), 
    phone VARCHAR(64), 
    website VARCHAR(255), 
    facility_type VARCHAR(40) NOT NULL, 
    emergency VARCHAR(16), 
    specialties JSONB NOT NULL, 
    operator_type VARCHAR(40), 
    external_metadata JSONB NOT NULL, 
    data_quality SMALLINT NOT NULL, 
    source_updated_at TIMESTAMP WITH TIME ZONE, 
    first_discovered_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    removed_from_source_at TIMESTAMP WITH TIME ZONE, 
    link_status discovery_link_status DEFAULT 'unlinked' NOT NULL, 
    linked_hospital_id UUID, 
    candidate_hospital_id UUID, 
    link_method VARCHAR(32), 
    linked_at TIMESTAMP WITH TIME ZONE, 
    linked_by UUID, 
    is_disputed BOOLEAN DEFAULT false NOT NULL, 
    is_simulated BOOLEAN DEFAULT false NOT NULL, 
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_discovered_hospitals PRIMARY KEY (id), 
    CONSTRAINT ck_discovered_hospitals_linked_has_hospital CHECK (link_status <> 'linked' OR linked_hospital_id IS NOT NULL), 
    CONSTRAINT ck_discovered_hospitals_possible_duplicate_has_candidate CHECK (link_status <> 'possible_duplicate' OR candidate_hospital_id IS NOT NULL), 
    CONSTRAINT ck_discovered_hospitals_synthetic_source_is_simulated CHECK (source <> 'synthetic' OR is_simulated), 
    CONSTRAINT ck_discovered_hospitals_data_quality_range CHECK (data_quality BETWEEN 0 AND 100), 
    CONSTRAINT fk_discovered_hospitals_candidate_hospital_id_hospitals FOREIGN KEY(candidate_hospital_id) REFERENCES hospitals (id) ON DELETE SET NULL, 
    CONSTRAINT fk_discovered_hospitals_linked_by_users FOREIGN KEY(linked_by) REFERENCES users (id), 
    CONSTRAINT fk_discovered_hospitals_linked_hospital_id_hospitals FOREIGN KEY(linked_hospital_id) REFERENCES hospitals (id) ON DELETE SET NULL, 
    CONSTRAINT uq_discovered_hospitals_source_external UNIQUE (source, external_id)
);

CREATE INDEX idx_discovered_hospitals_location ON discovered_hospitals USING gist (location);

CREATE INDEX ix_discovered_hospitals_candidate_hospital_id ON discovered_hospitals (candidate_hospital_id);

CREATE INDEX ix_discovered_hospitals_last_seen_at ON discovered_hospitals (last_seen_at);

CREATE INDEX ix_discovered_hospitals_link_status ON discovered_hospitals (link_status);

CREATE INDEX ix_discovered_hospitals_linked_hospital_id ON discovered_hospitals (linked_hospital_id);

CREATE INDEX ix_discovered_hospitals_normalized_name ON discovered_hospitals (normalized_name);

CREATE INDEX ix_discovered_hospitals_visible ON discovered_hospitals (removed_from_source_at, is_disputed);

UPDATE alembic_version SET version_num='0008' WHERE alembic_version.version_num = '0007';

COMMIT;

