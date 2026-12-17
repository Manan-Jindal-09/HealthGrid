"""Hospital onboarding, profile management and public hospital queries.

Onboarding rule: a registration always creates a NEW hospital together with its
first administrator, in ONE database transaction. Either both rows (plus the
first verification-history entry) are committed, or nothing is. Nobody can
attach themselves to an existing hospital: the registration number is unique,
and ``users.hospital_id`` is only ever set here, from the new hospital's id.
"""

import logging
import uuid
from datetime import UTC, datetime

from geoalchemy2.elements import WKTElement
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.permissions import UserRole
from app.core.security import hash_password
from app.database.errors import violated_constraint
from app.database.models import (
    Department,
    HealthcareResource,
    Hospital,
    HospitalReviewAction,
    HospitalType,
    HospitalVerificationReview,
    HospitalVerificationStatus,
    OwnershipType,
    Specialist,
    User,
)
from app.modules.auth.service import REGISTER_LIMIT_PER_IP
from app.modules.hospitals.schemas import (
    IDENTITY_FIELDS,
    HospitalPrivate,
    HospitalPublic,
    HospitalRegisterRequest,
    HospitalReviewEntry,
    HospitalUpdateRequest,
    HospitalVerificationOverview,
    ResubmitRequest,
    SortOrder,
)

logger = logging.getLogger("healthgrid.hospitals")

APPROVED = HospitalVerificationStatus.APPROVED
# Before approval the hospital may still correct its identity (name, type, ownership).
IDENTITY_EDITABLE_STATUSES = frozenset(
    {HospitalVerificationStatus.PENDING, HospitalVerificationStatus.CHANGES_REQUESTED}
)


def _now() -> datetime:
    return datetime.now(UTC)


def point(latitude: float, longitude: float) -> WKTElement:
    """WGS84 point. WKT order is (longitude latitude)."""
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


# ---------------------------------------------------------------------------
# Registration (public)
# ---------------------------------------------------------------------------


def _registration_conflict(constraint: str | None) -> ConflictError:
    if constraint == "uq_hospitals_registration_number":
        return ConflictError(
            "A hospital with this registration number is already registered on HealthGrid. "
            "Each hospital can be registered only once.",
            code="registration_number_taken",
        )
    return ConflictError(
        "This email already has a HealthGrid account. A hospital administrator needs "
        "a separate account, for example with a work email address.",
        code="email_already_registered",
    )


def register_hospital(
    db: Session, data: HospitalRegisterRequest, *, client_ip: str
) -> tuple[Hospital, User]:
    rate_limit.hit(
        "register:ip",
        client_ip,
        limit=REGISTER_LIMIT_PER_IP[0],
        window_seconds=REGISTER_LIMIT_PER_IP[1],
    )
    details, admin_input = data.hospital, data.admin
    if db.scalar(select(User.id).where(User.email == admin_input.email)) is not None:
        raise _registration_conflict("uq_users_email")
    if (
        db.scalar(
            select(Hospital.id).where(Hospital.registration_number == details.registration_number)
        )
        is not None
    ):
        raise _registration_conflict("uq_hospitals_registration_number")

    now = _now()
    hospital = Hospital(
        id=uuid.uuid4(),
        name=details.name,
        registration_number=details.registration_number,
        hospital_type=details.hospital_type,
        ownership_type=details.ownership_type,
        description=details.description,
        email=details.email,
        phone=details.phone,
        emergency_phone=details.emergency_phone,
        website=str(details.website) if details.website else None,
        address_line=details.address_line,
        city=details.city,
        state=details.state,
        postal_code=details.postal_code,
        country=details.country,
        location=point(details.latitude, details.longitude),
        open_24_hours=details.open_24_hours,
        operating_hours=details.operating_hours,
        emergency_services_available=details.emergency_services_available,
        verification_status=HospitalVerificationStatus.PENDING,  # never auto-approved
        submitted_at=now,
    )
    admin = User(
        id=uuid.uuid4(),
        email=admin_input.email,
        phone=admin_input.phone,
        password_hash=hash_password(admin_input.password),
        full_name=admin_input.full_name,
        role=UserRole.HOSPITAL_ADMIN,  # assigned by the server, never by the client
        hospital_id=hospital.id,
        terms_accepted_at=now,
    )
    try:
        # One transaction. The explicit flushes fix the insert order
        # (hospital -> admin -> history) because the rows reference each other.
        db.add(hospital)
        db.flush()
        db.add(admin)
        db.flush()
        db.add(
            HospitalVerificationReview(
                hospital_id=hospital.id,
                actor_id=admin.id,
                actor_role=UserRole.HOSPITAL_ADMIN,
                action=HospitalReviewAction.SUBMITTED,
                previous_status=None,
                new_status=HospitalVerificationStatus.PENDING,
            )
        )
        db.commit()
    except IntegrityError as exc:  # a parallel registration won the race
        db.rollback()
        raise _registration_conflict(violated_constraint(exc)) from exc
    db.refresh(hospital)
    logger.info("Hospital registered hospital_id=%s admin_id=%s", hospital.id, admin.id)
    return hospital, admin


