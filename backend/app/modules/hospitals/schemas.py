"""Hospital request/response models.

Three response shapes keep private data where it belongs:

- ``HospitalPublic``: approved hospitals for everyone (no registration number,
  no e-mail, no verification notes).
- ``HospitalPrivate``: the hospital's own administrators and verification staff.
- ``VerificationHospitalDetail`` (verification module): adds administrator contacts.

Requests use ``extra="forbid"``: a client cannot slip in ``verification_status``,
``registration_number`` (after registration), ``is_active`` or ``hospital_id``.
"""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.fields import Email, FullName, Phone
from app.core.permissions import UserRole
from app.database.models import (
    HospitalReviewAction,
    HospitalType,
    HospitalVerificationStatus,
    OwnershipType,
    ResourceCategory,
    TrackingMode,
)
from app.modules.auth.schemas import StrongPassword, UserPublic
from app.modules.resources.freshness import FreshnessStatus

_REGISTRATION_NUMBER = re.compile(r"[A-Z0-9][A-Z0-9/.\- ]{2,63}")


def normalize_registration_number(value: str) -> str:
    """Trim, collapse inner spaces and upper-case, so "mh/ 1234" and "MH/ 1234 " match."""
    normalized = " ".join(value.split()).upper()
    if not _REGISTRATION_NUMBER.fullmatch(normalized):
        raise ValueError(
            "Registration number must be 3-64 characters: letters, digits, spaces, '/', '-' or '.'."
        )
    return normalized


def _website_to_str(url: HttpUrl | None) -> str | None:
    return str(url) if url is not None else None


RegistrationNumber = Annotated[str, AfterValidator(normalize_registration_number)]
HospitalName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)
]
AddressLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=255)]
PlaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
PostalCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=16, pattern=r"^[A-Za-z0-9 -]+$"
    ),
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
OperatingHours = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Website = Annotated[HttpUrl, Field(description="Public website, e.g. https://hospital.example")]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


class HospitalDetailsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: HospitalName
    registration_number: RegistrationNumber = Field(
        description="Official registration/licence number. Unique across HealthGrid."
    )
    hospital_type: HospitalType
    ownership_type: OwnershipType
    description: Description | None = None
    email: Email = Field(description="Official e-mail for verification correspondence (private).")
    phone: Phone
    emergency_phone: Phone | None = None
    website: Website | None = None
    address_line: AddressLine
    city: PlaceName
    state: PlaceName
    postal_code: PostalCode
    country: PlaceName = "India"
    latitude: Latitude
    longitude: Longitude
    open_24_hours: bool = True
    operating_hours: OperatingHours | None = None
    emergency_services_available: bool = False


class HospitalAdminInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: FullName
    email: Email
    phone: Phone | None = None
    password: StrongPassword
    password_confirm: str

    @model_validator(mode="after")
    def _passwords_match(self) -> "HospitalAdminInput":
        if self.password != self.password_confirm:
            raise ValueError("The password and its confirmation do not match.")
        return self


