"""API shapes for automatic hospital discovery (Part 10).

One list mixes two kinds of hospitals and always says which is which:

- ``kind = "partner"``: an approved, active HealthGrid hospital (``verified_partner``).
  Resource figures come from the hospital itself, with freshness and verification.
- ``kind = "discovered"``: a facility found in public map data. Resource availability is
  always unknown (``resources_known = false``), and it cannot receive HealthGrid requests.

``discovery_status`` is about HealthGrid participation. It is not about how complete the
external record is (that is ``data_quality``). The two are never mixed.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.hospitals.schemas import CategoryAvailability

DiscoveryStatus = Literal[
    "verified_partner",
    "registered_pending_verification",
    "discovered_unverified",
    "disputed",
]
ProviderState = Literal["fresh", "cached", "refreshing", "stale", "unavailable", "disabled"]
SortOrder = Literal["distance", "suitability"]
FacilityFilter = Literal["hospital", "clinic"]

OSM_ATTRIBUTION = (
    "Hospital locations © OpenStreetMap contributors, available under the Open Database "
    "License (ODbL). Not verified by HealthGrid."
)


class SourceRef(BaseModel):
    source: str = Field(description="openstreetmap, synthetic or healthgrid")
    external_id: str | None = Field(description="e.g. osm:way:123 (None for HealthGrid)")
    last_seen_at: datetime | None
    url: str | None = Field(description="Public page of the source record, when there is one.")


class Suitability(BaseModel):
    """Discovery mode score: distance and listed emergency capability only (see
    docs/MATCHING_ALGORITHM.md §10). Never includes resources."""

    score: float
    distance_score: float
    emergency_score: float
    mode_version: str
    explanation: list[str]


class RouteInfo(BaseModel):
    status: Literal["available", "unavailable", "disabled"]
    road_distance_km: float | None
    eta_minutes: float | None
    traffic_aware: bool = False
    provider: str | None


class NearbyHospital(BaseModel):
    id: uuid.UUID
    kind: Literal["partner", "discovered"]
    discovery_status: DiscoveryStatus
    name: str | None = Field(description="None when the source has no name (never invented).")
    latitude: float
    longitude: float
    address: str | None
    city: str | None
    state: str | None
    postcode: str | None
    country: str | None
    phone: str | None
    website: str | None
    facility_type: str
    emergency: Literal["yes", "no", "unknown"]
    specialties: list[str] = Field(description="As listed by the source; not verified.")
    distance_km: float | None = Field(description="Straight line from the search point.")
    data_quality: int | None = Field(
        description="0-100 completeness of the external record (discovered only)."
    )
    sources: list[SourceRef]
    last_updated_at: datetime | None = Field(
        description="Partner: newest resource update. Discovered: last external refresh."
    )
    resources_known: bool
    resource_summary: list[CategoryAvailability] = Field(
        description="Partners only; empty for discovered hospitals."
    )
    can_receive_requests: bool
    possible_duplicate_of: str | None = Field(
        description="Name of a HealthGrid hospital this record may be (under review)."
    )
    partner_hospital_id: uuid.UUID | None = Field(
        description="For partners: the id of the HealthGrid hospital profile."
    )
    is_simulated: bool
    route: RouteInfo | None = None
    suitability: Suitability | None = None


class ProviderStatus(BaseModel):
    source: str = "openstreetmap"
    status: ProviderState
    refreshed_at: datetime | None = Field(description="Last successful refresh of this area.")
    message: str
    attribution: str = OSM_ATTRIBUTION


class NearbyResponse(BaseModel):
    items: list[NearbyHospital]
    total: int = Field(description="Hospitals in the radius before the result limit.")
    radius_km: int
    sort: SortOrder
    provider: ProviderStatus
    counts: dict[str, int] = Field(description="Hospitals per discovery_status.")
    routing_enabled: bool = Field(
        description="False: no routing server, so no road distance or ETA is shown."
    )


class DiscoveredDetail(NearbyHospital):
    operator_type: str | None
    first_discovered_at: datetime | None
    source_updated_at: datetime | None
    external_tags: dict[str, str] = Field(description="Whitelisted public tags from the source.")
    attribution: str = OSM_ATTRIBUTION


# ---------- Verification staff: link review ----------


class LinkCandidate(BaseModel):
    id: uuid.UUID
    external_id: str
    source: str
    name: str | None
    address: str | None
    city: str | None
    latitude: float
    longitude: float
    candidate_hospital_id: uuid.UUID
    candidate_hospital_name: str
    candidate_status: str
    distance_m: int
    is_simulated: bool


class LinkDecision(BaseModel):
    decision: Literal["link", "keep_separate"]


class DisputeRequest(BaseModel):
    disputed: bool
