"""Cryptographic building blocks: password hashing, JWTs and random tokens.

Concepts
--------
* **Password hashing (Argon2id).** A slow, memory-hard, salted one-way function.
  Even with the database, an attacker must spend ~64 MiB of RAM and real CPU time
  per guess. We store only the hash string, which embeds the salt and parameters.
* **JWT (JSON Web Token).** ``header.payload.signature``. The payload is readable
  by anyone (base64), so it never contains secrets. The HMAC-SHA256 signature
  proves the server issued it and nobody changed it.
* **Key separation.** Access and refresh tokens are signed with *different* keys
  derived from SECRET_KEY, so one token type can never be accepted as the other.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

TokenType = Literal["access", "refresh"]
JWT_ALGORITHM = "HS256"

# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------

# argon2-cffi defaults follow RFC 9106: Argon2id, 64 MiB memory, 3 passes, 4 lanes.
_password_hasher = PasswordHasher()

# Verifying against this when an e-mail is unknown makes "no such user" take as
# long as "wrong password", so response timing does not reveal registered e-mails.
_DUMMY_HASH = _password_hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_password_against_dummy(password: str) -> None:
    """Spend the same time as a real verification; always 'fails'."""
    verify_password(password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    """True when the hash uses outdated parameters (upgrade it after a successful login)."""
    return _password_hasher.check_needs_rehash(password_hash)


# ---------------------------------------------------------------------------
# Random tokens (password reset, invitations)
# ---------------------------------------------------------------------------


def generate_token(num_bytes: int = 32) -> str:
    """Cryptographically secure, URL-safe random token (256 bits by default)."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(token: str) -> str:
    """SHA-256 of a high-entropy token. Stored instead of the token itself, so a
    leaked Redis dump cannot be used to reset passwords or accept invitations."""
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------------
# JWTs
# ---------------------------------------------------------------------------


class TokenError(Exception):
    """Token is malformed, has a bad signature, wrong type/audience, or is expired."""


class TokenExpiredError(TokenError):
    """Signature is valid but the token is past its ``exp``."""


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    role: str
    token_version: int
    # Login session (refresh-token family) this access token belongs to. Checked on
    # every request, so logging out revokes the access token immediately as well.
    session_id: str
    jti: str
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class RefreshTokenClaims:
    user_id: uuid.UUID
    family_id: str
    jti: str
    token_version: int
    issued_at: datetime
    expires_at: datetime


def _signing_key(token_type: TokenType) -> bytes:
    secret = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(secret, f"healthgrid-jwt-{token_type}".encode(), hashlib.sha256).digest()


def _now() -> datetime:
    return datetime.now(UTC)


def _encode(token_type: TokenType, claims: dict[str, Any]) -> str:
    settings = get_settings()
    payload = {
        **claims,
        "typ": token_type,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    return jwt.encode(payload, _signing_key(token_type), algorithm=JWT_ALGORITHM)


def _decode(token: str, token_type: TokenType) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            _signing_key(token_type),
            algorithms=[JWT_ALGORITHM],  # never trust the token's own "alg" header
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "jti", "typ", "ver"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Token is invalid.") from exc
    if payload.get("typ") != token_type:
        raise TokenError("Wrong token type.")
    return payload


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    token_version: int,
    session_id: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, AccessTokenClaims]:
    settings = get_settings()
    issued_at = _now()
    expires_at = issued_at + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    claims = AccessTokenClaims(
        user_id=user_id,
        role=role,
        token_version=token_version,
        session_id=session_id,
        jti=uuid.uuid4().hex,
        issued_at=issued_at,
        expires_at=expires_at,
    )
    token = _encode(
        "access",
        {
            "sub": str(user_id),
            "role": role,
            "ver": token_version,
            "sid": session_id,
            "jti": claims.jti,
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        },
    )
    return token, claims


def decode_access_token(token: str) -> AccessTokenClaims:
    payload = _decode(token, "access")
    try:
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            role=str(payload["role"]),
            token_version=int(payload["ver"]),
            session_id=str(payload["sid"]),
            jti=str(payload["jti"]),
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise TokenError("Token claims are invalid.") from exc


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    family_id: str,
    jti: str,
    token_version: int,
    expires_at: datetime,
    issued_at: datetime | None = None,
) -> str:
    issued_at = issued_at or _now()
    return _encode(
        "refresh",
        {
            "sub": str(user_id),
            "fam": family_id,
            "jti": jti,
            "ver": token_version,
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        },
    )


def decode_refresh_token(token: str) -> RefreshTokenClaims:
    payload = _decode(token, "refresh")
    try:
        return RefreshTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            family_id=str(payload["fam"]),
            jti=str(payload["jti"]),
            token_version=int(payload["ver"]),
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise TokenError("Token claims are invalid.") from exc
