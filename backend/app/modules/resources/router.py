"""Healthcare resource endpoints.

Hospital administrators (own hospital only, ``resource:manage_own``):
    GET  /api/hospitals/me/resources                     list
    POST /api/hospitals/me/resources                     create
    GET  /api/hospitals/me/resources/summary             dashboard summary
    GET  /api/hospitals/me/resources/history             history of all resources
    GET  /api/resources/{id}                             details
    PATCH /api/resources/{id}                            name/description/unit/activity
    POST /api/resources/{id}/update-availability         quantities or facility status
    POST /api/resources/{id}/request-verification        ask verification staff
    GET  /api/resources/{id}/history                     history of one resource

Public:
    GET /api/resources/catalogue                         resource types, units, categories
    GET /api/resources/public/search                     availability across approved hospitals

Static paths are declared before ``/resources/{resource_id}``.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.openapi import errors
from app.core.pagination import Page, Pagination
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import (
    ResourceCategory,
    ResourceChangeType,
    ResourceType,
    ResourceVerificationStatus,
    User,
)
from app.modules.auth.dependencies import require_own_hospital
from app.modules.resources import service
from app.modules.resources.freshness import FreshnessStatus
from app.modules.resources.schemas import (
    AvailabilityUpdateRequest,
    CatalogueEntry,
    PublicResourceSearchItem,
    ResourceCreateRequest,
    ResourceDetailsUpdateRequest,
    ResourceHistoryEntry,
    ResourceOut,
    ResourceSummary,
    VerificationRequest,
)

router = APIRouter(tags=["resources"])

ResourceManager = Annotated[User, Depends(require_own_hospital(Permission.RESOURCE_MANAGE_OWN))]
DateFrom = Annotated[date | None, Query(alias="from", description="From this day (UTC), inclusive")]
DateTo = Annotated[date | None, Query(alias="to", description="Up to this day (UTC), inclusive")]


# ----- Public -----


@router.get(
    "/resources/catalogue",
    response_model=list[CatalogueEntry],
    summary="Resource types HealthGrid understands",
)
def get_catalogue() -> list[CatalogueEntry]:
    """Public. Category, default unit and tracking mode of every resource type.
    ``count`` types take quantities; ``status`` types (facilities) take an
    operational status instead."""
    return service.catalogue()


@router.get(
    "/resources/public/search",
    response_model=Page[PublicResourceSearchItem],
    summary="Search resource availability across approved hospitals",
)
def public_search(
    db: DbSession,
    pagination: Pagination,
    resource_type: ResourceType | None = None,
    category: ResourceCategory | None = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    state: Annotated[str | None, Query(max_length=100)] = None,
    min_available: Annotated[int | None, Query(ge=0, le=100_000)] = None,
    verified_only: bool = False,
    exclude_stale: bool = False,
) -> Page[PublicResourceSearchItem]:
    """Public. Only approved, active hospitals. Availability is hospital-reported;
    read ``verification_status`` and ``freshness_status`` before relying on it.
    Ranking and matching arrive in Stage 6."""
    return service.public_search(
        db,
        pagination,
        resource_type=resource_type,
        category=category,
        city=city,
        state=state,
        min_available=min_available,
        verified_only=verified_only,
        exclude_stale=exclude_stale,
    )


# ----- Hospital administrators: collection -----


@router.get(
    "/hospitals/me/resources",
    response_model=list[ResourceOut],
    summary="List my hospital's resources",
    responses=errors(401, 403),
)
def list_resources(
    user: ResourceManager,
    db: DbSession,
    category: ResourceCategory | None = None,
    verification_status: ResourceVerificationStatus | None = None,
    freshness: FreshnessStatus | None = None,
    include_inactive: bool = True,
) -> list[ResourceOut]:
    return service.list_own_resources(
        db,
        user,
        category=category,
        verification_status=verification_status,
        freshness=freshness,
        include_inactive=include_inactive,
    )


@router.post(
    "/hospitals/me/resources",
    response_model=ResourceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a resource",
    responses=errors(401, 403, 409, 422),
)
def create_resource(
    data: ResourceCreateRequest, user: ResourceManager, db: DbSession
) -> ResourceOut:
    """``available_quantity`` is calculated, never accepted (422 if sent). New
    resources start as ``hospital_reported``, version 1, with a history entry."""
    return service.create_resource(db, user, data)


@router.get(
    "/hospitals/me/resources/summary",
    response_model=ResourceSummary,
    summary="Resource summary for the hospital dashboard",
    responses=errors(401, 403),
)
def resource_summary(user: ResourceManager, db: DbSession) -> ResourceSummary:
    return service.summary(db, user)


@router.get(
    "/hospitals/me/resources/history",
    response_model=Page[ResourceHistoryEntry],
    summary="Change history of all my hospital's resources",
    responses=errors(401, 403),
)
def hospital_resource_history(
    user: ResourceManager,
    db: DbSession,
    pagination: Pagination,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    resource_id: uuid.UUID | None = None,
    change_type: ResourceChangeType | None = None,
) -> Page[ResourceHistoryEntry]:
    assert user.hospital_id is not None
    return service.history_page(
        db,
        user.hospital_id,
        pagination,
        resource_id=resource_id,
        change_type=change_type,
        date_from=date_from,
        date_to=date_to,
    )


# ----- Hospital administrators: one resource -----


@router.get(
    "/resources/{resource_id}",
    response_model=ResourceOut,
    summary="Resource details",
    responses=errors(401, 403, 404),
)
def get_resource(resource_id: uuid.UUID, user: ResourceManager, db: DbSession) -> ResourceOut:
    return service.get_own_resource(db, user, resource_id)


@router.patch(
    "/resources/{resource_id}",
    response_model=ResourceOut,
    summary="Update resource details or (de)activate it",
    responses=errors(401, 403, 404, 409, 422),
)
def update_resource(
    resource_id: uuid.UUID, data: ResourceDetailsUpdateRequest, user: ResourceManager, db: DbSession
) -> ResourceOut:
    """Requires the current ``version`` (409 ``resource_version_conflict`` if stale)
    and a ``change_reason``. Quantities change only through update-availability."""
    return service.update_details(db, user, resource_id, data)


@router.post(
    "/resources/{resource_id}/update-availability",
    response_model=ResourceOut,
    summary="Update availability (quantities or facility status)",
    responses=errors(401, 403, 404, 409, 422),
)
def update_availability(
    resource_id: uuid.UUID, data: AvailabilityUpdateRequest, user: ResourceManager, db: DbSession
) -> ResourceOut:
    """Locks the row, checks ``version``, validates
    occupied + reserved + out_of_service <= total, saves the change and its history
    entry in one transaction, and refreshes the freshness timestamp. Changing the
    total of a verified or disputed resource returns it to ``hospital_reported``."""
    return service.update_availability(db, user, resource_id, data)


@router.post(
    "/resources/{resource_id}/request-verification",
    response_model=ResourceOut,
    summary="Ask verification staff to verify this resource",
    responses=errors(401, 403, 404, 409, 422),
)
def request_verification(
    resource_id: uuid.UUID, data: VerificationRequest, user: ResourceManager, db: DbSession
) -> ResourceOut:
    """Hospital must be approved; resource must be ``hospital_reported`` or ``disputed``."""
    return service.request_verification(db, user, resource_id, data)


@router.get(
    "/resources/{resource_id}/history",
    response_model=Page[ResourceHistoryEntry],
    summary="Change history of one resource",
    responses=errors(401, 403, 404),
)
def resource_history(
    resource_id: uuid.UUID,
    user: ResourceManager,
    db: DbSession,
    pagination: Pagination,
    date_from: DateFrom = None,
    date_to: DateTo = None,
) -> Page[ResourceHistoryEntry]:
    resource = service.get_own_resource(db, user, resource_id)  # ownership check (404)
    return service.history_page(
        db,
        resource.hospital_id,
        pagination,
        resource_id=resource.id,
        date_from=date_from,
        date_to=date_to,
    )