class HospitalRegisterRequest(BaseModel):
    """Creates a NEW hospital (status ``pending``) and its first administrator."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "hospital": {
                    "name": "Sunrise Multispecialty Hospital (synthetic)",
                    "registration_number": "MH-PUNE-2026-0001",
                    "hospital_type": "multispecialty_hospital",
                    "ownership_type": "private",
                    "email": "admin@sunrise-hospital.example",
                    "phone": "+91 20 4000 1000",
                    "emergency_phone": "+91 20 4000 1111",
                    "address_line": "12 Example Road, Shivajinagar",
                    "city": "Pune",
                    "state": "Maharashtra",
                    "postal_code": "411005",
                    "latitude": 18.5308,
                    "longitude": 73.8475,
                    "open_24_hours": True,
                    "emergency_services_available": True,
                },
                "admin": {
                    "full_name": "Asha Kulkarni",
                    "email": "asha.kulkarni@sunrise-hospital.example",
                    "password": "Example-Passphrase-2026",
                    "password_confirm": "Example-Passphrase-2026",
                },
                "accept_terms": True,
                "authorized_representative": True,
            }
        },
    )

    hospital: HospitalDetailsInput
    admin: HospitalAdminInput
    accept_terms: bool = Field(description="Must be true: the administrator accepts the terms.")
    authorized_representative: bool = Field(
        description="Must be true: the person is authorized to register this hospital."
    )

    @field_validator("accept_terms", "authorized_representative")
    @classmethod
    def _must_be_true(cls, value: bool) -> bool:
        if not value:
            raise ValueError("This confirmation is required to register a hospital.")
        return value


# ---------------------------------------------------------------------------
# Profile updates
# ---------------------------------------------------------------------------

# Fields that identify the hospital. They can change only before approval.
IDENTITY_FIELDS = frozenset({"name", "hospital_type", "ownership_type"})
_REQUIRED_WHEN_SENT = frozenset(
    {
        "name",
        "hospital_type",
        "ownership_type",
        "email",
        "phone",
        "address_line",
        "city",
        "state",
        "postal_code",
        "country",
        "latitude",
        "longitude",
        "open_24_hours",
        "emergency_services_available",
    }
)


class HospitalUpdateRequest(BaseModel):
    """Partial update of the caller's own hospital. Registration number, verification
    fields, activity and ownership are not part of this model (sending them is a 422)."""

    model_config = ConfigDict(extra="forbid")

    name: HospitalName | None = None
    hospital_type: HospitalType | None = None
    ownership_type: OwnershipType | None = None
    description: Description | None = None
    email: Email | None = None
    phone: Phone | None = None
    emergency_phone: Phone | None = None
    website: Website | None = None
    address_line: AddressLine | None = None
    city: PlaceName | None = None
    state: PlaceName | None = None
    postal_code: PostalCode | None = None
    country: PlaceName | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    open_24_hours: bool | None = None
    operating_hours: OperatingHours | None = None
    emergency_services_available: bool | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> "HospitalUpdateRequest":
        sent = self.model_fields_set
        if not sent:
            raise ValueError("Provide at least one field to update.")
        cleared = sorted(
            field for field in sent & _REQUIRED_WHEN_SENT if getattr(self, field) is None
        )
        if cleared:
            raise ValueError(f"These fields cannot be empty: {', '.join(cleared)}.")
        if ("latitude" in sent) != ("longitude" in sent):
            raise ValueError("Send latitude and longitude together.")
        return self

    def changes(self) -> dict[str, object]:
        data: dict[str, object] = {field: getattr(self, field) for field in self.model_fields_set}
        if "website" in data:
            data["website"] = _website_to_str(self.website)
        return data


class ResubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = Field(default=None, description="Optional message to the reviewers.")


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class HospitalPublic(BaseModel):
    """What anyone may see about an *approved* hospital."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    hospital_type: HospitalType
    ownership_type: OwnershipType
    description: str | None
    phone: str
    emergency_phone: str | None
    website: str | None
    address_line: str
    city: str
    state: str
    postal_code: str
    country: str
    latitude: float
    longitude: float
    open_24_hours: bool
    operating_hours: str | None
    emergency_services_available: bool
    verification_status: HospitalVerificationStatus
    verified_at: datetime | None
    is_simulated: bool = Field(description="True for synthetic demo data.")


class CategoryAvailability(BaseModel):
    """Availability of one resource category at a hospital (active resources only)."""

    category: ResourceCategory
    label: str
    tracking_mode: TrackingMode
    resource_count: int
    total_quantity: int
    available_quantity: int
    operational_count: int = Field(description="Facilities currently operational.")
    verified_count: int
    oldest_update_at: datetime | None
    freshness_status: FreshnessStatus = Field(
        description="Freshness of the least recently updated resource in this category."
    )


class HospitalDiscoveryItem(HospitalPublic):
    """Public hospital plus what a patient needs to compare hospitals."""

    distance_km: float | None = Field(
        description="Straight-line distance from the location you sent (not travel time)."
    )
    departments: list[str]
    specialist_count: int
    on_duty_specialist_count: int
    resource_summary: list[CategoryAvailability]
    last_resource_update_at: datetime | None


class HospitalPrivate(HospitalPublic):
    """The hospital's own administrators and verification staff only."""

    registration_number: str
    email: str
    verification_notes: str | None
    rejection_reason: str | None
    submitted_at: datetime
    is_active: bool
    created_at: datetime
    updated_at: datetime
    identity_editable: bool = Field(
        description="Name, type and ownership can change only before approval."
    )
    profile_editable: bool = Field(description="False while under review or after rejection.")
    department_count: int
    specialist_count: int
    resource_count: int


class HospitalRegistrationResponse(BaseModel):
    message: str
    hospital: HospitalPrivate
    admin: UserPublic


class HospitalReviewEntry(BaseModel):
    id: int
    action: HospitalReviewAction
    previous_status: HospitalVerificationStatus | None
    new_status: HospitalVerificationStatus
    review_notes: str | None
    rejection_reason: str | None
    actor_role: UserRole
    actor_name: str | None = Field(
        description="Name of the person who acted. Hidden from hospitals for staff decisions."
    )
    created_at: datetime


class HospitalVerificationOverview(BaseModel):
    hospital: HospitalPrivate
    history: list[HospitalReviewEntry]
    next_step: str


SortOrder = Literal["name", "city", "recent", "distance"]
