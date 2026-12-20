"""Ambulance dispatch and the assignment state machine.

    action           who                 from -> to
    (dispatch)       hospital admin      - -> pending_operator_acceptance
    accept           operator            pending_operator_acceptance -> accepted
    reject           operator (reason)   pending_operator_acceptance -> rejected
    start            operator            accepted -> en_route_to_pickup
    arrive_pickup    operator            en_route_to_pickup -> arrived_at_pickup
    onboard          operator            arrived_at_pickup -> patient_onboard
    depart           operator            patient_onboard -> en_route_to_hospital
    arrive_hospital  operator, hospital  en_route_to_hospital -> arrived_at_hospital
    complete         operator, hospital  arrived_at_hospital -> completed
    cancel           hospital (reason)   pending .. arrived_at_pickup -> cancelled
    (expire)         system              pending (timeout) -> cancelled

Rules:
- Dispatch is always an explicit decision of the hospital that ACCEPTED the request,
  using its own fleet. Nothing is dispatched automatically; patients only ask.
- Every action locks the assignment, ambulance and operator rows (``FOR UPDATE``),
  writes an append-only history row in the same transaction and publishes an event
  after commit. Partial unique indexes guarantee one active assignment per ambulance,
  per operator and per request even under concurrent dispatches.
- Ambulance and operator statuses follow the assignment; when it closes both return to
  "available" (the unique indexes prove they are on no other trip).
- Unanswered assignments expire lazily (``AMBULANCE_ACCEPT_MINUTES``) when read or acted on.
- Ownership: operators see their own assignments, hospitals their own dispatches and
  trips coming to them after an approved destination change, patients assignments for
  their own requests. Anything else answers 404.
- Destination (Stage 9): ``hospital_id`` is the dispatching hospital (owns the ambulance
  and every action); ``destination_hospital_id`` is where the trip goes. A receiving
  hospital that did not dispatch may only confirm arrival and completion
  (``RECEIVING_ACTIONS``). Destination changes live in ``destinations.py``; when a trip
  closes, a pending change request is marked ``superseded`` in the same transaction.
- Every state change also writes an audit row (``app/modules/audit``) in the same
  transaction.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.core.geo import point
from app.core.permissions import UserRole
from app.database.models import (
    ACTIVE_ASSIGNMENT_STATUSES,
    CLOSED_ASSIGNMENT_STATUSES,
    TRACKING_STATUSES,
    Ambulance,
    AmbulanceAssignment,
    AmbulanceAssignmentHistory,
    AmbulanceCapability,
    AmbulanceOperator,
    AmbulanceStatus,
    AmbulanceType,
    AssignmentStatus,
    DestinationChangeRequest,
    DestinationChangeStatus,
    EmergencyRequest,
    EmergencyRequestStatus,
    Hospital,
    OperatorStatus,
    Patient,
    User,
)
from app.modules.ambulances.fleet import (
    ambulance_brief,
    last_location,
    now,
    operator_profile,
)
from app.modules.ambulances.schemas import (
    AssignmentAction,
    AssignmentDetail,
    AssignmentHistoryEntry,
    AssignmentSummary,
    CrewContact,
    DispatchRequest,
    EligibleAmbulance,
    EligibleAmbulances,
    GeoPoint,
    HospitalBrief,
    LastLocation,
    OperatorRef,
    PatientAmbulanceStatus,
    PatientContactForCrew,
    PickupInfo,
    RequestRef,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.hospitals.service import ensure_hospital_writable, get_own_hospital
from app.modules.patients.service import get_patient
from app.realtime import events

logger = logging.getLogger("healthgrid.ambulances")

S = AssignmentStatus
AA = AmbulanceAssignment
OPERATOR = UserRole.AMBULANCE_OPERATOR
HOSPITAL = UserRole.HOSPITAL_ADMIN

TRANSITIONS: dict[str, tuple[frozenset[S], S, frozenset[UserRole]]] = {
    "accept": (frozenset({S.PENDING_OPERATOR_ACCEPTANCE}), S.ACCEPTED, frozenset({OPERATOR})),
    "reject": (frozenset({S.PENDING_OPERATOR_ACCEPTANCE}), S.REJECTED, frozenset({OPERATOR})),
    "start": (frozenset({S.ACCEPTED}), S.EN_ROUTE_TO_PICKUP, frozenset({OPERATOR})),
    "arrive_pickup": (
        frozenset({S.EN_ROUTE_TO_PICKUP}),
        S.ARRIVED_AT_PICKUP,
        frozenset({OPERATOR}),
    ),
    "onboard": (frozenset({S.ARRIVED_AT_PICKUP}), S.PATIENT_ONBOARD, frozenset({OPERATOR})),
    "depart": (frozenset({S.PATIENT_ONBOARD}), S.EN_ROUTE_TO_HOSPITAL, frozenset({OPERATOR})),
    "arrive_hospital": (
        frozenset({S.EN_ROUTE_TO_HOSPITAL}),
        S.ARRIVED_AT_HOSPITAL,
        frozenset({OPERATOR, HOSPITAL}),
    ),
    "complete": (
        frozenset({S.ARRIVED_AT_HOSPITAL}),
        S.COMPLETED,
        frozenset({OPERATOR, HOSPITAL}),
    ),
    "cancel": (
        frozenset(
            {S.PENDING_OPERATOR_ACCEPTANCE, S.ACCEPTED, S.EN_ROUTE_TO_PICKUP, S.ARRIVED_AT_PICKUP}
        ),
        S.CANCELLED,
        frozenset({HOSPITAL}),
    ),
}
REASON_REQUIRED = frozenset({"reject", "cancel"})
# What a receiving hospital that did not dispatch the ambulance may do (Stage 9).
RECEIVING_ACTIONS = frozenset({"arrive_hospital", "complete"})
# A destination change is possible from dispatch until arrival at the hospital.
DESTINATION_CHANGE_STATUSES = frozenset(ACTIVE_ASSIGNMENT_STATUSES - {S.ARRIVED_AT_HOSPITAL})
# Once the patient is on board a trip can only finish at the hospital.
ONBOARD_STATUSES = frozenset({S.PATIENT_ONBOARD, S.EN_ROUTE_TO_HOSPITAL, S.ARRIVED_AT_HOSPITAL})

AMBULANCE_STATUS: dict[S, AmbulanceStatus] = {
    S.PENDING_OPERATOR_ACCEPTANCE: AmbulanceStatus.ASSIGNED,
    S.ACCEPTED: AmbulanceStatus.ASSIGNED,
    S.EN_ROUTE_TO_PICKUP: AmbulanceStatus.EN_ROUTE_TO_PICKUP,
    S.ARRIVED_AT_PICKUP: AmbulanceStatus.AT_PICKUP,
    S.PATIENT_ONBOARD: AmbulanceStatus.TRANSPORTING,
    S.EN_ROUTE_TO_HOSPITAL: AmbulanceStatus.TRANSPORTING,
    S.ARRIVED_AT_HOSPITAL: AmbulanceStatus.AT_HOSPITAL,
}
TIMESTAMP_FIELD: dict[S, str] = {
    S.ACCEPTED: "accepted_at",
    S.REJECTED: "rejected_at",
    S.EN_ROUTE_TO_PICKUP: "departed_at",
    S.ARRIVED_AT_PICKUP: "arrived_at_pickup_at",
    S.PATIENT_ONBOARD: "pickup_confirmed_at",
    S.ARRIVED_AT_HOSPITAL: "arrived_at",
    S.COMPLETED: "completed_at",
    S.CANCELLED: "cancelled_at",
}
DISPATCH_GPS_MAX_AGE_SECONDS = 900  # older GPS is not used for dispatch distances
ROLE_LABELS = {
    UserRole.PATIENT: "Patient",
    UserRole.HOSPITAL_ADMIN: "Hospital",
    UserRole.AMBULANCE_OPERATOR: "Ambulance crew",
    UserRole.VERIFICATION_STAFF: "HealthGrid staff",
}


def _not_found() -> NotFoundError:
    return NotFoundError("Ambulance assignment not found.", code="assignment_not_found")


# ---------------------------------------------------------------------------
# State machine core
# ---------------------------------------------------------------------------


def _lock_parts(
    db: Session, assignment: AmbulanceAssignment
) -> tuple[Ambulance, AmbulanceOperator]:
    ambulance = db.scalar(
        select(Ambulance).where(Ambulance.id == assignment.ambulance_id).with_for_update()
    )
    operator = db.scalar(
        select(AmbulanceOperator)
        .where(AmbulanceOperator.id == assignment.operator_id)
        .with_for_update()
    )
    assert ambulance is not None and operator is not None  # foreign keys
    return ambulance, operator


def _record(
    db: Session,
    assignment: AmbulanceAssignment,
    previous: S | None,
    actor: User | None,
    reason: str | None,
) -> None:
    db.add(
        AmbulanceAssignmentHistory(
            assignment_id=assignment.id,
            previous_status=previous,
            new_status=assignment.status,
            changed_by=actor.id if actor else None,
            actor_role=actor.role if actor else None,
            reason=reason,
        )
    )


def _sync_statuses(
    assignment: AmbulanceAssignment, ambulance: Ambulance, operator: AmbulanceOperator
) -> None:
    if assignment.status in CLOSED_ASSIGNMENT_STATUSES:
        ambulance.status = AmbulanceStatus.AVAILABLE
        if operator.status is not OperatorStatus.SUSPENDED:
            operator.status = OperatorStatus.AVAILABLE
    else:
        ambulance.status = AMBULANCE_STATUS[assignment.status]
        operator.status = (
            OperatorStatus.ASSIGNED
            if assignment.status in (S.PENDING_OPERATOR_ACCEPTANCE, S.ACCEPTED)
            else OperatorStatus.ON_TRIP
        )
    ambulance.version += 1


def _transition(
    db: Session,
    assignment: AmbulanceAssignment,
    action: str,
    actor: User | None,
    reason: str | None,
) -> S:
    """Apply one action (rows already locked by the caller). Returns the previous status."""
    sources, target, _ = TRANSITIONS[action]
    if assignment.status not in sources:
        raise ConflictError(
            f"This assignment is '{assignment.status.value}', so '{action}' is not possible.",
            code="invalid_status_transition",
            details={"current_status": assignment.status.value, "action": action},
        )
    previous = assignment.status
    ambulance, operator = _lock_parts(db, assignment)
    assignment.status = target
    setattr(assignment, TIMESTAMP_FIELD.get(target, "updated_at"), now())
    if target is S.REJECTED:
        assignment.rejection_reason = reason
    if target is S.CANCELLED:
        assignment.cancellation_reason = reason
    assignment.version += 1
    _sync_statuses(assignment, ambulance, operator)
    _record(db, assignment, previous, actor, reason)
    hospitals = (assignment.hospital_id, assignment.destination_hospital_id)
    audit.record(
        db,
        AuditAction.AMBULANCE_ASSIGNMENT_STATUS_CHANGED,
        actor=actor,
        resource_type="ambulance_assignment",
        resource_id=assignment.id,
        hospital_ids=hospitals,
        description=f"Trip status changed from '{previous.value}' to '{target.value}'.",
        metadata={"action": action, "previous_status": previous.value, "status": target.value},
    )
    if previous in TRACKING_STATUSES and target not in TRACKING_STATUSES:
        audit.record(
            db,
            AuditAction.AMBULANCE_TRACKING_STOPPED,
            actor=actor,
            resource_type="ambulance_assignment",
            resource_id=assignment.id,
            hospital_ids=hospitals,
            description="Location tracking ended with the trip.",
            metadata={"status": target.value},
        )
    if target in CLOSED_ASSIGNMENT_STATUSES:
        _supersede_pending_change(db, assignment, actor)
    return previous


def _supersede_pending_change(
    db: Session, assignment: AmbulanceAssignment, actor: User | None
) -> None:
    """A trip that closes cannot change destination any more."""
    change = db.scalar(
        select(DestinationChangeRequest)
        .where(
            DestinationChangeRequest.assignment_id == assignment.id,
            DestinationChangeRequest.status == DestinationChangeStatus.PENDING,
        )
        .with_for_update()
    )
    if change is None:
        return
    change.status = DestinationChangeStatus.SUPERSEDED
    change.review_reason = "The trip ended before the destination change was reviewed."
    change.reviewed_at = now()
    change.version += 1
    audit.record(
        db,
        AuditAction.DESTINATION_CHANGE_SUPERSEDED,
        actor=actor,
        resource_type="destination_change_request",
        resource_id=change.id,
        hospital_ids=(
            assignment.hospital_id,
            change.current_hospital_id,
            change.proposed_hospital_id,
        ),
        description="Destination change request closed because the trip ended.",
        metadata={"assignment_id": assignment.id, "status": change.status.value},
    )
    # Published by publish_change() after the caller's commit.
    assignment.__dict__.setdefault("_superseded_changes", []).append(change.id)


def publish_change(db: Session, assignment: AmbulanceAssignment, previous: S | None) -> None:
    """Call only after ``db.commit()``."""
    patient_user_id = db.scalar(
        select(Patient.user_id)
        .join(EmergencyRequest, EmergencyRequest.patient_id == Patient.id)
        .where(EmergencyRequest.id == assignment.emergency_request_id)
    )
    operator_user_id = db.scalar(
        select(AmbulanceOperator.user_id).where(AmbulanceOperator.id == assignment.operator_id)
    )
    number = db.scalar(
        select(Ambulance.ambulance_number).where(Ambulance.id == assignment.ambulance_id)
    )
    events.ambulance_assignment_changed(
        assignment_id=assignment.id,
        request_id=assignment.emergency_request_id,
        hospital_id=assignment.hospital_id,
        ambulance_id=assignment.ambulance_id,
        ambulance_number=number or "",
        status=assignment.status.value,
        previous_status=previous.value if previous else None,
        version=assignment.version,
        patient_user_id=patient_user_id,
        operator_user_id=operator_user_id,
        destination_hospital_id=assignment.destination_hospital_id,
    )
    for change_id in assignment.__dict__.pop("_superseded_changes", []):
        change = db.get(DestinationChangeRequest, change_id)
        if change is None:
            continue
        names = dict(
            db.execute(
                select(Hospital.id, Hospital.name).where(
                    Hospital.id.in_([change.current_hospital_id, change.proposed_hospital_id])
                )
            ).all()
        )
        events.destination_change_changed(
            events.EventType.DESTINATION_CHANGE_SUPERSEDED,
            change_id=change.id,
            assignment_id=assignment.id,
            status=change.status.value,
            current_hospital=(
                change.current_hospital_id,
                names.get(change.current_hospital_id, ""),
            ),
            proposed_hospital=(
                change.proposed_hospital_id,
                names.get(change.proposed_hospital_id, ""),
            ),
            dispatching_hospital_id=assignment.hospital_id,
            version=change.version,
            user_ids=[patient_user_id, operator_user_id],
        )


def _expire_if_overdue(db: Session, assignment: AmbulanceAssignment) -> bool:
    """Pending too long: cancel it (system action), commit and publish."""
    if assignment.status is not S.PENDING_OPERATOR_ACCEPTANCE or assignment.respond_by > now():
        return False
    locked = db.scalar(select(AA).where(AA.id == assignment.id).with_for_update())
    if locked is None or locked.status is not S.PENDING_OPERATOR_ACCEPTANCE:
        return False
    minutes = get_settings().ambulance_accept_minutes
    previous = _transition(db, locked, "cancel", None, f"Not accepted within {minutes} minutes.")
    db.commit()
    publish_change(db, locked, previous)
    logger.info("Ambulance assignment expired id=%s", locked.id)
    return True


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def is_receiving_only(assignment: AmbulanceAssignment, user: User) -> bool:
    """A hospital admin of the destination that did not dispatch the ambulance."""
    return user.role is HOSPITAL and user.hospital_id != assignment.hospital_id


def _allowed_actions(assignment: AmbulanceAssignment, viewer: User) -> list[AssignmentAction]:
    if viewer.role not in (OPERATOR, HOSPITAL):
        return []
    receiving_only = is_receiving_only(assignment, viewer)
    return [
        action  # type: ignore[misc]
        for action, (sources, _, actors) in TRANSITIONS.items()
        if viewer.role in actors
        and assignment.status in sources
        and (not receiving_only or action in RECEIVING_ACTIONS)
    ]


def can_request_destination_change(assignment: AmbulanceAssignment, viewer: User) -> bool:
    """Patient, operator, dispatching or current destination hospital, while the trip
    has not reached the hospital. A pending request is checked when submitting."""
    return assignment.status in DESTINATION_CHANGE_STATUSES and viewer.role in (
        UserRole.PATIENT,
        OPERATOR,
        HOSPITAL,
    )


def _history(
    db: Session, assignment: AmbulanceAssignment, viewer: User
) -> list[AssignmentHistoryEntry]:
    rows = db.scalars(
        select(AmbulanceAssignmentHistory)
        .where(AmbulanceAssignmentHistory.assignment_id == assignment.id)
        .order_by(AmbulanceAssignmentHistory.created_at, AmbulanceAssignmentHistory.id)
    )
    entries = []
    for row in rows:
        if row.changed_by is None:
            label = "HealthGrid (automatic)"
        elif row.changed_by == viewer.id:
            label = "You"
        else:
            label = ROLE_LABELS.get(row.actor_role, "Staff") if row.actor_role else "Staff"
        entries.append(
            AssignmentHistoryEntry(
                previous_status=row.previous_status,
                new_status=row.new_status,
                actor_role=row.actor_role,
                actor_label=label,
                reason=row.reason,
                created_at=row.created_at,
            )
        )
    return entries


def _rounded(location: LastLocation | None, digits: int) -> LastLocation | None:
    if location is None:
        return None
    return location.model_copy(
        update={
            "latitude": round(location.latitude, digits),
            "longitude": round(location.longitude, digits),
        }
    )


def _detail(db: Session, assignment: AmbulanceAssignment, viewer: User) -> AssignmentDetail:
    db.refresh(assignment)
    request = db.get(EmergencyRequest, assignment.emergency_request_id)
    hospital = db.get(Hospital, assignment.destination_hospital_id)
    dispatcher = db.get(Hospital, assignment.hospital_id)
    ambulance = db.get(Ambulance, assignment.ambulance_id)
    assert request is not None and hospital is not None and ambulance is not None
    assert dispatcher is not None
    db.refresh(ambulance)
    role = viewer.role
    staff_view = role in (OPERATOR, HOSPITAL)
    # A receiving-only hospital gets no patient name or phone (it never received the
    # request or its consent snapshot).
    receiving_only = is_receiving_only(assignment, viewer)
    crew = None
    if role is HOSPITAL:
        operator_user = db.scalar(
            select(User)
            .join(AmbulanceOperator, AmbulanceOperator.user_id == User.id)
            .where(AmbulanceOperator.id == assignment.operator_id)
        )
        if operator_user is not None:
            crew = CrewContact(full_name=operator_user.full_name, phone=operator_user.phone)
    patient_contact = None
    if staff_view and not receiving_only:
        patient_name = db.scalar(
            select(User.full_name)
            .join(Patient, Patient.user_id == User.id)
            .where(Patient.id == request.patient_id)
        )
        patient_contact = PatientContactForCrew(
            full_name=patient_name or "Patient", contact_phone=request.contact_phone
        )
    location = last_location(ambulance) if assignment.status in ACTIVE_ASSIGNMENT_STATUSES else None
    return AssignmentDetail(
        id=assignment.id,
        status=assignment.status,
        is_active=assignment.status in ACTIVE_ASSIGNMENT_STATUSES,
        viewer_role=role,
        request=RequestRef(
            id=request.id,
            request_number=request.request_number,
            request_type=request.request_type,
            priority=request.priority,
        ),
        hospital=HospitalBrief(
            id=hospital.id,
            name=hospital.name,
            address_line=hospital.address_line,
            city=hospital.city,
        ),
        dispatching_hospital=HospitalBrief(
            id=dispatcher.id,
            name=dispatcher.name,
            address_line=dispatcher.address_line,
            city=dispatcher.city,
        ),
        destination_changed_at=assignment.destination_changed_at,
        can_request_destination_change=can_request_destination_change(assignment, viewer),
        ambulance=ambulance_brief(ambulance),
        operator=crew,
        pickup=PickupInfo(
            latitude=round(assignment.pickup_latitude, 6),
            longitude=round(assignment.pickup_longitude, 6),
            address=request.location_address,
        ),
        destination=GeoPoint(
            latitude=round(assignment.destination_latitude, 6),
            longitude=round(assignment.destination_longitude, 6),
        ),
        patient_contact=patient_contact,
        required_capabilities=list(assignment.required_capabilities),
        dispatch_note=assignment.dispatch_note if staff_view else None,
        assigned_at=assignment.assigned_at,
        respond_by=assignment.respond_by
        if assignment.status is S.PENDING_OPERATOR_ACCEPTANCE
        else None,
        accepted_at=assignment.accepted_at,
        departed_at=assignment.departed_at,
        arrived_at_pickup_at=assignment.arrived_at_pickup_at,
        pickup_confirmed_at=assignment.pickup_confirmed_at,
        arrived_at=assignment.arrived_at,
        completed_at=assignment.completed_at,
        rejected_at=assignment.rejected_at,
        rejection_reason=assignment.rejection_reason if staff_view else None,
        cancelled_at=assignment.cancelled_at,
        cancellation_reason=assignment.cancellation_reason,
        tracking_allowed=assignment.status in TRACKING_STATUSES,
        # Patients see an approximate position (~10 m).
        last_location=_rounded(location, 4) if role is UserRole.PATIENT else location,
        gps_stale_after_seconds=get_settings().gps_stale_after_seconds,
        allowed_actions=_allowed_actions(assignment, viewer),
        history=_history(db, assignment, viewer),
        version=assignment.version,
    )


def _summaries(db: Session, statement: Any) -> list[AssignmentSummary]:
    rows = db.execute(
        statement.add_columns(
            EmergencyRequest.request_number,
            Ambulance.ambulance_number,
            Ambulance.ambulance_type,
            Hospital.name,
        )
        .join(EmergencyRequest, EmergencyRequest.id == AA.emergency_request_id)
        .join(Ambulance, Ambulance.id == AA.ambulance_id)
        .join(Hospital, Hospital.id == AA.destination_hospital_id)
    ).all()
    return [
        AssignmentSummary(
            id=a.id,
            status=a.status,
            is_active=a.status in ACTIVE_ASSIGNMENT_STATUSES,
            request_id=a.emergency_request_id,
            request_number=number,
            ambulance_number=ambulance_number,
            ambulance_type=ambulance_type,
            hospital_name=hospital_name,
            assigned_at=a.assigned_at,
            updated_at=a.updated_at,
        )
        for a, number, ambulance_number, ambulance_type, hospital_name in rows
    ]


def _expire_scope(db: Session, *where: Any) -> None:
    overdue = db.scalars(
        select(AA).where(AA.status == S.PENDING_OPERATOR_ACCEPTANCE, AA.respond_by <= now(), *where)
    ).all()
    for assignment in overdue:
        _expire_if_overdue(db, assignment)


# ---------------------------------------------------------------------------
# Lookup by role (404 for anything that is not the caller's)
# ---------------------------------------------------------------------------


def _find(
    db: Session, user: User, assignment_id: uuid.UUID, *, for_update: bool = False
) -> AmbulanceAssignment:
    statement = select(AA).where(AA.id == assignment_id)
    if user.role is OPERATOR:
        operator = operator_profile(db, user)
        statement = statement.where(AA.operator_id == operator.id)
    elif user.role is HOSPITAL:
        statement = statement.where(
            or_(AA.hospital_id == user.hospital_id, AA.destination_hospital_id == user.hospital_id)
        )
    elif user.role is UserRole.PATIENT:
        patient = get_patient(db, user.id)
        statement = statement.join(
            EmergencyRequest, EmergencyRequest.id == AA.emergency_request_id
        ).where(EmergencyRequest.patient_id == patient.id)
    else:
        raise _not_found()
    if for_update:
        statement = statement.with_for_update(of=AA)
    assignment = db.scalar(statement)
    if assignment is None:
        raise _not_found()
    return assignment


def get_assignment(db: Session, user: User, assignment_id: uuid.UUID) -> AssignmentDetail:
    assignment = _find(db, user, assignment_id)
    _expire_if_overdue(db, assignment)
    return _detail(db, assignment, user)


def act(
    db: Session, user: User, assignment_id: uuid.UUID, action: str, reason: str | None
) -> AssignmentDetail:
    _, _, actors = TRANSITIONS[action]
    if user.role not in actors:
        raise PermissionDeniedError(
            "Your role cannot perform this action on an assignment.", code="action_not_permitted"
        )
    if user.role is HOSPITAL:
        ensure_hospital_writable(get_own_hospital(db, user))
    reason = (reason or "").strip() or None
    if action in REASON_REQUIRED and not reason:
        raise ConflictError("Please give a reason.", code="reason_required")
    assignment = _find(db, user, assignment_id)
    if _expire_if_overdue(db, assignment):
        raise ConflictError(
            "This assignment expired because it was not accepted in time.",
            code="assignment_expired",
        )
    assignment = _find(db, user, assignment_id, for_update=True)
    if is_receiving_only(assignment, user) and action not in RECEIVING_ACTIONS:
        raise PermissionDeniedError(
            "Only the hospital that dispatched this ambulance can do this.",
            code="action_not_permitted",
        )
    if user.role is OPERATOR and action == "accept":
        operator = operator_profile(db, user)
        if operator.status is OperatorStatus.SUSPENDED:
            raise ConflictError(
                "Your account is suspended from assignments.", code="operator_suspended"
            )
    default_reasons = {
        "accept": "Accepted by the ambulance crew.",
        "start": "On the way to the pickup location.",
        "arrive_pickup": "Arrived at the pickup location.",
        "onboard": "Patient on board.",
        "depart": "On the way to the hospital.",
        "arrive_hospital": "Arrived at the hospital.",
        "complete": "Trip completed.",
    }
    previous = _transition(db, assignment, action, user, reason or default_reasons.get(action))
    db.commit()
    publish_change(db, assignment, previous)
    logger.info("Ambulance assignment %s id=%s by role=%s", action, assignment.id, user.role.value)
    return _detail(db, assignment, user)


# ---------------------------------------------------------------------------
# Lists
# ---------------------------------------------------------------------------


def list_for_operator(db: Session, user: User) -> list[AssignmentSummary]:
    operator = operator_profile(db, user)
    _expire_scope(db, AA.operator_id == operator.id)
    is_active = AA.status.in_(ACTIVE_ASSIGNMENT_STATUSES)
    return _summaries(
        db,
        select(AA)
        .where(AA.operator_id == operator.id)
        .order_by(is_active.desc(), AA.assigned_at.desc())
        .limit(30),
    )


def list_for_hospital(db: Session, user: User, *, active: bool | None) -> list[AssignmentSummary]:
    """Own dispatches and trips coming to this hospital after a destination change."""
    _expire_scope(db, AA.hospital_id == user.hospital_id)
    statement = select(AA).where(
        or_(AA.hospital_id == user.hospital_id, AA.destination_hospital_id == user.hospital_id)
    )
    if active is True:
        statement = statement.where(AA.status.in_(ACTIVE_ASSIGNMENT_STATUSES))
    elif active is False:
        statement = statement.where(AA.status.in_(CLOSED_ASSIGNMENT_STATUSES))
    return _summaries(db, statement.order_by(AA.assigned_at.desc()).limit(100))


def summaries_for_request(db: Session, request_id: uuid.UUID) -> list[AssignmentSummary]:
    return _summaries(
        db, select(AA).where(AA.emergency_request_id == request_id).order_by(AA.assigned_at.desc())
    )


# ---------------------------------------------------------------------------
# Patients: ask for an ambulance, see the assignment of their own request
# ---------------------------------------------------------------------------

REQUESTABLE = frozenset(
    {EmergencyRequestStatus.PENDING_HOSPITAL_REVIEW, EmergencyRequestStatus.ACCEPTED}
)


def _own_request(
    db: Session, user: User, request_id: uuid.UUID, *, for_update: bool = False
) -> EmergencyRequest:
    patient = get_patient(db, user.id)
    statement = select(EmergencyRequest).where(
        EmergencyRequest.id == request_id, EmergencyRequest.patient_id == patient.id
    )
    if for_update:
        statement = statement.with_for_update()
    request = db.scalar(statement)
    if request is None:
        raise NotFoundError("Emergency request not found.", code="emergency_request_not_found")
    return request


def _patient_status(db: Session, request: EmergencyRequest) -> PatientAmbulanceStatus:
    _expire_scope(db, AA.emergency_request_id == request.id)
    summaries = summaries_for_request(db, request.id)
    current = next((s for s in summaries if s.is_active), summaries[0] if summaries else None)
    return PatientAmbulanceStatus(
        request_id=request.id,
        ambulance_requested_at=request.ambulance_requested_at,
        can_request=request.status in REQUESTABLE
        and request.ambulance_requested_at is None
        and not any(s.is_active for s in summaries),
        assignment=current,
    )


def patient_status(db: Session, user: User, request_id: uuid.UUID) -> PatientAmbulanceStatus:
    return _patient_status(db, _own_request(db, user, request_id))


def request_ambulance(db: Session, user: User, request_id: uuid.UUID) -> PatientAmbulanceStatus:
    """Record that the patient asks for an ambulance. The hospital decides whether and
    which ambulance to dispatch; this never assigns one."""
    request = _own_request(db, user, request_id, for_update=True)
    if request.status not in REQUESTABLE:
        raise ConflictError(
            "An ambulance can be requested once the request has been sent to a hospital "
            "and while it is open.",
            code="ambulance_request_not_possible",
            details={"current_status": request.status.value},
        )
    if request.ambulance_requested_at is None:
        request.ambulance_requested_at = now()
        db.commit()
        events.ambulance_requested(request, user.id)
        logger.info("Ambulance requested by patient request_id=%s", request.id)
    return _patient_status(db, request)


# ---------------------------------------------------------------------------
# Hooks used by the emergency request lifecycle (same transaction as the caller)
# ---------------------------------------------------------------------------


def cancel_for_emergency_cancellation(
    db: Session, request: EmergencyRequest, actor: User
) -> tuple[AmbulanceAssignment, S] | None:
    """Before a patient cancels a request: cancel its ambulance assignment too, or refuse
    when the patient is already on board. The caller commits and then publishes."""
    assignment = db.scalar(
        select(AA)
        .where(AA.emergency_request_id == request.id, AA.status.in_(ACTIVE_ASSIGNMENT_STATUSES))
        .with_for_update()
    )
    if assignment is None:
        return None
    if assignment.status in ONBOARD_STATUSES:
        raise ConflictError(
            "The patient is already in the ambulance, so this request cannot be cancelled now.",
            code="ambulance_trip_in_progress",
        )
    previous = _transition(db, assignment, "cancel", actor, "The patient cancelled the request.")
    return assignment, previous


def ensure_no_active_trip(db: Session, request: EmergencyRequest) -> None:
    """A hospital completes a request only after its ambulance trip is closed."""
    active = db.scalar(
        select(AA.id).where(
            AA.emergency_request_id == request.id, AA.status.in_(ACTIVE_ASSIGNMENT_STATUSES)
        )
    )
    if active is not None:
        raise ConflictError(
            "This request still has an active ambulance trip. Complete or cancel it first.",
            code="ambulance_trip_active",
        )


# ---------------------------------------------------------------------------
# Dispatch (hospital admins, own fleet, own accepted requests)
# ---------------------------------------------------------------------------


def _dispatchable_request(
    db: Session, user: User, request_id: uuid.UUID, *, for_update: bool = False
) -> EmergencyRequest:
    statement = select(EmergencyRequest).where(
        EmergencyRequest.id == request_id,
        EmergencyRequest.hospital_id == user.hospital_id,
        EmergencyRequest.status != EmergencyRequestStatus.SUBMITTED,
    )
    if for_update:
        statement = statement.with_for_update()
    request = db.scalar(statement)
    if request is None:
        raise NotFoundError("Emergency request not found.", code="emergency_request_not_found")
    if request.status is not EmergencyRequestStatus.ACCEPTED:
        raise ConflictError(
            "Accept the request before dispatching an ambulance.",
            code="request_not_dispatchable",
            details={"current_status": request.status.value},
        )
    return request


def _ineligibility(
    ambulance: Ambulance,
    operator: AmbulanceOperator | None,
    missing: list[AmbulanceCapability],
    wanted_type: AmbulanceType | None,
) -> list[str]:
    reasons = []
    if not ambulance.is_active:
        reasons.append("Ambulance is deactivated.")
    if ambulance.status is AmbulanceStatus.OUT_OF_SERVICE:
        reasons.append("Ambulance is out of service.")
    elif ambulance.status is not AmbulanceStatus.AVAILABLE:
        reasons.append("Ambulance is on another assignment.")
    if operator is None:
        reasons.append("No operator is assigned to this ambulance.")
    elif operator.status is OperatorStatus.SUSPENDED:
        reasons.append("Operator is suspended.")
    elif operator.status is OperatorStatus.OFFLINE:
        reasons.append("Operator is off duty.")
    elif operator.status is not OperatorStatus.AVAILABLE:
        reasons.append("Operator is on another assignment.")
    if wanted_type is not None and ambulance.ambulance_type is not wanted_type:
        reasons.append("Different ambulance type.")
    if missing:
        reasons.append(
            "Missing equipment: " + ", ".join(c.value.replace("_", " ") for c in missing) + "."
        )
    return reasons


def eligible_ambulances(
    db: Session,
    user: User,
    request_id: uuid.UUID,
    *,
    ambulance_type: AmbulanceType | None,
    capabilities: list[AmbulanceCapability],
) -> EligibleAmbulances:
    """Own fleet, suitable first, then by distance to the pickup. Never picks one."""
    request = _dispatchable_request(db, user, request_id)
    _expire_scope(db, AA.hospital_id == user.hospital_id)
    at = now()
    pickup = (
        select(EmergencyRequest.patient_location)
        .where(EmergencyRequest.id == request.id)
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            Ambulance,
            AmbulanceOperator,
            User.full_name,
            func.ST_Distance(Ambulance.current_location, pickup),
            func.ST_Distance(Ambulance.base_location, pickup),
        )
        .select_from(Ambulance)
        .outerjoin(AmbulanceOperator, AmbulanceOperator.id == Ambulance.current_operator_id)
        .outerjoin(User, User.id == AmbulanceOperator.user_id)
        .where(Ambulance.hospital_id == user.hospital_id)
    ).all()
    items = []
    for ambulance, operator, operator_name, gps_m, base_m in rows:
        missing = [c for c in capabilities if c not in ambulance.capabilities]
        reasons = _ineligibility(ambulance, operator, missing, ambulance_type)
        age = (
            int((at - ambulance.last_location_update).total_seconds())
            if ambulance.last_location_update
            else None
        )
        if gps_m is not None and age is not None and age <= DISPATCH_GPS_MAX_AGE_SECONDS:
            distance, source = gps_m, "gps"
        elif base_m is not None:
            distance, source, age = base_m, "station", None
        else:
            distance, source, age = None, None, None
        items.append(
            EligibleAmbulance(
                ambulance=ambulance_brief(ambulance),
                operator=OperatorRef(
                    id=operator.id, full_name=operator_name, status=operator.status
                )
                if operator
                else None,
                eligible=not reasons,
                reasons=reasons,
                missing_capabilities=missing,
                distance_km=round(distance / 1000, 2) if distance is not None else None,
                location_source=source,
                location_age_seconds=age,
            )
        )
    items.sort(
        key=lambda i: (
            not i.eligible,
            i.distance_km is None,
            i.distance_km or 0.0,
            i.ambulance.ambulance_number,
        )
    )
    return EligibleAmbulances(
        request_id=request.id,
        request_number=request.request_number,
        required_capabilities=capabilities,
        ambulance_type=ambulance_type,
        items=items,
        gps_stale_after_seconds=get_settings().gps_stale_after_seconds,
    )


def dispatch(
    db: Session, user: User, request_id: uuid.UUID, data: DispatchRequest
) -> AssignmentDetail:
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    request = _dispatchable_request(db, user, request_id, for_update=True)
    ambulance = db.scalar(
        select(Ambulance)
        .where(Ambulance.id == data.ambulance_id, Ambulance.hospital_id == hospital.id)
        .with_for_update()
    )
    if ambulance is None:
        raise NotFoundError("Ambulance not found.", code="ambulance_not_found")
    operator = (
        db.scalar(
            select(AmbulanceOperator)
            .where(AmbulanceOperator.id == ambulance.current_operator_id)
            .with_for_update()
        )
        if ambulance.current_operator_id
        else None
    )
    missing = [c for c in data.required_capabilities if c not in ambulance.capabilities]
    reasons = _ineligibility(ambulance, operator, missing, None)
    if reasons:
        raise ConflictError(
            "This ambulance cannot be dispatched: " + " ".join(reasons),
            code="ambulance_not_eligible",
            details={"reasons": reasons},
        )
    assert operator is not None
    assignment = AmbulanceAssignment(
        emergency_request_id=request.id,
        hospital_id=hospital.id,
        destination_hospital_id=hospital.id,
        ambulance_id=ambulance.id,
        operator_id=operator.id,
        assigned_by=user.id,
        pickup_location=point(request.latitude, request.longitude),
        destination_location=point(hospital.latitude, hospital.longitude),
        required_capabilities=list(data.required_capabilities),
        dispatch_note=data.note or None,
        respond_by=now() + timedelta(minutes=get_settings().ambulance_accept_minutes),
    )
    db.add(assignment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "This request or this ambulance already has an active assignment.",
            code="assignment_conflict",
        ) from None
    _sync_statuses(assignment, ambulance, operator)
    _record(db, assignment, None, user, f"Ambulance {ambulance.ambulance_number} dispatched.")
    audit.record(
        db,
        AuditAction.AMBULANCE_DISPATCHED,
        actor=user,
        resource_type="ambulance_assignment",
        resource_id=assignment.id,
        hospital_ids=(hospital.id,),
        description=(
            f"Ambulance {ambulance.ambulance_number} dispatched to {request.request_number}."
        ),
        metadata={
            "emergency_request_id": request.id,
            "ambulance_id": ambulance.id,
            "required_capabilities": [c.value for c in data.required_capabilities],
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "This request or this ambulance already has an active assignment.",
            code="assignment_conflict",
        ) from None
    publish_change(db, assignment, None)
    logger.info(
        "Ambulance dispatched assignment_id=%s request_id=%s ambulance_id=%s",
        assignment.id,
        request.id,
        ambulance.id,
    )
    return _detail(db, assignment, user)


def assignment_ref_for_request(db: Session, request_id: uuid.UUID) -> tuple[uuid.UUID, S] | None:
    """Latest assignment of a request (active first) for request detail pages."""
    row = db.execute(
        select(AA.id, AA.status)
        .where(AA.emergency_request_id == request_id)
        .order_by(AA.status.in_(ACTIVE_ASSIGNMENT_STATUSES).desc(), AA.assigned_at.desc())
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else None


def last_known(db: Session, assignment: AmbulanceAssignment) -> datetime | None:
    return db.scalar(
        select(Ambulance.last_location_update).where(Ambulance.id == assignment.ambulance_id)
    )
