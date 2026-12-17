"""Redis fixed-window rate limiter for sensitive endpoints (login, register, reset...).

How it works: each (scope, identifier) pair gets a counter key that lives for
``window_seconds``. Every attempt increments it (atomically, in a Lua script);
when the count passes ``limit`` the request is rejected with HTTP 429 and a
``Retry-After`` header. Identifiers such as e-mail addresses are hashed so no
personal data ends up in Redis key names.
"""

import hashlib

from fastapi import Request
from redis import Redis

from app.core.config import get_settings
from app.core.exceptions import RateLimitExceededError
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key

_INCREMENT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return {current, redis.call('TTL', KEYS[1])}
"""


def client_ip(request: Request) -> str:
    """Address of the connecting client. Behind a reverse proxy, run uvicorn with
    --proxy-headers and --forwarded-allow-ips so this is the real client address."""
    return request.client.host if request.client else "unknown"


def hit(scope: str, identifier: str, *, limit: int, window_seconds: int) -> None:
    """Count one attempt; raise RateLimitExceededError when over the limit."""
    if not get_settings().rate_limit_enabled:
        return
    digest = hashlib.sha256(identifier.lower().encode()).hexdigest()[:32]
    key = redis_key("ratelimit", scope, digest)
    client: Redis = get_redis()
    current, ttl = client.eval(_INCREMENT_SCRIPT, 1, key, window_seconds)  # type: ignore[misc]
    if int(current) > limit:
        raise RateLimitExceededError(retry_after_seconds=max(int(ttl), 1))
