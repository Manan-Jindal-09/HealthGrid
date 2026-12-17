"""Healthcare resource request/response models.

``available_quantity`` is never accepted from a client (``extra="forbid"`` turns
it into a 422). The server, and ultimately PostgreSQL's generated column,
computes it as total - occupied - reserved - out_of_service.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.database.models import (
    OperationalStatus,
    ResourceCategory,
    ResourceChangeType,
    ResourceDataSource,
    ResourceType,
    ResourceVerificationStatus,
    TrackingMode,
)
from app.modules.resources.catalogue import kind_of
from app.modules.resources.freshness import FreshnessStatus

MAX_QUANTITY = 100_000

Quantity = Annotated[int, Field(ge=0, le=MAX_QUANTITY)]
ResourceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
OptionalNote = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
Version = Annotated[
    int, Field(ge=1, description="The resource version this change is based on (optimistic lock).")
]

_ALLOCATION_ERROR = (
    "Occupied, reserved and out-of-service quantities together cannot exceed the total quantity."
)


class _Quantities(BaseModel):
    total_quantity: Quantity | None = None
    occupied_quantity: Quantity | None = None
    reserved_quantity: Quantity | None = None
    out_of_service_quantity: Quantity | None = None
    operational_status: OperationalStatus | None = None

    def quantity_fields_sent(self) -> bool:
        return any(
            value is not None
            for value in (
                self.total_quantity,
                self.occupied_quantity,
                self.reserved_quantity,
                self.out_of_service_quantity,
            )
        )

    def check_allocations(self) -> None:
        total = self.total_quantity or 0
        allocated = (
            (self.occupied_quantity or 0)
            + (self.reserved_quantity or 0)
            + (self.out_of_service_quantity or 0)
        )
        if allocated > total:
            raise ValueError(_ALLOCATION_ERROR)

    def validate_for(self, tracking_mode: TrackingMode) -> None:
        """Raise ValueError unless the values fit the resource's tracking mode."""
        if tracking_mode is TrackingMode.COUNT:
            if self.operational_status is not None:
                raise ValueError("Counted resources take quantities, not an operational status.")
            if self.total_quantity is None:
                raise ValueError("total_quantity is required.")
            self.check_allocations()
        else:
            if self.operational_status is None:
                raise ValueError("Facilities take an operational_status instead of quantities.")
            if self.quantity_fields_sent():
                raise ValueError("Facilities are tracked by status only; omit the quantities.")


class ResourceCreateRequest(_Quantities):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "resource_type": "icu_bed",
                "total_quantity": 20,
                "occupied_quantity": 15,
                "reserved_quantity": 2,
                "out_of_service_quantity": 1,
                "change_reason": "Initial ICU capacity",
            }
        },
    )

    resource_type: ResourceType
    resource_name: ResourceName | None = Field(
        default=None, description="Defaults to the catalogue label, e.g. 'ICU beds'."
    )
    description: Description | None = None
    unit: Unit | None = Field(default=None, description="Defaults to the catalogue unit.")
    change_reason: Reason | None = None

    @model_validator(mode="after")
    def _fits_resource_type(self) -> "ResourceCreateRequest":
        kind = kind_of(self.resource_type)
        self.validate_for(kind.tracking_mode)
        if kind.requires_custom_name and self.resource_name is None:
            raise ValueError("Give this resource a descriptive resource_name.")
        return self


