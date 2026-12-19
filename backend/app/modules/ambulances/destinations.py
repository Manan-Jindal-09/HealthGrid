"""Destination changes for active ambulance trips (Stage 9).

    action    who                                              status
    request   patient, operator, dispatching or current      -> pending
              destination hospital
    approve   proposed hospital (receiving consent)            pending -> approved
    reject    proposed hospital, or the dispatching hospital   pending -> rejected
              (fleet owner) unless it asked itself
    cancel    the requester                                    pending -> cancelled
    (close)   system, when the trip closes                     pending -> superseded

Rules:
- A request never changes the destination. Only an approval does, and only while the
  trip is between dispatch and arrival (``DESTINATION_CHANGE_STATUSES``).
- One pending request per trip (partial unique index; 409 otherwise).
- Every write locks the assignment row first, then the request row (``FOR UPDATE``), so
  two reviewers can never both succeed. An approval also checks that the destination is
  still the one the request started from; otherwise the request is ``superseded``.
- Approval updates ``destination_hospital_id`` / ``destination_location``, appends an
  assignment history row, writes audit rows, commits, then publishes events and asks
  for a new route. The route is computed on demand from the stored destination: when
  OSRM is unavailable the change still stands and the route reports ``available: false``
  (straight-line distances, no ETA). Nothing is invented.
- The proposed hospital sees only what it needs to decide: ambulance, request number,
  non-diagnostic request type, patient-reported priority, required equipment and a
  straight-line distance. Never the patient's identity, coordinates or medical text.
- The emergency request stays with the hospital that accepted it; its consent snapshot
  is not shared with a new destination.
- Reason texts are shown to the trip's participants and the proposed hospital. They are
  never logged, published or copied into audit metadata.
"""

