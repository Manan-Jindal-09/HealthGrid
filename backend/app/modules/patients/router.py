"""Patient endpoints: /api/patients/* (patient role only, own profile only)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.openapi import errors
from app.core.permissions import UserRole
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth.dependencies import require_role
from app.modules.patients import service
from app.modules.patients.schemas import PatientProfile, PatientProfileUpdate

router = APIRouter(prefix="/patients", tags=["patients"])

PatientUser = Annotated[User, Depends(require_role(UserRole.PATIENT))]


@router.get(
    "/me", response_model=PatientProfile, summary="My patient profile", responses=errors(401, 403)
)
def get_my_patient_profile(user: PatientUser, db: DbSession) -> PatientProfile:
    """Created automatically at registration. ``completion`` lists recommended details
    that are still missing; medical information is never required."""
    return service.get_profile_for_user(db, user)


@router.patch(
    "/me",
    response_model=PatientProfile,
    summary="Update my patient profile",
    responses=errors(401, 403, 422),
)
def update_my_patient_profile(
    data: PatientProfileUpdate, user: PatientUser, db: DbSession
) -> PatientProfile:
    """Partial update of the caller's own profile (there is no patient id in the URL, so
    no other patient can be addressed). Send ``null`` to clear an optional field, e.g.
    ``{"default_location": null}``."""
    return service.update_profile(db, user, data)
