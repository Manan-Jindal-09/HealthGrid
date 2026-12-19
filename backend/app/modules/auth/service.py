"""Authentication business logic. Routers stay thin and call these functions.

Error messages are deliberately generic where detail would help an attacker:
an unknown e-mail and a wrong password both produce "Incorrect email or
password.", and take the same time (see ``verify_password_against_dummy``).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    PermissionDeniedError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.permissions import UserRole
from app.core.security import (
    TokenError,
    TokenExpiredError,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    password_needs_rehash,
    verify_password,
    verify_password_against_dummy,
)
from app.database.models import AmbulanceOperator, Patient, User
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction, AuditOutcome
from app.modules.auth import one_time_tokens, sessions
from app.modules.auth.one_time_tokens import IssuedToken, TokenPurpose
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    InvitationDetails,
    LoginRequest,
    OperatorRegisterRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    PatientRegisterRequest,
)
from app.modules.auth.sessions import IssuedRefreshToken, RotationOutcome

logger = logging.getLogger("healthgrid.auth")

# (attempts, window in seconds). Counted per client IP and/or per account.
LOGIN_LIMIT_PER_IP = (30, 300)
LOGIN_LIMIT_PER_EMAIL = (10, 900)
REGISTER_LIMIT_PER_IP = (10, 3600)
REFRESH_LIMIT_PER_IP = (60, 60)
RESET_REQUEST_LIMIT_PER_IP = (10, 3600)
RESET_REQUEST_LIMIT_PER_EMAIL = (3, 3600)
RESET_CONFIRM_LIMIT_PER_IP = (20, 3600)
CHANGE_PASSWORD_LIMIT_PER_USER = (5, 900)
INVITATION_CHECK_LIMIT_PER_IP = (30, 3600)


@dataclass(frozen=True)
class AuthResult:
    """Everything the router needs to answer a successful login or refresh."""

    user: User
    access_token: str
    expires_in: int
    refresh_token: str
    refresh: IssuedRefreshToken


def _limit(scope: str, identifier: str, rule: tuple[int, int]) -> None:
    rate_limit.hit(scope, identifier, limit=rule[0], window_seconds=rule[1])


def _now() -> datetime:
    return datetime.now(UTC)


def _email_taken(db: Session, email: str) -> bool:
    # Includes soft-deleted accounts: the UNIQUE constraint covers every row.
    return db.scalar(select(User.id).where(User.email == email)) is not None


def _commit_new_user(db: Session, user: User) -> User:
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:  # a parallel request registered the same e-mail
        db.rollback()
        raise _email_conflict() from exc
    db.refresh(user)
    return user


def _email_conflict() -> ConflictError:
    return ConflictError(
        "An account with this email already exists.", code="email_already_registered"
    )


def _issue_tokens(user: User, refresh: IssuedRefreshToken) -> AuthResult:
    settings = get_settings()
    access_token, _ = create_access_token(
        user_id=user.id,
        role=user.role.value,
        token_version=user.token_version,
        session_id=refresh.family_id,
    )
    refresh_token = create_refresh_token(
        user_id=user.id,
        family_id=refresh.family_id,
        jti=refresh.jti,
        token_version=user.token_version,
        expires_at=datetime.fromtimestamp(refresh.expires_at_ms / 1000, UTC),
    )
    return AuthResult(
        user=user,
        access_token=access_token,
        expires_in=settings.access_token_expire_minutes * 60,
        refresh_token=refresh_token,
        refresh=refresh,
    )


def _revoke_all_sessions_best_effort(user_id: uuid.UUID, reason: str) -> None:
    """Called after the user's token_version was bumped in the database. That bump
    already invalidates every token, so a Redis failure here is not fatal."""
    try:
        sessions.revoke_all_for_user(user_id, reason=reason)
    except ServiceUnavailableError:
        logger.warning("Could not revoke sessions in Redis (token_version already bumped)")


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register_patient(db: Session, data: PatientRegisterRequest, *, client_ip: str) -> User:
    """Create a patient account and its (empty) patient profile in one transaction."""
    _limit("register:ip", client_ip, REGISTER_LIMIT_PER_IP)
    if _email_taken(db, data.email):
        raise _email_conflict()
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=UserRole.PATIENT,
        terms_accepted_at=_now(),
    )
    user.patient = Patient()  # same transaction: both rows are saved, or neither
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _email_conflict() from exc
    audit.record(
        db,
        AuditAction.PATIENT_REGISTERED,
        actor=user,
        resource_type="user",
        resource_id=user.id,
        description="Patient account registered.",
        with_client=True,
    )
    user = _commit_new_user(db, user)
    logger.info("Patient registered user_id=%s", user.id)
    return user


def create_operator_invitation(
    db: Session, *, email: str, invited_by: str, hospital_id: uuid.UUID | None = None
) -> IssuedToken:
    """Controlled onboarding: authorized platform staff invite an ambulance operator.

    Called from the management CLI. ``hospital_id`` (Stage 7) attaches the new operator
    to that hospital's ambulance fleet when the account is created.
    """
    email = email.strip().lower()
    if _email_taken(db, email):
        raise _email_conflict()
    settings = get_settings()
    return one_time_tokens.issue(
        TokenPurpose.OPERATOR_INVITATION,
        subject=email,
        payload={
            "email": email,
            "role": UserRole.AMBULANCE_OPERATOR.value,
            "invited_by": invited_by,
            "created_at": _now().isoformat(),
            # Redis hashes hold strings only: an empty value means "no fleet yet".
            "hospital_id": str(hospital_id) if hospital_id else "",
        },
        ttl_seconds=settings.invitation_expire_hours * 3600,
    )


def _invalid_invitation() -> AppError:
    return AppError(
        "This invitation is invalid, has expired or was already used.", code="invalid_invitation"
    )


def verify_invitation(token: str, *, client_ip: str) -> InvitationDetails:
    _limit("invitation-check:ip", client_ip, INVITATION_CHECK_LIMIT_PER_IP)
    found = one_time_tokens.peek(TokenPurpose.OPERATOR_INVITATION, token)
    if found is None:
        raise _invalid_invitation()
    payload, ttl = found
    return InvitationDetails(
        email=payload["email"], role=UserRole(payload["role"]), expires_in_seconds=ttl
    )


def register_operator(db: Session, data: OperatorRegisterRequest, *, client_ip: str) -> User:
    """Create an ambulance-operator account from a valid, single-use invitation.

    The e-mail and role come from the invitation, never from the request body,
    so nobody can pick a privileged role or another person's e-mail.
    """
    _limit("register:ip", client_ip, REGISTER_LIMIT_PER_IP)
    payload = one_time_tokens.consume(TokenPurpose.OPERATOR_INVITATION, data.invitation_token)
    if payload is None or payload.get("role") != UserRole.AMBULANCE_OPERATOR.value:
        raise _invalid_invitation()
    if _email_taken(db, payload["email"]):
        raise _email_conflict()
    user = User(
        email=payload["email"],
        phone=data.phone or None,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=UserRole.AMBULANCE_OPERATOR,
        terms_accepted_at=_now(),
    )
    # Stage 7: the operator profile (fleet from the invitation, off duty) is created in
    # the same transaction as the account.
    hospital_id = payload.get("hospital_id")
    db.add(user)
    try:
        db.flush()  # the user row first: the profile references it
    except IntegrityError as exc:
        db.rollback()
        raise _email_conflict() from exc
    db.add(
        AmbulanceOperator(
            user_id=user.id, hospital_id=uuid.UUID(hospital_id) if hospital_id else None
        )
    )
    audit.record(
        db,
        AuditAction.OPERATOR_REGISTERED,
        actor=user,
        resource_type="user",
        resource_id=user.id,
        hospital_ids=(uuid.UUID(hospital_id),) if hospital_id else (),
        description="Ambulance operator account created from an invitation.",
        with_client=True,
    )
    user = _commit_new_user(db, user)
    logger.info("Ambulance operator registered from invitation user_id=%s", user.id)
    return user


def create_verification_staff(db: Session, *, email: str, full_name: str, password: str) -> User:
    """Verification staff have no public sign-up; platform staff create them via the CLI."""
    email = email.strip().lower()
    if _email_taken(db, email):
        raise _email_conflict()
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        role=UserRole.VERIFICATION_STAFF,
        is_email_verified=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise _email_conflict() from exc
    audit.record(
        db,
        AuditAction.VERIFICATION_STAFF_CREATED,
        resource_type="user",
        resource_id=user.id,
        description="Verification staff account created with the management CLI.",
    )
    return _commit_new_user(db, user)


# ---------------------------------------------------------------------------
# Login, refresh, logout
# ---------------------------------------------------------------------------


def _invalid_credentials() -> UnauthorizedError:
    return UnauthorizedError("Incorrect email or password.", code="invalid_credentials")


def _audit_failed_login(email: str, user: User | None, cause: str) -> None:
    """Own transaction: the failed attempt is recorded although the request fails. The
    e-mail address is stored only as a short one-way fingerprint."""
    audit.record_separately(
        AuditAction.LOGIN_FAILED,
        resource_type="user",
        resource_id=user.id if user else None,
        actor_user_id=user.id if user else None,
        actor_role=user.role if user else None,
        outcome=AuditOutcome.FAILURE,
        description="Sign-in failed.",
        metadata={"cause": cause, "account_fingerprint": audit.account_fingerprint(email)},
    )


def login(db: Session, data: LoginRequest, *, client_ip: str) -> AuthResult:
    _limit("login:ip", client_ip, LOGIN_LIMIT_PER_IP)
    _limit("login:email", data.email, LOGIN_LIMIT_PER_EMAIL)

    user = db.scalar(select(User).where(User.email == data.email, User.deleted_at.is_(None)))
    if user is None:
        verify_password_against_dummy(data.password)  # same timing as a wrong password
        _audit_failed_login(data.email, None, "unknown_account")
        raise _invalid_credentials()
    if not verify_password(data.password, user.password_hash):
        _audit_failed_login(data.email, user, "wrong_password")
        raise _invalid_credentials()
    # Revealed only after the correct password was given.
    if not user.is_active:
        _audit_failed_login(data.email, user, "account_inactive")
        raise PermissionDeniedError(
            "This account has been deactivated. Contact HealthGrid support.",
            code="account_inactive",
        )
    if password_needs_rehash(user.password_hash):  # hashing parameters were upgraded
        user.password_hash = hash_password(data.password)

    refresh = sessions.start_session(user.id, remember=data.remember_me)
    user.last_login_at = _now()
    audit.record(
        db,
        AuditAction.LOGIN_SUCCEEDED,
        actor=user,
        resource_type="user",
        resource_id=user.id,
        hospital_ids=(user.hospital_id,),
        description="Signed in.",
        metadata={"remember_me": data.remember_me},
        with_client=True,
    )
    db.commit()
    logger.info("Login succeeded user_id=%s role=%s", user.id, user.role.value)
    return _issue_tokens(user, refresh)


def refresh_session(db: Session, refresh_token: str | None, *, client_ip: str) -> AuthResult:
    """Rotate the refresh token from the cookie and issue a new access token.

    Raises ``UnauthorizedError`` (the router then clears the cookie) or, for a
    harmless race between two tabs, ``ConflictError`` with code "refresh_conflict"
    (the cookie is kept and the client retries).
    """
    _limit("refresh:ip", client_ip, REFRESH_LIMIT_PER_IP)
    if not refresh_token:
        raise UnauthorizedError("You are not signed in.", code="refresh_token_missing")
    try:
        claims = decode_refresh_token(refresh_token)
    except TokenExpiredError as exc:
        raise UnauthorizedError(
            "Your session has expired. Please sign in again.", code="refresh_token_expired"
        ) from exc
    except TokenError as exc:
        raise UnauthorizedError(
            "Your session is invalid. Please sign in again.", code="refresh_token_invalid"
        ) from exc

    user = db.get(User, claims.user_id)
    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        or user.token_version != claims.token_version
    ):
        sessions.revoke_family(claims.family_id, user_id=claims.user_id, reason="account_changed")
        raise UnauthorizedError(
            "Your session is no longer valid. Please sign in again.", code="session_invalid"
        )

    result = sessions.rotate(user_id=user.id, family_id=claims.family_id, presented_jti=claims.jti)
    match result.outcome:
        case RotationOutcome.OK:
            assert result.token is not None
            return _issue_tokens(user, result.token)
        case RotationOutcome.CONFLICT:
            raise ConflictError(
                "This session was just refreshed by another request. Retry the request.",
                code="refresh_conflict",
            )
        case RotationOutcome.REUSE:
            logger.warning("Refresh-token reuse detected; session revoked user_id=%s", user.id)
            audit.record_separately(
                AuditAction.REFRESH_TOKEN_REUSED,
                resource_type="session",
                actor_user_id=user.id,
                actor_role=user.role,
                outcome=AuditOutcome.FAILURE,
                description="A refresh token was used twice; the session was signed out.",
            )
            raise UnauthorizedError(
                "For your security this session was signed out. Please sign in again.",
                code="refresh_token_reused",
            )
        case RotationOutcome.REVOKED:
            raise UnauthorizedError(
                "Your session has ended. Please sign in again.", code="session_revoked"
            )
        case _:
            raise UnauthorizedError(
                "Your session is invalid. Please sign in again.", code="refresh_token_invalid"
            )


def logout(refresh_token: str | None, access_token: str | None = None) -> None:
    """Revoke the login session (the whole token family) being signed out.

    The session is identified by the refresh cookie and, when the request also carries a
    valid access token, by that token's ``sid`` (which is the same family id). Using both
    means signing out still ends the session when the browser did not send the cookie
    (a ``Secure`` cookie over plain HTTP, a blocked third-party cookie, a cleared cookie
    jar). Idempotent: missing, expired or invalid tokens simply mean "already signed out".
    """
    targets: dict[str, uuid.UUID] = {}
    if refresh_token:
        try:
            refresh_claims = decode_refresh_token(refresh_token)
            targets[refresh_claims.family_id] = refresh_claims.user_id
        except TokenError:
            pass
    if access_token:
        try:
            access_claims = decode_access_token(access_token)
            targets.setdefault(access_claims.session_id, access_claims.user_id)
        except TokenError:
            pass
    for family_id, user_id in targets.items():
        sessions.revoke_family(family_id, user_id=user_id, reason="logout")
        logger.info("Logout user_id=%s", user_id)
        audit.record_separately(
            AuditAction.LOGOUT,
            resource_type="session",
            actor_user_id=user_id,
            description="Signed out.",
        )


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------


def change_password(db: Session, user: User, data: ChangePasswordRequest) -> None:
    """Change the password, then sign the user out everywhere (re-login required)."""
    _limit("change-password:user", str(user.id), CHANGE_PASSWORD_LIMIT_PER_USER)
    if not verify_password(data.current_password, user.password_hash):
        # 400, not 401: the access token is fine, only the typed password is wrong.
        raise AppError("The current password is incorrect.", code="invalid_current_password")
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1  # invalidates every access and refresh token immediately
    audit.record(
        db,
        AuditAction.PASSWORD_CHANGED,
        actor=user,
        resource_type="user",
        resource_id=user.id,
        description="Password changed; all sessions were signed out.",
        with_client=True,
    )
    db.commit()
    _revoke_all_sessions_best_effort(user.id, reason="password_changed")
    logger.info("Password changed user_id=%s", user.id)


def _reset_delivery_mode() -> str:
    settings = get_settings()
    if settings.password_reset_dev_expose_token and settings.is_dev_like:
        return "development_response"
    return "not_configured"


def request_password_reset(
    db: Session, data: PasswordResetRequest, *, client_ip: str
) -> PasswordResetRequestResponse:
    """Issue a single-use reset token (15 minutes by default).

    The response is identical whether or not the e-mail exists. No e-mail service
    is integrated yet, so the token is delivered only in development, inside the
    response and clearly labelled; elsewhere it is not delivered at all.
    """
    _limit("password-reset:ip", client_ip, RESET_REQUEST_LIMIT_PER_IP)
    _limit("password-reset:email", data.email, RESET_REQUEST_LIMIT_PER_EMAIL)
    settings = get_settings()
    delivery = _reset_delivery_mode()
    response = PasswordResetRequestResponse(
        message="If an account exists for this email, password reset instructions "
        "have been issued.",
        delivery=delivery,  # type: ignore[arg-type]
    )

    user = db.scalar(
        select(User).where(
            User.email == data.email, User.deleted_at.is_(None), User.is_active.is_(True)
        )
    )
    if user is None:
        return response

    issued = one_time_tokens.issue(
        TokenPurpose.PASSWORD_RESET,
        subject=str(user.id),
        payload={"user_id": str(user.id), "token_version": str(user.token_version)},
        ttl_seconds=settings.password_reset_token_expire_minutes * 60,
    )
    if delivery == "development_response":
        response.dev_reset_token = issued.token
        response.dev_reset_url = f"{settings.frontend_url}/reset-password#token={issued.token}"
        logger.info("Password reset token returned in development response user_id=%s", user.id)
    else:
        logger.warning(
            "Password reset requested but no email service is configured; "
            "the token was not delivered user_id=%s",
            user.id,
        )
    return response


def confirm_password_reset(
    db: Session, data: PasswordResetConfirmRequest, *, client_ip: str
) -> None:
    _limit("password-reset-confirm:ip", client_ip, RESET_CONFIRM_LIMIT_PER_IP)
    invalid = AppError(
        "This password reset link is invalid or has expired. Request a new one.",
        code="invalid_reset_token",
    )
    payload = one_time_tokens.consume(TokenPurpose.PASSWORD_RESET, data.token)  # single use
    if payload is None:
        raise invalid
    user = db.get(User, uuid.UUID(payload["user_id"]))
    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        # The password changed after this link was issued: the link is stale.
        or str(user.token_version) != payload["token_version"]
    ):
        raise invalid
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1
    audit.record(
        db,
        AuditAction.PASSWORD_RESET_COMPLETED,
        actor=user,
        resource_type="user",
        resource_id=user.id,
        description="Password reset completed; all sessions were signed out.",
        with_client=True,
    )
    db.commit()
    _revoke_all_sessions_best_effort(user.id, reason="password_reset")
    logger.info("Password reset completed user_id=%s", user.id)


# ---------------------------------------------------------------------------
# Account status (management CLI)
# ---------------------------------------------------------------------------


def set_user_active(db: Session, *, email: str, active: bool) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise AppError("No account with this email.", code="user_not_found")
    user.is_active = active
    audit.record(
        db,
        AuditAction.ACCOUNT_ACTIVATED if active else AuditAction.ACCOUNT_DEACTIVATED,
        resource_type="user",
        resource_id=user.id,
        hospital_ids=(user.hospital_id,),
        description=("Account activated" if active else "Account deactivated")
        + " with the management CLI.",
    )
    if not active:
        user.token_version += 1  # sign the user out everywhere, immediately
    db.commit()
    if not active:
        _revoke_all_sessions_best_effort(user.id, reason="deactivated")
    return user
