"""Fleet management (hospital admins) and operator self-service.

- A hospital admin manages only ambulances and operators of its own hospital's fleet;
  other hospitals' ids answer 404.
- Operators join a fleet only through an invitation or the management CLI. They can
  edit their phone and licence number and go on or off duty; they can never choose an
  ambulance, a fleet or a status such as "assigned".
- Status, crew and out-of-service changes are refused while the ambulance has an
  active assignment (the assignment state machine owns those statuses then).
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.core.geo import point
from app.database.errors import violated_constraint
from app.database.models import (
    ACTIVE_ASSIGNMENT_STATUSES,
    Ambulance,
    AmbulanceAssignment,
    AmbulanceOperator,
    AmbulanceStatus,
    Hospital,
    OperatorStatus,
    User,
)
from app.modules.ambulances.schemas import (
    AmbulanceBrief,
    AmbulanceCreate,
    AmbulanceOut,
    AmbulanceUpdate,
    CrewUpdate,
    FleetOperatorOut,
    GeoPoint,
    HospitalBrief,
    LastLocation,
    OperatorProfileOut,
    OperatorProfileUpdate,
    OperatorRef,
)
from app.modules.hospitals.service import ensure_hospital_writable, get_own_hospital
from app.realtime import events

logger = logging.getLogger("healthgrid.ambulances")


def now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def last_location(ambulance: Ambulance, *, at: datetime | None = None) -> LastLocation | None:
    """Latest GPS fix with its age. Freshness uses the server receive time."""
    if ambulance.last_location_update is None or ambulance.latitude is None:
        return None
    at = at or now()
    age = max(int((at - ambulance.last_location_update).total_seconds()), 0)
    return LastLocation(
        latitude=round(ambulance.latitude, 6),
        longitude=round(ambulance.longitude or 0.0, 6),
        accuracy_m=ambulance.location_accuracy_m,
        heading=ambulance.location_heading,
        speed_mps=ambulance.location_speed_mps,
        recorded_at=ambulance.location_recorded_at,
        received_at=ambulance.last_location_update,
        age_seconds=age,
        is_stale=age > get_settings().gps_stale_after_seconds,
    )


def ambulance_brief(ambulance: Ambulance) -> AmbulanceBrief:
    return AmbulanceBrief(
        id=ambulance.id,
        ambulance_number=ambulance.ambulance_number,
        ambulance_type=ambulance.ambulance_type,
        capabilities=list(ambulance.capabilities),
        status=ambulance.status,
    )


def active_assignment_ids(
    db: Session, *, ambulance_ids: list[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    if not ambulance_ids:
        return {}
    rows = db.execute(
        select(AmbulanceAssignment.ambulance_id, AmbulanceAssignment.id).where(
            AmbulanceAssignment.ambulance_id.in_(ambulance_ids),
            AmbulanceAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
    ).all()
    return {ambulance_id: assignment_id for ambulance_id, assignment_id in rows}


def _not_found() -> NotFoundError:
    return NotFoundError("Ambulance not found.", code="ambulance_not_found")


def _operator_not_found() -> NotFoundError:
    return NotFoundError("Operator not found.", code="operator_not_found")


def _own_ambulance(
    db: Session, user: User, ambulance_id: uuid.UUID, *, for_update: bool = False
) -> Ambulance:
    statement = select(Ambulance).where(
        Ambulance.id == ambulance_id, Ambulance.hospital_id == user.hospital_id
    )
    if for_update:
        statement = statement.with_for_update()
    ambulance = db.scalar(statement)
    if ambulance is None:
        raise _not_found()
    return ambulance


def _ensure_idle(db: Session, ambulance: Ambulance, action: str) -> None:
    if active_assignment_ids(db, ambulance_ids=[ambulance.id]):
        raise ConflictError(
            f"This ambulance is on an active assignment, so you cannot {action} now.",
            code="ambulance_busy",
        )


def _operators_by_id(
    db: Session, ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[AmbulanceOperator, User]]:
    if not ids:
        return {}
    rows = db.execute(
        select(AmbulanceOperator, User)
        .join(User, User.id == AmbulanceOperator.user_id)
        .where(AmbulanceOperator.id.in_(ids))
    ).all()
    return {operator.id: (operator, user) for operator, user in rows}


def _ambulance_out(
    ambulance: Ambulance,
    operator: tuple[AmbulanceOperator, User] | None,
    active_assignment_id: uuid.UUID | None,
) -> AmbulanceOut:
    base = (
        GeoPoint(latitude=ambulance.base_latitude, longitude=ambulance.base_longitude)
        if ambulance.base_latitude is not None and ambulance.base_longitude is not None
        else None
    )
    return AmbulanceOut(
        id=ambulance.id,
        ambulance_number=ambulance.ambulance_number,
        vehicle_registration_number=ambulance.vehicle_registration_number,
        ambulance_type=ambulance.ambulance_type,
        capacity=ambulance.capacity,
        capabilities=list(ambulance.capabilities),
        status=ambulance.status,
        is_active=ambulance.is_active,
        is_simulated=ambulance.is_simulated,
        operator=OperatorRef(
            id=operator[0].id, full_name=operator[1].full_name, status=operator[0].status
        )
        if operator
        else None,
        base_location=base,
        last_location=last_location(ambulance),
        active_assignment_id=active_assignment_id,
        version=ambulance.version,
        created_at=ambulance.created_at,
        updated_at=ambulance.updated_at,
    )


def _publish(ambulance: Ambulance) -> None:
    events.ambulance_updated(
        ambulance.hospital_id, ambulance.id, ambulance.status.value, ambulance.version
    )


# ---------------------------------------------------------------------------
# Ambulances (hospital admin, own fleet)
# ---------------------------------------------------------------------------


def list_fleet(db: Session, user: User) -> list[AmbulanceOut]:
    ambulances = list(
        db.scalars(
            select(Ambulance)
            .where(Ambulance.hospital_id == user.hospital_id)
            .order_by(Ambulance.is_active.desc(), Ambulance.ambulance_number)
        )
    )
    operators = _operators_by_id(
        db, {a.current_operator_id for a in ambulances if a.current_operator_id}
    )
    active = active_assignment_ids(db, ambulance_ids=[a.id for a in ambulances])
    return [
        _ambulance_out(
            a,
            operators.get(a.current_operator_id) if a.current_operator_id else None,
            active.get(a.id),
        )
        for a in ambulances
    ]


def get_ambulance(db: Session, user: User, ambulance_id: uuid.UUID) -> AmbulanceOut:
    ambulance = _own_ambulance(db, user, ambulance_id)
    return _detail(db, ambulance)


def _detail(db: Session, ambulance: Ambulance) -> AmbulanceOut:
    db.refresh(ambulance)
    operators = (
        _operators_by_id(db, {ambulance.current_operator_id})
        if ambulance.current_operator_id
        else {}
    )
    return _ambulance_out(
        ambulance,
        operators.get(ambulance.current_operator_id) if ambulance.current_operator_id else None,
        active_assignment_ids(db, ambulance_ids=[ambulance.id]).get(ambulance.id),
    )


def _duplicate(exc: IntegrityError) -> AppError:
    constraint = violated_constraint(exc) or ""
    if "registration" in constraint:
        return ConflictError(
            "An ambulance with this vehicle registration number already exists.",
            code="duplicate_registration",
        )
    if "ambulance_number" in constraint:
        return ConflictError(
            "An ambulance with this number already exists.", code="duplicate_ambulance_number"
        )
    if "current_operator" in constraint:
        return ConflictError(
            "This operator already crews another ambulance.", code="operator_already_assigned"
        )
    raise exc


def create_ambulance(db: Session, user: User, data: AmbulanceCreate) -> AmbulanceOut:
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    ambulance = Ambulance(
        hospital_id=hospital.id,
        ambulance_number=data.ambulance_number,
        vehicle_registration_number=data.vehicle_registration_number,
        ambulance_type=data.ambulance_type,
        capacity=data.capacity,
        capabilities=list(data.capabilities),
        base_location=point(data.base_latitude, data.base_longitude)
        if data.base_latitude is not None and data.base_longitude is not None
        else None,
        is_simulated=hospital.is_simulated,
    )
    db.add(ambulance)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _duplicate(exc) from None
    _publish(ambulance)
    logger.info("Ambulance created id=%s hospital_id=%s", ambulance.id, hospital.id)
    return _detail(db, ambulance)


def update_ambulance(
    db: Session, user: User, ambulance_id: uuid.UUID, data: AmbulanceUpdate
) -> AmbulanceOut:
    ensure_hospital_writable(get_own_hospital(db, user))
    ambulance = _own_ambulance(db, user, ambulance_id, for_update=True)
    changes = data.model_dump(exclude_unset=True)
    if changes.keys() & {"ambulance_type", "capabilities", "capacity"}:
        # Capabilities promised to a crew on a trip must not change under it.
        _ensure_idle(db, ambulance, "change its type or equipment")
    if data.ambulance_type is not None:
        ambulance.ambulance_type = data.ambulance_type
    if data.capacity is not None:
        ambulance.capacity = data.capacity
    if data.capabilities is not None:
        ambulance.capabilities = list(data.capabilities)
    if data.clear_base_location:
        ambulance.base_location = None
    elif data.base_latitude is not None and data.base_longitude is not None:
        ambulance.base_location = point(data.base_latitude, data.base_longitude)
    ambulance.version += 1
    db.commit()
    _publish(ambulance)
    return _detail(db, ambulance)


def set_service_status(
    db: Session, user: User, ambulance_id: uuid.UUID, *, out_of_service: bool
) -> AmbulanceOut:
    ensure_hospital_writable(get_own_hospital(db, user))
    ambulance = _own_ambulance(db, user, ambulance_id, for_update=True)
    _ensure_idle(db, ambulance, "change its service status")
    ambulance.status = (
        AmbulanceStatus.OUT_OF_SERVICE if out_of_service else AmbulanceStatus.AVAILABLE
    )
    ambulance.version += 1
    db.commit()
    _publish(ambulance)
    return _detail(db, ambulance)


def set_active(db: Session, user: User, ambulance_id: uuid.UUID, *, active: bool) -> AmbulanceOut:
    ensure_hospital_writable(get_own_hospital(db, user))
    ambulance = _own_ambulance(db, user, ambulance_id, for_update=True)
    _ensure_idle(db, ambulance, "deactivate it")
    ambulance.is_active = active
    if not active:
        ambulance.current_operator_id = None
    ambulance.version += 1
    db.commit()
    _publish(ambulance)
    return _detail(db, ambulance)


def set_crew(db: Session, user: User, ambulance_id: uuid.UUID, data: CrewUpdate) -> AmbulanceOut:
    """Attach one of the hospital's own operators to an ambulance (or detach)."""
    ensure_hospital_writable(get_own_hospital(db, user))
    ambulance = _own_ambulance(db, user, ambulance_id, for_update=True)
    _ensure_idle(db, ambulance, "change its crew")
    if data.operator_id is not None:
        operator = db.scalar(
            select(AmbulanceOperator)
            .where(
                AmbulanceOperator.id == data.operator_id,
                AmbulanceOperator.hospital_id == user.hospital_id,
            )
            .with_for_update()
        )
        if operator is None:
            raise _operator_not_found()
        if operator.status is OperatorStatus.SUSPENDED:
            raise ConflictError(
                "A suspended operator cannot be given an ambulance.", code="operator_suspended"
            )
        if not ambulance.is_active:
            raise ConflictError("Reactivate the ambulance first.", code="ambulance_inactive")
    ambulance.current_operator_id = data.operator_id
    ambulance.version += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _duplicate(exc) from None
    _publish(ambulance)
    return _detail(db, ambulance)


