"""Single-use, short-lived tokens kept in Redis: password resets and operator invitations.

The raw token is shown exactly once (inside a link). Redis stores only its
SHA-256 hash with a purpose and a small payload, so a leaked Redis dump cannot
be turned into working links. Consuming a token reads and deletes it in one
atomic step, so it can never be used twice. Issuing a new token for the same
subject (user or e-mail) deletes the previous one.

Keys: ``hg:auth:ott:{purpose}:{sha256(token)}`` (HASH, expires with the token) and
``hg:auth:ott:{purpose}:subject:{sha256(subject)}`` (pointer to the newest token).
"""

import hashlib
import logging
from dataclasses import dataclass
from enum import StrEnum

from redis.exceptions import RedisError

from app.core.exceptions import ServiceUnavailableError
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key
from app.core.security import generate_token, hash_token

logger = logging.getLogger("healthgrid.auth")


class TokenPurpose(StrEnum):
    PASSWORD_RESET = "password-reset"
    OPERATOR_INVITATION = "operator-invitation"
    WS_TICKET = "ws-ticket"  # Stage 5: single-use WebSocket ticket (30 s)


@dataclass(frozen=True)
class IssuedToken:
    token: str  # raw value: give it to the user once, never store or log it
    expires_in_seconds: int


# KEYS: 1 token key. Returns the hash fields and deletes the key, atomically.
_CONSUME_SCRIPT = """
local data = redis.call('HGETALL', KEYS[1])
if #data == 0 then return false end
redis.call('DEL', KEYS[1])
return data
"""


def _token_key(purpose: TokenPurpose, token: str) -> str:
    return redis_key("auth", "ott", purpose.value, hash_token(token))


def _subject_key(purpose: TokenPurpose, subject: str) -> str:
    digest = hashlib.sha256(subject.lower().encode()).hexdigest()
    return redis_key("auth", "ott", purpose.value, "subject", digest)


def _unavailable(exc: RedisError) -> ServiceUnavailableError:
    logger.error("One-time token store (Redis) error: %s", type(exc).__name__)
    return ServiceUnavailableError(
        "This service is temporarily unavailable. Please try again shortly.",
        code="token_store_unavailable",
    )


def issue(
    purpose: TokenPurpose, *, subject: str, payload: dict[str, str], ttl_seconds: int
) -> IssuedToken:
    token = generate_token()
    token_key = _token_key(purpose, token)
    subject_key = _subject_key(purpose, subject)
    try:
        client = get_redis()
        previous_key = client.get(subject_key)
        pipe = client.pipeline(transaction=True)
        if previous_key:
            pipe.delete(str(previous_key))
        pipe.hset(token_key, mapping=payload)
        pipe.expire(token_key, ttl_seconds)
        pipe.set(subject_key, token_key, ex=ttl_seconds)
        pipe.execute()
    except RedisError as exc:
        raise _unavailable(exc) from exc
    return IssuedToken(token=token, expires_in_seconds=ttl_seconds)


def peek(purpose: TokenPurpose, token: str) -> tuple[dict[str, str], int] | None:
    """Payload and remaining seconds of a valid token, without using it up."""
    key = _token_key(purpose, token)
    try:
        client = get_redis()
        payload: dict[str, str] = client.hgetall(key)  # type: ignore[assignment]
        ttl = int(client.ttl(key))  # type: ignore[arg-type]
    except RedisError as exc:
        raise _unavailable(exc) from exc
    if not payload or ttl <= 0:
        return None
    return payload, ttl


def consume(purpose: TokenPurpose, token: str) -> dict[str, str] | None:
    """Return the payload and delete the token; None if unknown, used or expired."""
    try:
        data = get_redis().eval(_CONSUME_SCRIPT, 1, _token_key(purpose, token))
    except RedisError as exc:
        raise _unavailable(exc) from exc
    if not data:
        return None
    fields: list[str] = list(data)  # type: ignore[arg-type]
    return dict(zip(fields[::2], fields[1::2], strict=True))
