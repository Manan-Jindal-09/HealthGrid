"""Department management endpoints (hospital administrators, own hospital only).

    /api/hospitals/me/departments          list, create
    /api/departments/{department_id}       read, update, delete (soft)

Every route checks the ``department:manage_own`` permission, and the service
only ever looks at departments of the caller's own hospital (others: 404).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.openapi import errors
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth.dependencies import require_own_hospital
from app.modules.departments import service
from app.modules.departments.schemas import (
    DepartmentCreateRequest,
    DepartmentOut,
    DepartmentUpdateRequest,
)

router = APIRouter(tags=["departments"])

DepartmentManager = Annotated[User, Depends(require_own_hospital(Permission.DEPARTMENT_MANAGE_OWN))]


@router.get(
    "/hospitals/me/departments",
    response_model=list[DepartmentOut],
    summary="List my hospital's departments",
    responses=errors(401, 403),
)
def list_departments(
    user: DepartmentManager,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100, description="Name contains")] = None,
    include_inactive: bool = True,
) -> list[DepartmentOut]:
    return service.list_own(db, user, q=q, include_inactive=include_inactive)


@router.post(
    "/hospitals/me/departments",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a department",
    responses=errors(401, 403, 409, 422),
)
def create_department(
    data: DepartmentCreateRequest, user: DepartmentManager, db: DbSession
) -> DepartmentOut:
    """Names are unique per hospital (case-insensitive): 409 ``department_name_taken``."""
    return service.create(db, user, data)


@router.get(
    "/departments/{department_id}",
    response_model=DepartmentOut,
    summary="Department details",
    responses=errors(401, 403, 404),
)
def get_department(
    department_id: uuid.UUID, user: DepartmentManager, db: DbSession
) -> DepartmentOut:
    return service.get_own(db, user, department_id)


@router.patch(
    "/departments/{department_id}",
    response_model=DepartmentOut,
    summary="Update or (de)activate a department",
    responses=errors(401, 403, 404, 409, 422),
)
def update_department(
    department_id: uuid.UUID, data: DepartmentUpdateRequest, user: DepartmentManager, db: DbSession
) -> DepartmentOut:
    """Deactivating a department with active specialists fails with 409
    ``department_has_active_specialists``."""
    return service.update(db, user, department_id, data)


@router.delete(
    "/departments/{department_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a department (soft delete)",
    responses=errors(401, 403, 404, 409),
)
def delete_department(department_id: uuid.UUID, user: DepartmentManager, db: DbSession) -> Response:
    """Soft delete. Refused while the department has active specialists."""
    service.delete(db, user, department_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
