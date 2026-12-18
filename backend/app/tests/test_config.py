"""Tests for environment-based settings."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

BASE = {
    "secret_key": "x" * 40,
    "postgres_password": "local-password",
}


def make_settings(**overrides: object) -> Settings:
    # _env_file=None isolates the test from the developer's real .env file.
    return Settings(_env_file=None, **{**BASE, **overrides})  # type: ignore[arg-type]


def test_cors_origins_are_parsed_from_comma_separated_string() -> None:
    settings = make_settings(backend_cors_origins="http://a.test, http://b.test ,")
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_database_url_escapes_special_characters_in_password() -> None:
    settings = make_settings(postgres_password="p@ss:w/rd")
    rendered = settings.database_url.render_as_string(hide_password=False)
    assert "p%40ss%3Aw%2Frd" in rendered
    assert rendered.startswith("postgresql+psycopg://")


def test_short_secret_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(secret_key="too-short")


def test_placeholder_secrets_are_rejected_in_production() -> None:
    with pytest.raises(ValidationError):
        make_settings(environment="production", secret_key="change-me-" + "x" * 40)


PRODUCTION_SAFE = {
    "environment": "production",
    "password_reset_dev_expose_token": False,
    "rate_limit_enabled": True,
    "backend_cors_origins": "https://healthgrid.example.org",
    "frontend_url": "https://healthgrid.example.org",
}


def test_safe_production_settings_are_accepted_and_cookie_is_secure() -> None:
    settings = make_settings(**PRODUCTION_SAFE)
    assert settings.refresh_cookie_is_secure is True
    assert make_settings(environment="development").refresh_cookie_is_secure is False


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"password_reset_dev_expose_token": True}, "PASSWORD_RESET_DEV_EXPOSE_TOKEN"),
        ({"rate_limit_enabled": False}, "Rate limiting"),
        ({"refresh_cookie_secure": False}, "must be Secure"),
    ],
)
def test_unsafe_auth_settings_are_rejected_in_production(override: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_settings(**{**PRODUCTION_SAFE, **override})


def test_samesite_none_requires_a_secure_cookie() -> None:
    with pytest.raises(ValidationError, match="requires a Secure cookie"):
        make_settings(environment="development", refresh_cookie_samesite="none")


# ---------------------------------------------------------------------------
# Stage 8: deployment safety
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"backend_cors_origins": ""}, "BACKEND_CORS_ORIGINS"),
        ({"backend_cors_origins": "http://healthgrid.example.org"}, "https://"),
        ({"frontend_url": "http://healthgrid.example.org"}, "https://"),
        ({"debug": True}, "DEBUG"),
    ],
)
def test_unsafe_deployment_settings_are_rejected(override: dict, message: str) -> None:
    for environment in ("staging", "production"):
        with pytest.raises(ValidationError, match=message):
            make_settings(**{**PRODUCTION_SAFE, "environment": environment, **override})


def test_plain_http_is_allowed_for_localhost_only() -> None:
    local = "http://localhost:8080"
    settings = make_settings(
        **{**PRODUCTION_SAFE, "backend_cors_origins": local, "frontend_url": local}
    )
    assert settings.cors_origins == [local]


def test_api_docs_are_off_in_production_unless_enabled() -> None:
    assert make_settings(**PRODUCTION_SAFE).docs_enabled is False
    assert make_settings(**{**PRODUCTION_SAFE, "api_docs_enabled": True}).docs_enabled is True
    assert make_settings(environment="development").docs_enabled is True


def test_missing_secrets_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError, match="secret_key"):
        Settings(_env_file=None, postgres_password="x")  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="postgres_password"):
        Settings(_env_file=None, secret_key="x" * 40)  # type: ignore[call-arg]


def test_matching_weights_must_add_up_to_100() -> None:
    assert make_settings().matching_weight_distance == 25  # defaults add up to 100
    with pytest.raises(ValidationError, match="add up to 100"):
        make_settings(matching_weight_distance=40)
    accepted = make_settings(matching_weight_distance=40, matching_weight_resource_availability=20)
    assert accepted.matching_weight_distance == 40
    with pytest.raises(ValidationError):
        make_settings(matching_weight_distance=-5, matching_weight_resource_availability=65)
