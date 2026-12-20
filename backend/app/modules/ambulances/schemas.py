"""Request and response models for ambulance fleet, dispatch and tracking (Stage 7)."""

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.geo import Latitude, Longitude
from app.core.permissions import UserRole
from app.database.models import (
    AmbulanceCapability,
    AmbulanceStatus,
    AmbulanceType,
    AssignmentStatus,
    DestinationChangeStatus,
    EmergencyPriority,
    EmergencyRequestType,
    OperatorStatus,
)

_NUMBER = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,19}$")
_REGISTRATION = re.compile(r"^[A-Z0-9][A-Z0-9 -]{3,19}$")
_PHONE = re.compile(r"^\+?[0-9 ()-]{7,20}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _unique_capabilities(values: list[AmbulanceCapability]) -> list[AmbulanceCapability]:
    seen: list[AmbulanceCapability] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


# ---------------------------------------------------------------------------
# Shared pieces
# ---------------------------------------------------------------------------


class GeoPoint(BaseModel):
    latitude: float
    longitude: float


class LastLocation(BaseModel):
    latitude: float
    longitude: float
    accuracy_m: float | None
    heading: float | None
    speed_mps: float | None
    recorded_at: datetime | None  # device time
    received_at: datetime  # server time: used for freshness
    age_seconds: int
    is_stale: bool


class OperatorRef(BaseModel):
    id: uuid.UUID
    full_name: str
    status: OperatorStatus


class AmbulanceBrief(BaseModel):
    id: uuid.UUID
    ambulance_number: str
    ambulance_type: AmbulanceType
    capabilities: list[AmbulanceCapability]
    status: AmbulanceStatus


class HospitalBrief(BaseModel):
    id: uuid.UUID
    name: str
    address_line: str | None = None
    city: str | None = None


# ---------------------------------------------------------------------------
# Fleet (hospital admins)
# ---------------------------------------------------------------------------


class _AmbulanceFields(_Strict):
    ambulance_type: AmbulanceType | None = None
    capacity: int | None = Field(default=None, ge=1, le=10)
    capabilities: list[AmbulanceCapability] | None = Field(default=None, max_length=7)
    base_latitude: Latitude | None = None
    base_longitude: Longitude | None = None

    @field_validator("capabilities")
    @classmethod
    def _dedupe(cls, value: list[AmbulanceCapability] | None) -> list[AmbulanceCapability] | None:
        return _unique_capabilities(value) if value is not None else None

    @model_validator(mode="after")
    def _both_coordinates(self) -> "_AmbulanceFields":
        if (self.base_latitude is None) != (self.base_longitude is None):
            raise ValueError("Give both base_latitude and base_longitude, or neither.")
        return self


class AmbulanceCreate(_AmbulanceFields):
    ambulance_number: str = Field(min_length=2, max_length=20, examples=["AMB-101"])
    vehicle_registration_number: str = Field(min_length=4, max_length=20, examples=["MH12AB1234"])
    ambulance_type: AmbulanceType
    capacity: int = Field(default=1, ge=1, le=10)
    capabilities: list[AmbulanceCapability] = Field(default_factory=list, max_length=7)

    @field_validator("ambulance_number")
    @classmethod
    def _number(cls, value: str) -> str:
        value = value.upper()
        if not _NUMBER.match(value):
            raise ValueError("Use 2-20 letters, digits or hyphens (e.g. AMB-101).")
        return value

    @field_validator("vehicle_registration_number")
    @classmethod
    def _registration(cls, value: str) -> str:
        value = " ".join(value.upper().split())
        if not _REGISTRATION.match(value):
            raise ValueError("Use 4-20 letters, digits, spaces or hyphens.")
        return value


class AmbulanceUpdate(_AmbulanceFields):
    """Details only. Status, crew and location change through their own actions."""

    clear_base_location: bool = False


class CrewUpdate(_Strict):
    operator_id: uuid.UUID | None


class ServiceStatusUpdate(_Strict):
    out_of_service: bool


class AmbulanceOut(BaseModel):
    id: uuid.UUID
    ambulance_number: str
    vehicle_registration_number: str
    ambulance_type: AmbulanceType
    capacity: int
    capabilities: list[AmbulanceCapability]
    status: AmbulanceStatus
    is_active: bool
    is_simulated: bool
    operator: OperatorRef | None
    base_location: GeoPoint | None
    last_location: LastLocation | None
    active_assignment_id: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class FleetOperatorOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    license_number: str | None
    status: OperatorStatus
    suspended_reason: str | None
    ambulance_id: uuid.UUID | None
    ambulance_number: str | None
    active_assignment_id: uuid.UUID | None


class SuspendRequest(_Strict):
    reason: str = Field(min_length=5, max_length=300)


# ---------------------------------------------------------------------------
# Operator self-service
# ---------------------------------------------------------------------------


class OperatorProfileOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    license_number: str | None
    status: OperatorStatus
    suspended_reason: str | None
    hospital: HospitalBrief | None
    ambulance: AmbulanceBrief | None
    active_assignment_id: uuid.UUID | None


class OperatorProfileUpdate(_Strict):
    """Only these fields. Role, fleet, ambulance and status are never self-assigned."""

    phone: str | None = Field(default=None, max_length=20)
    license_number: str | None = Field(default=None, max_length=40)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value and not _PHONE.match(value):
            raise ValueError("Enter a valid phone number.")
        return value or None


class DutyUpdate(_Strict):
    on_duty: bool


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------


class EligibleAmbulance(BaseModel):
    ambulance: AmbulanceBrief
    operator: OperatorRef | None
    eligible: bool
    reasons: list[str]
    missing_capabilities: list[AmbulanceCapability]
    distance_km: float | None
    location_source: Literal["gps", "station"] | None
    location_age_seconds: int | None


class EligibleAmbulances(BaseModel):
    request_id: uuid.UUID
    request_number: str
    required_capabilities: list[AmbulanceCapability]
    ambulance_type: AmbulanceType | None
    items: list[EligibleAmbulance]
    gps_stale_after_seconds: int


class DispatchRequest(_Strict):
    ambulance_id: uuid.UUID
    required_capabilities: list[AmbulanceCapability] = Field(default_factory=list, max_length=7)
    note: str | None = Field(
        default=None,
        max_length=300,
        description="Logistics note for the crew (access, landmark). No medical details.",
    )

    @field_validator("required_capabilities")
    @classmethod
    def _dedupe(cls, value: list[AmbulanceCapability]) -> list[AmbulanceCapability]:
        return _unique_capabilities(value)


class ActionReason(_Strict):
    reason: str | None = Field(default=None, max_length=300)


class RequiredReason(_Strict):
    reason: str = Field(min_length=3, max_length=300)


AssignmentAction = Literal[
    "accept",
    "reject",
    "start",
    "arrive_pickup",
    "onboard",
    "depart",
    "arrive_hospital",
    "complete",
    "cancel",
]


class AssignmentSummary(BaseModel):
    id: uuid.UUID
    status: AssignmentStatus
    is_active: bool
    request_id: uuid.UUID
    request_number: str
    ambulance_number: str
    ambulance_type: AmbulanceType
    hospital_name: str
    assigned_at: datetime
    updated_at: datetime


class RequestRef(BaseModel):
    id: uuid.UUID
    request_number: str
    request_type: EmergencyRequestType
    priority: EmergencyPriority  # patient-reported, never a triage result


class PickupInfo(BaseModel):
    latitude: float
    longitude: float
    address: str | None


class PatientContactForCrew(BaseModel):
    """What the crew needs to find the patient. No medical text."""

    full_name: str
    contact_phone: str


class CrewContact(BaseModel):
    full_name: str
    phone: str | None


class AssignmentHistoryEntry(BaseModel):
    previous_status: AssignmentStatus | None
    new_status: AssignmentStatus
    actor_role: UserRole | None
    actor_label: str
    reason: str | None
    created_at: datetime


class AssignmentDetail(BaseModel):
    """One view for every role; fields a role may not see are null."""

    id: uuid.UUID
    status: AssignmentStatus
    is_active: bool
    viewer_role: UserRole
    request: RequestRef
    # Destination hospital (where the ambulance is going).
    hospital: HospitalBrief
    # Hospital that dispatched the ambulance and owns the trip (Stage 9).
    dispatching_hospital: HospitalBrief
    destination_changed_at: datetime | None
    # The viewer may ask for another destination now (Stage 9).
    can_request_destination_change: bool
    ambulance: AmbulanceBrief
    operator: CrewContact | None
    pickup: PickupInfo
    destination: GeoPoint
    patient_contact: PatientContactForCrew | None
    required_capabilities: list[AmbulanceCapability]
    dispatch_note: str | None
    assigned_at: datetime
    respond_by: datetime | None
    accepted_at: datetime | None
    departed_at: datetime | None
    arrived_at_pickup_at: datetime | None
    pickup_confirmed_at: datetime | None
    arrived_at: datetime | None
    completed_at: datetime | None
    rejected_at: datetime | None
    rejection_reason: str | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    tracking_allowed: bool
    last_location: LastLocation | None
    gps_stale_after_seconds: int
    allowed_actions: list[AssignmentAction]
    history: list[AssignmentHistoryEntry]
    version: int


class PatientAmbulanceStatus(BaseModel):
    request_id: uuid.UUID
    ambulance_requested_at: datetime | None
    can_request: bool
    assignment: AssignmentSummary | None


# ---------------------------------------------------------------------------
# GPS and routing
# ---------------------------------------------------------------------------


class LocationUpdate(_Strict):
    latitude: Latitude
    longitude: Longitude
    accuracy_meters: float = Field(ge=0, le=100_000)
    heading: float | None = Field(default=None, ge=0, le=360)
    speed_mps: float | None = Field(default=None, ge=0, le=150)
    recorded_at: datetime = Field(description="Device time of the fix (ISO-8601 with offset).")

    @field_validator("recorded_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("recorded_at needs a time zone offset (e.g. ...Z).")
        return value


class LocationResult(BaseModel):
    accepted: bool
    reason: Literal["stale", "out_of_order", "inaccurate"] | None
    server_received_at: datetime
    next_interval_seconds: int


class RouteLeg(BaseModel):
    from_label: str
    to_label: str
    straight_line_km: float
    road_distance_km: float | None
    duration_minutes: float | None


class RouteOut(BaseModel):
    assignment_id: uuid.UUID
    phase: Literal["to_pickup", "to_hospital", "closed"]
    ambulance_position: LastLocation | None
    pickup: GeoPoint
    destination: GeoPoint
    provider: Literal["osrm"] | None
    available: bool
    geometry: list[tuple[float, float]]
    legs: list[RouteLeg]
    eta_minutes_to_pickup: float | None
    eta_minutes_to_hospital: float | None
    traffic_aware: bool = False
    calculated_at: datetime
    note: str


# ---------------------------------------------------------------------------
# Destination changes (Stage 9)
# ---------------------------------------------------------------------------


class DestinationChangeCreate(_Strict):
    proposed_hospital_id: uuid.UUID
    # Operational reason, shown to the trip's participants and the proposed hospital.
    # Not for medical details.
    reason: str = Field(min_length=5, max_length=500)


class DestinationReview(_Strict):
    reason: str | None = Field(default=None, max_length=500)


class DestinationOption(BaseModel):
    hospital_id: uuid.UUID
    name: str
    city: str | None
    hospital_type: str
    emergency_services_available: bool
    straight_line_km: float | None
    is_simulated: bool


class DestinationTripBrief(BaseModel):
    """What the proposed hospital sees before it accepts: no patient identity, no
    coordinates, no medical text."""

    ambulance_number: str
    ambulance_type: AmbulanceType
    assignment_status: AssignmentStatus
    request_number: str
    request_type: str
    priority: str  # patient-reported
    required_capabilities: list[AmbulanceCapability]
    straight_line_km_to_proposed: float | None
    distance_from: Literal["ambulance", "pickup"] | None


class DestinationChangeOut(BaseModel):
    id: uuid.UUID
    assignment_id: uuid.UUID
    status: DestinationChangeStatus
    current_hospital: HospitalBrief
    proposed_hospital: HospitalBrief
    requester_role: UserRole
    requester_label: str
    reason: str
    reviewer_label: str | None
    review_reason: str | None
    requested_at: datetime
    reviewed_at: datetime | None
    version: int
    can_cancel: bool
    can_approve: bool
    can_reject: bool
    trip: DestinationTripBrief | None = None
    # Only in an approval response: whether a road route could be calculated.
    route_available: bool | None = None
