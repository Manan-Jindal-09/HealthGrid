"""Specialist management for the caller's own hospital, plus the public list.

A specialist must work in an *active* department of the *same* hospital. The
service checks this with a clear error, and the composite foreign key
``(department_id, hospital_id)`` enforces it again inside PostgreSQL.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.search import LIKE_ESCAPE, contains
from app.database.models import Department, Specialist, SpecialistAvailability, User
from app.modules.hospitals.service import (
    ensure_hospital_writable,
    get_own_hospital,
    get_public_hospital,
)
from app.modules.specialists.schemas import (
    SpecialistCreateRequest,
    SpecialistOut,
    SpecialistPublic,
    SpecialistUpdateRequest,
)

logger = logging.getLogger("healthgrid.specialists")


def _select() -> Select:
    return select(Specialist, Department.name, Department.is_active).join(
        Department, Department.id == Specialist.department_id
    )


def _to_out(row) -> SpecialistOut:  # type: ignore[no-untyped-def]
    specialist, department_name, department_active = row
    return SpecialistOut(
        id=specialist.id,
        hospital_id=specialist.hospital_id,
        department_id=specialist.department_id,
        department_name=department_name,
        department_is_active=department_active,
        full_name=specialist.full_name,
        specialization=specialist.specialization,
        qualification=specialist.qualification,
        experience_years=specialist.experience_years,
        consultation_fee=specialist.consultation_fee,
        phone=specialist.phone,
        availability_status=specialist.availability_status,
        is_active=specialist.is_active,
        created_at=specialist.created_at,
        updated_at=specialist.updated_at,
    )


def _out_by_id(db: Session, specialist_id: uuid.UUID) -> SpecialistOut:
    return _to_out(db.execute(_select().where(Specialist.id == specialist_id)).one())


def _owned(
    db: Session, user: User, specialist_id: uuid.UUID, *, for_update: bool = False
) -> Specialist:
    statement = select(Specialist).where(
        Specialist.id == specialist_id,
        Specialist.hospital_id == user.hospital_id,
        Specialist.deleted_at.is_(None),
    )
    if for_update:
        statement = statement.with_for_update()
    specialist = db.scalar(statement)
    if specialist is None:
        raise NotFoundError("Specialist not found in your hospital.", code="specialist_not_found")
    return specialist


def _usable_department(db: Session, user: User, department_id: uuid.UUID) -> Department:
    """An active department of the caller's hospital. Another hospital's department
    gets the same answer as a missing one, so ids cannot be probed."""
    department = db.scalar(
        select(Department).where(
            Department.id == department_id,
            Department.hospital_id == user.hospital_id,
            Department.deleted_at.is_(None),
        )
    )
    if department is None:
        raise AppError("Choose a department of your own hospital.", code="invalid_department")
    if not department.is_active:
        raise AppError(
            "This department is inactive. Choose an active department.",
            code="invalid_department",
        )
    return department


def list_own(
    db: Session,
    user: User,
    params: PageParams,
    *,
    department_id: uuid.UUID | None = None,
    availability_status: SpecialistAvailability | None = None,
    q: str | None = None,
    include_inactive: bool = True,
) -> Page[SpecialistOut]:
    statement = _select().where(
        Specialist.hospital_id == user.hospital_id, Specialist.deleted_at.is_(None)
    )
    if department_id is not None:
        statement = statement.where(Specialist.department_id == department_id)
    if availability_status is not None:
        statement = statement.where(Specialist.availability_status == availability_status)
    if q:
        pattern = contains(q)
        statement = statement.where(
            or_(
                Specialist.full_name.ilike(pattern, escape=LIKE_ESCAPE),
                Specialist.specialization.ilike(pattern, escape=LIKE_ESCAPE),
            )
        )
    if not include_inactive:
        statement = statement.where(Specialist.is_active)
    total = count_rows(db, statement)
    rows = db.execute(
        statement.order_by(Specialist.is_active.desc(), Specialist.full_name, Specialist.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    return build_page([_to_out(row) for row in rows], total, params)


def get_own(db: Session, user: User, specialist_id: uuid.UUID) -> SpecialistOut:
    return _out_by_id(db, _owned(db, user, specialist_id).id)


def create(db: Session, user: User, data: SpecialistCreateRequest) -> SpecialistOut:
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    department = _usable_department(db, user, data.department_id)
    specialist = Specialist(
        hospital_id=hospital.id,
        department_id=department.id,
        full_name=data.full_name,
        specialization=data.specialization,
        qualification=data.qualification,
        experience_years=data.experience_years,
        consultation_fee=data.consultation_fee,
        phone=data.phone,
        availability_status=data.availability_status,
    )
    db.add(specialist)
    db.commit()
    logger.info("Specialist created specialist_id=%s hospital_id=%s", specialist.id, hospital.id)
    return _out_by_id(db, specialist.id)


def update(
    db: Session, user: User, specialist_id: uuid.UUID, data: SpecialistUpdateRequest
) -> SpecialistOut:
    ensure_hospital_writable(get_own_hospital(db, user))
    specialist = _owned(db, user, specialist_id, for_update=True)
    changes = {field: getattr(data, field) for field in data.model_fields_set}
    target_department = changes.get("department_id", specialist.department_id)
    becomes_active = changes.get("is_active", specialist.is_active)
    if "department_id" in changes or (becomes_active and not specialist.is_active):
        # An active specialist always needs an active department of this hospital.
        _usable_department(db, user, target_department)
    for field, value in changes.items():
        setattr(specialist, field, value)
    db.commit()
    return _out_by_id(db, specialist.id)


def delete(db: Session, user: User, specialist_id: uuid.UUID) -> None:
    ensure_hospital_writable(get_own_hospital(db, user))
    specialist = _owned(db, user, specialist_id, for_update=True)
    specialist.is_active = False
    specialist.deleted_at = datetime.now(UTC)
    db.commit()
    logger.info("Specialist deleted (soft) specialist_id=%s", specialist.id)


def list_public(
    db: Session,
    hospital_id: uuid.UUID,
    params: PageParams,
    *,
    department_id: uuid.UUID | None = None,
    availability_status: SpecialistAvailability | None = None,
) -> Page[SpecialistPublic]:
    get_public_hospital(db, hospital_id)
    statement = _select().where(
        Specialist.hospital_id == hospital_id,
        Specialist.is_active,
        Specialist.deleted_at.is_(None),
        Department.is_active,
        Department.deleted_at.is_(None),
    )
    if department_id is not None:
        statement = statement.where(Specialist.department_id == department_id)
    if availability_status is not None:
        statement = statement.where(Specialist.availability_status == availability_status)
    total = count_rows(db, statement)
    rows = db.execute(
        statement.order_by(Specialist.full_name, Specialist.id)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    items = [
        SpecialistPublic(
            id=s.id,
            department_id=s.department_id,
            department_name=department_name,
            full_name=s.full_name,
            specialization=s.specialization,
            qualification=s.qualification,
            experience_years=s.experience_years,
            consultation_fee=s.consultation_fee,
            availability_status=s.availability_status,
        )
        for s, department_name, _active in rows
    ]
    return build_page(items, total, params)
