"""Emergency request lifecycle.

State machine (every change writes an ``emergency_request_history`` row in the same
transaction, and every action locks the request row with ``SELECT ... FOR UPDATE``
so a patient cancelling and a hospital accepting at the same moment cannot both win):

    action             from                                      to
    send_to_hospital   submitted                                 pending_hospital_review
    accept             pending_hospital_review                   accepted
    decline            pending_hospital_review                   declined (reason)
    complete           accepted                                  completed
    cancel             submitted | pending_hospital_review       cancelled
                       | accepted
    expire (system)    submitted | pending_hospital_review       expired

Ownership: patients reach only requests whose ``patient_id`` is their own profile;
hospital admins reach only requests whose ``hospital_id`` is their hospital (and never
unassigned ones). Anything else answers 404, so ids cannot be probed.

Expiry is applied lazily: before a request is read or changed, overdue open requests in
that scope are moved to ``expired`` (with a history row). No background worker needed.
"""

import logging
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.core.geo import point
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.permissions import UserRole
from app.database.errors import violated_constraint
from app.database.models import (
    ACTIVE_STATUSES,
    EmergencyPriority,
    EmergencyRequest,
    EmergencyRequestHistory,
    EmergencyRequestStatus,
    Hospital,
    HospitalVerificationStatus,
    Patient,
    ResourceCategory,
    User,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.emergencies.schemas import (
    AcceptRequest,
    AmbulanceInfo,
    CancelRequest,
    CompleteRequest,
    DeclineRequest,
    EmergencyRequestCreate,
    EmergencyRequestDetail,
    EmergencyRequestSummary,
    HospitalAction,
    HospitalRef,
    HospitalRequestDetail,
    HospitalRequestSummary,
    PatientAction,
    PatientContact,
    SelectHospitalRequest,
    SharedMedicalInfo,
    StatusGroup,
    StatusHistoryEntry,
)
from app.modules.hospitals.service import ensure_hospital_writable, get_own_hospital
from app.modules.patients.service import get_patient
from app.realtime import events

logger = logging.getLogger("healthgrid.emergencies")

S = EmergencyRequestStatus
ER = EmergencyRequest
CREATE_LIMIT_PER_USER = (10, 3600)  # requests per hour per patient account
REQUEST_NUMBER_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L, U

TRANSITIONS: dict[str, tuple[frozenset[S], S]] = {
    "send_to_hospital": (frozenset({S.SUBMITTED}), S.PENDING_HOSPITAL_REVIEW),
    "accept": (frozenset({S.PENDING_HOSPITAL_REVIEW}), S.ACCEPTED),
    "decline": (frozenset({S.PENDING_HOSPITAL_REVIEW}), S.DECLINED),
    "complete": (frozenset({S.ACCEPTED}), S.COMPLETED),
    "cancel": (frozenset({S.SUBMITTED, S.PENDING_HOSPITAL_REVIEW, S.ACCEPTED}), S.CANCELLED),
    "expire": (frozenset({S.SUBMITTED, S.PENDING_HOSPITAL_REVIEW}), S.EXPIRED),
}
CLOSED_STATUSES = frozenset(set(S) - ACTIVE_STATUSES)
_AUDIT_ACTIONS = {
    "send_to_hospital": AuditAction.EMERGENCY_HOSPITAL_SELECTED,
    "accept": AuditAction.EMERGENCY_ACCEPTED,
    "decline": AuditAction.EMERGENCY_DECLINED,
    "complete": AuditAction.EMERGENCY_COMPLETED,
    "cancel": AuditAction.EMERGENCY_CANCELLED,
    "expire": AuditAction.EMERGENCY_EXPIRED,
}


def _now() -> datetime:
    return datetime.now(UTC)


def _expiry() -> datetime:
    return _now() + timedelta(minutes=get_settings().emergency_request_expiry_minutes)


def _request_number() -> str:
    suffix = "".join(secrets.choice(REQUEST_NUMBER_ALPHABET) for _ in range(6))
    return f"ER-{_now():%y%m%d}-{suffix}"


def _not_found() -> NotFoundError:
    return NotFoundError("Emergency request not found.", code="emergency_request_not_found")


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def _record(
    db: Session,
    request: EmergencyRequest,
    previous: S | None,
    actor: User | None,
    reason: str | None,
) -> None:
    db.add(
        EmergencyRequestHistory(
            emergency_request_id=request.id,
            previous_status=previous,
            new_status=request.status,
            changed_by=actor.id if actor else None,
            actor_role=actor.role if actor else None,
            change_reason=reason,
        )
    )


def _ambulance_info(db: Session, request: EmergencyRequest) -> AmbulanceInfo:
    from app.modules.ambulances.assignments import assignment_ref_for_request

    ref = assignment_ref_for_request(db, request.id)
    return AmbulanceInfo(
        requested_at=request.ambulance_requested_at,
        assignment_id=ref[0] if ref else None,
        assignment_status=ref[1].value if ref else None,
    )


def _publish(
    db: Session, request: EmergencyRequest, previous: S | None, *, created: bool = False
) -> None:
    """Call only after ``db.commit()``: real-time notice to the patient and the
    assigned hospital (ids and status only, never medical details)."""
    patient_user_id = db.scalar(select(Patient.user_id).where(Patient.id == request.patient_id))
    if patient_user_id is not None:
        events.emergency_request_changed(
            request, patient_user_id, previous_status=previous, created=created
        )


def _transition(
    db: Session, request: EmergencyRequest, action: str, actor: User | None, reason: str | None
) -> None:
    sources, target = TRANSITIONS[action]
    if request.status not in sources:
        raise ConflictError(
            f"This request is '{request.status.value}', so '{action}' is not possible.",
            code="invalid_status_transition",
            details={"current_status": request.status.value, "action": action},
        )
    previous = request.status
    request.status = target
    if target in CLOSED_STATUSES:
        request.closed_at = _now()
    _record(db, request, previous, actor, reason)
    # Status and categories only: never the description, symptoms or reasons.
    audit.record(
        db,
        _AUDIT_ACTIONS[action],
        actor=actor,
        resource_type="emergency_request",
        resource_id=request.id,
        hospital_ids=(request.hospital_id,),
        description=f"Emergency request {request.request_number}: {previous.value} -> "
        f"{target.value}.",
        metadata={"previous_status": previous.value, "status": target.value},
    )


def _expire_if_overdue(db: Session, request: EmergencyRequest) -> bool:
    """For a locked request: move it to ``expired`` if its time ran out."""
    if (
        request.status in TRANSITIONS["expire"][0]
        and request.expires_at is not None
        and request.expires_at <= _now()
    ):
        minutes = get_settings().emergency_request_expiry_minutes
        reason = (
            f"No hospital response within {minutes} minutes."
            if request.status is S.PENDING_HOSPITAL_REVIEW
            else f"No hospital was selected within {minutes} minutes."
        )
        _transition(db, request, "expire", None, reason)
        return True
    return False


def _expire_overdue(db: Session, *scope: ColumnElement[bool]) -> None:
    """Lazily expire overdue open requests within a scope (one patient or hospital)."""
    overdue = db.scalars(
        select(ER)
        .where(
            ER.status.in_(TRANSITIONS["expire"][0]),
            ER.expires_at.is_not(None),
            ER.expires_at <= _now(),
            *scope,
        )
        .with_for_update(skip_locked=True)
    ).all()
    if overdue:
        previous = {request.id: request.status for request in overdue}
        expired = [request for request in overdue if _expire_if_overdue(db, request)]
        db.commit()
        for request in expired:
            _publish(db, request, previous[request.id])
        logger.info("Expired %d overdue emergency request(s)", len(overdue))


def _raise_if_expired(db: Session, request: EmergencyRequest) -> None:
    previous = request.status
    if _expire_if_overdue(db, request):
        db.commit()
        _publish(db, request, previous)
        raise ConflictError(
            "This request has expired because nobody responded in time.",
            code="emergency_request_expired",
        )


def _approved_hospital(db: Session, hospital_id: uuid.UUID) -> Hospital:
    hospital = db.scalar(
        select(Hospital).where(
            Hospital.id == hospital_id,
            Hospital.verification_status == HospitalVerificationStatus.APPROVED,
            Hospital.is_active,
        )
    )
    if hospital is None:  # unapproved, inactive and unknown hospitals look the same
        raise AppError(
            "Choose an approved hospital listed on HealthGrid.", code="hospital_not_available"
        )
    return hospital


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------


def _age(birth: date | None) -> int | None:
    if birth is None:
        return None
    today = date.today()
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def _active_count(db: Session, patient_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(ER)
            .where(ER.patient_id == patient_id, ER.status.in_(ACTIVE_STATUSES))
        )
        or 0
    )


