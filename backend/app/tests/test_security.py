"""Unit tests for password hashing, JWTs, the password policy and the permission matrix.

These need no Docker containers.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.permissions import (
    PUBLIC_SELF_REGISTRATION_ROLES,
    ROLE_PERMISSIONS,
    Permission,
    UserRole,
    has_permission,
)
from app.core.security import (
    TokenError,
    TokenExpiredError,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.auth.schemas import validate_password_strength

USER_ID = uuid.uuid4()


# ----- Passwords -----


def test_password_hash_is_argon2id_salted_and_verifiable() -> None:
    first = hash_password("Correct-Horse-42-Battery")
    second = hash_password("Correct-Horse-42-Battery")
    assert first.startswith("$argon2id$")
    assert first != second  # random salt per hash
    assert "Correct-Horse" not in first
    assert verify_password("Correct-Horse-42-Battery", first)
    assert not verify_password("wrong-password-123", first)


def test_verify_password_rejects_malformed_hash() -> None:
    assert not verify_password("anything-123456", "not-a-hash")


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("Short1", "at least 12"),
        ("onlyletterspassword", "number"),
        ("123456789012345", "letter"),
        ("password1234", "too common"),
        ("x1" * 70, "at most 128"),
    ],
)
def test_weak_passwords_are_rejected(password: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        validate_password_strength(password)


def test_strong_password_is_accepted() -> None:
    assert validate_password_strength("SecurePassword123") == "SecurePassword123"


def test_token_hash_is_stable_sha256() -> None:
    assert hash_token("abc") == hash_token("abc")
    assert len(hash_token("abc")) == 64


# ----- JWTs -----


def _access(**overrides: object) -> str:
    params: dict = {
        "user_id": USER_ID,
        "role": "patient",
        "token_version": 3,
        "session_id": "family-1",
    }
    params.update(overrides)
    token, _ = create_access_token(**params)
    return token


def test_access_token_round_trip_contains_identity_role_and_session() -> None:
    token, issued = create_access_token(
        user_id=USER_ID, role="patient", token_version=3, session_id="family-1"
    )
    claims = decode_access_token(token)
    assert claims.user_id == USER_ID
    assert claims.role == "patient"
    assert claims.token_version == 3
    assert claims.session_id == "family-1"
    assert claims.jti == issued.jti and len(claims.jti) == 32


def test_access_token_lifetime_is_15_minutes() -> None:
    claims = decode_access_token(_access())
    assert claims.expires_at - claims.issued_at == timedelta(minutes=15)


def test_expired_access_token_is_rejected() -> None:
    with pytest.raises(TokenExpiredError):
        decode_access_token(_access(expires_delta=timedelta(seconds=-1)))


def test_tampered_token_is_rejected() -> None:
    header, payload, signature = _access().split(".")
    tampered_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(TokenError):
        decode_access_token(f"{header}.{payload}.{tampered_signature}")


def test_refresh_token_cannot_be_used_as_access_token_and_vice_versa() -> None:
    refresh = create_refresh_token(
        user_id=USER_ID,
        family_id="family-1",
        jti=uuid.uuid4().hex,
        token_version=0,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    with pytest.raises(TokenError):
        decode_access_token(refresh)
    with pytest.raises(TokenError):
        decode_refresh_token(_access())


def test_unsigned_alg_none_token_is_rejected() -> None:
    forged = jwt.encode(
        {
            "sub": str(USER_ID),
            "role": "hospital_admin",
            "ver": 0,
            "sid": "x",
            "jti": "x",
            "typ": "access",
            "iat": 0,
            "exp": 9_999_999_999,
        },
        key=None,
        algorithm="none",
    )
    with pytest.raises(TokenError):
        decode_access_token(forged)


def test_token_signed_with_another_secret_is_rejected() -> None:
    settings = get_settings()
    forged = jwt.encode(
        {
            "sub": str(USER_ID),
            "role": "patient",
            "ver": 0,
            "sid": "x",
            "jti": "x",
            "typ": "access",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": 0,
            "exp": 9_999_999_999,
        },
        key="attacker-chosen-secret-that-is-long-enough",
        algorithm="HS256",
    )
    with pytest.raises(TokenError):
        decode_access_token(forged)


# ----- Permission matrix -----


def test_only_patients_can_self_register() -> None:
    assert {UserRole.PATIENT} == PUBLIC_SELF_REGISTRATION_ROLES


def test_every_role_has_self_service_permissions() -> None:
    for role in UserRole:
        assert has_permission(role, Permission.PROFILE_READ_OWN)
        assert has_permission(role, Permission.PASSWORD_CHANGE_OWN)


@pytest.mark.parametrize(
    ("role", "permission"),
    [
        (UserRole.PATIENT, Permission.RESOURCE_MANAGE_OWN),
        (UserRole.PATIENT, Permission.VERIFICATION_HOSPITAL_REVIEW),
        (UserRole.HOSPITAL_ADMIN, Permission.AMBULANCE_LOCATION_UPDATE_OWN),
        (UserRole.AMBULANCE_OPERATOR, Permission.RESOURCE_MANAGE_OWN),
        (UserRole.VERIFICATION_STAFF, Permission.RESOURCE_MANAGE_OWN),
        (UserRole.VERIFICATION_STAFF, Permission.HOSPITAL_MANAGE_OWN),
    ],
)
def test_roles_lack_permissions_outside_their_scope(role: UserRole, permission: Permission) -> None:
    assert not has_permission(role, permission)


def test_every_role_is_in_the_matrix() -> None:
    assert set(ROLE_PERMISSIONS) == set(UserRole)
