"""Refresh-token sessions in Redis: rotation, token families and reuse detection.

Vocabulary
----------
* **Family (= login session).** Created at login. Every refresh token issued
  from that login belongs to the same family. Its id is the ``fam`` claim of
  refresh tokens and the ``sid`` claim of access tokens.
* **Rotation.** Each refresh token works exactly once. Using it returns a new
  refresh token and marks the old one ``rotated``.
* **Reuse detection.** If a ``rotated`` token is presented again, someone may
  have stolen it. The whole family is revoked, which signs out both the thief
  and the real user (who simply signs in again).

Redis layout (``hg`` is the configurable key prefix)
----------------------------------------------------
``hg:auth:family:{family_id}``   HASH user_id, status (active|revoked), current_jti,
                                      remember, created_at_ms, absolute_expires_at_ms
                                 expires at absolute_expires_at
``hg:auth:refresh:{jti}``        HASH user_id, family_id, status (active|rotated),
                                      issued_at_ms, expires_at_ms, rotated_at_ms
                                 expires when the token itself expires
``hg:auth:user-families:{user}`` SET  family ids of one user ("sign out everywhere")

Only token *identifiers* (jti) are stored, never the tokens themselves.
Rotation runs inside one Lua script, which Redis executes atomically: when two
requests race with the same token, exactly one wins (single-node Redis).
"""

import logging
import time
import uuid
from dataclasses import dataclass
from enum import StrEnum

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key

logger = logging.getLogger("healthgrid.auth")


class RotationOutcome(StrEnum):
    OK = "ok"
    CONFLICT = "conflict"  # token was rotated a moment ago by a parallel request
    REUSE = "reuse"  # rotated token presented again later: family revoked
    REVOKED = "revoked"  # family already revoked (logout, password change, reuse)
    INVALID = "invalid"  # unknown/expired session or mismatching identifiers


@dataclass(frozen=True)
class IssuedRefreshToken:
    family_id: str
    jti: str
    expires_at_ms: int
    remember: bool


@dataclass(frozen=True)
class RotationResult:
    outcome: RotationOutcome
    token: IssuedRefreshToken | None = None


def _family_key(family_id: str) -> str:
    return redis_key("auth", "family", family_id)


def _token_key(jti: str) -> str:
    return redis_key("auth", "refresh", jti)


def _user_families_key(user_id: uuid.UUID) -> str:
    return redis_key("auth", "user-families", str(user_id))


def _now_ms() -> int:
    return int(time.time() * 1000)


def _redis() -> Redis:
    return get_redis()


# KEYS: 1 family, 2 presented token, 3 new token
# ARGV: 1 user_id, 2 family_id, 3 presented jti, 4 new jti, 5 now_ms,
#       6 refresh lifetime ms, 7 reuse grace ms
_ROTATE_SCRIPT = """
local fam = redis.call('HMGET', KEYS[1], 'user_id', 'status', 'current_jti',
                       'absolute_expires_at_ms', 'remember')
if not fam[1] or fam[1] ~= ARGV[1] then return {'invalid'} end
if fam[2] ~= 'active' then return {'revoked'} end

local tok = redis.call('HMGET', KEYS[2], 'user_id', 'family_id', 'status', 'rotated_at_ms')
if not tok[1] or tok[1] ~= ARGV[1] or tok[2] ~= ARGV[2] then return {'invalid'} end

local now = tonumber(ARGV[5])
if tok[3] == 'active' and fam[3] == ARGV[3] then
  local expires = math.min(now + tonumber(ARGV[6]), tonumber(fam[4]))
  if expires <= now then return {'invalid'} end
  redis.call('HSET', KEYS[2], 'status', 'rotated', 'rotated_at_ms', ARGV[5])
  redis.call('HSET', KEYS[3], 'user_id', ARGV[1], 'family_id', ARGV[2], 'status', 'active',
             'issued_at_ms', ARGV[5], 'expires_at_ms', tostring(expires))
  redis.call('PEXPIREAT', KEYS[3], expires)
  redis.call('HSET', KEYS[1], 'current_jti', ARGV[4], 'last_rotated_at_ms', ARGV[5])
  return {'ok', tostring(expires), fam[5]}
end

if tok[3] == 'rotated' and (now - tonumber(tok[4] or '0')) < tonumber(ARGV[7]) then
  return {'conflict'}
end

redis.call('HSET', KEYS[1], 'status', 'revoked', 'revoked_reason', 'reuse_detected',
           'revoked_at_ms', ARGV[5])
return {'reuse'}
"""

# Mark a family revoked, but never create the key if it has already expired
# (HSET on a missing key would create a key without any expiry).
# KEYS: 1 family. ARGV: 1 reason, 2 now_ms
_REVOKE_SCRIPT = """
if redis.call('EXISTS', KEYS[1]) == 0 then return 0 end
if redis.call('HGET', KEYS[1], 'status') == 'revoked' then return 0 end
redis.call('HSET', KEYS[1], 'status', 'revoked', 'revoked_reason', ARGV[1],
           'revoked_at_ms', ARGV[2])
return 1
"""


