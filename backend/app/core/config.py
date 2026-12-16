"""Application settings loaded from environment variables.

Values are read (in order of precedence) from:
1. Real environment variables (used in Docker / CI).
2. The project-root ``.env`` file (used in local development).

Settings are validated by Pydantic at startup, so a missing or malformed
value fails fast with a clear error instead of breaking at runtime.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# backend/app/core/config.py -> parents[3] is the repository root (HealthGrid/)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"

Environment = Literal["development", "test", "staging", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- Application ----------
    app_name: str = "HealthGrid API"
    app_version: str = "0.1.0"
    environment: Environment = "development"
    debug: bool = False
    api_prefix: str = "/api"
    api_version: str = "1"
    secret_key: SecretStr = Field(min_length=32)
    # Comma-separated origins, e.g. "http://localhost:5173,http://127.0.0.1:5173"
    backend_cors_origins: str = ""

    # ---------- PostgreSQL ----------
    postgres_db: str = "healthgrid_db"
    postgres_user: str = "healthgrid_user"
    postgres_password: SecretStr
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    db_connect_timeout_seconds: int = 3
    sql_echo: bool = False

    # ---------- Redis ----------
    redis_host: str = "127.0.0.1"
    redis_port: int = 6380
    redis_db: int = 0
    redis_timeout_seconds: float = 2.0
    redis_max_retries: int = 2

    # ---------- Health checks ----------
    health_check_timeout_seconds: float = 1.0

    @model_validator(mode="after")
    def _forbid_placeholder_secrets_outside_dev(self) -> "Settings":
        if self.environment in ("staging", "production"):
            if self.secret_key.get_secret_value().startswith("change-me"):
                raise ValueError("SECRET_KEY still has its placeholder value.")
            if self.postgres_password.get_secret_value() == "change-me":
                raise ValueError("POSTGRES_PASSWORD still has its placeholder value.")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.backend_cors_origins.split(",") if origin.strip()]

    @property
    def database_url(self) -> URL:
        """SQLAlchemy URL. Built with URL.create so special characters in the
        password are escaped correctly."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance. Use this everywhere instead of Settings()."""
    return Settings()  # type: ignore[call-arg]  # values come from env
