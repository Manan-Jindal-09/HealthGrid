"""Department management for the caller's own hospital, plus the public list.

Deletion is soft (``deleted_at``), like user accounts. A department that still
has active specialists can be neither deactivated nor deleted: reassign or
deactivate those specialists first, so no active specialist ever points at a
hidden department.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import Select, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.search import LIKE_ESCAPE, contains
from app.database.errors import violated_constraint
from app.database.models import Department, Specialist, User
from app.modules.departments.schemas import (
    DepartmentCreateRequest,
    DepartmentOut,
    DepartmentPublic,
    DepartmentUpdateRequest,
)
from app.modules.hospitals.service import (
    ensure_hospital_writable,
    get_own_hospital,
    get_public_hospital,
)

logger = logging.getLogger("healthgrid.departments")

UNIQUE_NAME = "uq_departments_hospital_id_name"


def _name_taken() -> ConflictError:
    return ConflictError(
        "Your hospital already has a department with this name. Reactivate or rename it instead.",
        code="department_name_taken",
    )


def _with_counts() -> Select:
    """Departments plus their specialist counts in ONE query (no N+1)."""
    live = Specialist.deleted_at.is_(None)
    counts = (
        select(
            Specialist.department_id,
            func.count().filter(live).label("total"),
            func.count().filter(live, Specialist.is_active).label("active"),
        )
        .group_by(Specialist.department_id)
        .subquery()
    )
    return select(
        Department,
        func.coalesce(counts.c.total, 0),
        func.coalesce(counts.c.active, 0),
    ).outerjoin(counts, counts.c.department_id == Department.id)


def _to_out(row) -> DepartmentOut:  # type: ignore[no-untyped-def]
    department, total, active = row
    return DepartmentOut(
        id=department.id,
        hospital_id=department.hospital_id,
        name=department.name,
        description=department.description,
        floor_or_location=department.floor_or_location,
        is_active=department.is_active,
        specialist_count=total,
        active_specialist_count=active,
        created_at=department.created_at,
        updated_at=department.updated_at,
    )


def _owned(
    db: Session, user: User, department_id: uuid.UUID, *, for_update: bool = False
) -> Department:
    statement = select(Department).where(
        Department.id == department_id,
        Department.hospital_id == user.hospital_id,
        Department.deleted_at.is_(None),
    )
    if for_update:
        statement = statement.with_for_update()
    department = db.scalar(statement)
    if department is None:
        raise NotFoundError("Department not found in your hospital.", code="department_not_found")
    return department


def _out_by_id(db: Session, department_id: uuid.UUID) -> DepartmentOut:
    return _to_out(db.execute(_with_counts().where(Department.id == department_id)).one())


def _active_specialists(db: Session, department_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Specialist)
            .where(
                Specialist.department_id == department_id,
                Specialist.is_active,
                Specialist.deleted_at.is_(None),
            )
        )
        or 0
    )


def _ensure_no_active_specialists(db: Session, department_id: uuid.UUID, action: str) -> None:
    active = _active_specialists(db, department_id)
    if active:
        raise ConflictError(
            f"This department has {active} active specialist(s). Reassign or deactivate them "
            f"before you {action} the department.",
            code="department_has_active_specialists",
            details={"active_specialists": active},
        )


def list_own(
    db: Session, user: User, *, q: str | None = None, include_inactive: bool = True
) -> list[DepartmentOut]:
    statement = _with_counts().where(
        Department.hospital_id == user.hospital_id, Department.deleted_at.is_(None)
    )
    if q:
        statement = statement.where(Department.name.ilike(contains(q), escape=LIKE_ESCAPE))
    if not include_inactive:
        statement = statement.where(Department.is_active)
    # Active departments first, then by name.
    order = (case((Department.is_active, 0), else_=1), Department.name)
    return [_to_out(row) for row in db.execute(statement.order_by(*order)).all()]


def get_own(db: Session, user: User, department_id: uuid.UUID) -> DepartmentOut:
    return _out_by_id(db, _owned(db, user, department_id).id)


def create(db: Session, user: User, data: DepartmentCreateRequest) -> DepartmentOut:
    hospital = get_own_hospital(db, user)
    ensure_hospital_writable(hospital)
    department = Department(
        hospital_id=hospital.id,  # from the user record, never from the request
        name=data.name,
        description=data.description,
        floor_or_location=data.floor_or_location,
    )
    db.add(department)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == UNIQUE_NAME:
            raise _name_taken() from exc
        raise
    logger.info("Department created department_id=%s hospital_id=%s", department.id, hospital.id)
    return _out_by_id(db, department.id)


def update(
    db: Session, user: User, department_id: uuid.UUID, data: DepartmentUpdateRequest
) -> DepartmentOut:
    ensure_hospital_writable(get_own_hospital(db, user))
    department = _owned(db, user, department_id, for_update=True)
    changes = {field: getattr(data, field) for field in data.model_fields_set}
    if changes.get("is_active") is False and department.is_active:
        _ensure_no_active_specialists(db, department.id, "deactivate")
    for field, value in changes.items():
        setattr(department, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if violated_constraint(exc) == UNIQUE_NAME:
            raise _name_taken() from exc
        raise
    return _out_by_id(db, department.id)


def delete(db: Session, user: User, department_id: uuid.UUID) -> None:
    """Soft delete: hidden everywhere, kept for history. Its name becomes free again."""
    ensure_hospital_writable(get_own_hospital(db, user))
    department = _owned(db, user, department_id, for_update=True)
    _ensure_no_active_specialists(db, department.id, "delete")
    department.is_active = False
    department.deleted_at = datetime.now(UTC)
    db.commit()
    logger.info("Department deleted (soft) department_id=%s", department.id)


def list_public(db: Session, hospital_id: uuid.UUID) -> list[DepartmentPublic]:
    get_public_hospital(db, hospital_id)  # 404 unless approved and active
    rows = db.execute(
        _with_counts()
        .where(
            Department.hospital_id == hospital_id,
            Department.is_active,
            Department.deleted_at.is_(None),
        )
        .order_by(Department.name)
    ).all()
    return [
        DepartmentPublic(
            id=department.id,
            name=department.name,
            description=department.description,
            floor_or_location=department.floor_or_location,
            specialist_count=active,
        )
        for department, _total, active in rows
    ]
