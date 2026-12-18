"""Dependency checks for PostgreSQL/PostGIS and Redis.

Each check runs a real round trip and never raises: failures are reported
as ``status="down"`` with a short, non-sensitive error message.
"""

import logging
import time
from datetime import UTC, datetime

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.redis_client import create_probe_client
from app.database.connection import engine
from app.modules.health.schemas import (
    DependencyHealth,
    HealthDependencies,
    HealthResponse,
    ReadinessResponse,
)

logger = logging.getLogger("healthgrid.health")


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def check_database() -> DependencyHealth:
    started = time.perf_counter()
    try:
        with engine.connect() as conn:
            server_version = conn.execute(text("SHOW server_version")).scalar_one()
            postgis_version = conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")
            ).scalar_one_or_none()
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", exc.__class__.__name__)
        return DependencyHealth(
            status="down",
            latency_ms=_elapsed_ms(started),
            error=f"Cannot reach PostgreSQL ({exc.__class__.__name__}).",
        )

    return DependencyHealth(
        status="up",
        latency_ms=_elapsed_ms(started),
        details={
            "postgres_version": str(server_version).split(" ")[0],
            "postgis_version": postgis_version or "not installed",
        },
    )


def check_redis() -> DependencyHealth:
    started = time.perf_counter()
    client = create_probe_client()
    try:
        client.ping()
        redis_version = client.info(section="server").get("redis_version", "unknown")
    except RedisError as exc:  # base class of ConnectionError, TimeoutError, AuthenticationError
        logger.warning("Redis health check failed: %s", exc.__class__.__name__)
        return DependencyHealth(
            status="down",
            latency_ms=_elapsed_ms(started),
            error=f"Cannot reach Redis ({exc.__class__.__name__}).",
        )
    finally:
        client.close()

    return DependencyHealth(
        status="up",
        latency_ms=_elapsed_ms(started),
        details={"redis_version": str(redis_version)},
    )


def build_health_report() -> HealthResponse:
    settings = get_settings()
    dependencies = HealthDependencies(database=check_database(), redis=check_redis())
    all_up = dependencies.database.status == "up" and dependencies.redis.status == "up"
    return HealthResponse(
        status="healthy" if all_up else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
        dependencies=dependencies,
    )


def build_readiness() -> ReadinessResponse:
    """Readiness for load balancers: both dependencies must answer, and PostGIS must exist."""
    database = check_database()
    if database.status == "up" and database.details.get("postgis_version") == "not installed":
        database = DependencyHealth(status="down", error="PostGIS extension missing.")
    checks = {"database": database.status, "redis": check_redis().status}
    ready = all(value == "up" for value in checks.values())
    return ReadinessResponse(status="ready" if ready else "not_ready", checks=checks)
