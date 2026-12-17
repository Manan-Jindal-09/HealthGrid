"""Profile endpoints: /api/users/me (every role)."""

from fastapi import APIRouter

from app.database.connection import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.auth.schemas import UserPublic
from app.modules.users import service
from app.modules.users.schemas import ProfileUpdateRequest

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserPublic, summary="My account profile")
def get_my_profile(user: CurrentUser) -> UserPublic:
    return UserPublic.model_validate(user)


@router.patch("/me", response_model=UserPublic, summary="Update my account profile")
def update_my_profile(data: ProfileUpdateRequest, user: CurrentUser, db: DbSession) -> UserPublic:
    """Only ``full_name`` and ``phone`` can be changed. Role, hospital, e-mail and
    verification status are managed by controlled backend workflows."""
    return UserPublic.model_validate(service.update_profile(db, user, data))
