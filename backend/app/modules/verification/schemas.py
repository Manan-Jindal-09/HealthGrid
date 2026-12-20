"""Verification-staff request/response models."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.permissions import UserRole
from app.database.models import (
    HospitalType,
    HospitalVerificationStatus,
    OperationalStatus,
    OwnershipType,
    ResourceVerificationAction,
    ResourceVerificationStatus,
)
from app.modules.hospitals.schemas import HospitalPrivate
from app.modules.resources.schemas import ResourceOut

Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]

HospitalReviewDecision = Literal["start_review", "approve", "reject", "request_changes"]


class HospitalReviewRequest(BaseModel):
    """pending --start_review--> under_review --approve|reject|request_changes--> ..."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "action": "request_changes",
                "notes": "Please upload the full registration number as printed on the licence.",
            }
        },
    )

    action: HospitalReviewDecision
    notes: Notes | None = Field(
        default=None,
        description="Shared with the hospital's administrators (never public). "
        "Required for request_changes.",
    )
    rejection_reason: Reason | None = Field(
        default=None, description="Required for reject (at least 10 characters)."
    )

    @model_validator(mode="after")
    def _required_texts(self) -> "HospitalReviewRequest":
        if self.action == "reject" and not self.rejection_reason:
            raise ValueError("A rejection needs a reason (at least 10 characters).")
        if self.action == "request_changes" and not self.notes:
            raise ValueError("Describe the changes you need in the notes.")
        if self.action != "reject" and self.rejection_reason:
            raise ValueError("rejection_reason is only used when rejecting.")
        return self


ResourceDecision = Literal["verify", "dispute"]


class ResourceReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ResourceDecision
    version: int = Field(ge=1, description="The resource version you reviewed.")
    notes: Notes | None = None
    reason: Reason | None = Field(default=None, description="Required to dispute.")

    @model_validator(mode="after")
    def _reason_for_dispute(self) -> "ResourceReviewRequest":
        if self.decision == "dispute" and not self.reason:
            raise ValueError("Disputing a resource needs a reason (at least 10 characters).")
        return self


class VerificationHospitalItem(BaseModel):
    id: uuid.UUID
    name: str
    registration_number: str
    hospital_type: HospitalType
    ownership_type: OwnershipType
    city: str
    state: str
    verification_status: HospitalVerificationStatus
    submitted_at: datetime
    verified_at: datetime | None
    is_simulated: bool


class AdminContact(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    is_active: bool
    created_at: datetime


class VerificationHospitalDetail(HospitalPrivate):
    administrators: list[AdminContact]
    allowed_actions: list[HospitalReviewDecision]


class ResourceQueueItem(BaseModel):
    hospital_id: uuid.UUID
    hospital_name: str
    hospital_city: str
    resource: ResourceOut


class ResourceReviewEntry(BaseModel):
    id: int
    action: ResourceVerificationAction
    previous_status: ResourceVerificationStatus
    new_status: ResourceVerificationStatus
    notes: str | None
    reason: str | None
    actor_role: UserRole
    actor_name: str
    resource_version: int
    total_quantity: int
    available_quantity: int
    operational_status: OperationalStatus | None
    created_at: datetime


class ResourceReviewDetail(BaseModel):
    hospital_id: uuid.UUID
    hospital_name: str
    hospital_city: str
    hospital_verification_status: HospitalVerificationStatus
    resource: ResourceOut
    reviews: list[ResourceReviewEntry]
    allowed_decisions: list[ResourceDecision]
