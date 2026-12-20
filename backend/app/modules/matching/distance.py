"""Distance and travel-time estimates.

- Distance: PostGIS ``ST_Distance`` on ``geography`` values (metres along the WGS84
  spheroid, straight line). Always available when a location is known; this is what
  the score uses.
- ETA: optional OSRM road-network estimate (``OSRM_BASE_URL``) for a short list of
  hospitals, informational only. OSRM has no live traffic, the request has a short
  timeout, and any failure simply means "no ETA". The score never depends on it, so
  rankings stay identical whether routing is up or down.

Privacy: coordinates are sent only to the configured (self-hosted) OSRM server,
rounded to 3 decimals (~100 m). Cache keys hash the coordinates.
"""

import contextlib
import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from redis.exceptions import RedisError
from sqlalchemy import func

from app.core.config import get_settings
from app.core.geo import geography_point
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key
from app.database.models import Hospital

logger = logging.getLogger(__name__)


def distance_expr(latitude: float, longitude: float) -> Any:
    """Metres from the point to each hospital (PostGIS geography)."""
    return func.ST_Distance(Hospital.location, geography_point(latitude, longitude))


@dataclass(frozen=True)
class RouteEstimate:
    duration_minutes: float
    distance_km: float


def routing_enabled() -> bool:
    settings = get_settings()
    return bool(settings.osrm_base_url) and settings.osrm_max_routes > 0


def _cache_key(origin: tuple[float, float], hospital_id: uuid.UUID) -> str:
    digest = hashlib.sha256(f"{origin[0]:.3f},{origin[1]:.3f}:{hospital_id}".encode()).hexdigest()
    return redis_key("matching", "eta", digest[:32])


def _fetch_table(
    origin: tuple[float, float], destinations: list[tuple[float, float]]
) -> dict[str, Any] | None:
    """One OSRM ``table`` call: durations and distances from the origin to every
    destination. Returns None on any error (timeout, bad response, OSRM down)."""
    settings = get_settings()
    base = settings.osrm_base_url.rstrip("/")
    if urlsplit(base).scheme not in ("http", "https"):
        return None
    points = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in [origin, *destinations])
    url = f"{base}/table/v1/driving/{points}?sources=0&annotations=duration,distance"
    try:
        with urlopen(  # noqa: S310 - scheme checked above; URL comes from settings
            Request(url, headers={"Accept": "application/json"}),
            timeout=settings.osrm_timeout_seconds,
        ) as response:
            body = json.loads(response.read(1_000_000))
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        logger.warning("OSRM routing unavailable: %s", type(exc).__name__)
        return None
    if body.get("code") != "Ok":
        logger.warning("OSRM returned code=%s", body.get("code"))
        return None
    return body


def estimate_routes(
    origin: tuple[float, float], hospitals: list[tuple[uuid.UUID, float, float]]
) -> dict[uuid.UUID, RouteEstimate | None]:
    """ETA per hospital id (None when OSRM has no route). Empty dict when routing is
    disabled or unavailable. ``origin`` and hospitals are (lat, lon)."""
    if not routing_enabled() or not hospitals:
        return {}
    settings = get_settings()
    origin = (round(origin[0], 3), round(origin[1], 3))
    hospitals = hospitals[: settings.osrm_max_routes]
    results: dict[uuid.UUID, RouteEstimate | None] = {}
    redis = get_redis()
    missing = []
    for hospital_id, lat, lon in hospitals:
        cached = None
        if settings.osrm_cache_seconds:
            try:
                cached = redis.get(_cache_key(origin, hospital_id))
            except RedisError:
                cached = None
        if cached is not None:
            data = json.loads(cached)
            results[hospital_id] = RouteEstimate(**data) if data else None
        else:
            missing.append((hospital_id, lat, lon))
    if missing:
        body = _fetch_table(origin, [(lat, lon) for _, lat, lon in missing])
        if body is None:
            return results  # routing down: whatever was cached, nothing else
        durations = (body.get("durations") or [[]])[0]
        distances = (body.get("distances") or [[]])[0]
        for index, (hospital_id, _, _) in enumerate(missing, start=1):
            seconds = durations[index] if index < len(durations) else None
            metres = distances[index] if index < len(distances) else None
            estimate = (
                RouteEstimate(round(seconds / 60, 1), round(metres / 1000, 2))
                if isinstance(seconds, int | float) and isinstance(metres, int | float)
                else None
            )
            results[hospital_id] = estimate
            if settings.osrm_cache_seconds:
                with contextlib.suppress(RedisError):
                    redis.set(
                        _cache_key(origin, hospital_id),
                        json.dumps(estimate.__dict__ if estimate else None),
                        ex=settings.osrm_cache_seconds,
                    )
    return results
