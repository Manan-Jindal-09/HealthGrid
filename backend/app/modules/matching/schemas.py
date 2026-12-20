"""Request and response schemas for hospital matching.

Responses carry public hospital data and the engine's structured results only: no
patient coordinates, medical text, contact details or internal verification notes.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.database.models import (
    EmergencyRequestStatus,
    HospitalType,
    OperationalStatus,
    OwnershipType,
    ResourceCategory,
    ResourceType,
    ResourceVerificationStatus,
    TrackingMode,
)
from app.modules.matching.config import Dimension
from app.modules.resources.freshness import FreshnessStatus


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


class MatchingRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "emergency_request_id": "6f1c2d1e-0d8a-4b8e-9a51-6c1f0f0a2b3c",
                    "max_radius_km": 25,
                    "resource_types": ["ct scan"],
                    "department": "Cardiology",
                    "specialization": "Cardiologist",
                    "emergency_services_only": False,
                    "ownership_types": [],
                    "hospital_types": [],
                    "limit": 10,
                }
            ]
        },
    )

    emergency_request_id: uuid.UUID
    max_radius_km: float | None = Field(default=None, gt=0, le=1000)
    hospital_types: list[HospitalType] = Field(default_factory=list, max_length=10)
    ownership_types: list[OwnershipType] = Field(default_factory=list, max_length=5)
    department: str | None = Field(default=None, min_length=2, max_length=80)
    specialization: str | None = Field(default=None, min_length=2, max_length=80)
    # Specific resource types or aliases, e.g. "ct scan", "MRI", "ventilator".
    resource_types: list[str] = Field(default_factory=list, max_length=10)
    emergency_services_only: bool = False
    limit: int | None = Field(default=None, ge=1, le=100)

    _strip = field_validator("department", "specialization")(_clean)

    @field_validator("resource_types")
    @classmethod
    def _short(cls, values: list[str]) -> list[str]:
        if any(len(v) > 60 for v in values):
            raise ValueError("Each resource type must be at most 60 characters.")
        return values


class MatchedHospital(BaseModel):
    id: uuid.UUID
    name: str
    hospital_type: HospitalType
    ownership_type: OwnershipType
    city: str
    address_line: str
    latitude: float
    longitude: float
    emergency_services_available: bool
    verification_status: Literal["approved"] = "approved"


class DistanceInfo(BaseModel):
    distance_km: float | None
    source: Literal["postgis"] | None
    straight_line: bool = True


class EtaInfo(BaseModel):
    duration_minutes: float
    route_distance_km: float
    source: Literal["osrm"] = "osrm"
    traffic_aware: bool = False


class ScoreDimension(BaseModel):
    key: Dimension
    label: str
    score: float | None  # None = not applicable to this request
    weight: float  # configured weight (relative)
    effective_weight: float  # share of the final score, 0-1 (0 when not applicable)


class RequirementMatch(BaseModel):
    key: str
    label: str
    category: ResourceCategory
    state: Literal["confirmed", "provisional", "unavailable", "missing"]
    resource_id: uuid.UUID | None = None
    resource_name: str | None = None
    resource_type: ResourceType | None = None
    tracking_mode: TrackingMode | None = None
    available_quantity: int | None = None
    total_quantity: int | None = None
    unit: str | None = None
    operational_status: OperationalStatus | None = None
    verification_status: ResourceVerificationStatus | None = None
    freshness_status: FreshnessStatus | None = None
    last_updated_at: datetime | None = None
    version: int | None = None


class DepartmentMatchOut(BaseModel):
    requested_department: str | None
    matched_department: str | None
    requested_specialization: str | None
    specialists_on_duty: int
    specialists_on_call: int


class Recommendation(BaseModel):
    rank: int
    eligibility_status: Literal["eligible", "provisional"]
    hospital: MatchedHospital
    overall_score: float
    distance: DistanceInfo
    eta: EtaInfo | None
    score_breakdown: list[ScoreDimension]
    requirements: list[RequirementMatch]
    department_match: DepartmentMatchOut | None
    matching_reasons: list[str]
    warnings: list[str]


class ExcludedHospital(BaseModel):
    hospital_id: uuid.UUID
    name: str
    city: str
    distance_km: float | None
    reason_codes: list[str]
    reasons: list[str]


class RequirementOut(BaseModel):
    key: str
    label: str
    category: ResourceCategory
    resource_types: list[ResourceType]
    source: Literal["request_type", "patient_selected", "criteria"]


class CriteriaOut(BaseModel):
    requirements: list[RequirementOut]
    radius_km: float
    hospital_types: list[HospitalType]
    ownership_types: list[OwnershipType]
    department: str | None
    specialization: str | None
    emergency_services_only: bool
    limit: int


class RoutingInfo(BaseModel):
    provider: Literal["osrm"] | None
    available: bool
    note: str


class UnregisteredNearby(BaseModel):
    """A nearby hospital found in public map data that is not a HealthGrid partner
    (Part 10). Not scored and not selectable: its resources are unknown and it cannot
    receive a request through HealthGrid. No contact details are stored with the run."""

    discovered_id: uuid.UUID
    name: str | None
    city: str | None
    address: str | None
    latitude: float
    longitude: float
    distance_km: float | None
    emergency: Literal["yes", "no", "unknown"]
    discovery_status: str
    source: str
    external_id: str
    is_simulated: bool


class DiscoveryInfo(BaseModel):
    status: str
    refreshed_at: datetime | None
    message: str
    attribution: str


class MatchingResult(BaseModel):
    recommendation_id: uuid.UUID
    emergency_request_id: uuid.UUID
    request_number: str
    request_status: EmergencyRequestStatus
    # True while the request is unassigned: the patient may send it to a listed hospital.
    selectable: bool
    generated_at: datetime
    algorithm_version: str
    # Algorithm version + hash of the weights and parameters in force (Stage 9).
    # Absent from recommendations stored before Stage 9.
    config_version: str | None = None
    location_source: Literal["emergency_request"] = "emergency_request"
    criteria: CriteriaOut
    results: list[Recommendation]
    provisional_results: list[Recommendation]
    excluded_hospitals: list[ExcludedHospital]
    eligible_count: int
    provisional_count: int
    excluded_count: int
    candidates_considered: int
    routing: RoutingInfo
    limitations: list[str]
    # Part 10: nearby hospitals that never registered (unscored). Empty for older runs.
    nearby_not_on_healthgrid: list[UnregisteredNearby] = Field(default_factory=list)
    discovery: DiscoveryInfo | None = None