# ---------------------------------------------------------------------------
# Operators of the fleet (hospital admin)
# ---------------------------------------------------------------------------


def _active_by_operator(db: Session, operator_ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    if not operator_ids:
        return {}
    rows = db.execute(
        select(AmbulanceAssignment.operator_id, AmbulanceAssignment.id).where(
            AmbulanceAssignment.operator_id.in_(operator_ids),
            AmbulanceAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
    ).all()
    return {operator_id: assignment_id for operator_id, assignment_id in rows}


def list_fleet_operators(db: Session, user: User) -> list[FleetOperatorOut]:
    rows = db.execute(
        select(AmbulanceOperator, User, Ambulance)
        .join(User, User.id == AmbulanceOperator.user_id)
        .outerjoin(Ambulance, Ambulance.current_operator_id == AmbulanceOperator.id)
        .where(AmbulanceOperator.hospital_id == user.hospital_id)
        .order_by(User.full_name)
    ).all()
    active = _active_by_operator(db, [operator.id for operator, _, _ in rows])
    return [
        FleetOperatorOut(
            id=operator.id,
            full_name=account.full_name,
            email=account.email,
            phone=account.phone,
            license_number=operator.license_number,
            status=operator.status,
            suspended_reason=operator.suspended_reason,
            ambulance_id=ambulance.id if ambulance else None,
            ambulance_number=ambulance.ambulance_number if ambulance else None,
            active_assignment_id=active.get(operator.id),
        )
        for operator, account, ambulance in rows
    ]


def _own_operator(db: Session, user: User, operator_id: uuid.UUID) -> AmbulanceOperator:
    operator = db.scalar(
        select(AmbulanceOperator)
        .where(
            AmbulanceOperator.id == operator_id,
            AmbulanceOperator.hospital_id == user.hospital_id,
        )
        .with_for_update()
    )
    if operator is None:
        raise _operator_not_found()
    return operator


def suspend_operator(
    db: Session, user: User, operator_id: uuid.UUID, reason: str
) -> list[FleetOperatorOut]:
    ensure_hospital_writable(get_own_hospital(db, user))
    operator = _own_operator(db, user, operator_id)
    suspend(db, operator, reason)
    db.commit()
    logger.info("Operator suspended id=%s by hospital_id=%s", operator.id, user.hospital_id)
    return list_fleet_operators(db, user)


def reinstate_operator(db: Session, user: User, operator_id: uuid.UUID) -> list[FleetOperatorOut]:
    ensure_hospital_writable(get_own_hospital(db, user))
    operator = _own_operator(db, user, operator_id)
    reinstate(operator)
    db.commit()
    return list_fleet_operators(db, user)


def suspend(db: Session, operator: AmbulanceOperator, reason: str) -> None:
    """Shared by the portal and the CLI. Refused during an active assignment, so a trip
    is never abandoned silently: cancel or finish it first."""
    if _active_by_operator(db, [operator.id]):
        raise ConflictError(
            "This operator is on an active assignment. Cancel or finish it first.",
            code="operator_busy",
        )
    operator.status = OperatorStatus.SUSPENDED
    operator.suspended_reason = reason.strip()
    # A suspended operator crews no ambulance.
    ambulance = db.scalar(
        select(Ambulance).where(Ambulance.current_operator_id == operator.id).with_for_update()
    )
    if ambulance is not None:
        ambulance.current_operator_id = None
        ambulance.version += 1


def reinstate(operator: AmbulanceOperator) -> None:
    if operator.status is not OperatorStatus.SUSPENDED:
        raise ConflictError("This operator is not suspended.", code="operator_not_suspended")
    operator.status = OperatorStatus.OFFLINE
    operator.suspended_reason = None


# ---------------------------------------------------------------------------
# Operator self-service
# ---------------------------------------------------------------------------


def operator_profile(db: Session, user: User, *, for_update: bool = False) -> AmbulanceOperator:
    """The caller's operator profile, created on first use for accounts that existed
    before Stage 7 (no fleet yet: such operators cannot go on duty)."""
    statement = select(AmbulanceOperator).where(AmbulanceOperator.user_id == user.id)
    if for_update:
        statement = statement.with_for_update()
    operator = db.scalar(statement)
    if operator is None:
        operator = AmbulanceOperator(user_id=user.id)
        db.add(operator)
        try:
            db.commit()
        except IntegrityError:  # created by a parallel request
            db.rollback()
        operator = db.scalar(statement)
        assert operator is not None
    return operator


def operator_me(db: Session, user: User) -> OperatorProfileOut:
    operator = operator_profile(db, user)
    hospital = db.get(Hospital, operator.hospital_id) if operator.hospital_id else None
    ambulance = db.scalar(select(Ambulance).where(Ambulance.current_operator_id == operator.id))
    return OperatorProfileOut(
        id=operator.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        license_number=operator.license_number,
        status=operator.status,
        suspended_reason=operator.suspended_reason,
        hospital=HospitalBrief(
            id=hospital.id,
            name=hospital.name,
            address_line=hospital.address_line,
            city=hospital.city,
        )
        if hospital
        else None,
        ambulance=ambulance_brief(ambulance) if ambulance else None,
        active_assignment_id=_active_by_operator(db, [operator.id]).get(operator.id),
    )


def update_operator_me(db: Session, user: User, data: OperatorProfileUpdate) -> OperatorProfileOut:
    operator = operator_profile(db, user, for_update=True)
    changes = data.model_dump(exclude_unset=True)
    if "phone" in changes:
        user.phone = data.phone
    if "license_number" in changes:
        operator.license_number = data.license_number or None
    db.commit()
    return operator_me(db, user)


def set_duty(db: Session, user: User, *, on_duty: bool) -> OperatorProfileOut:
    operator = operator_profile(db, user, for_update=True)
    if operator.status is OperatorStatus.SUSPENDED:
        raise ConflictError(
            "Your account is suspended from assignments. Contact your hospital.",
            code="operator_suspended",
        )
    if operator.status in (OperatorStatus.ASSIGNED, OperatorStatus.ON_TRIP):
        raise ConflictError(
            "You have an active assignment. Finish it before changing your duty status.",
            code="operator_busy",
        )
    if on_duty and operator.hospital_id is None:
        raise ConflictError(
            "You are not attached to a hospital fleet yet. Ask your hospital to add you.",
            code="operator_without_fleet",
        )
    operator.status = OperatorStatus.AVAILABLE if on_duty else OperatorStatus.OFFLINE
    db.commit()
    # The crewed ambulance's dispatch eligibility depends on the crew's duty status:
    # tell the fleet's hospital so open dispatch screens refresh (ids/status only).
    ambulance = db.scalar(select(Ambulance).where(Ambulance.current_operator_id == operator.id))
    if ambulance is not None:
        _publish(ambulance)
    return operator_me(db, user)