import contextlib
import logging
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.core.geo import geography_point, point
from app.core.permissions import UserRole
from app.core.search import LIKE_ESCAPE, contains
from app.database.models import (
    Ambulance,
    AmbulanceAssignment,
    AmbulanceAssignmentHistory,
    AmbulanceOperator,
    DestinationChangeRequest,
    DestinationChangeStatus,
    EmergencyRequest,
    Hospital,
    HospitalVerificationStatus,
    Patient,
    User,
)
from app.modules.ambulances import tracking
from app.modules.ambulances.assignments import (
    DESTINATION_CHANGE_STATUSES,
    HOSPITAL,
    OPERATOR,
    ROLE_LABELS,
    _find,
)
from app.modules.ambulances.fleet import now
from app.modules.ambulances.schemas import (
    DestinationChangeCreate,
    DestinationChangeOut,
    DestinationOption,
    DestinationTripBrief,
    HospitalBrief,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.hospitals.service import ensure_hospital_writable, get_own_hospital
from app.realtime import events
from app.realtime.schemas import EventType

logger = logging.getLogger("healthgrid.ambulances")

DCR = DestinationChangeRequest
P = DestinationChangeStatus
GPS_FOR_DISTANCE_SECONDS = 900  # older positions are not used for the distance shown
MAX_OPTIONS = 25

_EVENTS = {
    P.PENDING: EventType.DESTINATION_CHANGE_REQUESTED,
    P.APPROVED: EventType.DESTINATION_CHANGE_APPROVED,
    P.REJECTED: EventType.DESTINATION_CHANGE_REJECTED,
    P.CANCELLED: EventType.DESTINATION_CHANGE_CANCELLED,
    P.SUPERSEDED: EventType.DESTINATION_CHANGE_SUPERSEDED,
}
_AUDIT = {
    P.PENDING: AuditAction.DESTINATION_CHANGE_REQUESTED,
    P.APPROVED: AuditAction.DESTINATION_CHANGE_APPROVED,
    P.REJECTED: AuditAction.DESTINATION_CHANGE_REJECTED,
    P.CANCELLED: AuditAction.DESTINATION_CHANGE_CANCELLED,
    P.SUPERSEDED: AuditAction.DESTINATION_CHANGE_SUPERSEDED,
}


def _not_found() -> NotFoundError:
    return NotFoundError(
        "Destination change request not found.", code="destination_change_not_found"
    )


def _not_pending(change: DestinationChangeRequest) -> ConflictError:
    return ConflictError(
        f"This destination change is already '{change.status.value}'.",
        code="destination_change_not_pending",
        details={"current_status": change.status.value},
    )


def _receivable_hospital(db: Session, hospital_id: uuid.UUID) -> Hospital | None:
    return db.scalar(
        select(Hospital).where(
            Hospital.id == hospital_id,
            Hospital.verification_status == HospitalVerificationStatus.APPROVED,
            Hospital.is_active.is_(True),
        )
    )


def _brief(hospital: Hospital) -> HospitalBrief:
    return HospitalBrief(
        id=hospital.id, name=hospital.name, address_line=hospital.address_line, city=hospital.city
    )


def _origin(db: Session, assignment: AmbulanceAssignment) -> tuple[Any, str]:
    """Where distances are measured from: a recent ambulance fix, else the pickup.

    Returns a ``geography`` SQL expression built from the coordinate properties. A loaded
    WKB element would be bound as ``geometry`` and give planar degrees, not metres.
    """
    ambulance = db.get(Ambulance, assignment.ambulance_id)
    if (
        ambulance is not None
        and ambulance.latitude is not None
        and ambulance.longitude is not None
        and ambulance.last_location_update is not None
        and (now() - ambulance.last_location_update).total_seconds() <= GPS_FOR_DISTANCE_SECONDS
    ):
        return geography_point(ambulance.latitude, ambulance.longitude), "ambulance"
    return geography_point(assignment.pickup_latitude, assignment.pickup_longitude), "pickup"


def _participant_user_ids(db: Session, assignment: AmbulanceAssignment) -> list[uuid.UUID | None]:
    patient_user_id = db.scalar(
        select(Patient.user_id)
        .join(EmergencyRequest, EmergencyRequest.patient_id == Patient.id)
        .where(EmergencyRequest.id == assignment.emergency_request_id)
    )
    operator_user_id = db.scalar(
        select(AmbulanceOperator.user_id).where(AmbulanceOperator.id == assignment.operator_id)
    )
    return [patient_user_id, operator_user_id]


def _scope_hospitals(assignment: AmbulanceAssignment, change: DestinationChangeRequest) -> tuple:
    return (assignment.hospital_id, change.current_hospital_id, change.proposed_hospital_id)


# ---------------------------------------------------------------------------
# Permissions on one request
# ---------------------------------------------------------------------------


def _can_approve(change: DestinationChangeRequest, user: User) -> bool:
    return (
        change.status is P.PENDING
        and user.role is HOSPITAL
        and user.hospital_id == change.proposed_hospital_id
    )


def _can_reject(
    change: DestinationChangeRequest, assignment: AmbulanceAssignment, user: User
) -> bool:
    if change.status is not P.PENDING or user.role is not HOSPITAL:
        return False
    if user.hospital_id == change.proposed_hospital_id:
        return True
    # The fleet owner may veto a change someone else asked for.
    return user.hospital_id == assignment.hospital_id and change.requested_by != user.id


def _can_cancel(change: DestinationChangeRequest, user: User) -> bool:
    return change.status is P.PENDING and change.requested_by == user.id


def _label(user_id: uuid.UUID | None, role: UserRole | None, viewer: User) -> str | None:
    if user_id is None:
        return None if role is None else ROLE_LABELS.get(role, "Staff")
    if user_id == viewer.id:
        return "You"
    return ROLE_LABELS.get(role, "Staff") if role else "Staff"


def _out(
    db: Session,
    change: DestinationChangeRequest,
    assignment: AmbulanceAssignment,
    viewer: User,
    *,
    with_trip: bool = False,
) -> DestinationChangeOut:
    current = db.get(Hospital, change.current_hospital_id)
    proposed = db.get(Hospital, change.proposed_hospital_id)
    assert current is not None and proposed is not None
    trip = None
    if with_trip:
        request = db.get(EmergencyRequest, assignment.emergency_request_id)
        ambulance = db.get(Ambulance, assignment.ambulance_id)
        assert request is not None and ambulance is not None
        origin, source = _origin(db, assignment)
        metres = db.scalar(
            select(func.ST_Distance(Hospital.location, origin)).where(Hospital.id == proposed.id)
        )
        trip = DestinationTripBrief(
            ambulance_number=ambulance.ambulance_number,
            ambulance_type=ambulance.ambulance_type,
            assignment_status=assignment.status,
            request_number=request.request_number,
            request_type=request.request_type.value,
            priority=request.priority.value,
            required_capabilities=list(assignment.required_capabilities),
            straight_line_km_to_proposed=round(metres / 1000, 2) if metres is not None else None,
            distance_from=source if metres is not None else None,  # type: ignore[arg-type]
        )
    reviewer = None
    if change.status in (P.APPROVED, P.REJECTED):
        reviewer = _label(change.reviewed_by, change.reviewer_role, viewer)
    elif change.status is P.SUPERSEDED:
        reviewer = "HealthGrid (automatic)"
    return DestinationChangeOut(
        id=change.id,
        assignment_id=change.assignment_id,
        status=change.status,
        current_hospital=_brief(current),
        proposed_hospital=_brief(proposed),
        requester_role=change.requester_role,
        requester_label=_label(change.requested_by, change.requester_role, viewer) or "Staff",
        reason=change.reason,
        reviewer_label=reviewer,
        review_reason=change.review_reason,
        requested_at=change.requested_at,
        reviewed_at=change.reviewed_at,
        version=change.version,
        can_cancel=_can_cancel(change, viewer),
        can_approve=_can_approve(change, viewer),
        can_reject=_can_reject(change, assignment, viewer),
        trip=trip,
    )


def _publish(
    db: Session, change: DestinationChangeRequest, assignment: AmbulanceAssignment
) -> None:
    """After commit only."""
    names = dict(
        db.execute(
            select(Hospital.id, Hospital.name).where(
                Hospital.id.in_([change.current_hospital_id, change.proposed_hospital_id])
            )
        ).all()
    )
    events.destination_change_changed(
        _EVENTS[change.status],
        change_id=change.id,
        assignment_id=assignment.id,
        status=change.status.value,
        current_hospital=(change.current_hospital_id, names.get(change.current_hospital_id, "")),
        proposed_hospital=(change.proposed_hospital_id, names.get(change.proposed_hospital_id, "")),
        dispatching_hospital_id=assignment.hospital_id,
        version=change.version,
        user_ids=_participant_user_ids(db, assignment),
    )


def _audit(
    db: Session,
    change: DestinationChangeRequest,
    assignment: AmbulanceAssignment,
    actor: User | None,
    description: str,
) -> None:
    audit.record(
        db,
        _AUDIT[change.status],
        actor=actor,
        resource_type="destination_change_request",
        resource_id=change.id,
        hospital_ids=_scope_hospitals(assignment, change),
        description=description,
        metadata={
            "assignment_id": assignment.id,
            "current_hospital_id": change.current_hospital_id,
            "proposed_hospital_id": change.proposed_hospital_id,
            "status": change.status.value,
            "requester_role": change.requester_role.value,
        },
    )


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------


def _ensure_requester(user: User, db: Session) -> None:
    if user.role not in (UserRole.PATIENT, OPERATOR, HOSPITAL):
        raise PermissionDeniedError(
            "Your role cannot request a destination change.", code="action_not_permitted"
        )
    if user.role is HOSPITAL:
        ensure_hospital_writable(get_own_hospital(db, user))


def _change_for(
    db: Session, user: User, change_id: uuid.UUID, *, for_update: bool = False
) -> tuple[DestinationChangeRequest, AmbulanceAssignment]:
    """The request and its assignment, for trip participants and the proposed hospital.
    With ``for_update`` the assignment is locked first, then the request."""
    change = db.get(DCR, change_id)
    if change is None:
        raise _not_found()
    proposed_reviewer = user.role is HOSPITAL and user.hospital_id == change.proposed_hospital_id
    if proposed_reviewer:
        statement = select(AmbulanceAssignment).where(
            AmbulanceAssignment.id == change.assignment_id
        )
        if for_update:
            statement = statement.with_for_update()
        assignment = db.scalar(statement)
        assert assignment is not None
    else:
        try:
            assignment = _find(db, user, change.assignment_id, for_update=for_update)
        except NotFoundError:
            raise _not_found() from None
    if for_update:
        locked = db.scalar(select(DCR).where(DCR.id == change.id).with_for_update())
        assert locked is not None
        db.refresh(locked)
        change = locked
    return change, assignment


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def destination_options(
    db: Session, user: User, assignment_id: uuid.UUID, *, query: str | None
) -> list[DestinationOption]:
    """Approved, active hospitals other than the current destination, nearest first
    (straight line from a recent ambulance position, else the pickup)."""
    assignment = _find(db, user, assignment_id)
    origin, _ = _origin(db, assignment)
    metres = func.ST_Distance(Hospital.location, origin)
    statement = (
        select(Hospital, metres)
        .where(
            Hospital.verification_status == HospitalVerificationStatus.APPROVED,
            Hospital.is_active.is_(True),
            Hospital.id != assignment.destination_hospital_id,
        )
        .order_by(metres, Hospital.name, Hospital.id)
        .limit(MAX_OPTIONS)
    )
    text = (query or "").strip()
    if text:
        like = contains(text)
        statement = statement.where(
            or_(
                Hospital.name.ilike(like, escape=LIKE_ESCAPE),
                Hospital.city.ilike(like, escape=LIKE_ESCAPE),
            )
        )
    return [
        DestinationOption(
            hospital_id=hospital.id,
            name=hospital.name,
            city=hospital.city,
            hospital_type=hospital.hospital_type.value,
            emergency_services_available=hospital.emergency_services_available,
            straight_line_km=round(distance / 1000, 2) if distance is not None else None,
            is_simulated=hospital.is_simulated,
        )
        for hospital, distance in db.execute(statement).all()
    ]


def list_for_assignment(
    db: Session, user: User, assignment_id: uuid.UUID
) -> list[DestinationChangeOut]:
    assignment = _find(db, user, assignment_id)
    changes = db.scalars(
        select(DCR)
        .where(DCR.assignment_id == assignment.id)
        .order_by(DCR.requested_at.desc(), DCR.id)
    ).all()
    return [_out(db, change, assignment, user) for change in changes]


def get_change(db: Session, user: User, change_id: uuid.UUID) -> DestinationChangeOut:
    change, assignment = _change_for(db, user, change_id)
    return _out(db, change, assignment, user, with_trip=True)


def list_for_hospital(db: Session, user: User, *, pending_only: bool) -> list[DestinationChangeOut]:
    """Requests this hospital may review or is concerned by: proposed to it, or about a
    trip it dispatched or is the destination of."""
    hospital_id = user.hospital_id
    statement = (
        select(DCR, AmbulanceAssignment)
        .join(AmbulanceAssignment, AmbulanceAssignment.id == DCR.assignment_id)
        .where(
            or_(
                DCR.proposed_hospital_id == hospital_id,
                DCR.current_hospital_id == hospital_id,
                AmbulanceAssignment.hospital_id == hospital_id,
            )
        )
        .order_by((DCR.status == P.PENDING).desc(), DCR.requested_at.desc())
        .limit(100)
    )
    if pending_only:
        statement = statement.where(DCR.status == P.PENDING)
    return [
        _out(db, change, assignment, user, with_trip=True)
        for change, assignment in db.execute(statement).all()
    ]


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def request_change(
    db: Session, user: User, assignment_id: uuid.UUID, data: DestinationChangeCreate
) -> DestinationChangeOut:
    _ensure_requester(user, db)
    assignment = _find(db, user, assignment_id, for_update=True)
    if assignment.status not in DESTINATION_CHANGE_STATUSES:
        raise ConflictError(
            "The destination can only be changed while the trip is on its way.",
            code="destination_change_not_possible",
            details={"current_status": assignment.status.value},
        )
    if data.proposed_hospital_id == assignment.destination_hospital_id:
        raise ConflictError(
            "This hospital is already the destination.", code="destination_unchanged"
        )
    proposed = _receivable_hospital(db, data.proposed_hospital_id)
    if proposed is None:
        raise NotFoundError(
            "Hospital not found or not accepting patients through HealthGrid.",
            code="hospital_not_found",
        )
    pending = db.scalar(
        select(DCR.id).where(DCR.assignment_id == assignment.id, DCR.status == P.PENDING)
    )
    if pending is not None:
        raise ConflictError(
            "A destination change for this trip is already waiting for review.",
            code="destination_change_pending",
        )
    change = DCR(
        assignment_id=assignment.id,
        emergency_request_id=assignment.emergency_request_id,
        current_hospital_id=assignment.destination_hospital_id,
        proposed_hospital_id=proposed.id,
        requested_by=user.id,
        requester_role=user.role,
        reason=data.reason.strip(),
        requested_at=now(),
    )
    db.add(change)
    try:
        db.flush()
    except IntegrityError:  # a parallel request won the partial unique index
        db.rollback()
        raise ConflictError(
            "A destination change for this trip is already waiting for review.",
            code="destination_change_pending",
        ) from None
    _audit(db, change, assignment, user, f"Destination change to {proposed.name} requested.")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "A destination change for this trip is already waiting for review.",
            code="destination_change_pending",
        ) from None
    _publish(db, change, assignment)
    logger.info(
        "Destination change requested id=%s assignment_id=%s role=%s",
        change.id,
        assignment.id,
        user.role.value,
    )
    return _out(db, change, assignment, user)


