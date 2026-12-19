"""Automatic nearby hospital discovery (Part 10).

``nearby`` answers "which hospitals are near this point?", whether or not they registered
with HealthGrid:

1. Refresh the area from OpenStreetMap if the stored data is older than the cache TTL
   (``refresh_area``: tile cache, single flight, upstream budget, stale fallback).
2. Query PostGIS for approved partners and for stored discovered records in the radius
   (``ST_DWithin`` with GiST indexes, then ``ST_Distance``).
3. Merge: a discovered record linked to an approved partner is shown once, as the partner.
4. Order by distance or by the discovery suitability mode, cut to the result limit, and
   add OSRM road distance and ETA for a short list (optional, never invented).

Privacy: the search point is rounded to 3 decimals (about 100 m), is never stored, and
never leaves HealthGrid. Overpass receives only the area tile centre.
"""

import logging
import math
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, not_, null, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.core.geo import geography_point, point
from app.core.rate_limit import hit
from app.core.search import LIKE_ESCAPE, contains
from app.database.connection import SessionLocal
from app.database.models import (
    DiscoveredHospital,
    DiscoveryLinkStatus,
    DiscoverySource,
    Hospital,
    HospitalType,
    HospitalVerificationStatus,
    User,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.discovery import cache, linking, overpass
from app.modules.discovery.deduplication import AUTO_LINK_METRES
from app.modules.discovery.normalization import NormalizedHospital
from app.modules.discovery.schemas import (
    DiscoveredDetail,
    DiscoveryStatus,
    FacilityFilter,
    LinkCandidate,
    NearbyHospital,
    NearbyResponse,
    ProviderStatus,
    RouteInfo,
    SortOrder,
    SourceRef,
    Suitability,
)
from app.modules.hospitals.service import discovery_items
from app.modules.matching import discovery_mode
from app.modules.matching.config import load_config
from app.modules.matching.distance import estimate_routes, routing_enabled

logger = logging.getLogger("healthgrid.discovery")

DH = DiscoveredHospital
L = DiscoveryLinkStatus
APPROVED = HospitalVerificationStatus.APPROVED
PENDING_STATUSES = (
    HospitalVerificationStatus.PENDING,
    HospitalVerificationStatus.UNDER_REVIEW,
    HospitalVerificationStatus.CHANGES_REQUESTED,
)
QUERY_CAP = 500  # rows per kind read from PostGIS before merging
UPSERT_BATCH = 500


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def allowed_radii() -> tuple[int, ...]:
    limit = get_settings().hospital_discovery_max_radius_km
    return tuple(r for r in cache.RADIUS_BUCKETS if r <= limit)


def validate_search(latitude: float, longitude: float, radius_km: int) -> None:
    if not -90 <= latitude <= 90:
        raise ValidationFailedError("Latitude must be between -90 and 90.", field="latitude")
    if not -180 <= longitude <= 180:
        raise ValidationFailedError("Longitude must be between -180 and 180.", field="longitude")
    radii = allowed_radii()
    if radius_km not in radii:
        raise ValidationFailedError(
            f"Radius must be one of {', '.join(str(r) for r in radii)} km.", field="radius_km"
        )


# ---------------------------------------------------------------------------
# Refresh from the external source
# ---------------------------------------------------------------------------


def _fallback(last: datetime | None, reason: str) -> ProviderStatus:
    if last is not None:
        return ProviderStatus(
            status="stale",
            refreshed_at=last,
            message=f"{reason} Showing hospitals stored from an earlier refresh; "
            "they may be out of date.",
        )
    return ProviderStatus(
        status="unavailable",
        refreshed_at=None,
        message=f"{reason} No stored hospital data for this area yet, so only HealthGrid "
        "partner hospitals can be shown.",
    )


def _store(db: Session, hospitals: list[NormalizedHospital], now: datetime) -> list[uuid.UUID]:
    """Insert new records, update known ones (unique on source + external id)."""
    ids: list[uuid.UUID] = []
    for start in range(0, len(hospitals), UPSERT_BATCH):
        rows = [
            {
                "source": DiscoverySource(h.source),
                "external_id": h.external_id,
                "name": h.name,
                "normalized_name": h.normalized_name,
                "location": point(h.latitude, h.longitude),
                "address": h.address,
                "city": h.city,
                "state": h.state,
                "country": h.country,
                "postcode": h.postcode,
                "phone": h.phone,
                "website": h.website,
                "facility_type": h.facility_type,
                "emergency": h.emergency,
                "specialties": list(h.specialties),
                "operator_type": h.operator_type,
                "external_metadata": h.metadata,
                "data_quality": h.data_quality,
                "source_updated_at": h.source_updated_at,
                "first_discovered_at": now,
                "last_seen_at": now,
            }
            for h in hospitals[start : start + UPSERT_BATCH]
        ]
        statement = pg_insert(DH).values(rows)
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            constraint="uq_discovered_hospitals_source_external",
            set_={
                **{
                    column: getattr(excluded, column)
                    for column in (
                        "name",
                        "normalized_name",
                        "location",
                        "address",
                        "city",
                        "state",
                        "country",
                        "postcode",
                        "phone",
                        "website",
                        "emergency",
                        "specialties",
                        "operator_type",
                        "external_metadata",
                        "data_quality",
                        "source_updated_at",
                    )
                },
                "last_seen_at": now,
                "removed_from_source_at": None,
                "updated_at": now,
            },
        ).returning(DH.id)
        ids.extend(db.scalars(statement).all())
    return ids


