"""Auth endpoints: /api/auth/*.

Routers only translate HTTP <-> service calls: read the request, call the
service, set or clear the refresh cookie, and shape the response.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.core.exceptions import UnauthorizedError, build_error_response
from app.core.openapi import errors
from app.core.permissions import permissions_for
from app.core.rate_limit import client_ip
from app.database.connection import DbSession
from app.modules.auth import service
from app.modules.auth.dependencies import CurrentUser, bearer_scheme
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    CurrentUserResponse,
    InvitationDetails,
    InvitationVerifyRequest,
    LoginRequest,
    MessageResponse,
    OperatorRegisterRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    PatientRegisterRequest,
    TokenResponse,
    UserPublic,
)
from app.modules.auth.security import (
    clear_refresh_cookie,
    read_refresh_cookie,
    require_csrf_header,
    set_refresh_cookie,
)
from app.modules.hospitals import service as hospitals_service
from app.modules.hospitals.schemas import HospitalRegisterRequest, HospitalRegistrationResponse

router = APIRouter(prefix="/auth", tags=["auth"])

CsrfProtected = Annotated[None, Depends(require_csrf_header)]


def _token_response(response: Response, result: service.AuthResult) -> TokenResponse:
    set_refresh_cookie(
        response,
        result.refresh_token,
        expires_at_ms=result.refresh.expires_at_ms,
        persistent=result.refresh.remember,
    )
    response.headers["Cache-Control"] = "no-store"  # tokens must never be cached
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=UserPublic.model_validate(result.user),
    )


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Register a patient account",
)
def register_patient(data: PatientRegisterRequest, request: Request, db: DbSession) -> UserPublic:
    """Public sign-up creates **patient** accounts only. The patient profile row is
    created in the same transaction. Sign in afterwards with ``POST /api/auth/login``."""
    user = service.register_patient(db, data, client_ip=client_ip(request))
    return UserPublic.model_validate(user)


@router.post(
    "/invitations/verify",
    response_model=InvitationDetails,
    summary="Check an ambulance-operator invitation",
)
def verify_invitation(data: InvitationVerifyRequest, request: Request) -> InvitationDetails:
    """Shows which e-mail an invitation is for, without using it up."""
    return service.verify_invitation(data.invitation_token, client_ip=client_ip(request))


@router.post(
    "/register/ambulance-operator",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Register an ambulance operator from an invitation",
)
def register_operator(data: OperatorRegisterRequest, request: Request, db: DbSession) -> UserPublic:
    """Controlled onboarding: requires a single-use invitation issued by authorized
    platform staff. E-mail and role come from the invitation."""
    user = service.register_operator(db, data, client_ip=client_ip(request))
    return UserPublic.model_validate(user)


@router.post(
    "/register/hospital",
    response_model=HospitalRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a hospital and its first administrator",
    responses=errors(409, 422, 429),
)
def register_hospital(
    data: HospitalRegisterRequest, request: Request, db: DbSession
) -> HospitalRegistrationResponse:
    """Creates a NEW hospital (status ``pending``, never auto-approved) and its first
    ``hospital_admin`` account in ONE transaction: both are saved or neither is.
    The role and the hospital link are set by the server. A registration number can
    be registered only once (409 ``registration_number_taken``), so nobody can claim
    an existing hospital. The administrator signs in afterwards and can follow the
    verification status in the Hospital Portal."""
    hospital, admin = hospitals_service.register_hospital(db, data, client_ip=client_ip(request))
    return HospitalRegistrationResponse(
        message="Hospital registered. It is pending verification by HealthGrid staff; "
        "sign in to follow its status.",
        hospital=hospitals_service.private_view(db, hospital),
        admin=UserPublic.model_validate(admin),
    )


@router.post("/login", response_model=TokenResponse, summary="Sign in")
def login(
    data: LoginRequest, request: Request, response: Response, db: DbSession, _: CsrfProtected
) -> TokenResponse:
    """Returns a 15-minute access token and sets the 7-day refresh token as an
    HttpOnly cookie (``hg_refresh``, path ``/api/auth``)."""
    result = service.login(db, data, client_ip=client_ip(request))
    return _token_response(response, result)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate the refresh cookie and get a new access token",
    responses={
        401: {"description": "No valid session. The refresh cookie is cleared."},
        409: {"description": "refresh_conflict: a parallel request just rotated the token."},
    },
)
def refresh(
    request: Request, response: Response, db: DbSession, _: CsrfProtected
) -> TokenResponse | JSONResponse:
    try:
        result = service.refresh_session(
            db, read_refresh_cookie(request), client_ip=client_ip(request)
        )
    except UnauthorizedError as exc:
        error_response = build_error_response(exc)
        clear_refresh_cookie(error_response)
        return error_response
    return _token_response(response, result)


@router.post("/logout", response_model=MessageResponse, summary="Sign out")
def logout(
    request: Request,
    response: Response,
    _: CsrfProtected,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> MessageResponse:
    """Revokes this login session (all refresh tokens of its family, and its access
    tokens) and clears the cookie. The session is found from the refresh cookie and, if
    present, the bearer access token. Safe to call when already signed out."""
    access_token = (
        credentials.credentials
        if credentials is not None and credentials.scheme.lower() == "bearer"
        else None
    )
    service.logout(read_refresh_cookie(request), access_token)
    clear_refresh_cookie(response)
    return MessageResponse(message="You have been signed out.")


@router.get("/me", response_model=CurrentUserResponse, summary="Current user")
def me(user: CurrentUser) -> CurrentUserResponse:
    return CurrentUserResponse(
        **UserPublic.model_validate(user).model_dump(),
        permissions=sorted(permission.value for permission in permissions_for(user.role)),
    )


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change password (signs out every session)",
)
def change_password(
    data: ChangePasswordRequest, response: Response, user: CurrentUser, db: DbSession
) -> MessageResponse:
    service.change_password(db, user, data)
    clear_refresh_cookie(response)
    return MessageResponse(message="Password changed. Please sign in again.")


@router.post(
    "/password-reset/request",
    response_model=PasswordResetRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset",
)
def request_password_reset(
    data: PasswordResetRequest, request: Request, db: DbSession
) -> PasswordResetRequestResponse:
    """Same response whether or not the e-mail exists. No e-mail service is
    integrated yet: in development the link is returned in ``dev_reset_url``."""
    return service.request_password_reset(db, data, client_ip=client_ip(request))


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    summary="Set a new password with a reset token",
)
def confirm_password_reset(
    data: PasswordResetConfirmRequest, request: Request, db: DbSession
) -> MessageResponse:
    service.confirm_password_reset(db, data, client_ip=client_ip(request))
    return MessageResponse(message="Your password has been reset. Please sign in.")
