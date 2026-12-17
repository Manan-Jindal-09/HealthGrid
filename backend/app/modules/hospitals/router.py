"""Hospital endpoints: /api/hospitals/*.

- ``/hospitals/me...``: the signed-in hospital administrator's own hospital. The
  hospital is taken from the user's account, never from the URL or the body.
- Everything else is public and returns only *approved*, active hospitals.

Route order matters: the ``/me`` routes are declared before ``/{hospital_id}``.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.exceptions import ValidationFailedError
from app.core.openapi import errors
from app.core.pagination import Page, PageParams, Pagination
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import (
    HospitalType,
    OwnershipType,
    ResourceCategory,
    ResourceType,
    SpecialistAvailability,
    User,
)
from app.modules.auth.dependencies import require_own_hospital
from app.modules.departments import service as departments_service
from app.modules.departments.schemas import DepartmentPublic
from app.modules.hospitals import service
from app.modules.hospitals.schemas import (
    HospitalDiscoveryItem,
    HospitalPrivate,
    HospitalUpdateRequest,
    HospitalVerificationOverview,
    ResubmitRequest,
    SortOrder,
)
from app.modules.resources import service as resources_service
from app.modules.resources.schemas import ResourcePublic
from app.modules.specialists import service as specialists_service
from app.modules.specialists.schemas import SpecialistPublic

router = APIRouter(prefix="/hospitals", tags=["hospitals"])

HospitalManager = Annotated[User, Depends(require_own_hospital(Permission.HOSPITAL_MANAGE_OWN))]
SignedInErrors = errors(401, 403)


# ----- The caller's own hospital (hospital administrators) -----


@router.get(
    "/me",
    response_model=HospitalPrivate,
    summary="My hospital (full profile)",
    responses=SignedInErrors,
)
def get_my_hospital(user: HospitalManager, db: DbSession) -> HospitalPrivate:
    """Hospital administrators only. Includes private fields (registration number,
    official e-mail, reviewer notes) and counts used by the dashboard."""
    return service.private_view(db, service.get_own_hospital(db, user))


@router.patch(
    "/me",
    response_model=HospitalPrivate,
    summary="Update my hospital profile",
    responses=errors(401, 403, 409, 422),
)
def update_my_hospital(
    data: HospitalUpdateRequest, user: HospitalManager, db: DbSession
) -> HospitalPrivate:
    """Partial update. Not editable here: registration number, verification fields
    and activity (422 if sent). Name, type and ownership change only before approval
    (409 ``identity_fields_locked``). Editing pauses while under review (409
    ``hospital_under_review``) and ends after rejection (403 ``hospital_rejected``)."""
    hospital = service.update_own_hospital(db, user, data)
    return service.private_view(db, hospital)


@router.post(
    "/me/resubmit",
    response_model=HospitalPrivate,
    summary="Resubmit my hospital for verification",
    responses=errors(401, 403, 409),
)
def resubmit_my_hospital(
    data: ResubmitRequest, user: HospitalManager, db: DbSession
) -> HospitalPrivate:
    """Only after verification staff requested changes (status ``changes_requested``).
    The hospital returns to ``pending`` and the step is recorded in its history."""
    return service.private_view(db, service.resubmit_own_hospital(db, user, data))


@router.get(
    "/me/verification",
    response_model=HospitalVerificationOverview,
    summary="My hospital's verification status and timeline",
    responses=SignedInErrors,
)
def my_verification(user: HospitalManager, db: DbSession) -> HospitalVerificationOverview:
    return service.own_verification_overview(db, user)


# ----- Public (approved hospitals only) -----


Lat = Annotated[
    float | None,
    Query(ge=-90, le=90, alias="lat", description="Your latitude (send with lng)."),
]
Lng = Annotated[
    float | None,
    Query(ge=-180, le=180, alias="lng", description="Your longitude (send with lat)."),
]


def _location(lat: float | None, lng: float | None) -> tuple[float | None, float | None]:
    if (lat is None) != (lng is None):
        raise ValidationFailedError("Send lat and lng together.", field="query.lat")
    return lat, lng


@router.get(
    "",
    response_model=Page[HospitalDiscoveryItem],
    summary="Discover approved hospitals",
    responses=errors(422),
)
def list_hospitals(
    db: DbSession,
    pagination: Pagination,
    q: Annotated[str | None, Query(max_length=100, description="Name or city contains")] = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    state: Annotated[str | None, Query(max_length=100)] = None,
    hospital_type: HospitalType | None = None,
    ownership_type: OwnershipType | None = None,
    emergency_services: bool | None = None,
    department: Annotated[
        str | None, Query(max_length=100, description="Has an active department named like this")
    ] = None,
    specialization: Annotated[
        str | None, Query(max_length=100, description="Has an active specialist matching this")
    ] = None,
    resource_category: Annotated[
        ResourceCategory | None,
        Query(description="Currently reports availability in this category"),
    ] = None,
    verified_resources: Annotated[
        bool | None, Query(description="Has at least one staff-verified resource")
    ] = None,
    lat: Lat = None,
    lng: Lng = None,
    radius_km: Annotated[float | None, Query(gt=0, le=500)] = None,
    sort: SortOrder | None = None,
) -> Page[HospitalDiscoveryItem]:
    """Public. Only approved, active hospitals. With ``lat``/``lng`` each result has
    ``distance_km`` (straight line, PostGIS geography) and results are nearest first.
    Your location is used for this query only; it is not stored."""
    latitude, longitude = _location(lat, lng)
    return service.list_public_hospitals(
        db,
        pagination,
        q=q,
        city=city,
        state=state,
        hospital_type=hospital_type,
        ownership_type=ownership_type,
        emergency_services=emergency_services,
        department=department,
        specialization=specialization,
        resource_category=resource_category,
        verified_resources=verified_resources,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        sort=sort,
    )


@router.get(
    "/nearby",
    response_model=list[HospitalDiscoveryItem],
    summary="Nearest approved hospitals",
    responses=errors(422),
)
def nearby_hospitals(
    db: DbSession,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
    radius_km: Annotated[float, Query(gt=0, le=500)] = 25,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    emergency_services: bool | None = None,
) -> list[HospitalDiscoveryItem]:
    """Public. Approved hospitals within ``radius_km``, nearest first. This is a plain
    distance list, not a recommendation (matching arrives in Stage 6)."""
    page = service.list_public_hospitals(
        db,
        PageParams(page=1, page_size=limit),
        latitude=lat,
        longitude=lng,
        radius_km=radius_km,
        emergency_services=emergency_services,
        sort="distance",
    )
    return page.items


@router.get(
    "/{hospital_id}",
    response_model=HospitalDiscoveryItem,
    summary="Public hospital profile",
    responses=errors(404, 422),
)
def get_hospital(
    hospital_id: uuid.UUID, db: DbSession, lat: Lat = None, lng: Lng = None
) -> HospitalDiscoveryItem:
    """Public. 404 unless the hospital is approved and active. No registration number,
    e-mail or reviewer notes. Optional ``lat``/``lng`` add ``distance_km``."""
    latitude, longitude = _location(lat, lng)
    return service.get_public_detail(db, hospital_id, latitude=latitude, longitude=longitude)


@router.get(
    "/{hospital_id}/departments",
    response_model=list[DepartmentPublic],
    summary="Departments of an approved hospital",
    responses=errors(404),
)
def get_hospital_departments(hospital_id: uuid.UUID, db: DbSession) -> list[DepartmentPublic]:
    return departments_service.list_public(db, hospital_id)


@router.get(
    "/{hospital_id}/specialists",
    response_model=Page[SpecialistPublic],
    summary="Specialists of an approved hospital",
    responses=errors(404),
)
def get_hospital_specialists(
    hospital_id: uuid.UUID,
    db: DbSession,
    pagination: Pagination,
    department_id: uuid.UUID | None = None,
    availability_status: SpecialistAvailability | None = None,
) -> Page[SpecialistPublic]:
    """Public. Active specialists of active departments; private phone numbers are
    never included."""
    return specialists_service.list_public(
        db,
        hospital_id,
        pagination,
        department_id=department_id,
        availability_status=availability_status,
    )


@router.get(
    "/{hospital_id}/resources",
    response_model=list[ResourcePublic],
    summary="Resource availability of an approved hospital",
    responses=errors(404),
)
def get_hospital_resources(
    hospital_id: uuid.UUID,
    db: DbSession,
    category: ResourceCategory | None = None,
    resource_type: ResourceType | None = None,
) -> list[ResourcePublic]:
    """Public. Each resource carries ``verification_status`` and ``freshness_status``
    separately: hospital-reported data is never presented as verified."""
    return resources_service.list_public_for_hospital(
        db, hospital_id, category=category, resource_type=resource_type
    )
