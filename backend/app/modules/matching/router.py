"""Hospital matching endpoints (patients, own requests only).

    POST /api/matching/recommendations                       run matching, store the run
    GET  /api/matching/recommendations/{recommendation_id}   a stored run (snapshot)
    GET  /api/matching/requests/{emergency_request_id}       latest run for a request

The engine never assigns a hospital: the patient chooses one and sends the request
with ``POST /api/emergency-requests/{id}/select-hospital``.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.openapi import errors
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth.dependencies import require_permission
from app.modules.matching import service
from app.modules.matching.schemas import MatchingRequest, MatchingResult

router = APIRouter(prefix="/matching", tags=["hospital matching"])

PatientMatcher = Annotated[User, Depends(require_permission(Permission.MATCHING_RUN_OWN))]


@router.post(
    "/recommendations",
    response_model=MatchingResult,
    summary="Recommend hospitals for my emergency request",
    description=(
        "Runs the deterministic matching engine for one of the caller's open emergency "
        "requests: hard eligibility filters (approved hospitals, required resources, "
        "department/specialist, emergency services, radius), a weighted 0-100 score, "
        "stable ranking and explanations. Hospitals whose only matching data is stale, "
        "never reported or disputed are listed separately as provisional. The run is "
        "stored as a snapshot. Rate limited per account. Requires `matching:run_own`."
    ),
    responses=errors(401, 403, 404, 409, 422, 429),
)
def recommend(data: MatchingRequest, db: DbSession, user: PatientMatcher) -> MatchingResult:
    return service.run_matching(db, user, data)


@router.get(
    "/recommendations/{recommendation_id}",
    response_model=MatchingResult,
    summary="Get a stored recommendation run",
    description=(
        "Returns a previous run exactly as generated (availability may have changed "
        "since), with the request's current status. Own runs only; others answer 404."
    ),
    responses=errors(401, 403, 404),
)
def get_recommendation(
    recommendation_id: uuid.UUID, db: DbSession, user: PatientMatcher
) -> MatchingResult:
    return service.get_run(db, user, recommendation_id)


@router.get(
    "/requests/{emergency_request_id}",
    response_model=MatchingResult,
    summary="Latest recommendation run for my request",
    description="The most recent stored run for one of the caller's requests, or 404.",
    responses=errors(401, 403, 404),
)
def latest_recommendation(
    emergency_request_id: uuid.UUID, db: DbSession, user: PatientMatcher
) -> MatchingResult:
    return service.latest_for_request(db, user, emergency_request_id)