def _by_idempotency_key(db: Session, patient_id: uuid.UUID, key: str) -> EmergencyRequest | None:
    return db.scalar(select(ER).where(ER.patient_id == patient_id, ER.idempotency_key == key))


def create_request(
    db: Session, user: User, data: EmergencyRequestCreate, *, idempotency_key: str | None
) -> tuple[EmergencyRequest, bool]:
    """Returns ``(request, created)``. A retried submission with the same
    ``Idempotency-Key`` returns the original request with ``created=False``."""
    patient = get_patient(db, user.id)
    if idempotency_key:
        existing = _by_idempotency_key(db, patient.id, idempotency_key)
        if existing is not None:
            return existing, False
    rate_limit.hit(
        "emergency-create:user",
        str(user.id),
        limit=CREATE_LIMIT_PER_USER[0],
        window_seconds=CREATE_LIMIT_PER_USER[1],
    )
    _expire_overdue(db, ER.patient_id == patient.id)
    max_active = get_settings().emergency_max_active_requests
    if _active_count(db, patient.id) >= max_active:
        raise ConflictError(
            f"You already have {max_active} open requests. Cancel or close one first.",
            code="too_many_active_requests",
        )
    hospital = _approved_hospital(db, data.hospital_id) if data.hospital_id else None

    for attempt in range(3):  # request numbers are random: retry on the rare collision
        request = EmergencyRequest(
            id=uuid.uuid4(),
            request_number=_request_number(),
            patient_id=patient.id,
            request_type=data.request_type,
            priority=data.priority,
            status=S.SUBMITTED,
            description=data.description,
            symptoms_summary=data.symptoms_summary,
            additional_info=data.additional_info,
            required_resources=[category.value for category in data.required_resources],
            patient_location=point(data.location.latitude, data.location.longitude),
            location_address=data.location_address,
            contact_phone=data.contact_phone,
            shares_medical_info=data.share_medical_info,
            idempotency_key=idempotency_key,
            expires_at=_expiry(),
        )
        if data.share_medical_info:  # explicit consent: snapshot of the profile
            request.shared_age_years = _age(patient.date_of_birth)
            request.shared_sex = patient.sex
            request.shared_blood_group = patient.blood_group
            request.shared_medical_notes = patient.medical_notes
        db.add(request)
        try:
            db.flush()
            _record(db, request, None, user, "Request submitted by the patient.")
            audit.record(
                db,
                AuditAction.EMERGENCY_CREATED,
                actor=user,
                resource_type="emergency_request",
                resource_id=request.id,
                hospital_ids=(hospital.id if hospital else None,),
                description=f"Emergency request {request.request_number} submitted.",
                metadata={
                    "request_type": request.request_type.value,
                    "priority_patient_reported": request.priority.value,
                    "required_resources": list(request.required_resources),
                    "shares_profile": bool(data.share_medical_info),
                },
            )
            if hospital is not None:
                request.hospital_id = hospital.id
                _transition(db, request, "send_to_hospital", user, f"Sent to {hospital.name}.")
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            constraint = violated_constraint(exc)
            if constraint == "uq_emergency_requests_patient_idempotency" and idempotency_key:
                existing = _by_idempotency_key(db, patient.id, idempotency_key)
                if existing is not None:  # a parallel retry won the race
                    return existing, False
            if constraint == "uq_emergency_requests_request_number" and attempt < 2:
                continue
            raise
        db.refresh(request)
        _publish(db, request, None, created=True)
        # Never log descriptions or symptoms: ids only.
        logger.info(
            "Emergency request created id=%s hospital_id=%s", request.id, request.hospital_id
        )
        return request, True
    raise AssertionError("unreachable")  # pragma: no cover


