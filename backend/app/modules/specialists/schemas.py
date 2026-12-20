"""Specialist request/response models. The phone number is private: it appears only
in the hospital's own view, never in ``SpecialistPublic``."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.fields import FullName, Phone
from app.database.models import SpecialistAvailability

Specialization = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
]
Qualification = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)
]
ExperienceYears = Annotated[int, Field(ge=0, le=70)]
Fee = Annotated[
    Decimal, Field(ge=0, le=1_000_000, max_digits=10, decimal_places=2, description="INR")
]


class SpecialistCreateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "department_id": "3f1c2d4e-0000-4000-8000-000000000001",
                "full_name": "Dr. Meera Iyer (synthetic)",
                "specialization": "Interventional cardiology",
                "qualification": "MBBS, MD, DM (Cardiology)",
                "experience_years": 12,
                "consultation_fee": "800.00",
                "availability_status": "on_call",
            }
        },
    )

    department_id: uuid.UUID
    full_name: FullName
    specialization: Specialization
    qualification: Qualification
    experience_years: ExperienceYears
    consultation_fee: Fee | None = None
    phone: Phone | None = None
    availability_status: SpecialistAvailability = SpecialistAvailability.OFF_DUTY


class SpecialistUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: uuid.UUID | None = None
    full_name: FullName | None = None
    specialization: Specialization | None = None
    qualification: Qualification | None = None
    experience_years: ExperienceYears | None = None
    consultation_fee: Fee | None = None
    phone: Phone | None = None
    availability_status: SpecialistAvailability | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> "SpecialistUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        nullable = {"consultation_fee", "phone"}
        cleared = sorted(
            field for field in self.model_fields_set - nullable if getattr(self, field) is None
        )
        if cleared:
            raise ValueError(f"These fields cannot be empty: {', '.join(cleared)}.")
        return self


class SpecialistOut(BaseModel):
    id: uuid.UUID
    hospital_id: uuid.UUID
    department_id: uuid.UUID
    department_name: str
    department_is_active: bool
    full_name: str
    specialization: str
    qualification: str
    experience_years: int
    consultation_fee: Decimal | None
    phone: str | None
    availability_status: SpecialistAvailability
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SpecialistPublic(BaseModel):
    id: uuid.UUID
    department_id: uuid.UUID
    department_name: str
    full_name: str
    specialization: str
    qualification: str
    experience_years: int
    consultation_fee: Decimal | None
    availability_status: SpecialistAvailability
