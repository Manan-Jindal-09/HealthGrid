"""Stage 9: destination changes, centralized audit log, matching config version.

- ``ambulance_assignments.destination_hospital_id`` (backfilled from ``hospital_id``,
  then NOT NULL) and ``destination_changed_at``. ``hospital_id`` stays the dispatching
  hospital.
- ``destination_change_requests``: one row per requested destination change; a partial
  unique index allows one ``pending`` request per assignment.
- ``audit_logs``: append-only (``reject_audit_modification()`` trigger), no foreign keys
  on actor or hospitals so rows survive deletions; ``hospital_ids`` (uuid[], GIN index)
  scopes each event to the hospitals it concerns.
- ``hospital_matching_runs.config_version`` (NULL for older runs).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DESTINATION_STATUS = ("pending", "approved", "rejected", "cancelled", "superseded")
USER_ROLES = ("patient", "hospital_admin", "ambulance_operator", "verification_staff")


def _enum(name: str, values: tuple[str, ...]) -> postgresql.ENUM:
    return postgresql.ENUM(*values, name=name, create_type=False)


def _now() -> sa.TextClause:
    return sa.text("now()")


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*DESTINATION_STATUS, name="destination_change_status").create(
        bind, checkfirst=True
    )
    role = _enum("user_role", USER_ROLES)

    # ----- ambulance_assignments: destination hospital -----
    op.add_column(
        "ambulance_assignments", sa.Column("destination_hospital_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "ambulance_assignments",
        sa.Column("destination_changed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Until now every trip went to the dispatching hospital.
    op.execute("UPDATE ambulance_assignments SET destination_hospital_id = hospital_id")
    op.alter_column("ambulance_assignments", "destination_hospital_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_ambulance_assignments_destination_hospital_id_hospitals"),
        "ambulance_assignments",
        "hospitals",
        ["destination_hospital_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_ambulance_assignments_destination_hospital_id"),
        "ambulance_assignments",
        ["destination_hospital_id"],
        unique=False,
    )

    # ----- destination_change_requests -----
    op.create_table(
        "destination_change_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("emergency_request_id", sa.Uuid(), nullable=False),
        sa.Column("current_hospital_id", sa.Uuid(), nullable=False),
        sa.Column("proposed_hospital_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("requester_role", role, nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "status",
            _enum("destination_change_status", DESTINATION_STATUS),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewer_role", role, nullable=True),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column(
            "requested_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.CheckConstraint(
            "proposed_hospital_id <> current_hospital_id",
            name=op.f("ck_destination_change_requests_destination_actually_changes"),
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR review_reason IS NOT NULL",
            name=op.f("ck_destination_change_requests_rejection_has_reason"),
        ),
        sa.CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR reviewed_at IS NOT NULL",
            name=op.f("ck_destination_change_requests_review_has_time"),
        ),
        sa.CheckConstraint(
            "version >= 1", name=op.f("ck_destination_change_requests_version_positive")
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["ambulance_assignments.id"],
            name=op.f("fk_destination_change_requests_assignment_id_ambulance_assignments"),
        ),
        sa.ForeignKeyConstraint(
            ["emergency_request_id"],
            ["emergency_requests.id"],
            name=op.f("fk_destination_change_requests_emergency_request_id_emergency_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["current_hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_destination_change_requests_current_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_hospital_id"],
            ["hospitals.id"],
            name=op.f("fk_destination_change_requests_proposed_hospital_id_hospitals"),
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name=op.f("fk_destination_change_requests_requested_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_destination_change_requests_reviewed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_destination_change_requests")),
    )
    op.create_index(
        "ix_destination_change_requests_assignment",
        "destination_change_requests",
        ["assignment_id", "requested_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_destination_change_requests_proposed_hospital_id"),
        "destination_change_requests",
        ["proposed_hospital_id"],
        unique=False,
    )
    op.create_index(
        "uq_destination_change_requests_pending",
        "destination_change_requests",
        ["assignment_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # ----- audit_logs -----
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", role, nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=40), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column(
            "hospital_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("outcome", sa.String(length=16), server_default="success", nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    for name, columns in (
        ("ix_audit_logs_created_at", ["created_at"]),
        ("ix_audit_logs_actor_created", ["actor_user_id", "created_at"]),
        ("ix_audit_logs_action_created", ["action", "created_at"]),
        ("ix_audit_logs_resource", ["resource_type", "resource_id"]),
        ("ix_audit_logs_request_id", ["request_id"]),
    ):
        op.create_index(name, "audit_logs", columns, unique=False)
    op.create_index(
        "ix_audit_logs_hospital_ids", "audit_logs", ["hospital_ids"], postgresql_using="gin"
    )
    op.execute(
        "CREATE TRIGGER trg_audit_logs_append_only BEFORE UPDATE OR DELETE "
        "ON audit_logs FOR EACH ROW EXECUTE FUNCTION reject_audit_modification()"
    )

    # ----- matching runs -----
    op.add_column(
        "hospital_matching_runs",
        sa.Column("config_version", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("hospital_matching_runs", "config_version")

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_append_only ON audit_logs")
    for name in (
        "ix_audit_logs_hospital_ids",
        "ix_audit_logs_request_id",
        "ix_audit_logs_resource",
        "ix_audit_logs_action_created",
        "ix_audit_logs_actor_created",
        "ix_audit_logs_created_at",
    ):
        op.drop_index(name, table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(
        "uq_destination_change_requests_pending",
        table_name="destination_change_requests",
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_index(
        op.f("ix_destination_change_requests_proposed_hospital_id"),
        table_name="destination_change_requests",
    )
    op.drop_index(
        "ix_destination_change_requests_assignment", table_name="destination_change_requests"
    )
    op.drop_table("destination_change_requests")

    op.drop_index(
        op.f("ix_ambulance_assignments_destination_hospital_id"),
        table_name="ambulance_assignments",
    )
    op.drop_constraint(
        op.f("fk_ambulance_assignments_destination_hospital_id_hospitals"),
        "ambulance_assignments",
        type_="foreignkey",
    )
    op.drop_column("ambulance_assignments", "destination_changed_at")
    op.drop_column("ambulance_assignments", "destination_hospital_id")
    postgresql.ENUM(name="destination_change_status").drop(op.get_bind(), checkfirst=True)