def _hospital_refs(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, HospitalRef]:
    if not ids:
        return {}
    hospitals = db.scalars(select(Hospital).where(Hospital.id.in_(ids))).all()
    return {
        h.id: HospitalRef(
            id=h.id,
            name=h.name,
            city=h.city,
            address_line=h.address_line,
            phone=h.phone,
            emergency_phone=h.emergency_phone,
        )
        for h in hospitals
    }


def _summary(request: EmergencyRequest, hospital: HospitalRef | None) -> dict[str, Any]:
    return {
        "id": request.id,
        "request_number": request.request_number,
        "request_type": request.request_type,
        "priority": request.priority,
        "status": request.status,
        "hospital": hospital,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
        "expires_at": request.expires_at if request.status in TRANSITIONS["expire"][0] else None,
        "is_active": request.status in ACTIVE_STATUSES,
    }


def _history(
    db: Session, request: EmergencyRequest, *, viewer: UserRole
) -> list[StatusHistoryEntry]:
    rows = db.execute(
        select(EmergencyRequestHistory, User.full_name)
        .outerjoin(User, User.id == EmergencyRequestHistory.changed_by)
        .where(EmergencyRequestHistory.emergency_request_id == request.id)
        .order_by(EmergencyRequestHistory.created_at, EmergencyRequestHistory.id)
    ).all()
    entries = []
    for entry, name in rows:
        if entry.actor_role is None:
            label = "System"
        elif entry.actor_role is UserRole.PATIENT:
            label = "You" if viewer is UserRole.PATIENT else "Patient"
        else:  # hospital staff: names stay inside the hospital
            label = name if viewer is UserRole.HOSPITAL_ADMIN and name else "Hospital"
        entries.append(
            StatusHistoryEntry(
                id=entry.id,
                previous_status=entry.previous_status,
                new_status=entry.new_status,
                actor_role=entry.actor_role,
                actor_label=label,
                change_reason=entry.change_reason,
                created_at=entry.created_at,
            )
        )
    return entries