# ---------------------------------------------------------------------------
# The caller's own hospital
# ---------------------------------------------------------------------------


def get_own_hospital(db: Session, user: User, *, for_update: bool = False) -> Hospital:
    """The hospital of a hospital admin. ``hospital_id`` comes from the user row."""
    statement = select(Hospital).where(Hospital.id == user.hospital_id)
    if for_update:
        statement = statement.with_for_update()
    hospital = db.scalar(statement)
    if hospital is None:  # impossible while the foreign key exists; defensive
        raise NotFoundError("Your hospital could not be found.", code="hospital_not_found")
    return hospital


def ensure_hospital_writable(hospital: Hospital) -> None:
    """Rejected or deactivated hospitals keep read access but cannot change data."""
    if hospital.verification_status is HospitalVerificationStatus.REJECTED:
        raise PermissionDeniedError(
            "This hospital registration was rejected, so its data can no longer be changed. "
            "Contact HealthGrid support if you believe this is a mistake.",
            code="hospital_rejected",
        )
    if not hospital.is_active:
        raise PermissionDeniedError(
            "This hospital has been deactivated on HealthGrid.", code="hospital_inactive"
        )


def _counts(db: Session, hospital_id: uuid.UUID) -> tuple[int, int, int]:
    departments = db.scalar(
        select(func.count())
        .select_from(Department)
        .where(Department.hospital_id == hospital_id, Department.deleted_at.is_(None))
    )
    specialists = db.scalar(
        select(func.count())
        .select_from(Specialist)
        .where(Specialist.hospital_id == hospital_id, Specialist.deleted_at.is_(None))
    )
    resources = db.scalar(
        select(func.count())
        .select_from(HealthcareResource)
        .where(HealthcareResource.hospital_id == hospital_id)
    )
    return departments or 0, specialists or 0, resources or 0


def private_view(db: Session, hospital: Hospital) -> HospitalPrivate:
    departments, specialists, resources = _counts(db, hospital.id)
    status = hospital.verification_status
    return HospitalPrivate(
        **HospitalPublic.model_validate(hospital).model_dump(),
        registration_number=hospital.registration_number,
        email=hospital.email,
        verification_notes=hospital.verification_notes,
        rejection_reason=hospital.rejection_reason,
        submitted_at=hospital.submitted_at,
        is_active=hospital.is_active,
        created_at=hospital.created_at,
        updated_at=hospital.updated_at,
        identity_editable=status in IDENTITY_EDITABLE_STATUSES,
        profile_editable=status
        not in (HospitalVerificationStatus.UNDER_REVIEW, HospitalVerificationStatus.REJECTED),
        department_count=departments,
        specialist_count=specialists,
        resource_count=resources,
    )


def update_own_hospital(db: Session, user: User, data: HospitalUpdateRequest) -> Hospital:
    hospital = get_own_hospital(db, user, for_update=True)
    ensure_hospital_writable(hospital)
    if hospital.verification_status is HospitalVerificationStatus.UNDER_REVIEW:
        raise ConflictError(
            "Your hospital is being reviewed. The profile can be edited again after the "
            "review decision.",
            code="hospital_under_review",
        )
    changes = data.changes()
    locked = sorted(
        field
        for field in IDENTITY_FIELDS & changes.keys()
        if changes[field] != getattr(hospital, field)
    )
    if locked and hospital.verification_status not in IDENTITY_EDITABLE_STATUSES:
        raise ConflictError(
            "The hospital's name, type and ownership are verified and can no longer be "
            "changed here. Contact HealthGrid support to correct them.",
            code="identity_fields_locked",
            details={"fields": locked},
        )
    latitude, longitude = changes.pop("latitude", None), changes.pop("longitude", None)
    if latitude is not None and longitude is not None:
        hospital.location = point(float(latitude), float(longitude))  # type: ignore[arg-type]
    for field, value in changes.items():
        setattr(hospital, field, value)
    db.commit()
    db.refresh(hospital)  # reload computed latitude/longitude
    logger.info("Hospital profile updated hospital_id=%s by user_id=%s", hospital.id, user.id)
    return hospital


