"""Patient profile responses."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.database.models import BloodGroup, PatientSex


class GeoPoint(BaseModel):
    latitude: float
    longitude: float


class PatientProfile(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    date_of_birth: date | None
    sex: PatientSex | None
    blood_group: BloodGroup | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    default_location: GeoPoint | None
    created_at: datetime
    updated_at: datetime
