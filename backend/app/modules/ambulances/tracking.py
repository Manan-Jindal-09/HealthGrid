"""GPS ingestion, trip trail and route/ETA.

GPS (``POST /api/ambulance-assignments/{id}/location``):
- Only the assigned operator, only while the assignment is in ``TRACKING_STATUSES``
  (accepted .. arrived_at_hospital). Before acceptance and after completion or
  cancellation every update is refused: an operator is never tracked off-trip.
- Device time (``recorded_at``) must be recent (``GPS_MAX_AGE_SECONDS``) and not in the
  future (``GPS_MAX_FUTURE_SECONDS``). Ordering uses the ambulance row lock plus the
  last device time: an update older than the stored fix is ignored (``out_of_order``),
  never applied over a newer one. Freshness shown to users uses ``server_received_at``.
- Fixes worse than ``GPS_MAX_ACCURACY_M`` are ignored (``inaccurate``).
- Rate limit per operator account (``GPS_UPDATES_PER_MINUTE``).
- The trail (``ambulance_location_history``) keeps a point only when the ambulance moved
  ``GPS_HISTORY_MIN_DISTANCE_M`` or ``GPS_HISTORY_MIN_INTERVAL_SECONDS`` passed; trails
  are deleted after ``LOCATION_HISTORY_RETENTION_DAYS`` (CLI ``purge-locations``).
- Coordinates are never logged.

Route (``GET /api/ambulance-assignments/{id}/route``): OSRM driving route when
``OSRM_BASE_URL`` is set, cached ~60 s per ~100 m position; otherwise straight-line
distances and no ETA. OSRM has no live traffic: every ETA is labelled an estimate.
"""