def _mark_removed(
    db: Session, centre: tuple[float, float], radius_m: int, seen: set[str], now: datetime
) -> None:
    """Hide records inside the refreshed circle that the source no longer returns.
    A slightly smaller circle avoids flapping at the edge."""
    condition = [
        DH.source == DiscoverySource.OPENSTREETMAP,
        DH.removed_from_source_at.is_(None),
        func.ST_DWithin(DH.location, geography_point(*centre), radius_m * 0.98),
    ]
    if seen:
        condition.append(DH.external_id.not_in(seen))
    db.execute(update(DH).where(*condition).values(removed_from_source_at=now))


# Upstream refreshes run here, never in the patient's request: the public Overpass
# instance can take tens of seconds. Two threads per process; the per-tile Redis lock keeps
# workers and processes from refreshing the same area twice.
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hospital-discovery")
_pending: set[Future[ProviderStatus]] = set()
_pending_lock = threading.Lock()


def _run_refresh(tile: tuple[int, int], radius_km: int, last: datetime | None) -> ProviderStatus:
    """Fetch, store, link and mark one area. The tile lock is already held; released here."""
    try:
        if not cache.take_upstream_budget():
            return _fallback(last, "The map data service is busy.")
        centre = cache.tile_centre(tile)
        radius_m = cache.query_radius_m(radius_km, tile)
        result = overpass.fetch_hospitals(*centre, radius_m, tile=cache.tile_label(tile))
        if not result.ok:
            return _fallback(last, "The map data service (OpenStreetMap Overpass) did not respond.")
        now = datetime.now(UTC)
        with SessionLocal() as db:
            ids = _store(db, result.hospitals, now)
            _mark_removed(db, centre, radius_m, {h.external_id for h in result.hospitals}, now)
            linking.link_records(db, ids)
            db.commit()
        cache.mark_refreshed(tile, radius_km, now)
        return ProviderStatus(
            status="fresh", refreshed_at=now, message="Refreshed from OpenStreetMap just now."
        )
    except Exception:
        logger.exception("Hospital discovery refresh failed tile=%s", cache.tile_label(tile))
        return _fallback(last, "Refreshing hospital data failed.")
    finally:
        cache.release_lock(tile)


def wait_for_refreshes(timeout: float = 30.0) -> None:
    """Wait for background refreshes (tests and the CLI)."""
    with _pending_lock:
        pending = list(_pending)
    wait(pending, timeout=timeout)


