"""Patient profile queries."""

import uuid

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.models import Patient
from app.modules.patients.schemas import GeoPoint, PatientProfile


def get_profile_for_user(db: Session, user_id: uuid.UUID) -> PatientProfile:
    # PostGIS returns the point's coordinates: ST_Y = latitude, ST_X = longitude.
    point = cast(Patient.default_location, Geometry)
    row = db.execute(
        select(Patient, func.ST_Y(point), func.ST_X(point)).where(Patient.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise NotFoundError("Patient profile not found.", code="patient_profile_not_found")
    patient, latitude, longitude = row
    location = GeoPoint(latitude=latitude, longitude=longitude) if latitude is not None else None
    return PatientProfile(
        id=patient.id,
        user_id=patient.user_id,
        date_of_birth=patient.date_of_birth,
        sex=patient.sex,
        blood_group=patient.blood_group,
        emergency_contact_name=patient.emergency_contact_name,
        emergency_contact_phone=patient.emergency_contact_phone,
        default_location=location,
        created_at=patient.created_at,
        updated_at=patient.updated_at,
    )