import contextlib
import hashlib
import json
import logging
import math
import uuid
from datetime import timedelta
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.core.geo import point
from app.core.permissions import UserRole
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key
from app.database.models import (
    TRACKING_STATUSES,
    Ambulance,
    AmbulanceAssignment,
    AmbulanceLocationHistory,
    AssignmentStatus,
    User,
)
from app.modules.ambulances.assignments import ONBOARD_STATUSES, _find
from app.modules.ambulances.fleet import last_location, now
from app.modules.ambulances.schemas import (
    GeoPoint,
    LastLocation,
    LocationResult,
    LocationUpdate,
    RouteLeg,
    RouteOut,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.realtime import events

logger = logging.getLogger("healthgrid.ambulances")

S = AssignmentStatus
ROUTE_NOTE = (
    "Estimated road travel time from OpenStreetMap data (OSRM). No live traffic; "
    "actual travel time can differ."
)
NO_ROUTE_NOTE = "Road routing is unavailable. Distances are straight-line; no travel time estimate."


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------------------
# GPS ingestion
# ---------------------------------------------------------------------------


def _next_interval(speed: float | None) -> int:
    settings = get_settings()
    moving = speed is None or speed >= 1.0
    return (
        settings.gps_interval_moving_seconds if moving else settings.gps_interval_stationary_seconds
    )


def record_location(
    db: Session, user: User, assignment_id: uuid.UUID, data: LocationUpdate
) -> LocationResult:
    settings = get_settings()
    rate_limit.hit("gps", str(user.id), limit=settings.gps_updates_per_minute, window_seconds=60)
    assignment = _find(db, user, assignment_id)  # assigned operator only (404 otherwise)
    if assignment.status not in TRACKING_STATUSES:
        raise ConflictError(
            "Location sharing is only possible on an accepted, active assignment.",
            code="tracking_not_allowed",
            details={"current_status": assignment.status.value},
        )
    received = now()
    recorded = data.recorded_at
    interval = _next_interval(data.speed_mps)
    if recorded > received + timedelta(seconds=settings.gps_max_future_seconds):
        raise ConflictError(
            "The location time is in the future. Check the device clock.", code="gps_clock_skew"
        )
    if recorded < received - timedelta(seconds=settings.gps_max_age_seconds):
        return LocationResult(
            accepted=False,
            reason="stale",
            server_received_at=received,
            next_interval_seconds=interval,
        )
    if data.accuracy_meters > settings.gps_max_accuracy_m:
        return LocationResult(
            accepted=False,
            reason="inaccurate",
            server_received_at=received,
            next_interval_seconds=interval,
        )
    ambulance = db.scalar(
        select(Ambulance).where(Ambulance.id == assignment.ambulance_id).with_for_update()
    )
    assert ambulance is not None
    if ambulance.location_recorded_at is not None and recorded <= ambulance.location_recorded_at:
        db.rollback()
        return LocationResult(
            accepted=False,
            reason="out_of_order",
            server_received_at=received,
            next_interval_seconds=interval,
        )
    previous = (
        (ambulance.latitude, ambulance.longitude)
        if ambulance.latitude is not None and ambulance.longitude is not None
        else None
    )
    previous_received = ambulance.last_location_update
    position = (data.latitude, data.longitude)
    moved = haversine_m(previous, position) if previous else math.inf

    ambulance.current_location = point(data.latitude, data.longitude)
    ambulance.location_accuracy_m = data.accuracy_meters
    ambulance.location_heading = data.heading
    ambulance.location_speed_mps = data.speed_mps
    ambulance.location_recorded_at = recorded
    ambulance.last_location_update = received

    last_trail = db.scalar(
        select(AmbulanceLocationHistory.recorded_at)
        .where(AmbulanceLocationHistory.assignment_id == assignment.id)
        .order_by(AmbulanceLocationHistory.recorded_at.desc())
        .limit(1)
    )
    keep = (
        last_trail is None
        or moved >= settings.gps_history_min_distance_m
        or (recorded - last_trail).total_seconds() >= settings.gps_history_min_interval_seconds
    )
    if last_trail is None:
        # First accepted fix of this trip: sharing started (no coordinates in the audit row).
        audit.record(
            db,
            AuditAction.AMBULANCE_TRACKING_STARTED,
            actor=user,
            resource_type="ambulance_assignment",
            resource_id=assignment.id,
            hospital_ids=(assignment.hospital_id, assignment.destination_hospital_id),
            description="The crew started sharing the ambulance location.",
            metadata={"status": assignment.status.value},
        )
    if keep:
        db.add(
            AmbulanceLocationHistory(
                ambulance_id=ambulance.id,
                assignment_id=assignment.id,
                location=point(data.latitude, data.longitude),
                accuracy_m=data.accuracy_meters,
                speed_mps=data.speed_mps,
                heading=data.heading,
                recorded_at=recorded,
                server_received_at=received,
            )
        )
    db.commit()
    # Unchanged position within the history interval: no event (saves bandwidth);
    # subscribers still see freshness through the next real move or a REST reload.
    quiet = (
        moved < 1.0
        and previous_received is not None
        and (received - previous_received).total_seconds()
        < settings.gps_history_min_interval_seconds
    )
    if not quiet:
        events.ambulance_location_updated(
            {
                "assignment_id": str(assignment.id),
                "ambulance_id": str(ambulance.id),
                "latitude": round(data.latitude, 4),
                "longitude": round(data.longitude, 4),
                "accuracy_m": round(data.accuracy_meters, 1),
                "heading": data.heading,
                "speed_mps": data.speed_mps,
                "recorded_at": recorded.isoformat(),
                "server_received_at": received.isoformat(),
            },
            assignment.id,
        )
    return LocationResult(
        accepted=True, reason=None, server_received_at=received, next_interval_seconds=interval
    )


def trail(db: Session, user: User, assignment_id: uuid.UUID, *, limit: int = 500) -> list[GeoPoint]:
    """Thinned trail of a trip (operator and hospital only; patients see the live dot)."""
    assignment = _find(db, user, assignment_id)
    if user.role is UserRole.PATIENT:
        return []
    rows = db.scalars(
        select(AmbulanceLocationHistory)
        .where(AmbulanceLocationHistory.assignment_id == assignment.id)
        .order_by(AmbulanceLocationHistory.recorded_at.desc())
        .limit(limit)
    ).all()
    return [GeoPoint(latitude=r.latitude, longitude=r.longitude) for r in reversed(rows)]


def purge_location_history(db: Session, *, older_than_days: int | None = None) -> int:
    days = older_than_days or get_settings().location_history_retention_days
    cutoff = now() - timedelta(days=days)
    result = db.execute(
        delete(AmbulanceLocationHistory).where(AmbulanceLocationHistory.server_received_at < cutoff)
    )
    db.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


def _osrm_route(points: list[tuple[float, float]]) -> dict[str, Any] | None:
    """OSRM ``route`` through the points (lat, lon). None on any failure."""
    settings = get_settings()
    base = settings.osrm_base_url.rstrip("/")
    if not base or urlsplit(base).scheme not in ("http", "https"):
        return None
    coordinates = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in points)
    url = f"{base}/route/v1/driving/{coordinates}?overview=simplified&geometries=geojson"
    try:
        with urlopen(  # noqa: S310 - scheme checked above; URL comes from settings
            Request(url, headers={"Accept": "application/json"}),
            timeout=settings.osrm_timeout_seconds,
        ) as response:
            body = json.loads(response.read(2_000_000))
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        logger.warning("OSRM routing unavailable: %s", type(exc).__name__)
        return None
    if body.get("code") != "Ok" or not body.get("routes"):
        logger.warning("OSRM returned code=%s", body.get("code"))
        return None
    return body["routes"][0]


