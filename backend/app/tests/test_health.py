"""Tests for the root and health endpoints.

Unit tests replace the dependency checks so they run without Docker.
Integration tests (marked ``integration``) hit the real containers.
"""

import pytest
from fastapi.testclient import TestClient

from app.modules.health import service
from app.modules.health.schemas import DependencyHealth

UP = DependencyHealth(status="up", latency_ms=1.0, details={"version": "test"})
DOWN = DependencyHealth(status="down", latency_ms=1.0, error="Cannot reach (OperationalError).")


def test_root_returns_welcome_message(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "Welcome to HealthGrid API", "status": "running"}
    assert response.headers["X-API-Version"] == "1"


def test_health_is_healthy_when_all_dependencies_up(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "check_database", lambda: UP)
    monkeypatch.setattr(service, "check_redis", lambda: UP)

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["dependencies"]["database"]["status"] == "up"
    assert body["dependencies"]["redis"]["status"] == "up"


@pytest.mark.parametrize(
    ("database", "redis", "down_name"),
    [(DOWN, UP, "database"), (UP, DOWN, "redis")],
)
def test_health_is_degraded_with_503_when_a_dependency_is_down(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    database: DependencyHealth,
    redis: DependencyHealth,
    down_name: str,
) -> None:
    monkeypatch.setattr(service, "check_database", lambda: database)
    monkeypatch.setattr(service, "check_redis", lambda: redis)

    response = client.get("/api/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["dependencies"][down_name]["status"] == "down"
    assert body["dependencies"][down_name]["error"]


def test_unknown_route_uses_standard_error_shape(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_cors_allows_frontend_dev_origin(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unknown_origin(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers


def test_openapi_schema_lists_health_endpoint(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "/api/health" in response.json()["paths"]


@pytest.mark.integration
def test_health_reports_real_postgis_and_redis(client: TestClient, test_database: None) -> None:
    response = client.get("/api/health")
    body = response.json()

    assert response.status_code == 200, body
    assert body["status"] == "healthy"
    database = body["dependencies"]["database"]
    assert database["status"] == "up"
    assert database["details"]["postgres_version"].startswith("16")
    assert database["details"]["postgis_version"] != "not installed"
    assert body["dependencies"]["redis"]["status"] == "up"
