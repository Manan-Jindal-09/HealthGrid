"""Automatic hospital discovery (Part 10).

- ``GET /api/discovery/hospitals/nearby``: partners and discovered hospitals near a point.
- ``GET /api/discovery/hospitals/{id}``: one discovered hospital (public map data).
- Verification staff: review possible duplicates and flag disputed records.

The search point is used for this request only: it is rounded to about 100 m, never
stored, and never sent to the external provider (only an area tile centre is).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.openapi import errors
from app.core.permissions import Permission
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth.dependencies import require_permission
from app.modules.discovery import service
from app.modules.discovery.schemas import (
    DiscoveredDetail,
    DisputeRequest,
    FacilityFilter,
    LinkCandidate,
    LinkDecision,
    NearbyResponse,
    SortOrder,
)

router = APIRouter(prefix="/discovery", tags=["hospital discovery"])

Searcher = Annotated[User, Depends(require_permission(Permission.HOSPITAL_SEARCH))]
Reviewer = Annotated[User, Depends(require_permission(Permission.VERIFICATION_HOSPITAL_REVIEW))]


@router.get(
    "/hospitals/nearby",
    response_model=NearbyResponse,
    summary="Hospitals near a point (registered with HealthGrid or not)",
    responses=errors(401, 403, 422, 429),
)
def nearby_hospitals(
    db: DbSession,
    user: Searcher,
    latitude: Annotated[float, Query()],
    longitude: Annotated[float, Query()],
    radius_km: Annotated[int, Query(description="One of 5, 10, 25 or 50.")] = 25,
    q: Annotated[str | None, Query(max_length=100, description="Hospital name contains")] = None,
    facility_type: FacilityFilter | None = None,
    emergency_only: bool = False,
    sort: SortOrder = "distance",
) -> NearbyResponse:
    """HealthGrid verified partners **and** hospitals found in OpenStreetMap that never
    registered. Each item says which it is (``discovery_status``). Discovered hospitals
    have unknown resource availability and cannot receive requests through HealthGrid.
    ``provider.status`` says whether the external data was refreshed now (``fresh``),
    reused (``cached``), is older than the cache period because the provider failed
    (``stale``), or could not be loaded at all (``unavailable``)."""
    return service.nearby(
        db,
        user,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        q=q,
        facility=facility_type,
        emergency_only=emergency_only,
        sort=sort,
    )


@router.get(
    "/hospitals/{record_id}",
    response_model=DiscoveredDetail,
    summary="One discovered hospital",
    responses=errors(401, 403, 404, 422),
)
def discovered_hospital(
    db: DbSession,
    _: Searcher,
    record_id: uuid.UUID,
    latitude: float | None = None,
    longitude: float | None = None,
) -> DiscoveredDetail:
    """Public map data with its source. When the record is linked to an approved
    HealthGrid partner, ``partner_hospital_id`` points to the partner profile."""
    return service.get_discovered(db, record_id, latitude, longitude)


@router.get(
    "/link-reviews",
    response_model=list[LinkCandidate],
    summary="Possible duplicates waiting for review (verification staff)",
    responses=errors(401, 403),
)
def link_reviews(db: DbSession, _: Reviewer) -> list[LinkCandidate]:
    return service.list_link_candidates(db)


@router.post(
    "/link-reviews/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Confirm or dismiss a possible duplicate (verification staff)",
    responses=errors(401, 403, 404, 409),
)
def decide_link_review(
    db: DbSession, user: Reviewer, record_id: uuid.UUID, data: LinkDecision
) -> None:
    service.decide_link(db, user, record_id, data.decision)


@router.post(
    "/hospitals/{record_id}/dispute",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Flag or clear a disputed external record (verification staff)",
    responses=errors(401, 403, 404),
)
def dispute_record(
    db: DbSession, user: Reviewer, record_id: uuid.UUID, data: DisputeRequest
) -> None:
    service.set_disputed(db, user, record_id, data.disputed)
