"""Response models for the health module."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DependencyStatus = Literal["up", "down"]
OverallStatus = Literal["healthy", "degraded"]


class RootResponse(BaseModel):
    message: str = Field(examples=["Welcome to HealthGrid API"])
    status: str = Field(examples=["running"])


class DependencyHealth(BaseModel):
    status: DependencyStatus
    latency_ms: float | None = Field(default=None, description="Round-trip time of the check.")
    details: dict[str, str] = Field(default_factory=dict)
    error: str | None = None


class HealthDependencies(BaseModel):
    database: DependencyHealth
    redis: DependencyHealth


class HealthResponse(BaseModel):
    status: OverallStatus = Field(description="'healthy' only when every dependency is up.")
    service: str
    version: str
    environment: str
    timestamp: datetime
    dependencies: HealthDependencies


class LivenessResponse(BaseModel):
    status: Literal["alive"] = "alive"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"] = Field(
        description="'ready' only when PostgreSQL/PostGIS and Redis both answer."
    )
    checks: dict[str, DependencyStatus]
