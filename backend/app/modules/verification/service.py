"""Hospital and resource verification by verification staff.

Hospital state machine (every step is recorded in hospital_verification_reviews):

    pending --start_review--> under_review --approve---------> approved
                                           --reject----------> rejected (reason required)
                                           --request_changes-> changes_requested (notes required)
    changes_requested --resubmit (hospital admin)--> pending

Resource verification (recorded in resource_verification_reviews):

    hospital_reported | disputed --request (hospital admin)--> pending_verification
    pending_verification --verify--> verified
    pending_verification | verified --dispute (reason)--> disputed

Each decision locks the row (SELECT ... FOR UPDATE) and re-checks the current
status, so two reviewers acting at once cannot both succeed.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.permissions import UserRole
from app.core.search import LIKE_ESCAPE, contains
from app.database.models import (
    HealthcareResource,
    Hospital,
    HospitalReviewAction,
    HospitalVerificationReview,
    HospitalVerificationStatus,
    ResourceVerificationAction,
    ResourceVerificationReview,
    ResourceVerificationStatus,
    User,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.hospitals.service import private_view, review_history
from app.modules.resources.service import (
    check_version,
    record_verification_event,
    to_out,
    to_out_many,
)
from app.modules.verification.schemas import (
    AdminContact,
    HospitalReviewDecision,
    HospitalReviewRequest,
    ResourceDecision,
    ResourceQueueItem,
    ResourceReviewDetail,
    ResourceReviewEntry,
    ResourceReviewRequest,
    VerificationHospitalDetail,
    VerificationHospitalItem,
)
from app.realtime import events

logger = logging.getLogger("healthgrid.verification")

HS = HospitalVerificationStatus
VS = ResourceVerificationStatus

OPEN_STATUSES = (HS.PENDING, HS.UNDER_REVIEW)

# action -> (statuses it may start from, resulting status, history action)
HOSPITAL_TRANSITIONS: dict[
    HospitalReviewDecision, tuple[frozenset[HS], HS, HospitalReviewAction]
] = {
    "start_review": (frozenset({HS.PENDING}), HS.UNDER_REVIEW, HospitalReviewAction.REVIEW_STARTED),
    "approve": (frozenset({HS.UNDER_REVIEW}), HS.APPROVED, HospitalReviewAction.APPROVED),
    "reject": (frozenset({HS.UNDER_REVIEW}), HS.REJECTED, HospitalReviewAction.REJECTED),
    "request_changes": (
        frozenset({HS.UNDER_REVIEW}),
        HS.CHANGES_REQUESTED,
        HospitalReviewAction.CHANGES_REQUESTED,
    ),
}

RESOURCE_TRANSITIONS: dict[
    ResourceDecision, tuple[frozenset[VS], VS, ResourceVerificationAction]
] = {
    "verify": (
        frozenset({VS.PENDING_VERIFICATION}),
        VS.VERIFIED,
        ResourceVerificationAction.VERIFIED,
    ),
    "dispute": (
        frozenset({VS.PENDING_VERIFICATION, VS.VERIFIED}),
        VS.DISPUTED,
        ResourceVerificationAction.DISPUTED,
    ),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid_transition(current: str, action: str) -> ConflictError:
    return ConflictError(
        f"The action '{action}' is not possible while the status is '{current}'.",
        code="invalid_status_transition",
        details={"current_status": current, "action": action},
    )


# ---------------------------------------------------------------------------
# Hospitals
# ---------------------------------------------------------------------------


def _hospital(db: Session, hospital_id: uuid.UUID, *, for_update: bool = False) -> Hospital:
    statement = select(Hospital).where(Hospital.id == hospital_id)
    if for_update:
        statement = statement.with_for_update()
    hospital = db.scalar(statement)
    if hospital is None:
        raise NotFoundError("Hospital not found.", code="hospital_not_found")
    return hospital


def list_hospitals(
    db: Session,
    params: PageParams,
    *,
    statuses: list[HS] | None = None,
    q: str | None = None,
) -> Page[VerificationHospitalItem]:
    statement = select(Hospital).where(Hospital.verification_status.in_(statuses or OPEN_STATUSES))
    if q:
        pattern = contains(q)
        statement = statement.where(
            or_(
                Hospital.name.ilike(pattern, escape=LIKE_ESCAPE),
                Hospital.city.ilike(pattern, escape=LIKE_ESCAPE),
                Hospital.registration_number.ilike(pattern, escape=LIKE_ESCAPE),
            )
        )
    total = count_rows(db, statement)
    # Oldest submission first: first come, first served.
    hospitals = db.scalars(
        statement.order_by(Hospital.submitted_at, Hospital.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    items = [
        VerificationHospitalItem(
            id=h.id,
            name=h.name,
            registration_number=h.registration_number,
            hospital_type=h.hospital_type,
            ownership_type=h.ownership_type,
            city=h.city,
            state=h.state,
            verification_status=h.verification_status,
            submitted_at=h.submitted_at,
            verified_at=h.verified_at,
            is_simulated=h.is_simulated,
        )
        for h in hospitals
    ]
    return build_page(items, total, params)


def hospital_detail(db: Session, hospital_id: uuid.UUID) -> VerificationHospitalDetail:
    hospital = _hospital(db, hospital_id)
    admins = db.scalars(
        select(User)
        .where(User.hospital_id == hospital.id, User.role == UserRole.HOSPITAL_ADMIN)
        .order_by(User.created_at)
    ).all()
    allowed = [
        action
        for action, (sources, _, _) in HOSPITAL_TRANSITIONS.items()
        if hospital.verification_status in sources
    ]
    return VerificationHospitalDetail(
        **private_view(db, hospital).model_dump(),
        administrators=[
            AdminContact(
                id=a.id,
                full_name=a.full_name,
                email=a.email,
                phone=a.phone,
                is_active=a.is_active,
                created_at=a.created_at,
            )
            for a in admins
        ],
        allowed_actions=allowed,
    )


def review_hospital(
    db: Session, staff: User, hospital_id: uuid.UUID, data: HospitalReviewRequest
) -> VerificationHospitalDetail:
    hospital = _hospital(db, hospital_id, for_update=True)
    sources, target, history_action = HOSPITAL_TRANSITIONS[data.action]
    current = hospital.verification_status
    if current not in sources:
        raise _invalid_transition(current.value, data.action)

    hospital.verification_status = target
    if data.action == "approve":
        hospital.verified_at = _now()
        hospital.verified_by = staff.id
        hospital.rejection_reason = None
        hospital.verification_notes = data.notes
    elif data.action == "reject":
        hospital.rejection_reason = data.rejection_reason
        hospital.verification_notes = data.notes
    elif data.action == "request_changes":
        hospital.verification_notes = data.notes
    db.add(
        HospitalVerificationReview(
            hospital_id=hospital.id,
            actor_id=staff.id,
            actor_role=staff.role,
            action=history_action,
            previous_status=current,
            new_status=target,
            review_notes=data.notes,
            rejection_reason=data.rejection_reason,
        )
    )
    audit.record(
        db,
        AuditAction.HOSPITAL_VERIFICATION_REVIEWED,
        actor=staff,
        resource_type="hospital",
        resource_id=hospital.id,
        hospital_ids=(hospital.id,),
        description=f"Hospital verification decision: {data.action.replace('_', ' ')}.",
        metadata={
            "decision": data.action,
            "previous_status": current.value,
            "status": target.value,
        },
    )
    db.commit()
    events.hospital_verification_changed(hospital, current, data.action)
    logger.info(
        "Hospital verification %s hospital_id=%s reviewer_id=%s",
        data.action,
        hospital.id,
        staff.id,
    )
    return hospital_detail(db, hospital.id)


def hospital_history(db: Session, hospital_id: uuid.UUID):  # type: ignore[no-untyped-def]
    _hospital(db, hospital_id)
    return review_history(db, hospital_id, show_staff_names=True)


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


def list_resource_queue(
    db: Session, params: PageParams, *, status: VS = VS.PENDING_VERIFICATION
) -> Page[ResourceQueueItem]:
    statement = (
        select(HealthcareResource, Hospital.name, Hospital.city)
        .join(Hospital, Hospital.id == HealthcareResource.hospital_id)
        .where(HealthcareResource.verification_status == status, HealthcareResource.is_active)
    )
    total = count_rows(db, statement)
    rows = db.execute(
        statement.order_by(HealthcareResource.updated_at, HealthcareResource.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    outs = to_out_many(db, [row[0] for row in rows])
    items = [
        ResourceQueueItem(
            hospital_id=resource.hospital_id,
            hospital_name=name,
            hospital_city=city,
            resource=out,
        )
        for (resource, name, city), out in zip(rows, outs, strict=True)
    ]
    return build_page(items, total, params)


def _resource(
    db: Session, resource_id: uuid.UUID, *, for_update: bool = False
) -> HealthcareResource:
    statement = select(HealthcareResource).where(HealthcareResource.id == resource_id)
    if for_update:
        statement = statement.with_for_update()
    resource = db.scalar(statement)
    if resource is None:
        raise NotFoundError("Resource not found.", code="resource_not_found")
    return resource


def _resource_reviews(db: Session, resource_id: uuid.UUID) -> list[ResourceReviewEntry]:
    review = ResourceVerificationReview
    rows = db.execute(
        select(review, User.full_name)
        .join(User, User.id == review.actor_id)
        .where(review.resource_id == resource_id)
        .order_by(review.created_at.desc(), review.id.desc())
    ).all()
    return [
        ResourceReviewEntry(
            id=r.id,
            action=r.action,
            previous_status=r.previous_status,
            new_status=r.new_status,
            notes=r.notes,
            reason=r.reason,
            actor_role=r.actor_role,
            actor_name=name,
            resource_version=r.resource_version,
            total_quantity=r.total_quantity,
            available_quantity=r.available_quantity,
            operational_status=r.operational_status,
            created_at=r.created_at,
        )
        for r, name in rows
    ]


def resource_detail(db: Session, resource_id: uuid.UUID) -> ResourceReviewDetail:
    resource = _resource(db, resource_id)
    hospital = _hospital(db, resource.hospital_id)
    allowed = [
        decision
        for decision, (sources, _, _) in RESOURCE_TRANSITIONS.items()
        if resource.verification_status in sources and resource.is_active
    ]
    return ResourceReviewDetail(
        hospital_id=hospital.id,
        hospital_name=hospital.name,
        hospital_city=hospital.city,
        hospital_verification_status=hospital.verification_status,
        resource=to_out(db, resource),
        reviews=_resource_reviews(db, resource.id),
        allowed_decisions=allowed,
    )


def review_resource(
    db: Session, staff: User, resource_id: uuid.UUID, data: ResourceReviewRequest
) -> ResourceReviewDetail:
    resource = _resource(db, resource_id, for_update=True)
    # The reviewer must have looked at the current values, not an older version.
    check_version(resource, data.version)
    sources, target, action = RESOURCE_TRANSITIONS[data.decision]
    current = resource.verification_status
    if current not in sources or not resource.is_active:
        raise _invalid_transition(current.value, data.decision)
    resource.verification_status = target
    if data.decision == "verify":
        resource.last_verified_at = _now()
        resource.verified_by = staff.id
    db.flush()
    record_verification_event(
        db,
        resource,
        actor=staff,
        action=action,
        previous_status=current,
        notes=data.notes,
        reason=data.reason,
    )
    audit.record(
        db,
        AuditAction.RESOURCE_VERIFICATION_REVIEWED,
        actor=staff,
        resource_type="resource",
        resource_id=resource.id,
        hospital_ids=(resource.hospital_id,),
        description=f"Resource verification decision: {data.decision}.",
        metadata={
            "decision": data.decision,
            "resource_type": resource.resource_type.value,
            "previous_status": current.value,
            "status": target.value,
        },
    )
    db.commit()
    owner = db.get(Hospital, resource.hospital_id)
    if owner is not None:
        events.resource_verification_changed(resource, owner)
    logger.info(
        "Resource verification %s resource_id=%s reviewer_id=%s",
        data.decision,
        resource.id,
        staff.id,
    )
    return resource_detail(db, resource.id)
