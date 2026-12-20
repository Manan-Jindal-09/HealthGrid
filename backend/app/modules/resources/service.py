"""Healthcare resource management.

Concurrency protection (two administrators updating the same ICU beds at once):

1. ``SELECT ... FOR UPDATE`` locks the resource row for the rest of the
   transaction, so concurrent updates run one after another, never interleaved.
2. Every change quotes the ``version`` the client last saw. After waiting for
   the lock, a request whose version is no longer current gets
   ``409 resource_version_conflict`` instead of silently overwriting the other
   administrator's change (no lost updates).
3. The resource change and its history row are written in ONE transaction:
   both are committed or neither is.
4. PostgreSQL CHECK constraints and the generated ``available_quantity`` column
   make over-allocation impossible even if application code were wrong.
"""

import logging
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.search import LIKE_ESCAPE, exact
from app.database.errors import violated_constraint
from app.database.models import (
    HealthcareResource,
    HealthcareResourceHistory,
    Hospital,
    HospitalVerificationStatus,
    OperationalStatus,
    ResourceCategory,
    ResourceChangeType,
    ResourceDataSource,
    ResourceType,
    ResourceVerificationAction,
    ResourceVerificationReview,
    ResourceVerificationStatus,
    TrackingMode,
    User,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.hospitals.service import (
    ensure_hospital_writable,
    get_own_hospital,
    get_public_hospital,
)
from app.modules.resources.catalogue import CATALOGUE, CATEGORY_LABELS, CATEGORY_ORDER, kind_of
from app.modules.resources.freshness import FreshnessStatus, freshness_filter, freshness_of
from app.modules.resources.schemas import (
    AvailabilityUpdateRequest,
    CatalogueEntry,
    CategorySummary,
    PublicResourceSearchItem,
    ResourceCreateRequest,
    ResourceDetailsUpdateRequest,
    ResourceHistoryEntry,
    ResourceOut,
    ResourcePublic,
    ResourceSummary,
    StaleResource,
    VerificationRequest,
)
from app.realtime import events
from app.realtime.schemas import EventType

logger = logging.getLogger("healthgrid.resources")

R = HealthcareResource
VS = ResourceVerificationStatus
UNIQUE_NAME = "uq_healthcare_resources_hospital_type_name"


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Building responses
# ---------------------------------------------------------------------------


def catalogue() -> list[CatalogueEntry]:
    return [
        CatalogueEntry(
            resource_type=kind.type,
            category=kind.category,
            category_label=CATEGORY_LABELS[kind.category],
            label=kind.label,
            unit=kind.unit,
            tracking_mode=kind.tracking_mode,
            description=kind.description,
            requires_custom_name=kind.requires_custom_name,
        )
        for kind in CATALOGUE.values()
    ]


def to_public(resource: HealthcareResource, *, now: datetime | None = None) -> ResourcePublic:
    counted = resource.tracking_mode is TrackingMode.COUNT
    return ResourcePublic(
        id=resource.id,
        hospital_id=resource.hospital_id,
        resource_type=resource.resource_type,
        category=resource.category,
        tracking_mode=resource.tracking_mode,
        resource_name=resource.resource_name,
        description=resource.description,
        unit=resource.unit,
        total_quantity=resource.total_quantity if counted else None,
        occupied_quantity=resource.occupied_quantity if counted else None,
        available_quantity=resource.available_quantity if counted else None,
        operational_status=resource.operational_status,
        verification_status=resource.verification_status,
        freshness_status=freshness_of(resource.last_updated_at, now=now),
        last_updated_at=resource.last_updated_at,
        last_verified_at=resource.last_verified_at,
        is_simulated=resource.is_simulated,
    )


def _staff_feedback(db: Session, resource_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Latest verification-staff note or dispute reason per resource."""
    if not resource_ids:
        return {}
    review = ResourceVerificationReview
    rows = db.execute(
        select(review.resource_id, review.reason, review.notes)
        .where(
            review.resource_id.in_(resource_ids),
            review.action.in_(
                [ResourceVerificationAction.VERIFIED, ResourceVerificationAction.DISPUTED]
            ),
        )
        .ext(distinct_on(review.resource_id))
        .order_by(review.resource_id, review.created_at.desc(), review.id.desc())
    ).all()
    return {row.resource_id: row.reason or row.notes for row in rows if row.reason or row.notes}


def to_out_many(db: Session, resources: list[HealthcareResource]) -> list[ResourceOut]:
    ids = [resource.id for resource in resources]
    feedback = _staff_feedback(db, ids)
    updater_ids = {r.last_updated_by for r in resources if r.last_updated_by is not None}
    names = (
        dict(db.execute(select(User.id, User.full_name).where(User.id.in_(updater_ids))).all())
        if updater_ids
        else {}
    )
    now = _now()
    out = []
    for r in resources:
        show_feedback = r.verification_status in (VS.VERIFIED, VS.DISPUTED)
        out.append(
            ResourceOut(
                id=r.id,
                hospital_id=r.hospital_id,
                resource_type=r.resource_type,
                category=r.category,
                tracking_mode=r.tracking_mode,
                resource_name=r.resource_name,
                description=r.description,
                unit=r.unit,
                total_quantity=r.total_quantity,
                occupied_quantity=r.occupied_quantity,
                reserved_quantity=r.reserved_quantity,
                out_of_service_quantity=r.out_of_service_quantity,
                available_quantity=r.available_quantity,
                operational_status=r.operational_status,
                verification_status=r.verification_status,
                freshness_status=freshness_of(r.last_updated_at, now=now),
                verification_feedback=feedback.get(r.id) if show_feedback else None,
                data_source=r.data_source,
                last_updated_at=r.last_updated_at,
                last_updated_by_name=names.get(r.last_updated_by),
                last_verified_at=r.last_verified_at,
                version=r.version,
                is_active=r.is_active,
                is_simulated=r.is_simulated,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return out


def to_out(db: Session, resource: HealthcareResource) -> ResourceOut:
    return to_out_many(db, [resource])[0]


# ---------------------------------------------------------------------------
# History (append-only)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Snapshot:
    total: int
    occupied: int
    reserved: int
    out_of_service: int
    available: int
    operational_status: OperationalStatus | None


def _snapshot(resource: HealthcareResource) -> _Snapshot:
    return _Snapshot(
        total=resource.total_quantity,
        occupied=resource.occupied_quantity,
        reserved=resource.reserved_quantity,
        out_of_service=resource.out_of_service_quantity,
        available=resource.available_quantity,
        operational_status=resource.operational_status,
    )


def _record_change(
    db: Session,
    resource: HealthcareResource,
    *,
    previous: _Snapshot | None,
    change_type: ResourceChangeType,
    reason: str,
    actor: User,
) -> None:
    """Append the history row. Call after ``db.flush()`` so the generated
    ``available_quantity`` is current; commit together with the change."""
    db.add(
        HealthcareResourceHistory(
            resource_id=resource.id,
            hospital_id=resource.hospital_id,
            changed_by=actor.id,
            change_type=change_type,
            change_source=ResourceDataSource.HOSPITAL_ADMIN,
            previous_total=previous.total if previous else None,
            new_total=resource.total_quantity,
            previous_occupied=previous.occupied if previous else None,
            new_occupied=resource.occupied_quantity,
            previous_reserved=previous.reserved if previous else None,
            new_reserved=resource.reserved_quantity,
            previous_out_of_service=previous.out_of_service if previous else None,
            new_out_of_service=resource.out_of_service_quantity,
            previous_available=previous.available if previous else None,
            new_available=resource.available_quantity,
            previous_operational_status=previous.operational_status if previous else None,
            new_operational_status=resource.operational_status,
            change_reason=reason,
            resource_version=resource.version,
        )
    )


def record_verification_event(
    db: Session,
    resource: HealthcareResource,
    *,
    actor: User,
    action: ResourceVerificationAction,
    previous_status: ResourceVerificationStatus,
    notes: str | None = None,
    reason: str | None = None,
) -> None:
    db.add(
        ResourceVerificationReview(
            resource_id=resource.id,
            hospital_id=resource.hospital_id,
            actor_id=actor.id,
            actor_role=actor.role,
            action=action,
            previous_status=previous_status,
            new_status=resource.verification_status,
            notes=notes,
            reason=reason,
            resource_version=resource.version,
            total_quantity=resource.total_quantity,
            available_quantity=resource.available_quantity,
            operational_status=resource.operational_status,
        )
    )


def _history_select() -> Select:
    history = HealthcareResourceHistory
    return (
        select(history, R.resource_name, R.resource_type, User.full_name)
        .join(R, R.id == history.resource_id)
        .outerjoin(User, User.id == history.changed_by)
    )


def _history_entry(row) -> ResourceHistoryEntry:  # type: ignore[no-untyped-def]
    history, resource_name, resource_type, changed_by_name = row
    return ResourceHistoryEntry(
        id=history.id,
        resource_id=history.resource_id,
        resource_name=resource_name,
        resource_type=resource_type,
        change_type=history.change_type,
        change_source=history.change_source,
        changed_by_id=history.changed_by,
        changed_by_name=changed_by_name,
        previous_total=history.previous_total,
        new_total=history.new_total,
        previous_occupied=history.previous_occupied,
        new_occupied=history.new_occupied,
        previous_reserved=history.previous_reserved,
        new_reserved=history.new_reserved,
        previous_out_of_service=history.previous_out_of_service,
        new_out_of_service=history.new_out_of_service,
        previous_available=history.previous_available,
        new_available=history.new_available,
        previous_operational_status=history.previous_operational_status,
        new_operational_status=history.new_operational_status,
        change_reason=history.change_reason,
        resource_version=history.resource_version,
        created_at=history.created_at,
    )


def history_page(
    db: Session,
    hospital_id: uuid.UUID,
    params: PageParams,
    *,
    resource_id: uuid.UUID | None = None,
    change_type: ResourceChangeType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[ResourceHistoryEntry]:
    history = HealthcareResourceHistory
    statement = _history_select().where(history.hospital_id == hospital_id)
    if resource_id is not None:
        statement = statement.where(history.resource_id == resource_id)
    if change_type is not None:
        statement = statement.where(history.change_type == change_type)
    if date_from is not None:
        statement = statement.where(
            history.created_at >= datetime.combine(date_from, time.min, UTC)
        )
    if date_to is not None:  # inclusive: the whole "to" day
        end = datetime.combine(date_to, time.min, UTC) + timedelta(days=1)
        statement = statement.where(history.created_at < end)
    total = count_rows(db, statement)
    rows = db.execute(
        statement.order_by(history.created_at.desc(), history.id.desc())
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    return build_page([_history_entry(row) for row in rows], total, params)


# ---------------------------------------------------------------------------
# The caller's own resources
# ---------------------------------------------------------------------------


def _owned(
    db: Session, user: User, resource_id: uuid.UUID, *, for_update: bool = False
) -> HealthcareResource:
    """A resource of the caller's hospital. Other hospitals' resources are reported
    as not found, so their ids cannot be probed."""
    statement = select(R).where(R.id == resource_id, R.hospital_id == user.hospital_id)
    if for_update:
        statement = statement.with_for_update()
    resource = db.scalar(statement)
    if resource is None:
        raise NotFoundError("Resource not found in your hospital.", code="resource_not_found")
    return resource


def _publish(db: Session, resource: HealthcareResource, event_type: EventType) -> None:
    """After a successful commit only: tell connected clients (best effort)."""
    hospital = db.get(Hospital, resource.hospital_id)
    if hospital is not None:
        events.resource_changed(resource, hospital, event_type)


def check_version(resource: HealthcareResource, version: int) -> None:
    if resource.version != version:
        raise ConflictError(
            "This resource was changed by someone else after you loaded it. Reload it and "
            "apply your change again.",
            code="resource_version_conflict",
            details={"current_version": resource.version, "your_version": version},
        )


def _name_conflict() -> ConflictError:
    return ConflictError(
        "Your hospital already has a resource of this type with this name.",
        code="resource_already_exists",
    )


def get_own_resource(db: Session, user: User, resource_id: uuid.UUID) -> ResourceOut:
    return to_out(db, _owned(db, user, resource_id))


def list_own_resources(
    db: Session,
    user: User,
    *,
    category: ResourceCategory | None = None,
    verification_status: ResourceVerificationStatus | None = None,
    freshness: FreshnessStatus | None = None,
    include_inactive: bool = True,
) -> list[ResourceOut]:
    statement = select(R).where(R.hospital_id == user.hospital_id)
    if category is not None:
        statement = statement.where(R.category == category)
    if verification_status is not None:
        statement = statement.where(R.verification_status == verification_status)
    if freshness is not None:
        statement = statement.where(freshness_filter(freshness))
    if not include_inactive:
        statement = statement.where(R.is_active)
    resources = list(db.scalars(statement.order_by(R.category, R.resource_name)).all())
    return to_out_many(db, resources)


def _figures(resource: HealthcareResource) -> dict[str, object]:
    """Capacity figures for audit before/after values (no free text)."""
    if resource.tracking_mode is TrackingMode.STATUS:
        status = resource.operational_status
        return {"operational_status": status.value if status else None}
    return {
        "total": resource.total_quantity,
        "occupied": resource.occupied_quantity,
        "reserved": resource.reserved_quantity,
        "out_of_service": resource.out_of_service_quantity,
        "available": resource.available_quantity,
    }


def _audit(
    db: Session,
    action: AuditAction,
    resource: HealthcareResource,
    user: User,
    description: str,
    metadata: dict[str, object] | None = None,
) -> None:
    audit.record(
        db,
        action,
        actor=user,
        resource_type="resource",
        resource_id=resource.id,
        hospital_ids=(resource.hospital_id,),
        description=description,
        metadata={"resource_type": resource.resource_type.value, **(metadata or {})},
    )


def create_resource(db: Session, user: User, data: ResourceCreateRequest) -> ResourceOut:
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    kind = kind_of(data.resource_type)
    name = data.resource_name or kind.label
    duplicate = db.scalar(
        select(R.id).where(
            R.hospital_id == hospital.id,
            R.resource_type == data.resource_type,
            R.resource_name == name,  # CITEXT: case-insensitive
        )
    )
    if duplicate is not None:
        raise _name_conflict()
    counted = kind.tracking_mode is TrackingMode.COUNT
    now = _now()
    resource = R(
        hospital_id=hospital.id,
        resource_type=data.resource_type,
        category=kind.category,  # derived on the server
        tracking_mode=kind.tracking_mode,
        resource_name=name,
        description=data.description,
        unit=data.unit or kind.unit,
        # Facilities (status tracking) keep every quantity at 0.
        total_quantity=(data.total_quantity or 0) if counted else 0,
        occupied_quantity=(data.occupied_quantity or 0) if counted else 0,
        reserved_quantity=(data.reserved_quantity or 0) if counted else 0,
        out_of_service_quantity=(data.out_of_service_quantity or 0) if counted else 0,
        operational_status=None if counted else data.operational_status,
        verification_status=VS.HOSPITAL_REPORTED,  # never self-verified
        data_source=ResourceDataSource.HOSPITAL_ADMIN,
        last_updated_at=now,
        last_updated_by=user.id,
        version=1,
        is_simulated=hospital.is_simulated,
    )
    db.add(resource)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == UNIQUE_NAME:
            raise _name_conflict() from exc
        raise
    _record_change(
        db,
        resource,
        previous=None,
        change_type=ResourceChangeType.CREATED,
        reason=data.change_reason or "Resource added",
        actor=user,
    )
    _audit(
        db,
        AuditAction.RESOURCE_CREATED,
        resource,
        user,
        f"Resource '{resource.resource_name}' added.",
        {"after": _figures(resource)},
    )
    db.commit()
    logger.info("Resource created resource_id=%s hospital_id=%s", resource.id, hospital.id)
    events.resource_changed(resource, hospital, EventType.RESOURCE_CREATED)
    return to_out(db, resource)


def update_availability(
    db: Session, user: User, resource_id: uuid.UUID, data: AvailabilityUpdateRequest
) -> ResourceOut:
    resource = _owned(db, user, resource_id, for_update=True)  # waits for concurrent updates
    ensure_hospital_writable(get_own_hospital(db, user))
    if not resource.is_active:
        raise ConflictError(
            "Reactivate this resource before updating its availability.", code="resource_inactive"
        )
    check_version(resource, data.version)
    try:
        data.validate_for(resource.tracking_mode)
    except ValueError as exc:
        raise ValidationFailedError(str(exc)) from exc

    previous = _snapshot(resource)
    before = _figures(resource)
    previous_status = resource.verification_status
    if resource.tracking_mode is TrackingMode.COUNT:
        resource.total_quantity = data.total_quantity or 0
        resource.occupied_quantity = data.occupied_quantity or 0
        resource.reserved_quantity = data.reserved_quantity or 0
        resource.out_of_service_quantity = data.out_of_service_quantity or 0
    else:
        resource.operational_status = data.operational_status
    resource.last_updated_at = _now()
    resource.last_updated_by = user.id
    resource.data_source = ResourceDataSource.HOSPITAL_ADMIN
    resource.version += 1

    # Verification covers capacity. A new total is no longer the verified one.
    capacity_changed = resource.total_quantity != previous.total
    reset = capacity_changed and previous_status in (VS.VERIFIED, VS.DISPUTED)
    if reset:
        resource.verification_status = VS.HOSPITAL_REPORTED
    db.flush()  # UPDATE ... RETURNING the generated available_quantity
    _record_change(
        db,
        resource,
        previous=previous,
        change_type=ResourceChangeType.AVAILABILITY_UPDATED,
        reason=data.change_reason,
        actor=user,
    )
    if reset:
        record_verification_event(
            db,
            resource,
            actor=user,
            action=ResourceVerificationAction.RESET,
            previous_status=previous_status,
            notes="Total capacity changed after the last verification decision.",
        )
    _audit(
        db,
        AuditAction.RESOURCE_AVAILABILITY_UPDATED,
        resource,
        user,
        f"Availability of '{resource.resource_name}' updated.",
        {
            "before": before,
            "after": _figures(resource),
            "version": resource.version,
            "verification_reset": reset,
        },
    )
    db.commit()
    logger.info(
        "Resource availability updated resource_id=%s version=%s", resource.id, resource.version
    )
    _publish(db, resource, EventType.RESOURCE_AVAILABILITY_CHANGED)
    return to_out(db, resource)


def update_details(
    db: Session, user: User, resource_id: uuid.UUID, data: ResourceDetailsUpdateRequest
) -> ResourceOut:
    resource = _owned(db, user, resource_id, for_update=True)
    ensure_hospital_writable(get_own_hospital(db, user))
    check_version(resource, data.version)
    sent = data.model_fields_set
    changes = {
        field: getattr(data, field)
        for field in ("resource_name", "description", "unit", "is_active")
        if field in sent and getattr(data, field) != getattr(resource, field)
    }
    if (
        "resource_name" in changes
        and str(changes["resource_name"]).lower() == str(resource.resource_name).lower()
    ):
        changes.pop("resource_name")  # only the letter case differs: CITEXT treats it equal
    if not changes:
        return to_out(db, resource)  # nothing differs: no new version, no history row

    if "is_active" in changes:
        change_type = (
            ResourceChangeType.REACTIVATED
            if changes["is_active"]
            else ResourceChangeType.DEACTIVATED
        )
    else:
        change_type = ResourceChangeType.DETAILS_UPDATED
    previous = _snapshot(resource)
    for field, value in changes.items():
        setattr(resource, field, value)
    resource.version += 1
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == UNIQUE_NAME:
            raise _name_conflict() from exc
        raise
    _record_change(
        db,
        resource,
        previous=previous,
        change_type=change_type,
        reason=data.change_reason,
        actor=user,
    )
    action = {
        ResourceChangeType.REACTIVATED: AuditAction.RESOURCE_REACTIVATED,
        ResourceChangeType.DEACTIVATED: AuditAction.RESOURCE_DEACTIVATED,
    }.get(change_type, AuditAction.RESOURCE_DETAILS_UPDATED)
    _audit(
        db,
        action,
        resource,
        user,
        f"Resource '{resource.resource_name}' {change_type.value.replace('_', ' ')}.",
        {"fields": sorted(changes), "version": resource.version},
    )
    db.commit()
    _publish(db, resource, EventType.RESOURCE_UPDATED)
    return to_out(db, resource)


def request_verification(
    db: Session, user: User, resource_id: uuid.UUID, data: VerificationRequest
) -> ResourceOut:
    resource = _owned(db, user, resource_id, for_update=True)
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    if hospital.verification_status is not HospitalVerificationStatus.APPROVED:
        raise ConflictError(
            "Resources can be verified once your hospital itself is approved.",
            code="hospital_not_approved",
        )
    if not resource.is_active:
        raise ConflictError("Inactive resources cannot be verified.", code="resource_inactive")
    check_version(resource, data.version)
    if resource.verification_status not in (VS.HOSPITAL_REPORTED, VS.DISPUTED):
        raise ConflictError(
            "Verification can be requested only for hospital-reported or disputed resources.",
            code="invalid_status_transition",
            details={"current_status": resource.verification_status.value},
        )
    previous_status = resource.verification_status
    resource.verification_status = VS.PENDING_VERIFICATION
    db.flush()
    record_verification_event(
        db,
        resource,
        actor=user,
        action=ResourceVerificationAction.REQUESTED,
        previous_status=previous_status,
        notes=data.note,
    )
    _audit(
        db,
        AuditAction.RESOURCE_VERIFICATION_REQUESTED,
        resource,
        user,
        f"Verification requested for '{resource.resource_name}'.",
        {"previous_status": previous_status.value, "status": resource.verification_status.value},
    )
    db.commit()
    events.resource_verification_changed(resource, hospital)
    return to_out(db, resource)


def summary(db: Session, user: User) -> ResourceSummary:
    hospital_id = user.hospital_id
    assert hospital_id is not None
    resources = list(db.scalars(select(R).where(R.hospital_id == hospital_id)).all())
    active = [r for r in resources if r.is_active]
    now = _now()
    freshness = {r.id: freshness_of(r.last_updated_at, now=now) for r in active}

    categories = []
    for category in CATEGORY_ORDER:
        members = [r for r in active if r.category is category]
        modes = {r.tracking_mode for r in members}
        categories.append(
            CategorySummary(
                category=category,
                label=CATEGORY_LABELS[category],
                tracking_mode=modes.pop() if len(modes) == 1 else TrackingMode.COUNT,
                resource_count=len(members),
                total_quantity=sum(r.total_quantity for r in members),
                available_quantity=sum(r.available_quantity for r in members),
                operational_count=sum(
                    1 for r in members if r.operational_status is OperationalStatus.OPERATIONAL
                ),
            )
        )

    needs_update = sorted(
        (r for r in active if freshness[r.id] in (FreshnessStatus.STALE, FreshnessStatus.UNKNOWN)),
        key=lambda r: r.last_updated_at or datetime.min.replace(tzinfo=UTC),
    )
    updates = [r.last_updated_at for r in active if r.last_updated_at is not None]
    settings = get_settings()
    return ResourceSummary(
        hospital_id=hospital_id,
        active_resource_count=len(active),
        inactive_resource_count=len(resources) - len(active),
        categories=categories,
        freshness_counts={s: Counter(freshness.values()).get(s, 0) for s in FreshnessStatus},
        verification_counts={s: sum(1 for r in active if r.verification_status is s) for s in VS},
        needs_update=[
            StaleResource(
                id=r.id,
                resource_name=r.resource_name,
                resource_type=r.resource_type,
                freshness_status=freshness[r.id],
                last_updated_at=r.last_updated_at,
            )
            for r in needs_update
        ],
        last_resource_update_at=max(updates) if updates else None,
        recent_changes=history_page(db, hospital_id, PageParams(page=1, page_size=5)).items,
        fresh_within_minutes=settings.resource_fresh_max_minutes,
        stale_after_minutes=settings.resource_aging_max_minutes,
    )


# ---------------------------------------------------------------------------
# Public: active resources of approved hospitals
# ---------------------------------------------------------------------------


def list_public_for_hospital(
    db: Session,
    hospital_id: uuid.UUID,
    *,
    category: ResourceCategory | None = None,
    resource_type: ResourceType | None = None,
) -> list[ResourcePublic]:
    get_public_hospital(db, hospital_id)  # 404 unless approved and active
    statement = select(R).where(R.hospital_id == hospital_id, R.is_active)
    if category is not None:
        statement = statement.where(R.category == category)
    if resource_type is not None:
        statement = statement.where(R.resource_type == resource_type)
    now = _now()
    resources = db.scalars(statement.order_by(R.category, R.resource_name)).all()
    return [to_public(r, now=now) for r in resources]


def public_search(
    db: Session,
    params: PageParams,
    *,
    resource_type: ResourceType | None = None,
    category: ResourceCategory | None = None,
    city: str | None = None,
    state: str | None = None,
    min_available: int | None = None,
    verified_only: bool = False,
    exclude_stale: bool = False,
) -> Page[PublicResourceSearchItem]:
    statement = (
        select(R, Hospital.name, Hospital.city, Hospital.state, Hospital.is_simulated)
        .join(Hospital, Hospital.id == R.hospital_id)
        .where(
            R.is_active,
            Hospital.verification_status == HospitalVerificationStatus.APPROVED,
            Hospital.is_active,
        )
    )
    if resource_type is not None:
        statement = statement.where(R.resource_type == resource_type)
    if category is not None:
        statement = statement.where(R.category == category)
    if city:
        statement = statement.where(Hospital.city.ilike(exact(city), escape=LIKE_ESCAPE))
    if state:
        statement = statement.where(Hospital.state.ilike(exact(state), escape=LIKE_ESCAPE))
    if min_available is not None:
        statement = statement.where(
            R.tracking_mode == TrackingMode.COUNT, R.available_quantity >= min_available
        )
    if verified_only:
        statement = statement.where(R.verification_status == VS.VERIFIED)
    if exclude_stale:
        statement = statement.where(
            ~freshness_filter(FreshnessStatus.STALE), R.last_updated_at.is_not(None)
        )
    total = count_rows(db, statement)
    rows = db.execute(
        statement.order_by(R.last_updated_at.desc().nulls_last(), R.available_quantity.desc(), R.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    now = _now()
    items = [
        PublicResourceSearchItem(
            hospital_id=resource.hospital_id,
            hospital_name=name,
            city=hospital_city,
            state=hospital_state,
            is_simulated_hospital=simulated,
            resource=to_public(resource, now=now),
        )
        for resource, name, hospital_city, hospital_state, simulated in rows
    ]
    return build_page(items, total, params)
