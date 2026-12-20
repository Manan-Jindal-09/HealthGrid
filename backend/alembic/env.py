"""Alembic migration environment for HealthGrid.

- The database URL comes from app.core.config (environment / .env), never
  from alembic.ini.
- ``target_metadata`` is the shared SQLAlchemy ``Base.metadata``; importing
  ``app.database.models`` registers every model for autogenerate.
- PostGIS-owned objects (spatial_ref_sys, tiger/topology schemas) are
  excluded so autogenerate never proposes dropping them.
"""

from logging.config import fileConfig

from alembic import context
from geoalchemy2 import alembic_helpers
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.database.models import Base

config = context.config

if config.config_file_name is not None:
    # disable_existing_loggers=False: running migrations from code (e.g. the test
    # suite) must not silence the application's own loggers.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Built from settings; render_as_string keeps special characters escaped.
# "%" is doubled because Alembic's config is parsed by configparser.
_database_url = get_settings().database_url.render_as_string(hide_password=False)
config.set_main_option("sqlalchemy.url", _database_url.replace("%", "%%"))

target_metadata = Base.metadata

# Objects created by the PostGIS extension itself, not by HealthGrid models.
POSTGIS_TABLES = {"spatial_ref_sys"}
POSTGIS_SCHEMAS = {"tiger", "tiger_data", "topology"}


def include_object(obj, name, type_, reflected, compare_to):  # type: ignore[no-untyped-def]
    if type_ == "table" and (name in POSTGIS_TABLES or obj.schema in POSTGIS_SCHEMAS):
        return False
    return alembic_helpers.include_object(obj, name, type_, reflected, compare_to)


def _configure_kwargs() -> dict:
    return {
        "target_metadata": target_metadata,
        "include_object": include_object,
        "process_revision_directives": alembic_helpers.writer,
        "render_item": alembic_helpers.render_item,
        "compare_type": True,
    }


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of executing it (``alembic upgrade head --sql``)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_configure_kwargs(),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        # The postgis/postgis image adds the "tiger" geocoder schema to the
        # database search_path. Pinning migrations to "public" stops Alembic
        # from reflecting ~40 TIGER tables as if they were HealthGrid tables.
        connect_args={"options": "-c search_path=public"},
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, **_configure_kwargs())
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