class AvailabilityUpdateRequest(_Quantities):
    """Full replacement of the availability values. Counted resources send all four
    quantities (omitted allocations count as 0); facilities send ``operational_status``.
    Sending the same values again simply confirms them and refreshes the freshness."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "version": 3,
                "total_quantity": 20,
                "occupied_quantity": 17,
                "reserved_quantity": 1,
                "out_of_service_quantity": 1,
                "change_reason": "Two admissions from the emergency department",
            }
        },
    )

    version: Version
    change_reason: Reason


class ResourceDetailsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    change_reason: Reason
    resource_name: ResourceName | None = None
    description: Description | None = None
    unit: Unit | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _something_changes(self) -> "ResourceDetailsUpdateRequest":
        editable = {"resource_name", "description", "unit", "is_active"}
        if not editable & self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field in ("resource_name", "unit", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    note: OptionalNote | None = Field(default=None, description="Optional note for the reviewer.")


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class CatalogueEntry(BaseModel):
    resource_type: ResourceType
    category: ResourceCategory
    category_label: str
    label: str
    unit: str
    tracking_mode: TrackingMode
    description: str
    requires_custom_name: bool


class ResourcePublic(BaseModel):
    """Public view. Availability is hospital-reported; ``verification_status`` and
    ``freshness_status`` are independent and both always present."""

    id: uuid.UUID
    hospital_id: uuid.UUID
    resource_type: ResourceType
    category: ResourceCategory
    tracking_mode: TrackingMode
    resource_name: str
    description: str | None
    unit: str
    total_quantity: int | None = Field(description="null for facilities tracked by status.")
    occupied_quantity: int | None = Field(description="null for facilities tracked by status.")
    available_quantity: int | None = Field(description="null for facilities tracked by status.")
    operational_status: OperationalStatus | None
    verification_status: ResourceVerificationStatus
    freshness_status: FreshnessStatus
    last_updated_at: datetime | None
    last_verified_at: datetime | None
    is_simulated: bool


class ResourceOut(BaseModel):
    """The owning hospital's view, with the full breakdown and the lock version."""

    id: uuid.UUID
    hospital_id: uuid.UUID
    resource_type: ResourceType
    category: ResourceCategory
    tracking_mode: TrackingMode
    resource_name: str
    description: str | None
    unit: str
    total_quantity: int
    occupied_quantity: int
    reserved_quantity: int
    out_of_service_quantity: int
    available_quantity: int
    operational_status: OperationalStatus | None
    verification_status: ResourceVerificationStatus
    freshness_status: FreshnessStatus
    verification_feedback: str | None = Field(
        description="Latest reviewer note or dispute reason, if any."
    )
    data_source: ResourceDataSource
    last_updated_at: datetime | None
    last_updated_by_name: str | None
    last_verified_at: datetime | None
    version: int
    is_active: bool
    is_simulated: bool
    created_at: datetime
    updated_at: datetime


class ResourceHistoryEntry(BaseModel):
    id: int
    resource_id: uuid.UUID
    resource_name: str
    resource_type: ResourceType
    change_type: ResourceChangeType
    change_source: ResourceDataSource
    changed_by_id: uuid.UUID | None
    changed_by_name: str | None
    previous_total: int | None
    new_total: int
    previous_occupied: int | None
    new_occupied: int
    previous_reserved: int | None
    new_reserved: int
    previous_out_of_service: int | None
    new_out_of_service: int
    previous_available: int | None
    new_available: int
    previous_operational_status: OperationalStatus | None
    new_operational_status: OperationalStatus | None
    change_reason: str
    resource_version: int
    created_at: datetime


class CategorySummary(BaseModel):
    category: ResourceCategory
    label: str
    tracking_mode: TrackingMode
    resource_count: int
    total_quantity: int
    available_quantity: int
    operational_count: int = Field(description="Facilities currently operational.")


class StaleResource(BaseModel):
    id: uuid.UUID
    resource_name: str
    resource_type: ResourceType
    freshness_status: FreshnessStatus
    last_updated_at: datetime | None


class ResourceSummary(BaseModel):
    hospital_id: uuid.UUID
    active_resource_count: int
    inactive_resource_count: int
    categories: list[CategorySummary]
    freshness_counts: dict[FreshnessStatus, int]
    verification_counts: dict[ResourceVerificationStatus, int]
    needs_update: list[StaleResource] = Field(
        description="Active resources whose availability is stale or was never reported."
    )
    last_resource_update_at: datetime | None
    recent_changes: list[ResourceHistoryEntry]
    fresh_within_minutes: int
    stale_after_minutes: int


class PublicResourceSearchItem(BaseModel):
    hospital_id: uuid.UUID
    hospital_name: str
    city: str
    state: str
    is_simulated_hospital: bool
    resource: ResourcePublic
