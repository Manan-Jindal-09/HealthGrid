"""Area tiles, refresh markers and upstream limits in Redis.

Searches are grouped into tiles of ``TILE_DEGREES`` (about 5.5 km). Overpass is asked
for the tile centre with the requested radius plus the tile's half-diagonal, so:

- the circle around any point inside the tile is covered by one upstream request,
- nearby patients share that request, and
- the patient's own point never leaves HealthGrid (only the tile centre does).

Keys (always through ``redis_key``; they contain tile indexes, never coordinates):

- ``discovery:area:<i>:<j>:<radius>``  fetched-at, expires after the cache TTL
- ``discovery:last:<i>:<j>:<radius>``  last successful refresh (kept 30 days, for "stale")
- ``discovery:lock:<i>:<j>``           single flight: one refresh per tile at a time
- ``discovery:budget:<minute>``        upstream requests in this minute (all users)

Redis errors never break a search: the area counts as "not cached", no lock is held,
and the upstream budget is not enforced for that call.
"""

import contextlib
import math
from datetime import UTC, datetime

from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key

TILE_DEGREES = 0.05
RADIUS_BUCKETS = (5, 10, 25, 50)
LAST_REFRESH_SECONDS = 30 * 86_400


def tile_of(latitude: float, longitude: float) -> tuple[int, int]:
    return math.floor(latitude / TILE_DEGREES), math.floor(longitude / TILE_DEGREES)


def tile_centre(tile: tuple[int, int]) -> tuple[float, float]:
    i, j = tile
    return round((i + 0.5) * TILE_DEGREES, 4), round((j + 0.5) * TILE_DEGREES, 4)


def tile_label(tile: tuple[int, int]) -> str:
    return f"{tile[0]}:{tile[1]}"


def query_radius_m(radius_km: int, tile: tuple[int, int]) -> int:
    """Requested radius plus the tile's half-diagonal (longitude degrees shrink with
    latitude, latitude degrees are about 111.32 km)."""
    lat, _ = tile_centre(tile)
    half_lat_m = TILE_DEGREES / 2 * 111_320
    half_lon_m = TILE_DEGREES / 2 * 111_320 * math.cos(math.radians(lat))
    return int(radius_km * 1000 + math.hypot(half_lat_m, half_lon_m) + 1)


def _area_key(tile: tuple[int, int], radius_km: int) -> str:
    return redis_key("discovery", "area", tile_label(tile), str(radius_km))


def _last_key(tile: tuple[int, int], radius_km: int) -> str:
    return redis_key("discovery", "last", tile_label(tile), str(radius_km))


def fresh_refresh(tile: tuple[int, int], radius_km: int) -> datetime | None:
    """When an equal or larger radius was refreshed within the TTL, else None."""
    try:
        redis = get_redis()
        for bucket in (b for b in RADIUS_BUCKETS if b >= radius_km):
            value = redis.get(_area_key(tile, bucket))
            if value:
                return datetime.fromisoformat(value.decode() if isinstance(value, bytes) else value)
    except RedisError:
        return None
    return None


def last_refresh(tile: tuple[int, int], radius_km: int) -> datetime | None:
    """Last successful refresh of an equal or larger radius, however old."""
    try:
        redis = get_redis()
        found = []
        for bucket in (b for b in RADIUS_BUCKETS if b >= radius_km):
            value = redis.get(_last_key(tile, bucket))
            if value:
                found.append(
                    datetime.fromisoformat(value.decode() if isinstance(value, bytes) else value)
                )
        return max(found) if found else None
    except RedisError:
        return None


def mark_refreshed(tile: tuple[int, int], radius_km: int, at: datetime) -> None:
    ttl = get_settings().hospital_discovery_cache_ttl
    with contextlib.suppress(RedisError):
        redis = get_redis()
        redis.set(_area_key(tile, radius_km), at.isoformat(), ex=ttl)
        redis.set(_last_key(tile, radius_km), at.isoformat(), ex=LAST_REFRESH_SECONDS)


def acquire_lock(tile: tuple[int, int]) -> bool:
    """Single flight per tile. True also when Redis is unavailable (no coordination)."""
    settings = get_settings()
    seconds = (
        int(settings.overpass_timeout_seconds * 1.25 + 2) * (settings.overpass_max_retries + 1) + 5
    )
    try:
        return bool(
            get_redis().set(
                redis_key("discovery", "lock", tile_label(tile)), "1", nx=True, ex=seconds
            )
        )
    except RedisError:
        return True


def release_lock(tile: tuple[int, int]) -> None:
    with contextlib.suppress(RedisError):
        get_redis().delete(redis_key("discovery", "lock", tile_label(tile)))


def take_upstream_budget() -> bool:
    """One upstream request from this deployment's per-minute budget."""
    limit = get_settings().overpass_max_requests_per_minute
    minute = datetime.now(UTC).strftime("%Y%m%d%H%M")
    key = redis_key("discovery", "budget", minute)
    try:
        redis = get_redis()
        used = redis.incr(key)
        if used == 1:
            redis.expire(key, 120)
        return int(used) <= limit
    except RedisError:
        return True
