-- HealthGrid database schema (GENERATED - do not edit by hand).
-- Source of truth: backend/alembic/versions. Regenerate from backend/ with:
--   .\venv\Scripts\alembic.exe upgrade head --sql > ..\database\schema.sql
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE EXTENSION IF NOT EXISTS postgis;

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;

