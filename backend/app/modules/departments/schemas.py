"""Department request/response models."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

DepartmentName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Location = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class DepartmentCreateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "name": "Cardiology",
                "description": "Adult cardiology and cardiac emergencies.",
                "floor_or_location": "Block B, 2nd floor",
            }
        },
    )

    name: DepartmentName
    description: Description | None = None
    floor_or_location: Location | None = None


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DepartmentName | None = None
    description: Description | None = None
    floor_or_location: Location | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> "DepartmentUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field in ("name", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self


class DepartmentOut(BaseModel):
    id: uuid.UUID
    hospital_id: uuid.UUID
    name: str
    description: str | None
    floor_or_location: str | None
    is_active: bool
    active_specialist_count: int
    specialist_count: int
    created_at: datetime
    updated_at: datetime


class DepartmentPublic(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    floor_or_location: str | None
    specialist_count: int