def _patient_actions(request: EmergencyRequest) -> list[PatientAction]:
    actions: list[PatientAction] = []
    if request.status in TRANSITIONS["cancel"][0]:
        actions.append("cancel")
    if request.status is S.SUBMITTED:
        actions.append("select_hospital")
    return actions


def _patient_detail(db: Session, request: EmergencyRequest) -> EmergencyRequestDetail:
    refs = _hospital_refs(db, {request.hospital_id} if request.hospital_id else set())
    return EmergencyRequestDetail(
        **_summary(request, refs.get(request.hospital_id) if request.hospital_id else None),
        description=request.description,
        symptoms_summary=request.symptoms_summary,
        additional_info=request.additional_info,
        required_resources=[ResourceCategory(value) for value in request.required_resources],
        latitude=request.latitude,
        longitude=request.longitude,
        location_address=request.location_address,
        contact_phone=request.contact_phone,
        shares_medical_info=request.shares_medical_info,
        hospital_note=request.hospital_note,
        decline_reason=request.decline_reason,
        cancellation_reason=request.cancellation_reason,
        responded_at=request.responded_at,
        closed_at=request.closed_at,
        cancelled_at=request.cancelled_at,
        allowed_actions=_patient_actions(request),
        ambulance=_ambulance_info(db, request),
        history=_history(db, request, viewer=UserRole.PATIENT),
    )


def _own_request(
    db: Session, patient: Patient, request_id: uuid.UUID, *, for_update: bool = False
) -> EmergencyRequest:
    statement = select(ER).where(ER.id == request_id, ER.patient_id == patient.id)
    if for_update:
        statement = statement.with_for_update()
    request = db.scalar(statement)
    if request is None:
        raise _not_found()
    return request


def detail_for_patient(
    db: Session, user: User, request: EmergencyRequest
) -> EmergencyRequestDetail:
    return _patient_detail(db, request)


