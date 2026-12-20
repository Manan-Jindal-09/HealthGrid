"""Emergency request endpoints.

Patients (``emergency:create`` / ``emergency:read_own``):
    POST /api/emergency-requests                         create (Idempotency-Key header)
    GET  /api/emergency-requests/me                      my requests
    GET  /api/emergency-requests/{id}                    details + timeline
    GET  /api/emergency-requests/{id}/history            timeline only
    POST /api/emergency-requests/{id}/cancel
    POST /api/emergency-requests/{id}/select-hospital    send an unassigned request

Hospital administrators (``emergency:read_hospital`` / ``emergency:respond_hospital``):
    GET  /api/hospitals/me/requests                      requests sent to my hospital
    GET  /api/hospitals/me/requests/{id}
    POST /api/hospitals/me/requests/{id}/accept | decline | complete
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status

from app.core.openapi import errors
from app.core.pagination import Page, Pagination
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import EmergencyRequestStatus, User
from app.modules.auth.dependencies import require_own_hospital, require_permission
from app.modules.emergencies import service
from app.modules.emergencies.schemas import (
    AcceptRequest,
    CancelRequest,
    CompleteRequest,
    DeclineRequest,
    EmergencyRequestCreate,
    EmergencyRequestDetail,
    EmergencyRequestSummary,
    HospitalRequestDetail,
    HospitalRequestSummary,
    SelectHospitalRequest,
    StatusGroup,
    StatusHistoryEntry,
)

router = APIRouter(prefix="/emergency-requests", tags=["emergency requests"])
hospital_router = APIRouter(prefix="/hospitals/me/requests", tags=["hospital requests"])

PatientCreator = Annotated[User, Depends(require_permission(Permission.EMERGENCY_CREATE))]
PatientReader = Annotated[User, Depends(require_permission(Permission.EMERGENCY_READ_OWN))]
HospitalReader = Annotated[User, Depends(require_own_hospital(Permission.EMERGENCY_READ_HOSPITAL))]
HospitalResponder = Annotated[
    User, Depends(require_own_hospital(Permission.EMERGENCY_RESPOND_HOSPITAL))
]
IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Random value generated once per submission (e.g. a UUID). Sending the "
        "same request again with the same key returns the original request (200).",
    ),
]


@router.post(
    "",
    response_model=EmergencyRequestDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an emergency request",
    responses={
        200: {"description": "Idempotent replay: the request created earlier with this key."},
        **errors(400, 401, 403, 409, 422, 429),
    },
)
def create_request(
    data: EmergencyRequestCreate,
    response: Response,
    user: PatientCreator,
    db: DbSession,
    idempotency_key: IdempotencyKey = None,
) -> EmergencyRequestDetail:
    """Creates the request and its first timeline entry in one transaction. With a
    ``hospital_id`` (approved hospitals only) it goes straight to
    ``pending_hospital_review``; without one it stays ``submitted`` and no hospital can
    see it until you choose one. ``priority`` is your own urgency indication, not a
    clinical assessment. HealthGrid does not replace emergency medical care: for
    life-threatening emergencies, contact local emergency services immediately."""
    request, created = service.create_request(db, user, data, idempotency_key=idempotency_key)
    if not created:
        response.status_code = status.HTTP_200_OK
    return service.detail_for_patient(db, user, request)


@router.get(
    "/me",
    response_model=Page[EmergencyRequestSummary],
    summary="My emergency requests",
    responses=errors(401, 403),
)
def my_requests(
    user: PatientReader,
    db: DbSession,
    pagination: Pagination,
    group: StatusGroup = "all",
    status: EmergencyRequestStatus | None = None,
) -> Page[EmergencyRequestSummary]:
    """``group``: active (submitted, pending review, accepted), closed or all."""
    return service.list_own(db, user, pagination, group=group, status=status)


@router.get(
    "/{request_id}",
    response_model=EmergencyRequestDetail,
    summary="Emergency request details",
    responses=errors(401, 403, 404),
)
def get_request(
    request_id: uuid.UUID, user: PatientReader, db: DbSession
) -> EmergencyRequestDetail:
    """Only your own requests; any other id answers 404."""
    return service.get_own(db, user, request_id)


@router.get(
    "/{request_id}/history",
    response_model=list[StatusHistoryEntry],
    summary="Status timeline of my request",
    responses=errors(401, 403, 404),
)
def get_history(
    request_id: uuid.UUID, user: PatientReader, db: DbSession
) -> list[StatusHistoryEntry]:
    return service.history_own(db, user, request_id)


@router.post(
    "/{request_id}/cancel",
    response_model=EmergencyRequestDetail,
    summary="Cancel my request",
    responses=errors(401, 403, 404, 409, 422),
)
def cancel_request(
    request_id: uuid.UUID, data: CancelRequest, user: PatientCreator, db: DbSession
) -> EmergencyRequestDetail:
    """Allowed while submitted, pending hospital review or accepted. Requests are never
    deleted; the cancellation is recorded in the timeline."""
    return service.cancel_own(db, user, request_id, data)


@router.post(
    "/{request_id}/select-hospital",
    response_model=EmergencyRequestDetail,
    summary="Send an unassigned request to a hospital",
    responses=errors(400, 401, 403, 404, 409, 422),
)
def select_hospital(
    request_id: uuid.UUID, data: SelectHospitalRequest, user: PatientCreator, db: DbSession
) -> EmergencyRequestDetail:
    return service.select_hospital(db, user, request_id, data)


# ----- Hospital side -----


@hospital_router.get(
    "",
    response_model=Page[HospitalRequestSummary],
    summary="Emergency requests sent to my hospital",
    responses=errors(401, 403),
)
def hospital_requests(
    user: HospitalReader,
    db: DbSession,
    pagination: Pagination,
    status: EmergencyRequestStatus | None = None,
) -> Page[HospitalRequestSummary]:
    """Waiting requests first, then by patient-reported urgency. Unassigned requests and
    other hospitals' requests are never included."""
    return service.list_for_hospital(db, user, pagination, status=status)


@hospital_router.get(
    "/{request_id}",
    response_model=HospitalRequestDetail,
    summary="Request details for my hospital",
    responses=errors(401, 403, 404),
)
def hospital_request(
    request_id: uuid.UUID, user: HospitalReader, db: DbSession
) -> HospitalRequestDetail:
    """Includes the patient's contact phone and location; medical details only if the
    patient chose to share them."""
    return service.get_for_hospital(db, user, request_id)


@hospital_router.post(
    "/{request_id}/accept",
    response_model=HospitalRequestDetail,
    summary="Accept a request",
    responses=errors(401, 403, 404, 409, 422),
)
def accept_request(
    request_id: uuid.UUID, data: AcceptRequest, user: HospitalResponder, db: DbSession
) -> HospitalRequestDetail:
    return service.accept(db, user, request_id, data)


@hospital_router.post(
    "/{request_id}/decline",
    response_model=HospitalRequestDetail,
    summary="Decline a request (reason required)",
    responses=errors(401, 403, 404, 409, 422),
)
def decline_request(
    request_id: uuid.UUID, data: DeclineRequest, user: HospitalResponder, db: DbSession
) -> HospitalRequestDetail:
    return service.decline(db, user, request_id, data)


@hospital_router.post(
    "/{request_id}/complete",
    response_model=HospitalRequestDetail,
    summary="Mark an accepted request completed",
    responses=errors(401, 403, 404, 409, 422),
)
def complete_request(
    request_id: uuid.UUID, data: CompleteRequest, user: HospitalResponder, db: DbSession
) -> HospitalRequestDetail:
    return service.complete(db, user, request_id, data)