def refresh_area(db: Session, latitude: float, longitude: float, radius_km: int) -> ProviderStatus:
    """Make sure the area's external data is fresh enough. With background refresh (the
    default) this never waits for the provider: it starts a refresh and returns
    ``refreshing``; the stored records are shown meanwhile and the client asks again."""
    del db  # refreshes use their own session (they may outlive the request)
    settings = get_settings()
    if not settings.hospital_discovery_enabled:
        return ProviderStatus(
            status="disabled",
            refreshed_at=None,
            message="Automatic discovery is switched off on this server. Showing HealthGrid "
            "partner hospitals and previously stored records only.",
        )
    tile = cache.tile_of(latitude, longitude)
    fresh = cache.fresh_refresh(tile, radius_km)
    if fresh is not None:
        return ProviderStatus(
            status="cached",
            refreshed_at=fresh,
            message="From the last refresh of this area (OpenStreetMap).",
        )
    last = cache.last_refresh(tile, radius_km)
    refreshing = ProviderStatus(
        status="refreshing",
        refreshed_at=last,
        message="Looking up hospitals in this area in OpenStreetMap. This can take up to a "
        "minute; the list updates by itself. Stored results are shown meanwhile.",
    )
    if not cache.acquire_lock(tile):
        return refreshing  # another search is already refreshing this area
    if not settings.hospital_discovery_background_refresh:
        return _run_refresh(tile, radius_km, last)
    future = _executor.submit(_run_refresh, tile, radius_km, last)
    with _pending_lock:
        _pending.add(future)
    future.add_done_callback(lambda done: _forget(done))
    return refreshing


def _forget(future: Future[ProviderStatus]) -> None:
    with _pending_lock:
        _pending.discard(future)
    if future.done() and not future.cancelled():
        status = future.result()
        if status.status != "fresh":
            logger.warning("Hospital discovery background refresh ended status=%s", status.status)


# ---------------------------------------------------------------------------
# Building list items
# ---------------------------------------------------------------------------


def source_url(external_id: str | None) -> str | None:
    if external_id and external_id.startswith("osm:"):
        _, osm_type, osm_id = external_id.split(":", 2)
        return f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
    return None


def _source_ref(record: DiscoveredHospital) -> SourceRef:
    return SourceRef(
        source=record.source.value,
        external_id=record.external_id,
        last_seen_at=record.last_seen_at,
        url=source_url(record.external_id),
    )


def _discovered_status(
    record: DiscoveredHospital,
    linked_status: HospitalVerificationStatus | None,
    active: bool | None,
) -> DiscoveryStatus:
    if record.is_disputed:
        return "disputed"
    if record.link_status is L.LINKED and active and linked_status in PENDING_STATUSES:
        return "registered_pending_verification"
    return "discovered_unverified"


def _discovered_item(
    record: DiscoveredHospital,
    distance_m: float,
    status: DiscoveryStatus,
    possible_of: str | None,
) -> NearbyHospital:
    return NearbyHospital(
        id=record.id,
        kind="discovered",
        discovery_status=status,
        name=record.name,
        latitude=record.latitude,
        longitude=record.longitude,
        address=record.address,
        city=record.city,
        state=record.state,
        postcode=record.postcode,
        country=record.country,
        phone=record.phone,
        website=record.website,
        facility_type=record.facility_type,
        emergency=record.emergency if record.emergency in ("yes", "no") else "unknown",  # type: ignore[arg-type]
        specialties=list(record.specialties or []),
        distance_km=round(distance_m / 1000, 2),
        data_quality=record.data_quality,
        sources=[_source_ref(record)],
        last_updated_at=record.last_seen_at,
        resources_known=False,
        resource_summary=[],
        can_receive_requests=False,
        possible_duplicate_of=possible_of,
        partner_hospital_id=None,
        is_simulated=record.is_simulated,
    )


