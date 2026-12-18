"""WebSocket authentication (single-use tickets) and subscription authorisation.

Browsers cannot send an Authorization header on a WebSocket, and access tokens
must not appear in URLs (proxies and server logs record URLs). So the client
first calls ``POST /api/realtime/ticket`` with its normal Bearer token and gets a
random ticket that is valid for 30 seconds, usable once, bound to that login
session and stored only as a SHA-256 hash in Redis (same mechanism as password
reset tokens). It is NOT a second authentication system: the ticket only proves
"a valid session asked for this connection a moment ago".
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.permissions import UserRole
from app.database.connection import SessionLocal
from app.database.models import (
    AmbulanceAssignment,
    AmbulanceOperator,
    EmergencyRequest,
    EmergencyRequestStatus,
    Hospital,
    HospitalVerificationStatus,
    Patient,
    User,
)
from app.modules.auth import one_time_tokens, sessions
from app.modules.auth.one_time_tokens import TokenPurpose
from app.realtime import channels


@dataclass(frozen=True)
class Identity:
    user_id: uuid.UUID
    role: UserRole
    hospital_id: uuid.UUID | None
    session_id: str
    token_version: int


def issue_ticket(user: User, session_id: str) -> tuple[str, int]:
    ttl = get_settings().ws_ticket_ttl_seconds
    issued = one_time_tokens.issue(
        TokenPurpose.WS_TICKET,
        # A unique subject per ticket: two tabs asking at once must not cancel each other.
        subject=f"{user.id}:{uuid.uuid4()}",
        payload={
            "user_id": str(user.id),
            "session_id": session_id,
            "token_version": str(user.token_version),
        },
        ttl_seconds=ttl,
    )
    return issued.token, ttl


def _valid_user(identity: Identity) -> bool:
    """The account is still active, unchanged and the login session not revoked."""
    try:
        if not sessions.is_session_active(session_id=identity.session_id, user_id=identity.user_id):
            return False
    except ServiceUnavailableError:
        return False
    with SessionLocal() as db:
        user = db.get(User, identity.user_id)
        return bool(
            user is not None
            and user.deleted_at is None
            and user.is_active
            and user.token_version == identity.token_version
            and user.role is identity.role
        )


def authenticate_ticket(ticket: str | None) -> Identity | None:
    """Consume the ticket (single use) and return who connects, or None."""
    if not ticket or len(ticket) > 200:
        return None
    try:
        payload = one_time_tokens.consume(TokenPurpose.WS_TICKET, ticket)
    except ServiceUnavailableError:
        return None
    if payload is None:
        return None
    with SessionLocal() as db:
        user = db.get(User, uuid.UUID(payload["user_id"]))
        if user is None:
            return None
        identity = Identity(
            user_id=user.id,
            role=user.role,
            hospital_id=user.hospital_id,
            session_id=payload["session_id"],
            token_version=int(payload["token_version"]),
        )
    return identity if _valid_user(identity) else None


def still_valid(identity: Identity) -> bool:
    return _valid_user(identity)


def default_channels(identity: Identity) -> list[str]:
    """Joined automatically on connect: the user's own channel plus the role's."""
    joined = [channels.user(identity.user_id)]
    if identity.role is UserRole.HOSPITAL_ADMIN and identity.hospital_id is not None:
        joined.append(channels.hospital(identity.hospital_id))
    if identity.role is UserRole.VERIFICATION_STAFF:
        joined.append(channels.VERIFICATION)
    return joined


def can_subscribe(identity: Identity, channel: str) -> bool:
    """Every subscription is checked here, against the database. Default: deny."""
    parsed = channels.parse(channel)
    if parsed is None:
        return False
    kind, target = parsed
    if kind == "user":
        return target == identity.user_id
    if kind == "hospital":
        return identity.role is UserRole.HOSPITAL_ADMIN and target == identity.hospital_id
    if kind == "verification":
        return identity.role is UserRole.VERIFICATION_STAFF
    if kind == "public:resources":
        return True  # public resource availability only
    with SessionLocal() as db:
        if kind == "public:hospital":
            return (
                db.scalar(
                    select(Hospital.id).where(
                        Hospital.id == target,
                        Hospital.verification_status == HospitalVerificationStatus.APPROVED,
                        Hospital.is_active,
                    )
                )
                is not None
            )
        if kind == "assignment":
            assignment = db.get(AmbulanceAssignment, target)
            if assignment is None:
                return False
            if identity.role is UserRole.HOSPITAL_ADMIN:
                # Dispatching hospital, or the destination after an approved change.
                return identity.hospital_id is not None and identity.hospital_id in (
                    assignment.hospital_id,
                    assignment.destination_hospital_id,
                )
            if identity.role is UserRole.AMBULANCE_OPERATOR:
                operator_user = db.scalar(
                    select(AmbulanceOperator.user_id).where(
                        AmbulanceOperator.id == assignment.operator_id
                    )
                )
                return operator_user == identity.user_id
            if identity.role is UserRole.PATIENT:
                owner = db.scalar(
                    select(Patient.user_id)
                    .join(EmergencyRequest, EmergencyRequest.patient_id == Patient.id)
                    .where(EmergencyRequest.id == assignment.emergency_request_id)
                )
                return owner == identity.user_id
            return False
        if kind == "request":
            request = db.get(EmergencyRequest, target)
            if request is None:
                return False
            if identity.role is UserRole.PATIENT:
                owner = db.scalar(select(Patient.user_id).where(Patient.id == request.patient_id))
                return owner == identity.user_id
            if identity.role is UserRole.HOSPITAL_ADMIN:
                return (
                    request.hospital_id is not None
                    and request.hospital_id == identity.hospital_id
                    and request.status is not EmergencyRequestStatus.SUBMITTED
                )
    return False
