"""Stage 7: ambulance coordination and live GPS tracking.

- ``ambulance_operators``: operator profile (fleet hospital, status, suspension reason).
- ``ambulances``: hospital fleet, unique number and registration, type, capabilities
  (enum array), status, current crew (one ambulance per operator), base location and
  latest GPS fix.
- ``ambulance_assignments``: dispatch of one ambulance to one emergency request, with
  partial unique indexes allowing one active assignment per ambulance, per operator and
  per request.
- ``ambulance_assignment_history``: append-only timeline (``reject_audit_modification()``).
- ``ambulance_location_history``: thinned trip trail, deleted after the retention period.
- ``emergency_requests.ambulance_requested_at``.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS: dict[str, tuple[str, ...]] = {
    "operator_status": ("available", "assigned", "on_trip", "offline", "suspended"),
    "ambulance_type": ("bls", "als", "patient_transport", "other"),
    "ambulance_status": (
        "available",
        "assigned",
        "en_route_to_pickup",
        "at_pickup",
        "transporting",
        "at_hospital",
        "out_of_service",
    ),
    "ambulance_capability": (
        "basic_first_aid",
        "oxygen",
        "stretcher",
        "cardiac_monitor",
        "defibrillator",
        "advanced_life_support",
        "wheelchair_access",
    ),
    "ambulance_assignment_status": (
        "pending_operator_acceptance",
        "accepted",
        "rejected",
        "en_route_to_pickup",
        "arrived_at_pickup",
        "patient_onboard",
        "en_route_to_hospital",
        "arrived_at_hospital",
        "completed",
        "cancelled",
    ),
}
EXISTING_ENUMS: dict[str, tuple[str, ...]] = {
    "user_role": ("patient", "hospital_admin", "ambulance_operator", "verification_staff"),
}


def _enum(name: str) -> postgresql.ENUM:
    values = ENUMS.get(name) or EXISTING_ENUMS[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)
    """Upgrade schema."""
    op.create_table(
        "ambulance_operators",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=True),
        sa.Column("license_number", sa.String(length=40), nullable=True),
        sa.Column("status", _enum("operator_status"), server_default="offline", nullable=False),
        sa.Column("suspended_reason", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'suspended' OR suspended_reason IS NOT NULL",
            name=op.f("ck_ambulance_operators_suspension_has_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_ambulance_operators_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ambulance_operators_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ambulance_operators")),
        sa.UniqueConstraint("user_id", name=op.f("uq_ambulance_operators_user_id")),
    )
    op.create_index(
        op.f("ix_ambulance_operators_hospital_id"),
        "ambulance_operators",
        ["hospital_id"],
        unique=False,
    )
    op.create_geospatial_table(
        "ambulances",
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("ambulance_number", sa.String(length=20), nullable=False),
        sa.Column("vehicle_registration_number", sa.String(length=20), nullable=False),
        sa.Column("ambulance_type", _enum("ambulance_type"), nullable=False),
        sa.Column("capacity", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column(
            "capabilities",
            sa.ARRAY(_enum("ambulance_capability")),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("status", _enum("ambulance_status"), server_default="available", nullable=False),
        sa.Column("current_operator_id", sa.Uuid(), nullable=True),
        sa.Column(
            "base_location",
            Geography(
                geometry_type="POINT",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeogFromText",
                name="geography",
            ),
            nullable=True,
        ),
        sa.Column(
            "current_location",
            Geography(
                geometry_type="POINT",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeogFromText",
                name="geography",
            ),
            nullable=True,
        ),
        sa.Column("location_accuracy_m", sa.Float(), nullable=True),
        sa.Column("location_heading", sa.Float(), nullable=True),
        sa.Column("location_speed_mps", sa.Float(), nullable=True),
        sa.Column("location_recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_location_update", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("capacity BETWEEN 1 AND 10", name=op.f("ck_ambulances_capacity_range")),
        sa.CheckConstraint(
            "location_accuracy_m IS NULL OR location_accuracy_m >= 0",
            name=op.f("ck_ambulances_accuracy_non_negative"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_ambulances_version_positive")),
        sa.ForeignKeyConstraint(
            ["current_operator_id"],
            ["ambulance_operators.id"],
            name=op.f("fk_ambulances_current_operator_id_ambulance_operators"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"], ["hospitals.id"], name=op.f("fk_ambulances_hospital_id_hospitals")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ambulances")),
        sa.UniqueConstraint("ambulance_number", name=op.f("uq_ambulances_ambulance_number")),
        sa.UniqueConstraint("current_operator_id", name=op.f("uq_ambulances_current_operator_id")),
        sa.UniqueConstraint(
            "vehicle_registration_number", name=op.f("uq_ambulances_vehicle_registration_number")
        ),
    )
    op.create_geospatial_index(
        "idx_ambulances_current_location",
        "ambulances",
        ["current_location"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(
        "ix_ambulances_hospital_status", "ambulances", ["hospital_id", "status"], unique=False
    )
    op.create_geospatial_table(
        "ambulance_assignments",
        sa.Column("emergency_request_id", sa.Uuid(), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=False),
        sa.Column("ambulance_id", sa.Uuid(), nullable=False),
        sa.Column("operator_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            _enum("ambulance_assignment_status"),
            server_default="pending_operator_acceptance",
            nullable=False,
        ),
        sa.Column(
            "pickup_location",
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
        sa.Column(
            "destination_location",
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
        sa.Column(
            "required_capabilities",
            sa.ARRAY(_enum("ambulance_capability")),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("dispatch_note", sa.Text(), nullable=True),
        sa.Column("respond_by", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("departed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("arrived_at_pickup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pickup_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'cancelled' OR cancellation_reason IS NOT NULL",
            name=op.f("ck_ambulance_assignments_cancellation_has_reason"),
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL",
            name=op.f("ck_ambulance_assignments_rejection_has_reason"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_ambulance_assignments_version_positive")),
        sa.ForeignKeyConstraint(
            ["ambulance_id"],
            ["ambulances.id"],
            name=op.f("fk_ambulance_assignments_ambulance_id_ambulances"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"], ["users.id"], name=op.f("fk_ambulance_assignments_assigned_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["emergency_request_id"],
            ["emergency_requests.id"],
            name=op.f("fk_ambulance_assignments_emergency_request_id_emergency_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_ambulance_assignments_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["ambulance_operators.id"],
            name=op.f("fk_ambulance_assignments_operator_id_ambulance_operators"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ambulance_assignments")),
    )
    op.create_index(
        "ix_ambulance_assignments_hospital_status",
        "ambulance_assignments",
        ["hospital_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_ambulance_assignments_request",
        "ambulance_assignments",
        ["emergency_request_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_ambulance_assignments_active_ambulance",
        "ambulance_assignments",
        ["ambulance_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.create_index(
        "uq_ambulance_assignments_active_operator",
        "ambulance_assignments",
        ["operator_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.create_index(
        "uq_ambulance_assignments_active_request",
        "ambulance_assignments",
        ["emergency_request_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.create_table(
        "ambulance_assignment_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", _enum("ambulance_assignment_status"), nullable=True),
        sa.Column("new_status", _enum("ambulance_assignment_status"), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("actor_role", _enum("user_role"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["ambulance_assignments.id"],
            name=op.f("fk_ambulance_assignment_history_assignment_id_ambulance_assignments"),
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"],
            ["users.id"],
            name=op.f("fk_ambulance_assignment_history_changed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ambulance_assignment_history")),
    )
    op.create_index(
        "ix_ambulance_assignment_history_assignment",
        "ambulance_assignment_history",
        ["assignment_id", "created_at"],
        unique=False,
    )
    op.create_geospatial_table(
        "ambulance_location_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("ambulance_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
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
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("speed_mps", sa.Float(), nullable=True),
        sa.Column("heading", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "server_received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["ambulance_id"],
            ["ambulances.id"],
            name=op.f("fk_ambulance_location_history_ambulance_id_ambulances"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["ambulance_assignments.id"],
            name=op.f("fk_ambulance_location_history_assignment_id_ambulance_assignments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ambulance_location_history")),
    )
    op.create_index(
        "ix_ambulance_location_history_assignment",
        "ambulance_location_history",
        ["assignment_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        "ix_ambulance_location_history_received",
        "ambulance_location_history",
        ["server_received_at"],
        unique=False,
    )
    op.add_column(
        "emergency_requests",
        sa.Column("ambulance_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "CREATE TRIGGER trg_ambulance_assignment_history_append_only BEFORE UPDATE OR DELETE "
        "ON ambulance_assignment_history FOR EACH ROW EXECUTE FUNCTION reject_audit_modification()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ambulance_assignment_history_append_only "
        "ON ambulance_assignment_history"
    )
    """Downgrade schema."""
    op.drop_column("emergency_requests", "ambulance_requested_at")
    op.drop_index("ix_ambulance_location_history_received", table_name="ambulance_location_history")
    op.drop_index(
        "ix_ambulance_location_history_assignment", table_name="ambulance_location_history"
    )
    op.drop_geospatial_table("ambulance_location_history")
    op.drop_index(
        "ix_ambulance_assignment_history_assignment", table_name="ambulance_assignment_history"
    )
    op.drop_table("ambulance_assignment_history")
    op.drop_index(
        "uq_ambulance_assignments_active_request",
        table_name="ambulance_assignments",
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.drop_index(
        "uq_ambulance_assignments_active_operator",
        table_name="ambulance_assignments",
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.drop_index(
        "uq_ambulance_assignments_active_ambulance",
        table_name="ambulance_assignments",
        postgresql_where=sa.text("status NOT IN ('rejected', 'completed', 'cancelled')"),
    )
    op.drop_index("ix_ambulance_assignments_request", table_name="ambulance_assignments")
    op.drop_index("ix_ambulance_assignments_hospital_status", table_name="ambulance_assignments")
    op.drop_geospatial_table("ambulance_assignments")
    op.drop_index("ix_ambulances_hospital_status", table_name="ambulances")
    op.drop_geospatial_index(
        "idx_ambulances_current_location",
        table_name="ambulances",
        postgresql_using="gist",
        column_name="current_location",
    )
    op.drop_geospatial_table("ambulances")
    op.drop_index(op.f("ix_ambulance_operators_hospital_id"), table_name="ambulance_operators")
    op.drop_table("ambulance_operators")
    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