def _discovered_query(origin: Any, radius_m: float) -> Any:
    """Visible discovered records in the radius that are not shown as a partner, with the
    linked hospital's status and an approved candidate's name (pending hospitals stay
    private, so their names are never shown)."""
    linked = aliased(Hospital)
    candidate = aliased(Hospital)
    distance = func.ST_Distance(DH.location, origin)
    statement = (
        select(
            DH,
            distance.label("distance_m"),
            linked.verification_status,
            linked.is_active,
            candidate.name,
            candidate.verification_status,
            candidate.is_active,
        )
        .outerjoin(linked, linked.id == DH.linked_hospital_id)
        .outerjoin(candidate, candidate.id == DH.candidate_hospital_id)
        .where(
            DH.removed_from_source_at.is_(None),
            func.ST_DWithin(DH.location, origin, radius_m),
            not_(
                and_(
                    DH.link_status == L.LINKED,
                    linked.verification_status == APPROVED,
                    linked.is_active.is_(True),
                )
            ),
        )
    )
    return statement, distance


def _collapse(
    items: list[NearbyHospital], names: dict[uuid.UUID, str | None]
) -> list[NearbyHospital]:
    """Two external objects for one facility (e.g. a node and a building outline with
    the same name within 150 m): keep the more complete one."""
    kept: list[NearbyHospital] = []
    for item in sorted(items, key=lambda i: (-(i.data_quality or 0), str(i.id))):
        name = names.get(item.id)
        duplicate = name and any(
            names.get(other.id) == name and _metres(item, other) <= AUTO_LINK_METRES
            for other in kept
        )
        if not duplicate:
            kept.append(item)
    return kept


def _metres(a: NearbyHospital, b: NearbyHospital) -> float:
    # Short distances only: an equirectangular approximation is accurate to well under 1 m.
    lat = math.radians((a.latitude + b.latitude) / 2)
    dx = math.radians(b.longitude - a.longitude) * math.cos(lat)
    dy = math.radians(b.latitude - a.latitude)
    return 6_371_000 * math.hypot(dx, dy)


def _partner_items(
    db: Session,
    origin: Any,
    radius_m: float,
    q: str | None,
    facility: FacilityFilter | None,
    emergency_only: bool,
) -> list[NearbyHospital]:
    distance = func.ST_Distance(Hospital.location, origin)
    statement = select(Hospital, distance).where(
        Hospital.verification_status == APPROVED,
        Hospital.is_active.is_(True),
        func.ST_DWithin(Hospital.location, origin, radius_m),
    )
    if q:
        statement = statement.where(Hospital.name.ilike(contains(q), escape=LIKE_ESCAPE))
    if facility == "clinic":
        statement = statement.where(Hospital.hospital_type == HospitalType.CLINIC)
    elif facility == "hospital":
        statement = statement.where(Hospital.hospital_type != HospitalType.CLINIC)
    if emergency_only:
        statement = statement.where(Hospital.emergency_services_available.is_(True))
    rows = db.execute(statement.order_by(distance, Hospital.id).limit(QUERY_CAP)).all()
    details = discovery_items(db, [(hospital, metres) for hospital, metres in rows])
    linked_sources: dict[uuid.UUID, list[SourceRef]] = {}
    if details:
        for record in db.scalars(
            select(DH).where(
                DH.linked_hospital_id.in_([d.id for d in details]),
                DH.link_status == L.LINKED,
                DH.removed_from_source_at.is_(None),
            )
        ):
            linked_sources.setdefault(record.linked_hospital_id, []).append(_source_ref(record))  # type: ignore[arg-type]
    items = []
    for detail in details:
        items.append(
            NearbyHospital(
                id=detail.id,
                kind="partner",
                discovery_status="verified_partner",
                name=detail.name,
                latitude=detail.latitude,
                longitude=detail.longitude,
                address=detail.address_line,
                city=detail.city,
                state=detail.state,
                postcode=detail.postal_code,
                country=detail.country,
                phone=detail.phone,
                website=detail.website,
                facility_type="clinic"
                if detail.hospital_type is HospitalType.CLINIC
                else "hospital",
                emergency="yes" if detail.emergency_services_available else "no",
                specialties=detail.departments,
                distance_km=detail.distance_km or 0.0,
                data_quality=None,
                sources=[
                    SourceRef(source="healthgrid", external_id=None, last_seen_at=None, url=None),
                    *linked_sources.get(detail.id, []),
                ],
                last_updated_at=detail.last_resource_update_at,
                resources_known=bool(detail.resource_summary),
                resource_summary=detail.resource_summary,
                can_receive_requests=True,
                possible_duplicate_of=None,
                partner_hospital_id=detail.id,
                is_simulated=detail.is_simulated,
            )
        )
    return items