def list_own(
    db: Session,
    user: User,
    params: PageParams,
    *,
    group: StatusGroup = "all",
    status: S | None = None,
) -> Page[EmergencyRequestSummary]:
    patient = get_patient(db, user.id)
    _expire_overdue(db, ER.patient_id == patient.id)
    statement = select(ER).where(ER.patient_id == patient.id)
    if group == "active":
        statement = statement.where(ER.status.in_(ACTIVE_STATUSES))
    elif group == "closed":
        statement = statement.where(ER.status.in_(CLOSED_STATUSES))
    if status is not None:
        statement = statement.where(ER.status == status)
    total = count_rows(db, statement)
    requests = db.scalars(
        statement.order_by(ER.created_at.desc(), ER.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    refs = _hospital_refs(db, {r.hospital_id for r in requests if r.hospital_id})
    items = [
        EmergencyRequestSummary(**_summary(r, refs.get(r.hospital_id) if r.hospital_id else None))
        for r in requests
    ]
    return build_page(items, total, params)


def get_own(db: Session, user: User, request_id: uuid.UUID) -> EmergencyRequestDetail:
    patient = get_patient(db, user.id)
    _expire_overdue(db, ER.patient_id == patient.id, ER.id == request_id)
    return _patient_detail(db, _own_request(db, patient, request_id))


def history_own(db: Session, user: User, request_id: uuid.UUID) -> list[StatusHistoryEntry]:
    patient = get_patient(db, user.id)
    return _history(db, _own_request(db, patient, request_id), viewer=UserRole.PATIENT)


def cancel_own(
    db: Session, user: User, request_id: uuid.UUID, data: CancelRequest
) -> EmergencyRequestDetail:
    patient = get_patient(db, user.id)
    request = _own_request(db, patient, request_id, for_update=True)
    _raise_if_expired(db, request)
    previous = request.status
    # Stage 7: an ambulance on the way is called off in the same transaction; once the
    # patient is on board the request cannot be cancelled (409).
    from app.modules.ambulances import assignments as ambulance_assignments

    trip = ambulance_assignments.cancel_for_emergency_cancellation(db, request, user)
    _transition(db, request, "cancel", user, data.reason or "Cancelled by the patient.")
    request.cancelled_at = _now()
    request.cancellation_reason = data.reason
    db.commit()
    _publish(db, request, previous)
    if trip is not None:
        ambulance_assignments.publish_change(db, trip[0], trip[1])
    logger.info("Emergency request cancelled by patient id=%s", request.id)
    return _patient_detail(db, request)


def select_hospital(
    db: Session, user: User, request_id: uuid.UUID, data: SelectHospitalRequest
) -> EmergencyRequestDetail:
    """Send an unassigned request to an approved hospital (submitted -> pending review)."""
    patient = get_patient(db, user.id)
    request = _own_request(db, patient, request_id, for_update=True)
    _raise_if_expired(db, request)
    hospital = _approved_hospital(db, data.hospital_id)
    if request.status is not S.SUBMITTED:
        raise ConflictError(
            "A hospital can be chosen only while the request is not yet sent.",
            code="invalid_status_transition",
            details={"current_status": request.status.value, "action": "select_hospital"},
        )
    request.hospital_id = hospital.id
    request.expires_at = _expiry()  # the hospital gets the full response window
    _transition(db, request, "send_to_hospital", user, f"Sent to {hospital.name}.")
    db.commit()
    _publish(db, request, S.SUBMITTED)
    return _patient_detail(db, request)


# ---------------------------------------------------------------------------
# Hospitals (requests sent to the caller's own hospital only)
# ---------------------------------------------------------------------------


def _hospital_scope(user: User) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    # Unassigned (submitted) requests are never visible to hospitals.
    return ER.hospital_id == user.hospital_id, ER.status != S.SUBMITTED


def _own_hospital_request(
    db: Session, user: User, request_id: uuid.UUID, *, for_update: bool = False
) -> EmergencyRequest:
    statement = select(ER).where(ER.id == request_id, *_hospital_scope(user))
    if for_update:
        statement = statement.with_for_update()
    request = db.scalar(statement)
    if request is None:
        raise _not_found()
    return request


def _distance_km(db: Session, request: EmergencyRequest) -> float:
    meters = db.scalar(
        select(func.ST_Distance(ER.patient_location, Hospital.location))
        .join(Hospital, Hospital.id == ER.hospital_id)
        .where(ER.id == request.id)
    )
    return round((meters or 0) / 1000, 2)


def _hospital_actions(request: EmergencyRequest) -> list[HospitalAction]:
    if request.status is S.PENDING_HOSPITAL_REVIEW:
        return ["accept", "decline"]
    if request.status is S.ACCEPTED:
        return ["complete"]
    return []


def _hospital_detail(db: Session, request: EmergencyRequest) -> HospitalRequestDetail:
    patient_name = db.scalar(
        select(User.full_name)
        .join(Patient, Patient.user_id == User.id)
        .where(Patient.id == request.patient_id)
    )
    shared = (
        SharedMedicalInfo(
            age_years=request.shared_age_years,
            sex=request.shared_sex,
            blood_group=request.shared_blood_group,
            medical_notes=request.shared_medical_notes,
        )
        if request.shares_medical_info
        else None
    )
    return HospitalRequestDetail(
        id=request.id,
        request_number=request.request_number,
        request_type=request.request_type,
        priority=request.priority,
        status=request.status,
        patient_name=patient_name or "Patient",
        required_resources=[ResourceCategory(value) for value in request.required_resources],
        distance_km=_distance_km(db, request),
        created_at=request.created_at,
        updated_at=request.updated_at,
        expires_at=request.expires_at if request.status is S.PENDING_HOSPITAL_REVIEW else None,
        description=request.description,
        symptoms_summary=request.symptoms_summary,
        additional_info=request.additional_info,
        patient=PatientContact(
            full_name=patient_name or "Patient", contact_phone=request.contact_phone
        ),
        latitude=request.latitude,
        longitude=request.longitude,
        location_address=request.location_address,
        shared_medical_info=shared,
        hospital_note=request.hospital_note,
        decline_reason=request.decline_reason,
        cancellation_reason=request.cancellation_reason,
        responded_at=request.responded_at,
        closed_at=request.closed_at,
        allowed_actions=_hospital_actions(request),
        ambulance=_ambulance_info(db, request),
        history=_history(db, request, viewer=UserRole.HOSPITAL_ADMIN),
    )


def list_for_hospital(
    db: Session, user: User, params: PageParams, *, status: S | None = None
) -> Page[HospitalRequestSummary]:
    scope = _hospital_scope(user)
    _expire_overdue(db, *scope)
    statement = (
        select(
            ER,
            User.full_name,
            func.ST_Distance(ER.patient_location, Hospital.location).label("distance_m"),
        )
        .join(Patient, Patient.id == ER.patient_id)
        .join(User, User.id == Patient.user_id)
        .join(Hospital, Hospital.id == ER.hospital_id)
        .where(*scope)
    )
    if status is not None:
        statement = statement.where(ER.status == status)
    total = count_rows(db, statement)
    # Waiting requests first, then patient-reported urgency, newest first within those.
    status_order = case(
        (ER.status == S.PENDING_HOSPITAL_REVIEW, 0), (ER.status == S.ACCEPTED, 1), else_=2
    )
    priority_order = case(
        {p: index for index, p in enumerate(EmergencyPriority)}, value=ER.priority
    )
    rows = db.execute(
        statement.order_by(status_order, priority_order, ER.created_at.desc(), ER.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    items = [
        HospitalRequestSummary(
            id=request.id,
            request_number=request.request_number,
            request_type=request.request_type,
            priority=request.priority,
            status=request.status,
            patient_name=name,
            required_resources=[ResourceCategory(v) for v in request.required_resources],
            distance_km=round(distance_m / 1000, 2),
            created_at=request.created_at,
            updated_at=request.updated_at,
            expires_at=request.expires_at if request.status is S.PENDING_HOSPITAL_REVIEW else None,
        )
        for request, name, distance_m in rows
    ]
    return build_page(items, total, params)


def get_for_hospital(db: Session, user: User, request_id: uuid.UUID) -> HospitalRequestDetail:
    _expire_overdue(db, *_hospital_scope(user), ER.id == request_id)
    return _hospital_detail(db, _own_hospital_request(db, user, request_id))


def _respond(
    db: Session, user: User, request_id: uuid.UUID, action: HospitalAction, reason: str | None
) -> EmergencyRequest:
    ensure_hospital_writable(get_own_hospital(db, user))
    request = _own_hospital_request(db, user, request_id, for_update=True)
    _raise_if_expired(db, request)
    _transition(db, request, action, user, reason)
    request.responded_at = _now()
    request.responded_by = user.id
    return request


def accept(
    db: Session, user: User, request_id: uuid.UUID, data: AcceptRequest
) -> HospitalRequestDetail:
    request = _respond(db, user, request_id, "accept", data.note or "Accepted by the hospital.")
    request.hospital_note = data.note
    db.commit()
    _publish(db, request, S.PENDING_HOSPITAL_REVIEW)
    logger.info("Emergency request accepted id=%s hospital_id=%s", request.id, user.hospital_id)
    return _hospital_detail(db, request)


def decline(
    db: Session, user: User, request_id: uuid.UUID, data: DeclineRequest
) -> HospitalRequestDetail:
    request = _respond(db, user, request_id, "decline", data.reason)
    request.decline_reason = data.reason
    db.commit()
    _publish(db, request, S.PENDING_HOSPITAL_REVIEW)
    logger.info("Emergency request declined id=%s hospital_id=%s", request.id, user.hospital_id)
    return _hospital_detail(db, request)


def complete(
    db: Session, user: User, request_id: uuid.UUID, data: CompleteRequest
) -> HospitalRequestDetail:
    from app.modules.ambulances import assignments as ambulance_assignments

    request = _respond(
        db, user, request_id, "complete", data.note or "Marked completed by the hospital."
    )
    ambulance_assignments.ensure_no_active_trip(db, request)
    db.commit()
    _publish(db, request, S.ACCEPTED)
    logger.info("Emergency request completed id=%s hospital_id=%s", request.id, user.hospital_id)
    return _hospital_detail(db, request)
