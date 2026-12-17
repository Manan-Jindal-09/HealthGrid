"""Rate limiting of sensitive authentication endpoints."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.modules.auth import service
from app.tests.helpers import register_patient

pytestmark = pytest.mark.integration


@pytest.fixture
def limits_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)


def test_repeated_failed_logins_for_one_account_are_throttled(
    api: TestClient, limits_on: None
) -> None:
    register_patient(api)
    attempts, _window = service.LOGIN_LIMIT_PER_EMAIL
    body = {"email": "patient@example.com", "password": "Wrong-Passw0rd-1"}
    for _ in range(attempts):
        assert api.post("/api/auth/login", json=body).status_code == 401

    blocked = api.post("/api/auth/login", json=body)

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_requests"
    assert int(blocked.headers["retry-after"]) > 0


def test_password_reset_requests_are_throttled_per_email(api: TestClient, limits_on: None) -> None:
    attempts, _window = service.RESET_REQUEST_LIMIT_PER_EMAIL
    for _ in range(attempts):
        response = api.post("/api/auth/password-reset/request", json={"email": "x@example.com"})
        assert response.status_code == 202
    blocked = api.post("/api/auth/password-reset/request", json={"email": "x@example.com"})
    assert blocked.status_code == 429


def test_rate_limit_keys_do_not_contain_raw_emails(api: TestClient, limits_on: None) -> None:
    from app.core.redis_client import get_redis

    api.post("/api/auth/login", json={"email": "secret@example.com", "password": "Wrong-Pw-12345"})
    keys = list(get_redis().scan_iter(match="hgtest:ratelimit:*"))
    assert keys
    assert not any("secret" in key for key in keys)
