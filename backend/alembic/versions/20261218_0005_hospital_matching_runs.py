"""Stage 6: hospital matching runs.

- ``hospital_matching_runs``: one row per matching run a patient asks for, holding the
  criteria and the ranked result as a snapshot (no patient coordinates or medical
  text). Append-only via the ``reject_audit_modification()`` trigger from 0003.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hospital_matching_runs",
        sa.Column("emergency_request_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=16), nullable=False),
        sa.Column("criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("eligible_count", sa.SmallInteger(), nullable=False),
        sa.Column("provisional_count", sa.SmallInteger(), nullable=False),
        sa.Column("excluded_count", sa.SmallInteger(), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["emergency_request_id"],
            ["emergency_requests.id"],
            name=op.f("fk_hospital_matching_runs_emergency_request_id_emergency_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_hospital_matching_runs_patient_id_patients"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hospital_matching_runs")),
    )
    op.create_index(
        "ix_hospital_matching_runs_patient_generated",
        "hospital_matching_runs",
        ["patient_id", "generated_at"],
    )
    op.create_index(
        "ix_hospital_matching_runs_request_generated",
        "hospital_matching_runs",
        ["emergency_request_id", "generated_at"],
    )
    op.execute(
        "CREATE TRIGGER trg_hospital_matching_runs_append_only BEFORE UPDATE OR DELETE "
        "ON hospital_matching_runs FOR EACH ROW EXECUTE FUNCTION reject_audit_modification()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_hospital_matching_runs_append_only ON hospital_matching_runs"
    )
    op.drop_index(
        "ix_hospital_matching_runs_request_generated", table_name="hospital_matching_runs"
    )
    op.drop_index(
        "ix_hospital_matching_runs_patient_generated", table_name="hospital_matching_runs"
    )
    op.drop_table("hospital_matching_runs")
