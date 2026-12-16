"""enable postgis

Enables the PostGIS extension, which every geospatial column in HealthGrid
(hospital, patient, emergency and ambulance locations) depends on.

Note: the postgis/postgis Docker image already creates the extension when the
database is first initialised. ``IF NOT EXISTS`` makes this migration safe in
that case and essential on any other PostgreSQL server (CI, cloud database).

Revision ID: 0001
Revises:
Create Date: 2026-12-17
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")


def downgrade() -> None:
    # Intentionally a no-op. Dropping PostGIS would destroy every geography
    # column in the database and fail while postgis_topology/tiger depend on
    # it. Remove it manually only when tearing the database down completely.
    pass