def _cached_route(points: list[tuple[float, float]]) -> dict[str, Any] | None:
    settings = get_settings()
    rounded = [(round(lat, 3), round(lon, 3)) for lat, lon in points]
    digest = hashlib.sha256(json.dumps(rounded).encode()).hexdigest()[:32]
    key = redis_key("ambulance", "route", digest)
    redis = get_redis()
    if settings.route_cache_seconds:
        try:
            cached = redis.get(key)
        except RedisError:
            cached = None
        if cached is not None:
            data = json.loads(cached)
            return data or None
    route = _osrm_route(points)
    if route is not None and settings.route_cache_seconds:
        slim = {
            "geometry": route.get("geometry"),
            "legs": [
                {"distance": leg.get("distance"), "duration": leg.get("duration")}
                for leg in route.get("legs", [])
            ],
        }
        with contextlib.suppress(RedisError):
            redis.set(key, json.dumps(slim), ex=settings.route_cache_seconds)
        return slim
    return route


def route_for(db: Session, user: User, assignment_id: uuid.UUID) -> RouteOut:
    assignment: AmbulanceAssignment = _find(db, user, assignment_id)
    ambulance = db.get(Ambulance, assignment.ambulance_id)
    assert ambulance is not None
    db.refresh(ambulance)
    pickup = (assignment.pickup_latitude, assignment.pickup_longitude)
    destination = (assignment.destination_latitude, assignment.destination_longitude)
    active = (
        assignment.status in TRACKING_STATUSES or assignment.status is S.PENDING_OPERATOR_ACCEPTANCE
    )
    position: LastLocation | None = last_location(ambulance) if active else None
    if user.role is UserRole.PATIENT and position is not None:
        position = position.model_copy(
            update={
                "latitude": round(position.latitude, 4),
                "longitude": round(position.longitude, 4),
            }
        )
    calculated = now()
    if not active:
        phase = "closed"
    elif assignment.status in ONBOARD_STATUSES:
        phase = "to_hospital"
    else:
        phase = "to_pickup"

    # Points along the remaining journey (lat, lon) with leg labels.
    here = (position.latitude, position.longitude) if position and not position.is_stale else None
    labels: list[tuple[str, str]]
    if phase == "to_hospital":
        points = [here or pickup, destination]
        labels = [("Ambulance" if here else "Pickup", "Hospital")]
    elif phase == "to_pickup" and here:
        points = [here, pickup, destination]
        labels = [("Ambulance", "Pickup"), ("Pickup", "Hospital")]
    else:
        points = [pickup, destination]
        labels = [("Pickup", "Hospital")]

    route = _cached_route(points) if phase != "closed" else None
    legs = []
    raw_legs = (route or {}).get("legs", [])
    for index, (start, end) in enumerate(zip(points, points[1:], strict=False)):
        raw = raw_legs[index] if index < len(raw_legs) else {}
        metres, seconds = raw.get("distance"), raw.get("duration")
        legs.append(
            RouteLeg(
                from_label=labels[index][0],
                to_label=labels[index][1],
                straight_line_km=round(haversine_m(start, end) / 1000, 2),
                road_distance_km=round(metres / 1000, 2)
                if isinstance(metres, int | float)
                else None,
                duration_minutes=round(seconds / 60, 1)
                if isinstance(seconds, int | float)
                else None,
            )
        )
    available = route is not None and all(leg.duration_minutes is not None for leg in legs)
    eta_pickup = eta_hospital = None
    if available and phase == "to_pickup" and here:
        eta_pickup = legs[0].duration_minutes
        eta_hospital = round(sum(leg.duration_minutes or 0 for leg in legs), 1)
    elif available and phase == "to_hospital" and here:
        eta_hospital = legs[0].duration_minutes
    geometry: list[tuple[float, float]] = []
    coords = ((route or {}).get("geometry") or {}).get("coordinates") or []
    for pair in coords[:2000]:
        if isinstance(pair, list) and len(pair) == 2:
            lon, lat = pair
            digits = 4 if user.role is UserRole.PATIENT else 5
            geometry.append((round(lat, digits), round(lon, digits)))
    return RouteOut(
        assignment_id=assignment.id,
        phase=phase,  # type: ignore[arg-type]
        ambulance_position=position,
        pickup=GeoPoint(latitude=round(pickup[0], 6), longitude=round(pickup[1], 6)),
        destination=GeoPoint(latitude=round(destination[0], 6), longitude=round(destination[1], 6)),
        provider="osrm" if route is not None else None,
        available=available,
        geometry=geometry,
        legs=legs,
        eta_minutes_to_pickup=eta_pickup,
        eta_minutes_to_hospital=eta_hospital,
        calculated_at=calculated,
        note=ROUTE_NOTE if route is not None else NO_ROUTE_NOTE,
    )
