"""Authentication and authorization dependencies used by every protected endpoint.

FastAPI's dependency injection runs these before the endpoint body. If one
raises, the endpoint never runs. Typical use::

    @router.get("/patients/me")
    def my_profile(user: Annotated[User, Depends(require_role(UserRole.PATIENT))]): ...

    @router.patch("/hospitals/{hospital_id}")
    def update(hospital_id: UUID, user: Annotated[User, Depends(require_hospital_ownership)]): ...

Checks, in order:
1. ``get_current_user``: a valid, unexpired access token (signature, issuer,
   audience, type), an active login session in Redis, and a user whose
   ``token_version`` and role still match the token.
2. ``require_active_user``: the account is active.
3. ``require_role`` / ``require_permission``: the role may do this kind of action.
4. Ownership (``require_hospital_ownership``): the record belongs to the user.
"""

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.exceptions import PermissionDeniedError, UnauthorizedError
from app.core.permissions import Permission, UserRole, has_permission
from app.core.security import (
    AccessTokenClaims,
    TokenError,
    TokenExpiredError,
    decode_access_token,
)
from app.database.connection import DbSession
from app.database.models import User
from app.modules.auth import sessions

# auto_error=False: we raise our own 401 in the standard error format.
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Access token returned by POST /api/auth/login or /api/auth/refresh.",
)


def get_access_token_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AccessTokenClaims:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication required.", code="not_authenticated")
    try:
        return decode_access_token(credentials.credentials)
    except TokenExpiredError as exc:
        raise UnauthorizedError("Your access token has expired.", code="token_expired") from exc
    except TokenError as exc:
        raise UnauthorizedError("Invalid access token.", code="invalid_token") from exc


def get_current_user(
    claims: Annotated[AccessTokenClaims, Depends(get_access_token_claims)],
    db: DbSession,
) -> User:
    if not sessions.is_session_active(session_id=claims.session_id, user_id=claims.user_id):
        raise UnauthorizedError(
            "Your session has ended. Please sign in again.", code="session_revoked"
        )
    user = db.get(User, claims.user_id)
    if (
        user is None
        or user.deleted_at is not None
        or user.token_version != claims.token_version
        or user.role.value != claims.role
    ):
        raise UnauthorizedError(
            "Your session is no longer valid. Please sign in again.", code="invalid_token"
        )
    return user


def require_active_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_active:
        raise PermissionDeniedError("This account has been deactivated.", code="account_inactive")
    return user


# The type most endpoints use for "the signed-in, active user".
CurrentUser = Annotated[User, Depends(require_active_user)]


def require_role(*roles: UserRole) -> Callable[[User], User]:
    """Dependency factory: allow only the given roles."""
    allowed = frozenset(roles)

    def dependency(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDeniedError(
                "Your account type cannot access this resource.", code="role_not_allowed"
            )
        return user

    return dependency


def require_permission(permission: Permission) -> Callable[[User], User]:
    """Dependency factory: allow roles that hold ``permission`` in the central matrix."""

    def dependency(user: CurrentUser) -> User:
        if not has_permission(user.role, permission):
            raise PermissionDeniedError(
                "You do not have permission to perform this action.", code="permission_denied"
            )
        return user

    return dependency


def require_own_hospital(permission: Permission) -> Callable[[User], User]:
    """Dependency factory for ``/hospitals/me/...`` style endpoints.

    1. Permission: the role must hold ``permission`` (only hospital admins do).
    2. Ownership: the hospital is always ``user.hospital_id`` from the database,
       never a value sent by the client. Child records (departments, specialists,
       resources) are additionally filtered by this hospital id in the services.
    """

    def dependency(user: CurrentUser) -> User:
        if not has_permission(user.role, permission):
            raise PermissionDeniedError(
                "You do not have permission to perform this action.", code="permission_denied"
            )
        if user.role is not UserRole.HOSPITAL_ADMIN or user.hospital_id is None:
            raise PermissionDeniedError(
                "Only the hospital's administrators can manage it.", code="not_hospital_owner"
            )
        return user

    return dependency


def require_hospital_ownership(hospital_id: uuid.UUID, user: CurrentUser) -> User:
    """For routes with a ``{hospital_id}`` path parameter: only that hospital's admin passes.

    The role check matters: ``hospital_id`` is NULL for every other role, and the
    database CHECK constraint guarantees hospital admins always have one.
    """
    if user.role is not UserRole.HOSPITAL_ADMIN or user.hospital_id != hospital_id:
        raise PermissionDeniedError(
            "You can only manage your own hospital.", code="not_hospital_owner"
        )
    return user
