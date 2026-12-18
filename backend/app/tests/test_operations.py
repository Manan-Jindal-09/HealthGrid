"""Stage 8: liveness/readiness, request ids, structured logs and the body-size limit."""

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import register_exception_handlers
from app.core.logging_config import JsonFormatter, RequestIdFilter
from app.core.request_context import RequestContextMiddleware
from app.modules.health import service
from app.modules.health.schemas import DependencyHealth

UP = DependencyHealth(status="up", details={"postgis_version": "3.5"})
DOWN = DependencyHealth(status="down", error="Cannot reach Redis (ConnectionError).")


def test_liveness_needs_no_dependencies(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom() -> DependencyHealth:
        raise AssertionError("liveness must not touch dependencies")

    monkeypatch.setattr(service, "check_database", boom)
    monkeypatch.setattr(service, "check_redis", boom)
    response = client.get("/api/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_is_503_when_a_dependency_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "check_database", lambda: UP)
    monkeypatch.setattr(service, "check_redis", lambda: DOWN)
    response = client.get("/api/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "up", "redis": "down"}}
    assert "Cannot reach" not in response.text  # details stay in /api/health and logs


def test_readiness_requires_postgis(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    no_postgis = DependencyHealth(status="up", details={"postgis_version": "not installed"})
    monkeypatch.setattr(service, "check_database", lambda: no_postgis)
    monkeypatch.setattr(service, "check_redis", lambda: UP)
    assert client.get("/api/health/ready").status_code == 503


@pytest.mark.integration
def test_readiness_against_real_services(client: TestClient, test_database: None) -> None:
    response = client.get("/api/health/ready")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"


def test_request_id_is_generated_echoed_and_validated(client: TestClient) -> None:
    generated = client.get("/api/health/live").headers["x-request-id"]
    assert len(generated) == 32
    kept = client.get("/api/health/live", headers={"X-Request-ID": "nginx-abc12345"})
    assert kept.headers["x-request-id"] == "nginx-abc12345"
    replaced = client.get("/api/health/live", headers={"X-Request-ID": "bad id\nInjected: x"})
    assert replaced.headers["x-request-id"] != "bad id\nInjected: x"
    assert client.get("/api/health/live").headers["x-content-type-options"] == "nosniff"


def test_access_log_has_request_id_and_no_query_string(client: TestClient) -> None:
    seen: list[logging.LogRecord] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record)

    handler = Collect()
    handler.addFilter(RequestIdFilter())  # same filter as the real handler
    access = logging.getLogger("healthgrid.access")
    access.addHandler(handler)
    try:
        client.get(
            "/api/health/live?ticket=secret-ticket&q=chest+pain",
            headers={"X-Request-ID": "trace-12345678"},
        )
    finally:
        access.removeHandler(handler)

    record = seen[-1]
    assert record.request_id == "trace-12345678"  # type: ignore[attr-defined]
    assert record.path == "/api/health/live" and record.status == 200  # type: ignore[attr-defined]
    rendered = record.getMessage()
    assert "secret-ticket" not in rendered and "chest" not in rendered


def test_json_formatter_emits_one_object_with_request_id() -> None:
    record = logging.LogRecord(
        "healthgrid.test", logging.INFO, __file__, 1, "hello %s", ("x",), None
    )
    record.request_id = "abc12345"
    record.status = 201
    line = JsonFormatter().format(record)
    payload = json.loads(line)
    assert payload["message"] == "hello x"
    assert payload["request_id"] == "abc12345" and payload["status"] == 201
    assert "\n" not in line


def _echo_app(limit: int) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/echo")
    async def echo(body: dict) -> dict:
        return {"keys": len(body)}

    app.add_middleware(RequestContextMiddleware, max_body_bytes=limit)
    return app


def test_body_limit_by_content_length() -> None:
    with TestClient(_echo_app(64)) as small:
        response = small.post("/echo", content=b'{"a": "' + b"x" * 100 + b'"}')
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "payload_too_large"
        assert response.headers["x-request-id"]
        assert small.post("/echo", json={"a": 1}).status_code == 200


def test_body_limit_for_streamed_body_without_length() -> None:
    def chunks():  # type: ignore[no-untyped-def]
        yield b'{"a": "'
        yield b"x" * 100
        yield b'"}'

    with TestClient(_echo_app(64)) as small:
        response = small.post(
            "/echo", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413


def test_production_hides_api_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import config
    from app.main import create_app

    original = config.get_settings()
    hidden = original.model_copy(update={"api_docs_enabled": False})
    monkeypatch.setattr("app.main.get_settings", lambda: hidden)
    app = create_app()
    with TestClient(app) as docs_off:
        assert docs_off.get("/docs").status_code == 404
        assert docs_off.get("/openapi.json").status_code == 404


def test_unexpected_error_returns_request_id_not_internals() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/crash")
    def crash() -> None:
        raise RuntimeError("database password is hunter2")

    app.add_middleware(RequestContextMiddleware, max_body_bytes=1024)
    with TestClient(app, raise_server_exceptions=False) as api:
        response = api.get("/crash", headers={"X-Request-ID": "crash-12345678"})
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["details"]["request_id"] == "crash-12345678"
    assert "hunter2" not in response.text