def _supersede(
    db: Session, change: DestinationChangeRequest, assignment: AmbulanceAssignment, why: str
) -> None:
    change.status = P.SUPERSEDED
    change.review_reason = why
    change.reviewed_at = now()
    change.version += 1
    _audit(db, change, assignment, None, "Destination change request closed: " + why)
    db.commit()
    _publish(db, change, assignment)


def approve(
    db: Session, user: User, change_id: uuid.UUID, note: str | None
) -> DestinationChangeOut:
    if user.role is not HOSPITAL:
        raise PermissionDeniedError(
            "Only the proposed hospital can approve a destination change.",
            code="action_not_permitted",
        )
    ensure_hospital_writable(get_own_hospital(db, user))
    change, assignment = _change_for(db, user, change_id, for_update=True)
    if user.hospital_id != change.proposed_hospital_id:
        raise PermissionDeniedError(
            "Only the proposed hospital can approve a destination change.",
            code="action_not_permitted",
        )
    if change.status is not P.PENDING:
        raise _not_pending(change)
    if assignment.status not in DESTINATION_CHANGE_STATUSES:
        _supersede(db, change, assignment, "The trip is no longer on its way.")
        raise ConflictError(
            "The trip is no longer on its way, so its destination cannot change.",
            code="destination_change_not_possible",
            details={"current_status": assignment.status.value},
        )
    if assignment.destination_hospital_id != change.current_hospital_id:
        _supersede(db, change, assignment, "The destination changed in the meantime.")
        raise ConflictError(
            "The destination changed in the meantime.", code="destination_change_superseded"
        )
    proposed = _receivable_hospital(db, change.proposed_hospital_id)
    if proposed is None:
        raise ConflictError(
            "Your hospital is not currently accepting patients through HealthGrid.",
            code="hospital_not_available",
        )
    previous_hospital = db.get(Hospital, change.current_hospital_id)
    assert previous_hospital is not None
    reviewed = now()
    change.status = P.APPROVED
    change.reviewed_by = user.id
    change.reviewer_role = user.role
    change.review_reason = (note or "").strip() or None
    change.reviewed_at = reviewed
    change.version += 1

    assignment.destination_hospital_id = proposed.id
    assignment.destination_location = point(proposed.latitude, proposed.longitude)
    assignment.destination_changed_at = reviewed
    assignment.version += 1
    db.add(
        AmbulanceAssignmentHistory(
            assignment_id=assignment.id,
            previous_status=assignment.status,
            new_status=assignment.status,
            changed_by=user.id,
            actor_role=user.role,
            reason=f"Destination changed from {previous_hospital.name} to {proposed.name}.",
        )
    )
    _audit(db, change, assignment, user, f"Destination change to {proposed.name} approved.")
    audit.record(
        db,
        AuditAction.AMBULANCE_DESTINATION_UPDATED,
        actor=user,
        resource_type="ambulance_assignment",
        resource_id=assignment.id,
        hospital_ids=_scope_hospitals(assignment, change),
        description=f"Destination changed from {previous_hospital.name} to {proposed.name}.",
        metadata={
            "previous_hospital_id": previous_hospital.id,
            "destination_hospital_id": proposed.id,
            "destination_change_id": change.id,
        },
    )
    db.commit()

    users = _participant_user_ids(db, assignment)
    _publish(db, change, assignment)
    events.ambulance_destination_updated(
        assignment_id=assignment.id,
        destination_hospital=(proposed.id, proposed.name),
        previous_hospital_id=previous_hospital.id,
        dispatching_hospital_id=assignment.hospital_id,
        version=assignment.version,
        user_ids=users,
    )
    # Route recalculation is best effort: the approved destination stands either way.
    route_available: bool | None = None
    with contextlib.suppress(Exception):
        route = tracking.route_for(db, user, assignment.id)
        route_available = route.available
        events.ambulance_route_updated(
            assignment.id, available=route.available, provider=route.provider
        )
    logger.info(
        "Destination change approved id=%s assignment_id=%s route_available=%s",
        change.id,
        assignment.id,
        route_available,
    )
    out = _out(db, change, assignment, user, with_trip=True)
    out.route_available = route_available
    return out


