"""Redis clients.

Redis is used later for refresh-token storage, WebSocket pub/sub fan-out and
routing caches. One connection pool is shared by the whole process.

redis-py's default retry policy (3 retries with up to 10 s backoff) can stall
a request for ~45 s when Redis is down, so HealthGrid sets an explicit,
short policy instead.
"""

from functools import lru_cache

import redis
from redis.backoff import ExponentialBackoff, NoBackoff
from redis.retry import Retry

from app.core.config import get_settings


def redis_password() -> str | None:
    secret = get_settings().redis_password
    return secret.get_secret_value() if secret else None


@lru_cache
def get_redis() -> redis.Redis:
    """Shared application client: short timeouts, a couple of quick retries."""
    settings = get_settings()
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=redis_password(),
        decode_responses=True,
        socket_connect_timeout=settings.redis_timeout_seconds,
        socket_timeout=settings.redis_timeout_seconds,
        retry=Retry(ExponentialBackoff(cap=0.5, base=0.05), retries=settings.redis_max_retries),
    )


def create_probe_client() -> redis.Redis:
    """Single-attempt client for health checks: report "down" fast, never retry.

    The caller must close it.
    """
    settings = get_settings()
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=redis_password(),
        decode_responses=True,
        socket_connect_timeout=settings.health_check_timeout_seconds,
        socket_timeout=settings.health_check_timeout_seconds,
        retry=Retry(NoBackoff(), retries=0),
    )


def close_redis() -> None:
    if get_redis.cache_info().currsize:
        get_redis().close()
        get_redis.cache_clear()
