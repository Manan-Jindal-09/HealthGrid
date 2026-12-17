"""patient profile fields, emergency requests and their status history

Stage 4 schema:

- ``patients``: optional address fields and voluntary ``medical_notes`` (existing rows
  keep NULL; nothing is required).
- ``emergency_requests``: patient-reported requests with a geography(Point, 4326)
  location (GIST index), optional selected hospital, status state machine columns,
  consent-based medical snapshot and a per-patient idempotency key.
- ``emergency_request_history``: append-only status timeline, protected by the
  ``reject_audit_modification()`` trigger created in migration 0003.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS: dict[str, tuple[str, ...]] = {
    "emergency_request_type": (
        "general_emergency",
        "icu_requirement",
        "hospital_admission",
        "oxygen_support",
        "ventilator_support",
        "diagnostic_assistance",
        "other",
    ),
    "emergency_priority": ("critical", "high", "medium", "low"),
    "emergency_request_status": (
        "submitted",
        "pending_hospital_review",
        "accepted",
        "declined",
        "cancelled",
        "completed",
        "expired",
    ),
}
EXISTING_ENUMS: dict[str, tuple[str, ...]] = {
    "patient_sex": ("female", "male", "intersex", "unknown"),
    "blood_group": ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"),
    "user_role": ("patient", "hospital_admin", "ambulance_operator", "verification_staff"),
}


def _enum(name: str) -> postgresql.ENUM:
    values = ENUMS.get(name) or EXISTING_ENUMS[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    # ----- patient profile -----
    op.add_column("patients", sa.Column("address_line", sa.String(length=255), nullable=True))
    op.add_column("patients", sa.Column("city", sa.String(length=100), nullable=True))
    op.add_column("patients", sa.Column("state", sa.String(length=100), nullable=True))
    op.add_column("patients", sa.Column("postal_code", sa.String(length=16), nullable=True))
    op.add_column("patients", sa.Column("medical_notes", sa.Text(), nullable=True))

    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # ----- emergency requests -----
    op.create_geospatial_table(
        "emergency_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_number", sa.String(length=20), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=True),
        sa.Column("request_type", _enum("emergency_request_type"), nullable=False),
        sa.Column("priority", _enum("emergency_priority"), nullable=False),
        sa.Column(
            "status",
            _enum("emergency_request_status"),
            server_default="submitted",
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("symptoms_summary", sa.Text(), nullable=True),
        sa.Column("additional_info", sa.Text(), nullable=True),
        sa.Column(
            "required_resources",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "patient_location",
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
        sa.Column("location_address", sa.String(length=255), nullable=True),
        sa.Column("contact_phone", sa.String(length=32), nullable=False),
        sa.Column(
            "shares_medical_info", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("shared_age_years", sa.SmallInteger(), nullable=True),
        sa.Column("shared_sex", _enum("patient_sex"), nullable=True),
        sa.Column("shared_blood_group", _enum("blood_group"), nullable=True),
        sa.Column("shared_medical_notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("hospital_note", sa.Text(), nullable=True),
        sa.Column("decline_reason", sa.Text(), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responded_by", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('submitted', 'cancelled', 'expired') OR hospital_id IS NOT NULL",
            name=op.f("ck_emergency_requests_reviewed_requests_have_hospital"),
        ),
        sa.CheckConstraint(
            "status <> 'declined' OR decline_reason IS NOT NULL",
            name=op.f("ck_emergency_requests_decline_has_reason"),
        ),
        sa.CheckConstraint(
            "status <> 'cancelled' OR cancelled_at IS NOT NULL",
            name=op.f("ck_emergency_requests_cancel_has_timestamp"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(required_resources) = 'array'",
            name=op.f("ck_emergency_requests_required_resources_is_array"),
        ),
        sa.CheckConstraint(
            "shared_age_years IS NULL OR shared_age_years BETWEEN 0 AND 130",
            name=op.f("ck_emergency_requests_shared_age_range"),
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"], ["hospitals.id"], name=op.f("fk_emergency_requests_hospital_id_hospitals")
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patients.id"], name=op.f("fk_emergency_requests_patient_id_patients")
        ),
        sa.ForeignKeyConstraint(
            ["responded_by"], ["users.id"], name=op.f("fk_emergency_requests_responded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_emergency_requests")),
        sa.UniqueConstraint("request_number", name=op.f("uq_emergency_requests_request_number")),
        sa.UniqueConstraint(
            "patient_id", "idempotency_key", name="uq_emergency_requests_patient_idempotency"
        ),
    )
    op.create_geospatial_index(
        "idx_emergency_requests_patient_location",
        "emergency_requests",
        ["patient_location"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(
        op.f("ix_emergency_requests_patient_id"), "emergency_requests", ["patient_id"]
    )
    op.create_index(
        "ix_emergency_requests_patient_created", "emergency_requests", ["patient_id", "created_at"]
    )
    op.create_index(
        "ix_emergency_requests_hospital_status", "emergency_requests", ["hospital_id", "status"]
    )
    op.create_index(
        "ix_emergency_requests_status_expires", "emergency_requests", ["status", "expires_at"]
    )

    # ----- status history (append-only) -----
    op.create_table(
        "emergency_request_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("emergency_request_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", _enum("emergency_request_status"), nullable=True),
        sa.Column("new_status", _enum("emergency_request_status"), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("actor_role", _enum("user_role"), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name=op.f("fk_emergency_request_history_changed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["emergency_request_id"],
            ["emergency_requests.id"],
            name=op.f("fk_emergency_request_history_emergency_request_id_emergency_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_emergency_request_history")),
    )
    op.create_index(
        "ix_emergency_request_history_request_created",
        "emergency_request_history",
        ["emergency_request_id", "created_at"],
    )
    op.execute(
        "CREATE TRIGGER trg_emergency_request_history_append_only BEFORE UPDATE OR DELETE "
        "ON emergency_request_history FOR EACH ROW EXECUTE FUNCTION reject_audit_modification()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_emergency_request_history_append_only "
        "ON emergency_request_history"
    )
    op.drop_table("emergency_request_history")
    op.drop_geospatial_index(
        "idx_emergency_requests_patient_location",
        table_name="emergency_requests",
        postgresql_using="gist",
        column_name="patient_location",
    )
    op.drop_geospatial_table("emergency_requests")
    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
    for column in ("medical_notes", "postal_code", "state", "city", "address_line"):
        op.drop_column("patients", column)
