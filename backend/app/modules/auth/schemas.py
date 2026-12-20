"""Request and response models for the auth module.

Pydantic validates every request body before our code runs. Invalid input
never reaches the service layer and comes back as a 422 ``validation_error``.
"""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.config import get_settings
from app.core.fields import Email, FullName, Phone
from app.core.permissions import UserRole

PASSWORD_MAX_LENGTH = 128

# Passwords that satisfy the length/letter/digit rules but are still trivially guessed.
_COMMON_PASSWORDS = frozenset(
    {
        "password1234",
        "password12345",
        "password123456",
        "passw0rd1234",
        "qwerty123456",
        "qwertyuiop12",
        "qwertyuiop123",
        "123456789abc",
        "abc123456789",
        "letmein12345",
        "welcome12345",
        "iloveyou1234",
        "admin1234567",
        "healthgrid123",
        "healthgrid1234",
        "hospital1234",
        "changeme1234",
    }
)


def validate_password_strength(password: str) -> str:
    """Password policy (mirrored in the frontend registration form).

    Length is what makes passwords strong (NIST SP 800-63B), so we require at
    least 12 characters, plus a letter and a digit, and reject well-known passwords.
    """
    min_length = get_settings().password_min_length
    if len(password) < min_length:
        raise ValueError(f"Password must be at least {min_length} characters long.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"Password must be at most {PASSWORD_MAX_LENGTH} characters long.")
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("Password must contain at least one letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one number.")
    if password.lower() in _COMMON_PASSWORDS:
        raise ValueError("This password is too common. Choose a less predictable one.")
    return password


StrongPassword = Annotated[str, AfterValidator(validate_password_strength)]
# Passwords typed at login are only length-checked: the policy may change over time.
LoginPassword = Annotated[str, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]
OneTimeToken = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=20, max_length=200)
]


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class UserPublic(BaseModel):
    """The only user representation the API returns. No password hash, no token data."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    role: UserRole
    hospital_id: uuid.UUID | None
    is_active: bool
    is_email_verified: bool
    last_login_at: datetime | None
    created_at: datetime


class CurrentUserResponse(UserPublic):
    """``GET /api/auth/me``: the signed-in identity plus what its role may do.

    The permission list helps the frontend decide what to show. The backend
    still checks every request itself.
    """

    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access-token lifetime in seconds.")
    user: UserPublic


class MessageResponse(BaseModel):
    message: str


class PasswordResetRequestResponse(BaseModel):
    message: str
    delivery: Literal["email", "development_response", "not_configured"]
    # Present ONLY in development/test, because no e-mail service exists yet.
    dev_reset_token: str | None = None
    dev_reset_url: str | None = None


class InvitationDetails(BaseModel):
    email: str
    role: UserRole
    expires_in_seconds: int


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class PatientRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: FullName
    email: Email
    password: StrongPassword
    role: str = Field(
        default=UserRole.PATIENT.value,
        description='Must be "patient". Other roles are created through controlled workflows.',
    )
    accept_terms: bool = Field(description="Must be true: the user accepts the terms of use.")

    @field_validator("role")
    @classmethod
    def _only_patient_self_registration(cls, role: str) -> str:
        if role != UserRole.PATIENT.value:
            raise ValueError(
                "Only patient accounts can be created through public registration. "
                "Hospital administrators, ambulance operators and verification staff "
                "are onboarded through controlled workflows."
            )
        return role

    @field_validator("accept_terms")
    @classmethod
    def _terms_must_be_accepted(cls, accepted: bool) -> bool:
        if not accepted:
            raise ValueError("You must accept the terms of use to create an account.")
        return accepted


class OperatorRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitation_token: OneTimeToken
    full_name: FullName
    phone: Phone | None = None
    password: StrongPassword
    accept_terms: bool

    @field_validator("accept_terms")
    @classmethod
    def _terms_must_be_accepted(cls, accepted: bool) -> bool:
        if not accepted:
            raise ValueError("You must accept the terms of use to create an account.")
        return accepted


class InvitationVerifyRequest(BaseModel):
    invitation_token: OneTimeToken


class LoginRequest(BaseModel):
    email: Email
    password: LoginPassword
    remember_me: bool = Field(
        default=False,
        description="Keep the session for up to 30 days (otherwise it ends when the "
        "browser closes, and after 12 hours at most).",
    )


class ChangePasswordRequest(BaseModel):
    current_password: LoginPassword
    new_password: StrongPassword
    new_password_confirm: str

    @model_validator(mode="after")
    def _check_new_password(self) -> "ChangePasswordRequest":
        if self.new_password != self.new_password_confirm:
            raise ValueError("The new password and its confirmation do not match.")
        if self.new_password == self.current_password:
            raise ValueError("The new password must differ from the current password.")
        return self


class PasswordResetRequest(BaseModel):
    email: Email


class PasswordResetConfirmRequest(BaseModel):
    token: OneTimeToken
    new_password: StrongPassword
    new_password_confirm: str

    @model_validator(mode="after")
    def _passwords_match(self) -> "PasswordResetConfirmRequest":
        if self.new_password != self.new_password_confirm:
            raise ValueError("The new password and its confirmation do not match.")
        return self