def _discovered_items(
    db: Session,
    origin: Any,
    radius_m: float,
    q: str | None,
    emergency_only: bool,
    limit: int = QUERY_CAP,
) -> list[NearbyHospital]:
    statement, distance = _discovered_query(origin, radius_m)
    if q:
        statement = statement.where(DH.name.ilike(contains(q), escape=LIKE_ESCAPE))
    if emergency_only:
        statement = statement.where(DH.emergency == "yes")
    rows = db.execute(statement.order_by(distance, DH.id).limit(limit)).all()
    items: list[NearbyHospital] = []
    names: dict[uuid.UUID, str | None] = {}
    for record, metres, linked_status, linked_active, cand_name, cand_status, cand_active in rows:
        possible_of = (
            cand_name
            if record.link_status is L.POSSIBLE_DUPLICATE
            and cand_status == APPROVED
            and cand_active
            else None
        )
        status = _discovered_status(record, linked_status, linked_active)
        items.append(_discovered_item(record, metres, status, possible_of))
        names[record.id] = record.normalized_name
    return _collapse(items, names)


def _with_routes(origin: tuple[float, float], items: list[NearbyHospital]) -> None:
    if not routing_enabled():
        return
    shortlist = items[: get_settings().osrm_max_routes]
    estimates = estimate_routes(origin, [(i.id, i.latitude, i.longitude) for i in shortlist])
    for item in shortlist:
        estimate = estimates.get(item.id)
        item.route = RouteInfo(
            status="available" if estimate else "unavailable",
            road_distance_km=estimate.distance_km if estimate else None,
            eta_minutes=estimate.duration_minutes if estimate else None,
            provider="osrm",
        )


def _with_suitability(items: list[NearbyHospital]) -> None:
    config = load_config()
    for item in items:
        emergency = {"yes": True, "no": False}.get(item.emergency)
        result = discovery_mode.score(item.distance_km, emergency, config)
        item.suitability = Suitability(
            score=result.score,
            distance_score=result.distance_score,
            emergency_score=result.emergency_score,
            mode_version=discovery_mode.DISCOVERY_MODE_VERSION,
            explanation=list(result.explanation),
        )


def _limit(items: list[NearbyHospital], limit: int) -> list[NearbyHospital]:
    """Cut to the result limit without dropping HealthGrid partners: they are the only
    hospitals that can receive a request, so a crowd of nearer map records must not push
    them out. The order is kept."""
    if len(items) <= limit:
        return items
    partners = [i.id for i in items if i.kind == "partner"][:limit]
    others = [i.id for i in items if i.kind != "partner"][: limit - len(partners)]
    keep = set(partners) | set(others)
    return [i for i in items if i.id in keep]


