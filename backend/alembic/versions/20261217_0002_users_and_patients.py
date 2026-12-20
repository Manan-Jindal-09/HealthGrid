"""users and patients

Creates the authentication tables for Stage 2:

- ``users``: one row per account, for all four roles. Email is CITEXT so
  uniqueness is case-insensitive. A CHECK constraint enforces
  "hospital_admin <=> hospital_id IS NOT NULL". The foreign key from
  ``users.hospital_id`` to ``hospitals.id`` is added in Stage 3, by the
  migration that creates the ``hospitals`` table.
- ``patients``: the patient profile, one per patient user (created
  automatically at registration), with an optional geography(Point, 4326)
  default location and a GIST index.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_ROLES = ("patient", "hospital_admin", "ambulance_operator", "verification_staff")
PATIENT_SEXES = ("female", "male", "intersex", "unknown")
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    ]


def upgrade() -> None:
    # Case-insensitive text type used for e-mail addresses.
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.Enum(*USER_ROLES, name="user_role"), nullable=False),
        sa.Column("hospital_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "is_email_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("token_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "(role = 'hospital_admin') = (hospital_id IS NOT NULL)",
            name=op.f("ck_users_hospital_admin_requires_hospital"),
        ),
        sa.CheckConstraint(
            "token_version >= 0", name=op.f("ck_users_token_version_non_negative")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_hospital_id"), "users", ["hospital_id"], unique=False)

    op.create_geospatial_table(
        "patients",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("sex", sa.Enum(*PATIENT_SEXES, name="patient_sex"), nullable=True),
        sa.Column("blood_group", sa.Enum(*BLOOD_GROUPS, name="blood_group"), nullable=True),
        sa.Column("emergency_contact_name", sa.String(length=120), nullable=True),
        sa.Column("emergency_contact_phone", sa.String(length=32), nullable=True),
        sa.Column(
            "default_location",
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
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_patients_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patients")),
        sa.UniqueConstraint("user_id", name=op.f("uq_patients_user_id")),
    )
    op.create_geospatial_index(
        "idx_patients_default_location",
        "patients",
        ["default_location"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )


def downgrade() -> None:
    op.drop_geospatial_index(
        "idx_patients_default_location",
        table_name="patients",
        postgresql_using="gist",
        column_name="default_location",
    )
    op.drop_geospatial_table("patients")
    op.drop_index(op.f("ix_users_hospital_id"), table_name="users")
    op.drop_table("users")
    # Enum types are not dropped automatically together with their tables.
    for enum_name in ("blood_group", "patient_sex", "user_role"):
        sa.Enum(name=enum_name).drop(op.get_bind(), checkfirst=True)
    op.execute("DROP EXTENSION IF EXISTS citext")
