"""Specialist management endpoints (hospital administrators, own hospital only).

/api/hospitals/me/specialists          list (filters, pagination), create
/api/specialists/{specialist_id}       read, update, delete (soft)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.openapi import errors
from app.core.pagination import Page, Pagination
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import SpecialistAvailability, User
from app.modules.auth.dependencies import require_own_hospital
from app.modules.specialists import service
from app.modules.specialists.schemas import (
    SpecialistCreateRequest,
    SpecialistOut,
    SpecialistUpdateRequest,
)

router = APIRouter(tags=["specialists"])

SpecialistManager = Annotated[User, Depends(require_own_hospital(Permission.SPECIALIST_MANAGE_OWN))]


@router.get(
    "/hospitals/me/specialists",
    response_model=Page[SpecialistOut],
    summary="List my hospital's specialists",
    responses=errors(401, 403),
)
def list_specialists(
    user: SpecialistManager,
    db: DbSession,
    pagination: Pagination,
    department_id: uuid.UUID | None = None,
    availability_status: SpecialistAvailability | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Name or specialization")] = None,
    include_inactive: bool = True,
) -> Page[SpecialistOut]:
    return service.list_own(
        db,
        user,
        pagination,
        department_id=department_id,
        availability_status=availability_status,
        q=q,
        include_inactive=include_inactive,
    )


@router.post(
    "/hospitals/me/specialists",
    response_model=SpecialistOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a specialist",
    responses=errors(400, 401, 403, 422),
)
def create_specialist(
    data: SpecialistCreateRequest, user: SpecialistManager, db: DbSession
) -> SpecialistOut:
    """The department must be an active department of your hospital (400
    ``invalid_department`` otherwise; the database enforces the same rule)."""
    return service.create(db, user, data)


@router.get(
    "/specialists/{specialist_id}",
    response_model=SpecialistOut,
    summary="Specialist details",
    responses=errors(401, 403, 404),
)
def get_specialist(
    specialist_id: uuid.UUID, user: SpecialistManager, db: DbSession
) -> SpecialistOut:
    return service.get_own(db, user, specialist_id)


@router.patch(
    "/specialists/{specialist_id}",
    response_model=SpecialistOut,
    summary="Update a specialist (department, availability, activity...)",
    responses=errors(400, 401, 403, 404, 422),
)
def update_specialist(
    specialist_id: uuid.UUID, data: SpecialistUpdateRequest, user: SpecialistManager, db: DbSession
) -> SpecialistOut:
    return service.update(db, user, specialist_id, data)


@router.delete(
    "/specialists/{specialist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a specialist (soft delete)",
    responses=errors(401, 403, 404),
)
def delete_specialist(specialist_id: uuid.UUID, user: SpecialistManager, db: DbSession) -> Response:
    service.delete(db, user, specialist_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
