"""hospitals, departments, specialists, healthcare resources and audit trails

Stage 3 schema:

- ``hospitals`` with a geography(Point, 4326) location (GIST index), unique
  registration number and the verification state machine columns.
- ``users.hospital_id`` gets its foreign key to ``hospitals.id`` (deferred from
  Stage 2). Existing users are kept; the migration refuses to run if a
  hospital_admin row points at a hospital that does not exist.
- ``departments`` (unique name per hospital among non-deleted rows) and
  ``specialists`` (composite FK keeps the department in the same hospital).
- ``healthcare_resources`` with a generated ``available_quantity`` column and
  CHECK constraints that make over-allocation impossible.
- Append-only audit tables: ``hospital_verification_reviews``,
  ``healthcare_resource_history`` and ``resource_verification_reviews``. A
  trigger rejects UPDATE and DELETE on them.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Enum types created by this migration (name -> values). Created once up front and
# referenced with create_type=False, because several tables share the same type.
ENUMS: dict[str, tuple[str, ...]] = {
    "hospital_type": (
        "general_hospital",
        "multispecialty_hospital",
        "super_specialty_hospital",
        "clinic",
        "medical_college_hospital",
        "government_hospital",
        "other",
    ),
    "hospital_ownership": ("government", "private", "trust", "other"),
    "hospital_verification_status": (
        "pending",
        "under_review",
        "approved",
        "rejected",
        "changes_requested",
    ),
    "hospital_review_action": (
        "submitted",
        "review_started",
        "approved",
        "rejected",
        "changes_requested",
        "resubmitted",
    ),
    "specialist_availability": ("on_duty", "on_call", "off_duty"),
    "resource_type": (
        "general_bed",
        "isolation_bed",
        "icu_bed",
        "nicu_bed",
        "ventilator",
        "oxygen_bed",
        "oxygen_cylinder",
        "oxygen_concentrator",
        "ct_scanner",
        "mri_scanner",
        "x_ray",
        "ultrasound",
        "emergency_department",
        "trauma_care",
        "cath_lab",
        "blood_bank",
        "ambulance_service",
        "other_equipment",
    ),
    "resource_category": (
        "general_beds",
        "icu_beds",
        "ventilators",
        "oxygen_support",
        "diagnostic_equipment",
        "emergency_facilities",
        "other",
    ),
    "resource_tracking_mode": ("count", "status"),
    "resource_operational_status": ("operational", "limited", "unavailable"),
    "resource_verification_status": (
        "hospital_reported",
        "pending_verification",
        "verified",
        "disputed",
    ),
    "resource_data_source": ("hospital_admin", "verification_staff", "external_integration"),
    "resource_change_type": (
        "created",
        "availability_updated",
        "details_updated",
        "deactivated",
        "reactivated",
    ),
    "resource_verification_action": ("requested", "verified", "disputed", "reset"),
}

APPEND_ONLY_TABLES = (
    "hospital_verification_reviews",
    "healthcare_resource_history",
    "resource_verification_reviews",
)


def _enum(name: str) -> postgresql.ENUM:
    """Reference an enum type that already exists (never CREATE TYPE again)."""
    values = ENUMS.get(name) or (
        ("patient", "hospital_admin", "ambulance_operator", "verification_staff")
        if name == "user_role"
        else ()
    )
    return postgresql.ENUM(*values, name=name, create_type=False)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    ]


def _uuid_pk() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _identity_pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _check_no_orphan_hospital_admins() -> None:
    """users.hospital_id had no foreign key before this migration. Refuse to add it
    (instead of deleting anything) if a row points at a hospital that is missing.
    Skipped when only generating SQL (``alembic upgrade --sql``): there is no database."""
    if op.get_context().as_sql:
        return
    orphans = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM users WHERE hospital_id IS NOT NULL"))
        .scalar_one()
    )
    if orphans:
        raise RuntimeError(
            f"{orphans} user(s) reference a hospital that does not exist yet. "
            "Create those hospitals (or fix the users) before running migration 0003. "
            "No data was changed."
        )


def upgrade() -> None:
    _check_no_orphan_hospital_admins()
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # ----- hospitals -----
    op.create_geospatial_table(
        "hospitals",
        _uuid_pk(),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("registration_number", sa.String(length=64), nullable=False),
        sa.Column("hospital_type", _enum("hospital_type"), nullable=False),
        sa.Column("ownership_type", _enum("hospital_ownership"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("emergency_phone", sa.String(length=32), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("address_line", sa.String(length=255), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("postal_code", sa.String(length=16), nullable=False),
        sa.Column("country", sa.String(length=100), server_default="India", nullable=False),
        sa.Column(
            "location",
            Geography(
                geometry_type="POINT",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeogFromText",
                name="geography",
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column("open_24_hours", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("operating_hours", sa.String(length=255), nullable=True),
        sa.Column(
            "emergency_services_available",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "verification_status",
            _enum("hospital_verification_status"),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "verification_status <> 'approved' OR verified_at IS NOT NULL",
            name=op.f("ck_hospitals_approval_has_timestamp"),
        ),
        sa.CheckConstraint(
            "verification_status <> 'rejected' OR rejection_reason IS NOT NULL",
            name=op.f("ck_hospitals_rejection_has_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], name=op.f("fk_hospitals_verified_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hospitals")),
        sa.UniqueConstraint("registration_number", name=op.f("uq_hospitals_registration_number")),
    )
    op.create_geospatial_index(
        "idx_hospitals_location",
        "hospitals",
        ["location"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(op.f("ix_hospitals_city"), "hospitals", ["city"], unique=False)
    op.create_index(
        op.f("ix_hospitals_verification_status"), "hospitals", ["verification_status"]
    )

    # Deferred from Stage 2: hospital admins now point at a real hospital row.
    op.create_foreign_key(
        op.f("fk_users_hospital_id_hospitals"), "users", "hospitals", ["hospital_id"], ["id"]
    )

    # ----- hospital verification history -----
    op.create_table(
        "hospital_verification_reviews",
        _identity_pk(),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("actor_role", _enum("user_role"), nullable=False),
        sa.Column("action", _enum("hospital_review_action"), nullable=False),
        sa.Column("previous_status", _enum("hospital_verification_status"), nullable=True),
        sa.Column("new_status", _enum("hospital_verification_status"), nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_hospital_verification_reviews_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_hospital_verification_reviews_hospital_id_hospitals"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hospital_verification_reviews")),
    )
    op.create_index(
        op.f("ix_hospital_verification_reviews_hospital_id"),
        "hospital_verification_reviews",
        ["hospital_id"],
    )

    # ----- departments -----
    op.create_table(
        "departments",
        _uuid_pk(),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("name", postgresql.CITEXT(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("floor_or_location", sa.String(length=120), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["hospital_id"], ["hospitals.id"], name=op.f("fk_departments_hospital_id_hospitals")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_departments")),
        sa.UniqueConstraint("id", "hospital_id", name="uq_departments_id_hospital_id"),
    )
    op.create_index(op.f("ix_departments_hospital_id"), "departments", ["hospital_id"])
    op.create_index(
        "uq_departments_hospital_id_name",
        "departments",
        ["hospital_id", "name"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # ----- specialists -----
    op.create_table(
        "specialists",
        _uuid_pk(),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("specialization", sa.String(length=120), nullable=False),
        sa.Column("qualification", sa.String(length=200), nullable=False),
        sa.Column("experience_years", sa.SmallInteger(), nullable=False),
        sa.Column("consultation_fee", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column(
            "availability_status",
            _enum("specialist_availability"),
            server_default="off_duty",
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "consultation_fee >= 0", name=op.f("ck_specialists_consultation_fee_non_negative")
        ),
        sa.CheckConstraint(
            "experience_years BETWEEN 0 AND 70", name=op.f("ck_specialists_experience_years_range")
        ),
        sa.ForeignKeyConstraint(
            ["department_id", "hospital_id"],
            ["departments.id", "departments.hospital_id"],
            name="fk_specialists_department_same_hospital",
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"], ["hospitals.id"], name=op.f("fk_specialists_hospital_id_hospitals")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_specialists")),
    )
    op.create_index(op.f("ix_specialists_department_id"), "specialists", ["department_id"])
    op.create_index(op.f("ix_specialists_hospital_id"), "specialists", ["hospital_id"])

    # ----- healthcare resources -----
    op.create_table(
        "healthcare_resources",
        _uuid_pk(),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("resource_type", _enum("resource_type"), nullable=False),
        sa.Column("category", _enum("resource_category"), nullable=False),
        sa.Column("tracking_mode", _enum("resource_tracking_mode"), nullable=False),
        sa.Column("resource_name", postgresql.CITEXT(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("total_quantity", sa.Integer(), server_default="0", nullable=False),
        sa.Column("occupied_quantity", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reserved_quantity", sa.Integer(), server_default="0", nullable=False),
        sa.Column("out_of_service_quantity", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "available_quantity",
            sa.Integer(),
            sa.Computed(
                "total_quantity - occupied_quantity - reserved_quantity - out_of_service_quantity",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column("operational_status", _enum("resource_operational_status"), nullable=True),
        sa.Column(
            "verification_status",
            _enum("resource_verification_status"),
            server_default="hospital_reported",
            nullable=False,
        ),
        sa.Column(
            "data_source",
            _enum("resource_data_source"),
            server_default="hospital_admin",
            nullable=False,
        ),
        sa.Column("last_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_updated_by", sa.Uuid(), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "(tracking_mode = 'count' AND operational_status IS NULL) OR "
            "(tracking_mode = 'status' AND operational_status IS NOT NULL "
            "AND total_quantity = 0 AND occupied_quantity = 0 "
            "AND reserved_quantity = 0 AND out_of_service_quantity = 0)",
            name=op.f("ck_healthcare_resources_tracking_mode_fields"),
        ),
        sa.CheckConstraint(
            "occupied_quantity + reserved_quantity + out_of_service_quantity <= total_quantity",
            name=op.f("ck_healthcare_resources_allocations_within_total"),
        ),
        sa.CheckConstraint(
            "occupied_quantity >= 0", name=op.f("ck_healthcare_resources_occupied_non_negative")
        ),
        sa.CheckConstraint(
            "out_of_service_quantity >= 0",
            name=op.f("ck_healthcare_resources_out_of_service_non_negative"),
        ),
        sa.CheckConstraint(
            "reserved_quantity >= 0", name=op.f("ck_healthcare_resources_reserved_non_negative")
        ),
        sa.CheckConstraint(
            "total_quantity >= 0", name=op.f("ck_healthcare_resources_total_non_negative")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_healthcare_resources_version_positive")),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_healthcare_resources_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["last_updated_by"],
            ["users.id"],
            name=op.f("fk_healthcare_resources_last_updated_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], name=op.f("fk_healthcare_resources_verified_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_healthcare_resources")),
        sa.UniqueConstraint(
            "hospital_id",
            "resource_type",
            "resource_name",
            name="uq_healthcare_resources_hospital_type_name",
        ),
    )
    op.create_index(
        op.f("ix_healthcare_resources_category"), "healthcare_resources", ["category"]
    )
    op.create_index(
        op.f("ix_healthcare_resources_hospital_id"), "healthcare_resources", ["hospital_id"]
    )
    op.create_index(
        op.f("ix_healthcare_resources_verification_status"),
        "healthcare_resources",
        ["verification_status"],
    )

    # ----- resource history (append-only) -----
    op.create_table(
        "healthcare_resource_history",
        _identity_pk(),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("change_type", _enum("resource_change_type"), nullable=False),
        sa.Column("change_source", _enum("resource_data_source"), nullable=False),
        sa.Column("previous_total", sa.Integer(), nullable=True),
        sa.Column("new_total", sa.Integer(), nullable=False),
        sa.Column("previous_occupied", sa.Integer(), nullable=True),
        sa.Column("new_occupied", sa.Integer(), nullable=False),
        sa.Column("previous_reserved", sa.Integer(), nullable=True),
        sa.Column("new_reserved", sa.Integer(), nullable=False),
        sa.Column("previous_out_of_service", sa.Integer(), nullable=True),
        sa.Column("new_out_of_service", sa.Integer(), nullable=False),
        sa.Column("previous_available", sa.Integer(), nullable=True),
        sa.Column("new_available", sa.Integer(), nullable=False),
        sa.Column(
            "previous_operational_status", _enum("resource_operational_status"), nullable=True
        ),
        sa.Column("new_operational_status", _enum("resource_operational_status"), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=False),
        sa.Column("resource_version", sa.Integer(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name=op.f("fk_healthcare_resource_history_changed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_healthcare_resource_history_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["healthcare_resources.id"],
            name=op.f("fk_healthcare_resource_history_resource_id_healthcare_resources"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_healthcare_resource_history")),
    )
    op.create_index(
        "ix_healthcare_resource_history_hospital_created",
        "healthcare_resource_history",
        ["hospital_id", "created_at"],
    )
    op.create_index(
        "ix_healthcare_resource_history_resource_created",
        "healthcare_resource_history",
        ["resource_id", "created_at"],
    )

    # ----- resource verification audit (append-only) -----
    op.create_table(
        "resource_verification_reviews",
        _identity_pk(),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("actor_role", _enum("user_role"), nullable=False),
        sa.Column("action", _enum("resource_verification_action"), nullable=False),
        sa.Column("previous_status", _enum("resource_verification_status"), nullable=False),
        sa.Column("new_status", _enum("resource_verification_status"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("resource_version", sa.Integer(), nullable=False),
        sa.Column("total_quantity", sa.Integer(), nullable=False),
        sa.Column("available_quantity", sa.Integer(), nullable=False),
        sa.Column("operational_status", _enum("resource_operational_status"), nullable=True),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_resource_verification_reviews_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_resource_verification_reviews_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["healthcare_resources.id"],
            name=op.f("fk_resource_verification_reviews_resource_id_healthcare_resources"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_verification_reviews")),
    )
    op.create_index(
        op.f("ix_resource_verification_reviews_hospital_id"),
        "resource_verification_reviews",
        ["hospital_id"],
    )
    op.create_index(
        op.f("ix_resource_verification_reviews_resource_id"),
        "resource_verification_reviews",
        ["resource_id"],
    )

    # ----- append-only enforcement for audit tables -----
    op.execute(
        """
        CREATE FUNCTION reject_audit_modification() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Rows in % are append-only and cannot be changed or deleted.',
                TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END;
        $$
        """
    )
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_audit_modification()"
        )


def downgrade() -> None:
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS reject_audit_modification()")

    op.drop_table("resource_verification_reviews")
    op.drop_table("healthcare_resource_history")
    op.drop_table("healthcare_resources")
    op.drop_table("specialists")
    op.drop_index("uq_departments_hospital_id_name", table_name="departments")
    op.drop_table("departments")
    op.drop_table("hospital_verification_reviews")
    # Users stay; only the foreign key to hospitals is removed. Hospital admins
    # keep their hospital_id values (the CHECK constraint from 0002 still holds).
    op.drop_constraint(op.f("fk_users_hospital_id_hospitals"), "users", type_="foreignkey")
    op.drop_geospatial_index(
        "idx_hospitals_location",
        table_name="hospitals",
        postgresql_using="gist",
        column_name="location",
    )
    op.drop_geospatial_table("hospitals")
    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
