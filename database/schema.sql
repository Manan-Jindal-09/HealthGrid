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

COMMIT;

