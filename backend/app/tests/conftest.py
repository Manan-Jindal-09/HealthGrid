"""Shared pytest fixtures.

Isolation from development data
-------------------------------
Before the application is imported, the environment is pointed at a separate
PostgreSQL database (``healthgrid_test_db``, created on first use and migrated
with Alembic) and at Redis database 1 with the key prefix ``hgtest``. Tests
that use the ``api`` or ``db`` fixtures start with empty tables and no test
Redis keys. Development data in ``healthgrid_db`` / Redis DB 0 is never touched.
"""

import os

# Must run before any ``app`` module reads the settings.
os.environ["ENVIRONMENT"] = "test"
os.environ["POSTGRES_DB"] = os.environ.get("TEST_POSTGRES_DB", "healthgrid_test_db")
os.environ["REDIS_DB"] = os.environ.get("TEST_REDIS_DB", "1")
os.environ["REDIS_KEY_PREFIX"] = "hgtest"
os.environ["RATE_LIMIT_ENABLED"] = "false"  # tests that need it switch it on
os.environ["PASSWORD_RESET_DEV_EXPOSE_TOKEN"] = "true"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["BACKEND_CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
# Never call the real Overpass API from tests; discovery tests use a local stub.
os.environ["HOSPITAL_DISCOVERY_ENABLED"] = "false"
os.environ["HOSPITAL_DISCOVERY_BACKGROUND_REFRESH"] = "false"  # tests switch it on
os.environ["OVERPASS_API_URL"] = "http://127.0.0.1:9/overpass-disabled-in-tests"

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.redis_client import get_redis  # noqa: E402
from app.database.connection import SessionLocal  # noqa: E402
from app.database.models import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.helpers import CSRF_HEADERS  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[2]

_settings = get_settings()
# Hard guard: destructive cleanup below must only ever hit test resources.
assert "test" in _settings.postgres_db, "Refusing to run tests against a non-test database"
assert _settings.redis_key_prefix == "hgtest" and _settings.redis_db != 0


def _ensure_test_database() -> None:
    """CREATE DATABASE healthgrid_test_db if it does not exist (never drops anything)."""
    admin_engine = create_engine(
        _settings.database_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": _settings.postgres_db},
            )
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{_settings.postgres_db}"'))
    finally:
        admin_engine.dispose()


def _migrate_test_database() -> None:
    from alembic.config import Config

    from alembic import command

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


def _reset_state() -> None:
    tables = ", ".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with SessionLocal() as db:
        db.execute(text(f"TRUNCATE {tables} CASCADE"))
        db.commit()
    redis = get_redis()
    keys = list(redis.scan_iter(match="hgtest:*", count=500))
    if keys:
        redis.delete(*keys)


@pytest.fixture(scope="session")
def test_database() -> None:
    """Session-wide: make sure the test database exists and is at Alembic head."""
    try:
        _ensure_test_database()
        _migrate_test_database()
    except OperationalError as exc:
        pytest.fail(f"PostgreSQL is not reachable. Start Docker: docker compose up -d ({exc})")


@pytest.fixture
def clean_state(test_database: None) -> Iterator[None]:
    _reset_state()
    yield
    _reset_state()


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Plain client for tests that need no database (dependencies are faked)."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def api(clean_state: None) -> Iterator[TestClient]:
    """Client against the test database/Redis, sending the anti-CSRF header like the SPA."""
    with TestClient(app, headers=CSRF_HEADERS) as test_client:
        yield test_client


@pytest.fixture
def db(clean_state: None) -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