def nearby(
    db: Session,
    user: User,
    *,
    latitude: float,
    longitude: float,
    radius_km: int,
    q: str | None = None,
    facility: FacilityFilter | None = None,
    emergency_only: bool = False,
    sort: SortOrder = "distance",
) -> NearbyResponse:
    settings = get_settings()
    validate_search(latitude, longitude, radius_km)
    hit(
        "discovery-search",
        str(user.id),
        limit=settings.hospital_discovery_searches_per_minute,
        window_seconds=60,
    )
    latitude, longitude = round(latitude, 3), round(longitude, 3)
    provider = refresh_area(db, latitude, longitude, radius_km)
    origin = geography_point(latitude, longitude)
    radius_m = radius_km * 1000
    text = (q or "").strip().replace("%", "").replace("_", "")[:100] or None
    items = _partner_items(db, origin, radius_m, text, facility, emergency_only)
    if facility != "clinic":  # external records are hospitals only
        items += _discovered_items(db, origin, radius_m, text, emergency_only)
    _with_suitability(items)
    if sort == "suitability":
        items.sort(
            key=lambda i: (-(i.suitability.score if i.suitability else 0), i.distance_km, str(i.id))
        )
    else:
        items.sort(key=lambda i: (i.distance_km, (i.name or "").casefold(), str(i.id)))
    counts: dict[str, int] = {}
    for item in items:
        counts[item.discovery_status] = counts.get(item.discovery_status, 0) + 1
    total = len(items)
    items = _limit(items, settings.hospital_discovery_max_results)
    _with_routes((latitude, longitude), items)
    logger.info(
        "Hospital discovery radius_km=%d partners=%d discovered=%d provider=%s",
        radius_km,
        counts.get("verified_partner", 0),
        total - counts.get("verified_partner", 0),
        provider.status,
    )
    return NearbyResponse(
        items=items,
        total=total,
        radius_km=radius_km,
        sort=sort,
        provider=provider,
        counts=counts,
        routing_enabled=routing_enabled(),
    )


def nearby_unregistered(
    db: Session, latitude: float, longitude: float, radius_km: float, limit: int = 10
) -> tuple[list[NearbyHospital], ProviderStatus]:
    """For matching: discovered hospitals near a request that are not HealthGrid partners
    (nearest first, not scored). Refreshes the area like the discovery page does."""
    radius = min((r for r in allowed_radii() if r >= radius_km), default=max(allowed_radii()))
    provider = refresh_area(db, round(latitude, 3), round(longitude, 3), radius)
    origin = geography_point(round(latitude, 3), round(longitude, 3))
    items = _discovered_items(db, origin, radius_km * 1000, None, False, limit=limit * 3)
    items.sort(key=lambda i: (i.distance_km, str(i.id)))
    return items[:limit], provider


# ---------------------------------------------------------------------------
# One discovered hospital
# ---------------------------------------------------------------------------


def get_discovered(
    db: Session, record_id: uuid.UUID, latitude: float | None, longitude: float | None
) -> DiscoveredDetail:
    has_point = latitude is not None and longitude is not None
    if has_point:
        validate_search(latitude, longitude, allowed_radii()[0])  # type: ignore[arg-type]
        origin = geography_point(round(latitude, 3), round(longitude, 3))  # type: ignore[arg-type]
    else:
        origin = None
    linked = aliased(Hospital)
    candidate = aliased(Hospital)
    row = db.execute(
        select(
            DH,
            func.ST_Distance(DH.location, origin) if origin is not None else null(),
            linked.verification_status,
            linked.is_active,
            candidate.name,
            candidate.verification_status,
            candidate.is_active,
        )
        .outerjoin(linked, linked.id == DH.linked_hospital_id)
        .outerjoin(candidate, candidate.id == DH.candidate_hospital_id)
        .where(DH.id == record_id, DH.removed_from_source_at.is_(None))
    ).first()
    if row is None:
        raise NotFoundError("Hospital not found.", code="hospital_not_found")
    record, metres, linked_status, linked_active, cand_name, cand_status, cand_active = row
    if record.link_status is L.LINKED and linked_status == APPROVED and linked_active:
        status: DiscoveryStatus = "verified_partner"
    else:
        status = _discovered_status(record, linked_status, linked_active)
    possible_of = (
        cand_name
        if record.link_status is L.POSSIBLE_DUPLICATE and cand_status == APPROVED and cand_active
        else None
    )
    item = _discovered_item(record, metres or 0.0, status, possible_of)
    if status == "verified_partner":
        item.partner_hospital_id = record.linked_hospital_id
    detail = DiscoveredDetail(
        **item.model_dump(),
        operator_type=record.operator_type,
        first_discovered_at=record.first_discovered_at,
        source_updated_at=record.source_updated_at,
        external_tags=dict(record.external_metadata or {}),
    )
    if not has_point:
        detail.distance_km = None  # type: ignore[assignment]
    else:
        _with_suitability([detail])
        _with_routes((round(latitude, 3), round(longitude, 3)), [detail])  # type: ignore[arg-type]
    return detail


