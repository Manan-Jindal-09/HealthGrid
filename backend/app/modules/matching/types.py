"""Plain data the engine works on. The service loads these from the database; the
engine itself never touches the database, which keeps it deterministic and testable."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.database.models import (
    HospitalType,
    OperationalStatus,
    OwnershipType,
    ResourceCategory,
    ResourceType,
    ResourceVerificationStatus,
    SpecialistAvailability,
    TrackingMode,
)
from app.modules.matching.config import Dimension
from app.modules.matching.requirements import Requirement
from app.modules.resources.freshness import FreshnessStatus


@dataclass(frozen=True)
class ResourceFacts:
    id: uuid.UUID
    resource_type: ResourceType
    category: ResourceCategory
    tracking_mode: TrackingMode
    name: str
    unit: str
    total_quantity: int
    available_quantity: int
    operational_status: OperationalStatus | None
    verification_status: ResourceVerificationStatus
    last_updated_at: datetime | None
    version: int


@dataclass(frozen=True)
class SpecialistFacts:
    specialization: str
    department: str
    availability: SpecialistAvailability


@dataclass(frozen=True)
class HospitalFacts:
    id: uuid.UUID
    name: str
    hospital_type: HospitalType
    ownership_type: OwnershipType
    city: str
    address_line: str
    latitude: float
    longitude: float
    emergency_services_available: bool
    distance_km: float | None
    resources: tuple[ResourceFacts, ...] = ()
    departments: tuple[str, ...] = ()
    specialists: tuple[SpecialistFacts, ...] = ()


@dataclass(frozen=True)
class Criteria:
    requirements: tuple[Requirement, ...]
    department: str | None = None
    specialization: str | None = None
    emergency_services_only: bool = False

    @property
    def needs_emergency(self) -> bool:
        return self.emergency_services_only or any(r.is_emergency for r in self.requirements)


class RequirementState(StrEnum):
    CONFIRMED = "confirmed"  # usable, recent (fresh/aging) and not disputed
    PROVISIONAL = "provisional"  # usable, but stale/unknown/disputed data
    UNAVAILABLE = "unavailable"  # records exist but none reports availability
    MISSING = "missing"  # no record of this resource at the hospital


@dataclass(frozen=True)
class RequirementResult:
    requirement: Requirement
    state: RequirementState
    resource: ResourceFacts | None  # the best matching record, if any
    freshness: FreshnessStatus | None
    reason_code: str | None = None  # why it is not confirmed


class Eligibility(StrEnum):
    ELIGIBLE = "eligible"
    PROVISIONAL = "provisional"
    EXCLUDED = "excluded"


@dataclass(frozen=True)
class DepartmentMatch:
    requested_department: str | None
    matched_department: str | None
    requested_specialization: str | None
    specialists_on_duty: int
    specialists_on_call: int
    specialists_off_duty: int


@dataclass(frozen=True)
class Exclusion:
    code: str
    message: str


@dataclass
class Evaluation:
    hospital: HospitalFacts
    eligibility: Eligibility
    requirements: list[RequirementResult]
    department: DepartmentMatch | None
    exclusions: list[Exclusion] = field(default_factory=list)
    scores: dict[Dimension, float | None] = field(default_factory=dict)
    overall_score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rank: int | None = None
