"""Patient endpoints: /api/patients/* (patient role only)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.permissions import UserRole
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth.dependencies import require_role
from app.modules.patients import service
from app.modules.patients.schemas import PatientProfile

router = APIRouter(prefix="/patients", tags=["patients"])

PatientUser = Annotated[User, Depends(require_role(UserRole.PATIENT))]


@router.get("/me", response_model=PatientProfile, summary="My patient profile")
def get_my_patient_profile(user: PatientUser, db: DbSession) -> PatientProfile:
    """Created automatically at registration. Editing and location arrive in Stage 4."""
    return service.get_profile_for_user(db, user.id)