# ---------------------------------------------------------------------------
# Verification staff: possible duplicates and disputed records
# ---------------------------------------------------------------------------


def list_link_candidates(db: Session) -> list[LinkCandidate]:
    candidate = aliased(Hospital)
    rows = db.execute(
        select(
            DH,
            candidate.id,
            candidate.name,
            candidate.verification_status,
            func.ST_Distance(DH.location, candidate.location),
        )
        .join(candidate, candidate.id == DH.candidate_hospital_id)
        .where(DH.link_status == L.POSSIBLE_DUPLICATE, DH.removed_from_source_at.is_(None))
        .order_by(DH.updated_at, DH.id)
        .limit(200)
    ).all()
    return [
        LinkCandidate(
            id=record.id,
            external_id=record.external_id,
            source=record.source.value,
            name=record.name,
            address=record.address,
            city=record.city,
            latitude=record.latitude,
            longitude=record.longitude,
            candidate_hospital_id=hospital_id,
            candidate_hospital_name=name,
            candidate_status=status.value,
            distance_m=int(round(metres)),
            is_simulated=record.is_simulated,
        )
        for record, hospital_id, name, status, metres in rows
    ]


def _locked_record(db: Session, record_id: uuid.UUID) -> DiscoveredHospital:
    record = db.scalar(select(DH).where(DH.id == record_id).with_for_update())
    if record is None:
        raise NotFoundError("Hospital record not found.", code="hospital_not_found")
    return record


def decide_link(db: Session, user: User, record_id: uuid.UUID, decision: str) -> None:
    record = _locked_record(db, record_id)
    if record.link_status is not L.POSSIBLE_DUPLICATE or record.candidate_hospital_id is None:
        raise ConflictError(
            "This record is not waiting for a duplicate review.", code="not_pending_review"
        )
    hospital_id = record.candidate_hospital_id
    now = datetime.now(UTC)
    if decision == "link":
        record.link_status = L.LINKED
        record.linked_hospital_id = hospital_id
        record.candidate_hospital_id = None
        record.link_method = "verification_staff"
        record.linked_at = now
        record.linked_by = user.id
        action, text = AuditAction.DISCOVERY_LINK_CONFIRMED, "confirmed as the same hospital"
    else:
        record.link_status = L.NOT_DUPLICATE
        record.linked_by = user.id
        record.linked_at = now
        action, text = AuditAction.DISCOVERY_LINK_DISMISSED, "kept as a separate hospital"
    audit.record(
        db,
        action,
        actor=user,
        resource_type="discovered_hospital",
        resource_id=record.id,
        hospital_ids=(hospital_id,),
        description=f"External hospital record {text}.",
        metadata={
            "external_id": record.external_id,
            "hospital_id": hospital_id,
            "decision": decision,
        },
    )
    db.commit()
    logger.info(
        "Discovery link review record_id=%s decision=%s by=%s", record.id, decision, user.id
    )


def set_disputed(db: Session, user: User, record_id: uuid.UUID, disputed: bool) -> None:
    record = _locked_record(db, record_id)
    record.is_disputed = disputed
    audit.record(
        db,
        AuditAction.DISCOVERY_RECORD_DISPUTED,
        actor=user,
        resource_type="discovered_hospital",
        resource_id=record.id,
        hospital_ids=tuple(h for h in (record.linked_hospital_id,) if h),
        description="External hospital record marked as disputed."
        if disputed
        else "Dispute on external hospital record cleared.",
        metadata={"external_id": record.external_id, "disputed": disputed},
    )
    db.commit()