def _unavailable(exc: RedisError) -> ServiceUnavailableError:
    logger.error("Session store (Redis) error: %s", type(exc).__name__)
    return ServiceUnavailableError(
        "The session service is temporarily unavailable. Please try again shortly.",
        code="session_store_unavailable",
    )


def start_session(user_id: uuid.UUID, *, remember: bool) -> IssuedRefreshToken:
    """Create a new family (login session) and its first refresh-token record."""
    settings = get_settings()
    now = _now_ms()
    if remember:
        max_age_ms = settings.refresh_session_max_age_days * 86_400_000
    else:
        max_age_ms = settings.refresh_session_short_max_age_hours * 3_600_000
    absolute_expires_at = now + max_age_ms
    token_expires_at = min(
        now + settings.refresh_token_expire_days * 86_400_000, absolute_expires_at
    )

    family_id = uuid.uuid4().hex
    jti = uuid.uuid4().hex
    family_key = _family_key(family_id)
    token_key = _token_key(jti)
    families_key = _user_families_key(user_id)
    try:
        pipe = _redis().pipeline(transaction=True)  # MULTI/EXEC: all or nothing
        pipe.hset(
            family_key,
            mapping={
                "user_id": str(user_id),
                "status": "active",
                "current_jti": jti,
                "remember": "1" if remember else "0",
                "created_at_ms": str(now),
                "absolute_expires_at_ms": str(absolute_expires_at),
            },
        )
        pipe.pexpireat(family_key, absolute_expires_at)
        pipe.hset(
            token_key,
            mapping={
                "user_id": str(user_id),
                "family_id": family_id,
                "status": "active",
                "issued_at_ms": str(now),
                "expires_at_ms": str(token_expires_at),
            },
        )
        pipe.pexpireat(token_key, token_expires_at)
        pipe.sadd(families_key, family_id)
        pipe.pexpire(families_key, settings.refresh_session_max_age_days * 86_400_000)
        pipe.execute()
    except RedisError as exc:
        raise _unavailable(exc) from exc
    return IssuedRefreshToken(
        family_id=family_id, jti=jti, expires_at_ms=token_expires_at, remember=remember
    )


def rotate(*, user_id: uuid.UUID, family_id: str, presented_jti: str) -> RotationResult:
    """Atomically exchange the presented refresh token for a new one."""
    settings = get_settings()
    new_jti = uuid.uuid4().hex
    try:
        result = _redis().eval(
            _ROTATE_SCRIPT,
            3,
            _family_key(family_id),
            _token_key(presented_jti),
            _token_key(new_jti),
            str(user_id),
            family_id,
            presented_jti,
            new_jti,
            str(_now_ms()),
            str(settings.refresh_token_expire_days * 86_400_000),
            str(settings.refresh_reuse_grace_seconds * 1000),
        )
    except RedisError as exc:
        raise _unavailable(exc) from exc

    outcome = RotationOutcome(result[0])  # type: ignore[index]
    if outcome is not RotationOutcome.OK:
        return RotationResult(outcome=outcome)
    expires_at_ms, remember = int(result[1]), result[2] == "1"  # type: ignore[index]
    return RotationResult(
        outcome=outcome,
        token=IssuedRefreshToken(
            family_id=family_id, jti=new_jti, expires_at_ms=expires_at_ms, remember=remember
        ),
    )


def is_session_active(*, session_id: str, user_id: uuid.UUID) -> bool:
    """True if the login session (family) exists, is active and belongs to the user."""
    try:
        owner, status = _redis().hmget(_family_key(session_id), ["user_id", "status"])
    except RedisError as exc:
        raise _unavailable(exc) from exc
    return owner == str(user_id) and status == "active"


def revoke_family(family_id: str, *, user_id: uuid.UUID | None = None, reason: str) -> bool:
    try:
        client = _redis()
        revoked = bool(
            client.eval(_REVOKE_SCRIPT, 1, _family_key(family_id), reason, str(_now_ms()))
        )
        if user_id is not None:
            client.srem(_user_families_key(user_id), family_id)
    except RedisError as exc:
        raise _unavailable(exc) from exc
    return revoked


def revoke_all_for_user(user_id: uuid.UUID, *, reason: str) -> int:
    """Revoke every login session of a user (password change/reset, deactivation)."""
    families_key = _user_families_key(user_id)
    try:
        client = _redis()
        family_ids: set[str] = client.smembers(families_key)  # type: ignore[assignment]
        revoked = 0
        now = str(_now_ms())
        for family_id in family_ids:
            revoked += int(client.eval(_REVOKE_SCRIPT, 1, _family_key(family_id), reason, now))
        client.delete(families_key)
    except RedisError as exc:
        raise _unavailable(exc) from exc
    return revoked