def resubmit_own_hospital(db: Session, user: User, data: ResubmitRequest) -> Hospital:
    """After verification staff requested changes, send the hospital back to the queue."""
    hospital = get_own_hospital(db, user, for_update=True)
    ensure_hospital_writable(hospital)
    if hospital.verification_status is not HospitalVerificationStatus.CHANGES_REQUESTED:
        raise ConflictError(
            "Only a registration with requested changes can be resubmitted.",
            code="invalid_status_transition",
            details={"current_status": hospital.verification_status.value},
        )
    previous = hospital.verification_status
    hospital.verification_status = HospitalVerificationStatus.PENDING
    hospital.submitted_at = _now()
    db.add(
        HospitalVerificationReview(
            hospital_id=hospital.id,
            actor_id=user.id,
            actor_role=user.role,
            action=HospitalReviewAction.RESUBMITTED,
            previous_status=previous,
            new_status=HospitalVerificationStatus.PENDING,
            review_notes=data.note,
        )
    )
    db.commit()
    db.refresh(hospital)
    logger.info("Hospital resubmitted for verification hospital_id=%s", hospital.id)
    return hospital


def review_history(
    db: Session, hospital_id: uuid.UUID, *, show_staff_names: bool
) -> list[HospitalReviewEntry]:
    rows = db.execute(
        select(HospitalVerificationReview, User.full_name)
        .join(User, User.id == HospitalVerificationReview.actor_id)
        .where(HospitalVerificationReview.hospital_id == hospital_id)
        .order_by(HospitalVerificationReview.created_at, HospitalVerificationReview.id)
    ).all()
    entries = []
    for review, actor_name in rows:
        hide = not show_staff_names and review.actor_role is UserRole.VERIFICATION_STAFF
        entries.append(
            HospitalReviewEntry(
                id=review.id,
                action=review.action,
                previous_status=review.previous_status,
                new_status=review.new_status,
                review_notes=review.review_notes,
                rejection_reason=review.rejection_reason,
                actor_role=review.actor_role,
                actor_name=None if hide else actor_name,
                created_at=review.created_at,
            )
        )
    return entries


_NEXT_STEP = {
    HospitalVerificationStatus.PENDING: "Your registration is waiting for a HealthGrid "
    "verification officer. You can already prepare departments, specialists and resources; "
    "they become public after approval.",
    HospitalVerificationStatus.UNDER_REVIEW: "A verification officer is reviewing your "
    "registration. Profile editing is paused until the decision.",
    HospitalVerificationStatus.CHANGES_REQUESTED: "Update your hospital profile as described "
    "in the reviewer's notes, then resubmit it for verification.",
    HospitalVerificationStatus.APPROVED: "Your hospital is verified and visible to patients. "
    "Keep resource availability up to date so it stays fresh.",
    HospitalVerificationStatus.REJECTED: "This registration was rejected. Contact HealthGrid "
    "support if you believe this is a mistake.",
}


def own_verification_overview(db: Session, user: User) -> HospitalVerificationOverview:
    hospital = get_own_hospital(db, user)
    return HospitalVerificationOverview(
        hospital=private_view(db, hospital),
        history=review_history(db, hospital.id, show_staff_names=False),
        next_step=_NEXT_STEP[hospital.verification_status],
    )


# ---------------------------------------------------------------------------
# Public queries: approved, active hospitals only
# ---------------------------------------------------------------------------


def _public_hospitals() -> Select[tuple[Hospital]]:
    return select(Hospital).where(Hospital.verification_status == APPROVED, Hospital.is_active)


def get_public_hospital(db: Session, hospital_id: uuid.UUID) -> Hospital:
    """An approved, active hospital, or 404 (pending/rejected hospitals are not public)."""
    hospital = db.scalar(_public_hospitals().where(Hospital.id == hospital_id))
    if hospital is None:
        raise NotFoundError("Hospital not found.", code="hospital_not_found")
    return hospital


def list_public_hospitals(
    db: Session,
    params: PageParams,
    *,
    q: str | None = None,
    city: str | None = None,
    state: str | None = None,
    hospital_type: HospitalType | None = None,
    ownership_type: OwnershipType | None = None,
    emergency_services: bool | None = None,
    sort: SortOrder = "name",
) -> Page[HospitalPublic]:
    statement = _public_hospitals()
    if q:
        pattern = f"%{q.strip()}%"
        statement = statement.where(or_(Hospital.name.ilike(pattern), Hospital.city.ilike(pattern)))
    if city:
        statement = statement.where(Hospital.city.ilike(city.strip()))
    if state:
        statement = statement.where(Hospital.state.ilike(state.strip()))
    if hospital_type:
        statement = statement.where(Hospital.hospital_type == hospital_type)
    if ownership_type:
        statement = statement.where(Hospital.ownership_type == ownership_type)
    if emergency_services is not None:
        statement = statement.where(Hospital.emergency_services_available.is_(emergency_services))
    total = count_rows(db, statement)
    order = {
        "name": (Hospital.name, Hospital.id),
        "city": (Hospital.city, Hospital.name, Hospital.id),
        "recent": (Hospital.verified_at.desc(), Hospital.id),
    }[sort]
    hospitals = db.scalars(
        statement.order_by(*order).offset(params.offset).limit(params.page_size)
    ).all()
    return build_page([HospitalPublic.model_validate(h) for h in hospitals], total, params)
