"""Verification endpoints: /api/verification/* (verification staff only).

A limited review area, not an admin command center: staff can list and inspect
submissions and record decisions. They cannot edit hospital data.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.openapi import errors
from app.core.pagination import Page, Pagination
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import HospitalVerificationStatus, ResourceVerificationStatus, User
from app.modules.auth.dependencies import require_permission
from app.modules.hospitals.schemas import HospitalReviewEntry
from app.modules.verification import service
from app.modules.verification.schemas import (
    HospitalReviewRequest,
    ResourceQueueItem,
    ResourceReviewDetail,
    ResourceReviewRequest,
    VerificationHospitalDetail,
    VerificationHospitalItem,
)

router = APIRouter(prefix="/verification", tags=["verification"])

HospitalReviewer = Annotated[
    User, Depends(require_permission(Permission.VERIFICATION_HOSPITAL_REVIEW))
]
ResourceReviewer = Annotated[
    User, Depends(require_permission(Permission.VERIFICATION_RESOURCE_REVIEW))
]
StaffErrors = errors(401, 403)


@router.get(
    "/hospitals",
    response_model=Page[VerificationHospitalItem],
    summary="Hospital verification queue",
    responses=StaffErrors,
)
def list_hospitals(
    _: HospitalReviewer,
    db: DbSession,
    pagination: Pagination,
    status: Annotated[
        list[HospitalVerificationStatus] | None,
        Query(description="Repeatable. Default: pending and under_review (the open queue)."),
    ] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[VerificationHospitalItem]:
    """Oldest submission first."""
    return service.list_hospitals(db, pagination, statuses=status, q=q)


@router.get(
    "/hospitals/{hospital_id}",
    response_model=VerificationHospitalDetail,
    summary="Submitted hospital details",
    responses=errors(401, 403, 404),
)
def get_hospital(
    hospital_id: uuid.UUID, _: HospitalReviewer, db: DbSession
) -> VerificationHospitalDetail:
    return service.hospital_detail(db, hospital_id)


@router.post(
    "/hospitals/{hospital_id}/review",
    response_model=VerificationHospitalDetail,
    summary="Record a verification decision",
    responses=errors(401, 403, 404, 409, 422),
)
def review_hospital(
    hospital_id: uuid.UUID, data: HospitalReviewRequest, staff: HospitalReviewer, db: DbSession
) -> VerificationHospitalDetail:
    """``start_review`` (pending -> under_review), then ``approve``, ``reject`` (needs
    ``rejection_reason``) or ``request_changes`` (needs ``notes``). Any other move is
    409 ``invalid_status_transition``. Every decision is recorded with the reviewer."""
    return service.review_hospital(db, staff, hospital_id, data)


@router.get(
    "/hospitals/{hospital_id}/history",
    response_model=list[HospitalReviewEntry],
    summary="Verification history of a hospital",
    responses=errors(401, 403, 404),
)
def hospital_history(
    hospital_id: uuid.UUID, _: HospitalReviewer, db: DbSession
) -> list[HospitalReviewEntry]:
    return service.hospital_history(db, hospital_id)


@router.get(
    "/resources",
    response_model=Page[ResourceQueueItem],
    summary="Resource verification queue",
    responses=StaffErrors,
)
def list_resources(
    _: ResourceReviewer,
    db: DbSession,
    pagination: Pagination,
    status: ResourceVerificationStatus = ResourceVerificationStatus.PENDING_VERIFICATION,
) -> Page[ResourceQueueItem]:
    return service.list_resource_queue(db, pagination, status=status)


@router.get(
    "/resources/{resource_id}",
    response_model=ResourceReviewDetail,
    summary="Resource submission details and review history",
    responses=errors(401, 403, 404),
)
def get_resource(
    resource_id: uuid.UUID, _: ResourceReviewer, db: DbSession
) -> ResourceReviewDetail:
    return service.resource_detail(db, resource_id)


@router.post(
    "/resources/{resource_id}/review",
    response_model=ResourceReviewDetail,
    summary="Verify or dispute a resource",
    responses=errors(401, 403, 404, 409, 422),
)
def review_resource(
    resource_id: uuid.UUID, data: ResourceReviewRequest, staff: ResourceReviewer, db: DbSession
) -> ResourceReviewDetail:
    """``verify`` (from pending_verification) or ``dispute`` with a ``reason`` (from
    pending_verification or verified). ``version`` must match the reviewed values."""
    return service.review_resource(db, staff, resource_id, data)
