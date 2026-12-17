"""Patient profile request/response models.

The profile is private: only the patient sees it. Nothing here is returned by any
public endpoint. Medical notes are voluntary and reach a hospital only when the
patient explicitly shares them on an emergency request.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.fields import FullName, Phone
from app.core.geo import GeoPointIn
from app.database.models import BloodGroup, PatientSex

AddressLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)]
PlaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
PostalCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=16, pattern=r"^[A-Za-z0-9 -]+$"
    ),
]
ContactName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
MedicalNotes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class GeoPoint(BaseModel):
    latitude: float
    longitude: float


class ProfileCompletion(BaseModel):
    """Recommended details for emergencies. Medical information is never required."""

    percent: int
    missing: list[str]


class PatientProfile(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    date_of_birth: date | None
    sex: PatientSex | None
    blood_group: BloodGroup | None
    address_line: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    medical_notes: str | None
    default_location: GeoPoint | None
    completion: ProfileCompletion
    created_at: datetime
    updated_at: datetime


class PatientProfileUpdate(BaseModel):
    """Partial update. ``user_id``, ``role``, e-mail and any other field are refused (422)."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "phone": "+91 98765 43210",
                "date_of_birth": "1988-04-12",
                "blood_group": "O+",
                "city": "Pune",
                "emergency_contact_name": "Ravi Verma",
                "emergency_contact_phone": "+91 98765 00000",
                "default_location": {"latitude": 18.52, "longitude": 73.85},
            }
        },
    )

    full_name: FullName | None = None
    phone: Phone | None = None
    date_of_birth: date | None = None
    sex: PatientSex | None = None
    blood_group: BloodGroup | None = None
    address_line: AddressLine | None = None
    city: PlaceName | None = None
    state: PlaceName | None = None
    postal_code: PostalCode | None = None
    emergency_contact_name: ContactName | None = None
    emergency_contact_phone: Phone | None = None
    medical_notes: MedicalNotes | None = Field(
        default=None, description="Optional: allergies, conditions, medication."
    )
    default_location: GeoPointIn | None = None

    @field_validator("date_of_birth")
    @classmethod
    def _plausible_birth_date(cls, value: date | None) -> date | None:
        if value is None:
            return value
        today = date.today()
        if value > today:
            raise ValueError("Date of birth cannot be in the future.")
        if value.year < today.year - 130:
            raise ValueError("Enter a realistic date of birth.")
        return value

    @model_validator(mode="after")
    def _check(self) -> "PatientProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be empty.")
        return self
