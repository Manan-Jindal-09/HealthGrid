"""Patient profile queries and updates (the patient's own profile only)."""

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.geo import point
from app.database.models import Patient, User
from app.modules.patients.schemas import (
    GeoPoint,
    PatientProfile,
    PatientProfileUpdate,
    ProfileCompletion,
)

logger = logging.getLogger("healthgrid.patients")

# Details that make an emergency request faster to handle. Medical information is
# deliberately not part of the score: it is always optional.
RECOMMENDED_FIELDS = (
    "phone",
    "date_of_birth",
    "city",
    "emergency_contact_name",
    "emergency_contact_phone",
    "default_location",
)
USER_FIELDS = frozenset({"full_name", "phone"})


def get_patient(db: Session, user_id: uuid.UUID, *, for_update: bool = False) -> Patient:
    statement = select(Patient).where(Patient.user_id == user_id)
    if for_update:
        statement = statement.with_for_update()
    patient = db.scalar(statement)
    if patient is None:
        raise NotFoundError("Patient profile not found.", code="patient_profile_not_found")
    return patient


def _location(db: Session, patient: Patient) -> GeoPoint | None:
    if patient.default_location is None:
        return None
    shape = func.geometry(Patient.default_location)
    row = db.execute(
        select(func.ST_Y(shape), func.ST_X(shape)).where(Patient.id == patient.id)
    ).one()
    return GeoPoint(latitude=row[0], longitude=row[1])


def _completion(values: dict[str, object]) -> ProfileCompletion:
    missing = [field for field in RECOMMENDED_FIELDS if not values.get(field)]
    filled = len(RECOMMENDED_FIELDS) - len(missing)
    return ProfileCompletion(percent=round(100 * filled / len(RECOMMENDED_FIELDS)), missing=missing)


def to_profile(db: Session, user: User, patient: Patient) -> PatientProfile:
    location = _location(db, patient)
    values = {
        "phone": user.phone,
        "date_of_birth": patient.date_of_birth,
        "city": patient.city,
        "emergency_contact_name": patient.emergency_contact_name,
        "emergency_contact_phone": patient.emergency_contact_phone,
        "default_location": location,
    }
    return PatientProfile(
        id=patient.id,
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        date_of_birth=patient.date_of_birth,
        sex=patient.sex,
        blood_group=patient.blood_group,
        address_line=patient.address_line,
        city=patient.city,
        state=patient.state,
        postal_code=patient.postal_code,
        emergency_contact_name=patient.emergency_contact_name,
        emergency_contact_phone=patient.emergency_contact_phone,
        medical_notes=patient.medical_notes,
        default_location=location,
        completion=_completion(values),
        created_at=patient.created_at,
        updated_at=patient.updated_at,
    )


def get_profile_for_user(db: Session, user: User) -> PatientProfile:
    return to_profile(db, user, get_patient(db, user.id))


def update_profile(db: Session, user: User, data: PatientProfileUpdate) -> PatientProfile:
    """The user row (name, phone) and the patient row change in one transaction."""
    patient = get_patient(db, user.id, for_update=True)
    for field in data.model_fields_set:
        value = getattr(data, field)
        if field in USER_FIELDS:
            setattr(user, field, value)
        elif field == "default_location":
            patient.default_location = (
                point(value.latitude, value.longitude) if value is not None else None
            )
        else:
            setattr(patient, field, value)
    db.commit()
    db.refresh(patient)
    logger.info("Patient profile updated patient_id=%s", patient.id)  # no field values
    return to_profile(db, user, patient)
