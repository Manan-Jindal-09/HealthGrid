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
