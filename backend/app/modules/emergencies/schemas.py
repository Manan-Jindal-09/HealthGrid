"""Emergency request models.

Wording matters here: ``priority`` is what the patient reported, never a clinical
triage result, and ``submitted`` / ``pending_hospital_review`` never mean "accepted".
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.fields import Phone
from app.core.geo import GeoPointIn
from app.core.permissions import UserRole
from app.database.models import (
    BloodGroup,
    EmergencyPriority,
    EmergencyRequestStatus,
    EmergencyRequestType,
    PatientSex,
    ResourceCategory,
)

FreeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=255)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
DeclineReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)
]

PatientAction = Literal["cancel", "select_hospital"]
HospitalAction = Literal["accept", "decline", "complete"]
StatusGroup = Literal["active", "closed", "all"]


class EmergencyRequestCreate(BaseModel):
    """The patient comes from the signed-in account; a ``patient_id`` field is refused."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "request_type": "icu_requirement",
                "priority": "high",
                "description": "Breathing difficulty since this morning (synthetic example).",
                "required_resources": ["icu_beds", "oxygen_support"],
                "location": {"latitude": 18.5204, "longitude": 73.8567},
                "location_address": "Near Shaniwar Wada, Pune",
                "contact_phone": "+91 98765 43210",
                "hospital_id": None,
                "share_medical_info": False,
            }
        },
    )

    request_type: EmergencyRequestType
    priority: EmergencyPriority = Field(
        description="Self-reported urgency. Not a clinical triage assessment."
    )
    description: FreeText | None = None
    symptoms_summary: FreeText | None = None
    additional_info: FreeText | None = None
    required_resources: list[ResourceCategory] = Field(default_factory=list, max_length=7)
    location: GeoPointIn
    location_address: Address | None = None
    contact_phone: Phone
    hospital_id: uuid.UUID | None = Field(
        default=None, description="An approved hospital, or null to choose one later."
    )
    share_medical_info: bool = Field(
        default=False,
        description="Share age, sex, blood group and medical notes from your profile "
        "with the selected hospital.",
    )

    @field_validator("required_resources")
    @classmethod
    def _unique(cls, value: list[ResourceCategory]) -> list[ResourceCategory]:
        return list(dict.fromkeys(value))


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Note | None = None


class SelectHospitalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hospital_id: uuid.UUID


class AcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = Field(
        default=None, description="Shown to the patient, e.g. which entrance."
    )


class DeclineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: DeclineReason = Field(description="Shown to the patient (at least 5 characters).")


class CompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = None


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class HospitalRef(BaseModel):
    id: uuid.UUID
    name: str
    city: str
    address_line: str
    phone: str
    emergency_phone: str | None


class StatusHistoryEntry(BaseModel):
    id: int
    previous_status: EmergencyRequestStatus | None
    new_status: EmergencyRequestStatus
    actor_role: UserRole | None
    actor_label: str = Field(description="'You', 'Hospital', a staff name or 'System'.")
    change_reason: str | None
    created_at: datetime


class EmergencyRequestSummary(BaseModel):
    id: uuid.UUID
    request_number: str
    request_type: EmergencyRequestType
    priority: EmergencyPriority
    status: EmergencyRequestStatus
    hospital: HospitalRef | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    is_active: bool


class AmbulanceInfo(BaseModel):
    """Stage 7: ambulance state of this request (the trip itself has its own endpoint)."""

    requested_at: datetime | None
    assignment_id: uuid.UUID | None
    assignment_status: str | None


class EmergencyRequestDetail(EmergencyRequestSummary):
    """The patient's own view, including their exact location."""

    description: str | None
    symptoms_summary: str | None
    additional_info: str | None
    required_resources: list[ResourceCategory]
    latitude: float
    longitude: float
    location_address: str | None
    contact_phone: str
    shares_medical_info: bool
    hospital_note: str | None
    decline_reason: str | None
    cancellation_reason: str | None
    responded_at: datetime | None
    closed_at: datetime | None
    cancelled_at: datetime | None
    allowed_actions: list[PatientAction]
    ambulance: AmbulanceInfo
    history: list[StatusHistoryEntry]


class SharedMedicalInfo(BaseModel):
    age_years: int | None
    sex: PatientSex | None
    blood_group: BloodGroup | None
    medical_notes: str | None


class PatientContact(BaseModel):
    full_name: str
    contact_phone: str


class HospitalRequestSummary(BaseModel):
    id: uuid.UUID
    request_number: str
    request_type: EmergencyRequestType
    priority: EmergencyPriority
    status: EmergencyRequestStatus
    patient_name: str
    required_resources: list[ResourceCategory]
    distance_km: float = Field(description="Straight-line distance from your hospital.")
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None


class HospitalRequestDetail(HospitalRequestSummary):
    """What the selected hospital may see. Only requests sent to it, never others."""

    description: str | None
    symptoms_summary: str | None
    additional_info: str | None
    patient: PatientContact
    latitude: float
    longitude: float
    location_address: str | None
    shared_medical_info: SharedMedicalInfo | None
    hospital_note: str | None
    decline_reason: str | None
    cancellation_reason: str | None
    responded_at: datetime | None
    closed_at: datetime | None
    allowed_actions: list[HospitalAction]
    ambulance: AmbulanceInfo
    history: list[StatusHistoryEntry]