def reject(
    db: Session, user: User, change_id: uuid.UUID, reason: str | None
) -> DestinationChangeOut:
    if user.role is not HOSPITAL:
        raise PermissionDeniedError(
            "Your role cannot reject a destination change.", code="action_not_permitted"
        )
    ensure_hospital_writable(get_own_hospital(db, user))
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ConflictError("Please give a reason.", code="reason_required")
    change, assignment = _change_for(db, user, change_id, for_update=True)
    if change.status is not P.PENDING:
        raise _not_pending(change)
    if not _can_reject(change, assignment, user):
        raise PermissionDeniedError(
            "Your hospital cannot reject this destination change.", code="action_not_permitted"
        )
    change.status = P.REJECTED
    change.reviewed_by = user.id
    change.reviewer_role = user.role
    change.review_reason = reason
    change.reviewed_at = now()
    change.version += 1
    _audit(db, change, assignment, user, "Destination change rejected.")
    db.commit()
    _publish(db, change, assignment)
    logger.info("Destination change rejected id=%s", change.id)
    return _out(db, change, assignment, user, with_trip=True)


def cancel(db: Session, user: User, change_id: uuid.UUID) -> DestinationChangeOut:
    change, assignment = _change_for(db, user, change_id, for_update=True)
    if change.status is not P.PENDING:
        raise _not_pending(change)
    if change.requested_by != user.id:
        raise PermissionDeniedError(
            "Only the person who asked for this change can withdraw it.",
            code="action_not_permitted",
        )
    change.status = P.CANCELLED
    change.reviewed_at = None
    change.version += 1
    _audit(db, change, assignment, user, "Destination change request withdrawn.")
    db.commit()
    _publish(db, change, assignment)
    logger.info("Destination change cancelled id=%s", change.id)
    return _out(db, change, assignment, user)


__all__ = [
    "approve",
    "cancel",
    "destination_options",
    "get_change",
    "list_for_assignment",
    "list_for_hospital",
    "reject",
    "request_change",
]
