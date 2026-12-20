"""Application settings loaded from environment variables.

Values are read (in order of precedence) from:
1. Real environment variables (used in Docker / CI).
2. The project-root ``.env`` file (used in local development).

Settings are validated by Pydantic at startup, so a missing or malformed
value fails fast with a clear error instead of breaking at runtime.
"""

import re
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
    # Swagger/ReDoc/OpenAPI. Default: on everywhere except production.
    api_docs_enabled: bool | None = None
    # Largest accepted HTTP request body. The API only takes small JSON documents.
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)

    # ---------- Logging ----------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # "json": one JSON object per line (production); "text": human-readable (development).
    log_format: Literal["text", "json"] = "text"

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
    # Optional locally; required by the production compose file.
    redis_password: SecretStr | None = None
    redis_timeout_seconds: float = 2.0
    redis_max_retries: int = 2

    # Every Redis key HealthGrid writes starts with this prefix ("hg:auth:...").
    # Tests use a different prefix and Redis database so they never touch dev data.
    redis_key_prefix: str = "hg"

    # ---------- Health checks ----------
    health_check_timeout_seconds: float = 1.0

    # ---------- Frontend ----------
    # Used to build links (operator invitations, password reset in development).
    frontend_url: str = "http://localhost:5173"

    # ---------- Authentication: tokens ----------
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    # Absolute lifetime of one login session (a refresh-token family), even if
    # it keeps being refreshed. After this the user must sign in again.
    # "Keep me signed in" sessions use the long value; others the short one and a
    # browser-session cookie (deleted when the browser closes).
    refresh_session_max_age_days: int = Field(default=30, ge=1, le=90)
    refresh_session_short_max_age_hours: int = Field(default=12, ge=1, le=72)
    # Window in which a just-rotated refresh token gets a retryable 409 instead
    # of being treated as token theft (covers two tabs refreshing at once).
    refresh_reuse_grace_seconds: int = Field(default=10, ge=0, le=60)
    jwt_issuer: str = "healthgrid-api"
    jwt_audience: str = "healthgrid-web"

    # ---------- Authentication: refresh cookie ----------
    refresh_cookie_name: str = "hg_refresh"
    # The cookie is only sent to /api/auth/* (refresh and logout), never to other APIs.
    refresh_cookie_path: str = "/api/auth"
    refresh_cookie_domain: str | None = None
    # None = automatic: Secure everywhere except development/test (plain http://localhost).
    refresh_cookie_secure: bool | None = None
    refresh_cookie_samesite: Literal["strict", "lax", "none"] = "strict"

    # ---------- Authentication: passwords, reset, invitations ----------
    password_min_length: int = Field(default=12, ge=8, le=64)
    password_reset_token_expire_minutes: int = Field(default=15, ge=5, le=60)
    # Development/test only: return the reset token in the API response because
    # no email service exists yet. Rejected in staging/production.
    password_reset_dev_expose_token: bool = False
    invitation_expire_hours: int = Field(default=72, ge=1, le=336)

    # ---------- Rate limiting ----------
    rate_limit_enabled: bool = True

    # ---------- Healthcare resources: data freshness ----------
    # Freshness is about *when* availability was last reported, never about whether
    # it was verified. <= fresh: "fresh"; <= aging: "aging"; older: "stale";
    # never reported: "unknown".
    resource_fresh_max_minutes: int = Field(default=30, ge=1, le=1440)
    resource_aging_max_minutes: int = Field(default=120, ge=2, le=10080)

    # ---------- Real-time (WebSockets, Stage 5) ----------
    ws_ticket_ttl_seconds: int = Field(default=30, ge=5, le=120)
    ws_max_connections_per_user: int = Field(default=5, ge=1, le=20)
    ws_max_subscriptions: int = Field(default=50, ge=5, le=500)
    ws_max_message_bytes: int = Field(default=4096, ge=256, le=65536)
    # Clients ping every ws_heartbeat_seconds; silence longer than the idle timeout closes.
    ws_heartbeat_seconds: int = Field(default=25, ge=5, le=120)
    ws_idle_timeout_seconds: int = Field(default=75, ge=10, le=600)
    # How often an open connection re-checks that its login session is still valid.
    ws_session_check_seconds: int = Field(default=60, ge=5, le=600)

    # ---------- Emergency requests ----------
    # A request that no hospital has answered (or that was never sent to one) expires
    # after this time, so it never looks "still waiting" forever.
    emergency_request_expiry_minutes: int = Field(default=60, ge=5, le=1440)
    # Abuse protection: maximum open (submitted/pending/accepted) requests per patient.
    emergency_max_active_requests: int = Field(default=3, ge=1, le=10)

    # ---------- Hospital matching (Stage 6) ----------
    # Initial engineering assumptions, NOT medically validated parameters. Weights are
    # relative: dimensions that do not apply to a request are left out and the rest
    # re-normalised (see docs/matching-engine.md).
    matching_weight_resource_availability: float = Field(default=35, ge=0, le=100)
    matching_weight_distance: float = Field(default=25, ge=0, le=100)
    matching_weight_freshness: float = Field(default=15, ge=0, le=100)
    matching_weight_verification: float = Field(default=10, ge=0, le=100)
    matching_weight_department: float = Field(default=10, ge=0, le=100)
    matching_weight_emergency: float = Field(default=5, ge=0, le=100)
    # Distance score: 100 up to the preferred distance, then exponential decay.
    matching_preferred_distance_km: float = Field(default=5, ge=0, le=100)
    matching_distance_decay_km: float = Field(default=15, gt=0, le=500)
    matching_default_radius_km: float = Field(default=50, gt=0, le=500)
    matching_max_radius_km: float = Field(default=200, gt=0, le=1000)
    matching_default_results: int = Field(default=10, ge=1, le=50)
    matching_max_results: int = Field(default=25, ge=1, le=100)
    # Hospitals considered per run (nearest first) before scoring.
    matching_candidate_limit: int = Field(default=200, ge=10, le=2000)
    # Units at which a count resource reaches the full availability score (more
    # units beyond this do not make a hospital "better").
    matching_quantity_target: int = Field(default=5, ge=1, le=100)
    # "provisional": stale data is listed separately as unconfirmed; "exclude": dropped.
    matching_stale_policy: Literal["provisional", "exclude"] = "provisional"
    matching_runs_per_10_minutes: int = Field(default=20, ge=1, le=200)
    # Optional OSRM routing for ETAs (e.g. http://127.0.0.1:5000). Empty = disabled;
    # ETA is informational and never used in the score.
    osrm_base_url: str = ""
    osrm_timeout_seconds: float = Field(default=2.0, gt=0, le=10)
    osrm_max_routes: int = Field(default=5, ge=0, le=25)
    osrm_cache_seconds: int = Field(default=300, ge=0, le=3600)

    # ---------- Part 10: automatic hospital discovery (OpenStreetMap / Overpass) ----------
    # Patients see hospitals found in public map data, registered with HealthGrid or not.
    # Only rounded area centres are sent to Overpass, never a patient's exact location.
    hospital_discovery_enabled: bool = True
    overpass_api_url: str = "https://overpass-api.de/api/interpreter"
    # Overpass is slow under load (tens of seconds is normal). Refreshes run in the
    # background, so this never delays a patient's request.
    overpass_timeout_seconds: float = Field(default=60.0, gt=0, le=180)
    hospital_discovery_background_refresh: bool = True
    # Retries only on timeouts, 429 and 5xx, with exponential backoff (1 s, 2 s, ...).
    overpass_max_retries: int = Field(default=1, ge=0, le=3)
    # The Overpass usage policy asks clients to identify themselves.
    overpass_user_agent: str = "HealthGrid/0.1 (hospital discovery; self-hosted)"
    # Upper bound for upstream requests from this deployment (all users together).
    overpass_max_requests_per_minute: int = Field(default=6, ge=1, le=60)
    # How long a refreshed area is reused before Overpass is asked again (seconds).
    hospital_discovery_cache_ttl: int = Field(default=86_400, ge=60, le=30 * 86_400)
    hospital_discovery_default_radius_km: int = Field(default=25, ge=1, le=50)
    hospital_discovery_max_radius_km: int = Field(default=50, ge=1, le=50)
    hospital_discovery_max_results: int = Field(default=100, ge=10, le=300)
    hospital_discovery_searches_per_minute: int = Field(default=30, ge=1, le=300)

    # ---------- Stage 7: ambulance coordination and GPS ----------
    # An assignment not accepted within this time is cancelled automatically.
    ambulance_accept_minutes: int = Field(default=10, ge=1, le=120)
    # Suggested client intervals (seconds) while moving / stationary.
    gps_interval_moving_seconds: int = Field(default=5, ge=2, le=60)
    gps_interval_stationary_seconds: int = Field(default=15, ge=5, le=300)
    # Server-side limit per operator account (updates per minute).
    gps_updates_per_minute: int = Field(default=30, ge=1, le=120)
    # Fixes older than this (by device time) or further in the future are not used.
    gps_max_age_seconds: int = Field(default=120, ge=10, le=3600)
    gps_max_future_seconds: int = Field(default=30, ge=0, le=300)
    # Fixes less accurate than this are not used.
    gps_max_accuracy_m: float = Field(default=1000, gt=0, le=10000)
    # Trail thinning: keep a point when the ambulance moved this far or this long passed.
    gps_history_min_distance_m: float = Field(default=25, ge=0, le=1000)
    gps_history_min_interval_seconds: int = Field(default=30, ge=0, le=600)
    # Location shown as "temporarily unavailable" after this long without a fix.
    gps_stale_after_seconds: int = Field(default=60, ge=10, le=3600)
    # Trip trails are deleted after this many days (python -m app.cli purge-locations).
    location_history_retention_days: int = Field(default=30, ge=1, le=365)
    # Route cache; origins rounded to ~100 m, so moving recalculates the route.
    route_cache_seconds: int = Field(default=60, ge=0, le=3600)

    @model_validator(mode="after")
    def _validate_matching_weights(self) -> "Settings":
        """Stage 9: the six matching weights are percentages and must add up to 100, so
        one documented rule applies (docs/MATCHING_ALGORITHM.md). Startup fails otherwise."""
        weights = (
            self.matching_weight_resource_availability,
            self.matching_weight_distance,
            self.matching_weight_freshness,
            self.matching_weight_verification,
            self.matching_weight_department,
            self.matching_weight_emergency,
        )
        if abs(sum(weights) - 100) > 0.01:
            raise ValueError(
                f"MATCHING_WEIGHT_* values must add up to 100 (they add up to {sum(weights):g})."
            )
        return self

    @model_validator(mode="after")
    def _forbid_placeholder_secrets_outside_dev(self) -> "Settings":
        if self.environment in ("staging", "production"):
            if self.secret_key.get_secret_value().startswith("change-me"):
                raise ValueError("SECRET_KEY still has its placeholder value.")
            if self.postgres_password.get_secret_value() == "change-me":
                raise ValueError("POSTGRES_PASSWORD still has its placeholder value.")
        return self

    @model_validator(mode="after")
    def _enforce_safe_auth_settings(self) -> "Settings":
        if self.refresh_cookie_samesite == "none" and not self.refresh_cookie_is_secure:
            raise ValueError("REFRESH_COOKIE_SAMESITE=none requires a Secure cookie.")
        if self.environment in ("staging", "production"):
            if not self.refresh_cookie_is_secure:
                raise ValueError("The refresh cookie must be Secure outside development/test.")
            if self.password_reset_dev_expose_token:
                raise ValueError(
                    "PASSWORD_RESET_DEV_EXPOSE_TOKEN must be false outside development/test."
                )
            if not self.rate_limit_enabled:
                raise ValueError("Rate limiting cannot be disabled outside development/test.")
        return self

    @model_validator(mode="after")
    def _enforce_safe_deployment_settings(self) -> "Settings":
        if self.environment in ("staging", "production"):
            if self.debug:
                raise ValueError("DEBUG must be false outside development/test.")
            if not self.cors_origins:
                raise ValueError("BACKEND_CORS_ORIGINS must list the site's public origin.")
            for origin in [*self.cors_origins, self.frontend_url]:
                if origin.startswith("https://") or _is_local_origin(origin):
                    continue
                raise ValueError(
                    f"{origin!r} must use https:// outside development/test "
                    "(plain http is allowed only for localhost)."
                )
        return self

    @model_validator(mode="after")
    def _freshness_thresholds_in_order(self) -> "Settings":
        if self.resource_fresh_max_minutes >= self.resource_aging_max_minutes:
            raise ValueError(
                "RESOURCE_FRESH_MAX_MINUTES must be smaller than RESOURCE_AGING_MAX_MINUTES."
            )
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.backend_cors_origins.split(",") if origin.strip()]

    @property
    def refresh_cookie_is_secure(self) -> bool:
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.environment not in ("development", "test")

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.environment != "production"

    @property
    def is_dev_like(self) -> bool:
        return self.environment in ("development", "test")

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


def _is_local_origin(origin: str) -> bool:
    return re.fullmatch(r"http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", origin) is not None


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance. Use this everywhere instead of Settings()."""
    return Settings()  # type: ignore[call-arg]  # values come from env
