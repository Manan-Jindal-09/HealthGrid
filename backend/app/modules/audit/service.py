"""Write and read the centralized audit log (Stage 9).

Writing
-------
``record(db, ...)`` adds the row to the caller's session: it is committed with the
business change, and a rolled-back change leaves no "success" event. Call it before
``db.commit()``.

``record_separately(...)`` writes in its own short transaction. Use it only for events
that must survive the caller's failure (failed logins, refresh-token reuse, logout,
where no business row is written). It returns ``False`` and logs an error when the row
could not be written; callers never claim the event was recorded in that case.

Metadata guard: keys that look sensitive are refused with ``ValueError`` (a programming
error caught by tests), values must be scalars, short strings, short lists or small
nested objects, and the whole object must stay under 4 KB.

Reading
-------
``list_entries`` scopes rows by role: hospital admins see events that concern their
hospital, verification staff see verification-domain events. Account and session events
(``SECURITY_ACTIONS``) are never returned by the web API; read them with
``python -m app.cli audit-log``. IP addresses and user agents are never returned by the API.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.exceptions import PermissionDeniedError
from app.core.pagination import Page, PageParams, build_page, count_rows
from app.core.permissions import UserRole
from app.core.request_context import current_client, current_request_id
from app.database.connection import SessionLocal
from app.database.models import AuditLog, User
from app.modules.audit.actions import (
    SECURITY_ACTIONS,
    VERIFICATION_ACTIONS,
    AuditAction,
    AuditOutcome,
)
from app.modules.audit.schemas import AuditEntry, AuditFilters

logger = logging.getLogger("healthgrid.audit")

MAX_METADATA_BYTES = 4096
MAX_STRING = 200
MAX_LIST = 25
MAX_DEPTH = 3
# Substrings that must never appear in a metadata key.
SENSITIVE_KEY_PARTS = (
    "password",
    "token",
    "secret",
    "hash",
    "cookie",
    "authorization",
    "ticket",
    "phone",
    "email",
    "description",
    "symptom",
    "medical",
    "note",
    "reason",
    "latitude",
    "longitude",
    "location",
    "coordinate",
    "address",
)

ROLE_LABELS = {
    UserRole.PATIENT: "Patient",
    UserRole.HOSPITAL_ADMIN: "Hospital staff",
    UserRole.AMBULANCE_OPERATOR: "Ambulance crew",
    UserRole.VERIFICATION_STAFF: "HealthGrid verification staff",
}


def _check_value(key: str, value: Any, depth: int) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise ValueError(f"Audit metadata '{key}' is longer than {MAX_STRING} characters.")
        return value
    if isinstance(value, list | tuple | set | frozenset):
        items = list(value)
        if len(items) > MAX_LIST:
            raise ValueError(f"Audit metadata '{key}' has more than {MAX_LIST} items.")
        return [_check_value(key, item, depth + 1) for item in items]
    if isinstance(value, dict):
        if depth >= MAX_DEPTH:
            raise ValueError(f"Audit metadata '{key}' is nested too deeply.")
        return sanitize_metadata(value, depth + 1)
    raise ValueError(f"Audit metadata '{key}' has an unsupported type {type(value).__name__}.")


def sanitize_metadata(metadata: dict[str, Any] | None, depth: int = 0) -> dict[str, Any]:
    """Return a JSON-safe copy, or raise ValueError for anything that could be sensitive."""
    clean: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        lowered = str(key).lower()
        if any(part in lowered for part in SENSITIVE_KEY_PARTS):
            raise ValueError(f"Audit metadata key '{key}' may hold sensitive data.")
        clean[str(key)] = _check_value(str(key), value, depth)
    if depth == 0 and len(json.dumps(clean, default=str)) > MAX_METADATA_BYTES:
        raise ValueError("Audit metadata is larger than 4 KB.")
    return clean


def account_fingerprint(email: str) -> str:
    """Short, non-reversible marker so repeated failed logins for one account can be
    correlated without storing the e-mail address."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:16]


def _build(
    action: AuditAction,
    *,
    actor: User | None,
    actor_user_id: uuid.UUID | None,
    actor_role: UserRole | None,
    resource_type: str,
    resource_id: Any,
    hospital_ids: Iterable[uuid.UUID | None],
    description: str,
    metadata: dict[str, Any] | None,
    outcome: AuditOutcome,
    with_client: bool,
) -> AuditLog:
    ip, agent = current_client() if with_client else (None, None)
    request_id = current_request_id()
    return AuditLog(
        actor_user_id=actor.id if actor is not None else actor_user_id,
        actor_role=actor.role if actor is not None else actor_role,
        action=action.value,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        hospital_ids=sorted({h for h in hospital_ids if h is not None}, key=str),
        outcome=outcome.value,
        description=description[:300],
        details=sanitize_metadata(metadata),
        request_id=request_id if request_id != "-" else None,
        ip_address=ip if ip and ip not in ("testclient", "unknown") else None,
        user_agent=agent,
    )


def record(
    db: Session,
    action: AuditAction,
    *,
    resource_type: str,
    resource_id: Any = None,
    description: str,
    actor: User | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_role: UserRole | None = None,
    hospital_ids: Iterable[uuid.UUID | None] = (),
    metadata: dict[str, Any] | None = None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    with_client: bool = False,
) -> None:
    """Add an audit row to the caller's transaction (committed with the business change).
    ``actor=None`` and no ``actor_user_id`` means a system action."""
    db.add(
        _build(
            action,
            actor=actor,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            resource_type=resource_type,
            resource_id=resource_id,
            hospital_ids=hospital_ids,
            description=description,
            metadata=metadata,
            outcome=outcome,
            with_client=with_client,
        )
    )


def record_separately(
    action: AuditAction,
    *,
    resource_type: str,
    resource_id: Any = None,
    description: str,
    actor_user_id: uuid.UUID | None = None,
    actor_role: UserRole | None = None,
    hospital_ids: Iterable[uuid.UUID | None] = (),
    metadata: dict[str, Any] | None = None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    with_client: bool = True,
) -> bool:
    """Write one audit row in its own transaction. Returns False (and logs an error) if
    the row could not be written."""
    row = _build(
        action,
        actor=None,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        resource_type=resource_type,
        resource_id=resource_id,
        hospital_ids=hospital_ids,
        description=description,
        metadata=metadata,
        outcome=outcome,
        with_client=with_client,
    )
    try:
        with SessionLocal() as db:
            db.add(row)
            db.commit()
    except Exception:  # noqa: BLE001 - reported below, never claimed as recorded
        logger.error("Audit event could not be recorded action=%s", action.value)
        return False
    return True


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _scope(user: User) -> Select[tuple[AuditLog]]:
    statement = select(AuditLog).where(AuditLog.action.not_in([a.value for a in SECURITY_ACTIONS]))
    if user.role is UserRole.HOSPITAL_ADMIN and user.hospital_id is not None:
        return statement.where(AuditLog.hospital_ids.contains([user.hospital_id]))
    if user.role is UserRole.VERIFICATION_STAFF:
        return statement.where(AuditLog.action.in_([a.value for a in VERIFICATION_ACTIONS]))
    raise PermissionDeniedError(
        "You do not have permission to read audit records.", code="permission_denied"
    )


def _actor_label(row: AuditLog, viewer: User) -> str:
    if row.actor_user_id is None:
        return "HealthGrid (automatic)"
    if row.actor_user_id == viewer.id:
        return "You"
    return ROLE_LABELS.get(row.actor_role, "Staff") if row.actor_role else "Staff"


def _entry(row: AuditLog, viewer: User) -> AuditEntry:
    return AuditEntry(
        id=row.id,
        created_at=row.created_at,
        action=row.action,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        actor_role=row.actor_role,
        actor_label=_actor_label(row, viewer),
        outcome=row.outcome,
        description=row.description,
        request_id=row.request_id,
        details=row.details,
    )


def list_entries(
    db: Session, user: User, filters: AuditFilters, params: PageParams
) -> Page[AuditEntry]:
    statement = _scope(user)
    if filters.actor_user_id is not None:
        statement = statement.where(AuditLog.actor_user_id == filters.actor_user_id)
    if filters.action:
        statement = statement.where(AuditLog.action == filters.action)
    if filters.resource_type:
        statement = statement.where(AuditLog.resource_type == filters.resource_type)
    if filters.resource_id:
        statement = statement.where(AuditLog.resource_id == filters.resource_id)
    if filters.request_id:
        statement = statement.where(AuditLog.request_id == filters.request_id)
    if filters.date_from is not None:
        statement = statement.where(AuditLog.created_at >= _day_start(filters.date_from))
    if filters.date_to is not None:  # inclusive: the whole "to" day
        statement = statement.where(
            AuditLog.created_at < _day_start(filters.date_to) + timedelta(days=1)
        )
    total = count_rows(db, statement)
    rows = db.scalars(
        statement.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    return build_page([_entry(row, user) for row in rows], total, params)


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, UTC)


def cli_rows(
    db: Session, *, action: str | None, actor_user_id: uuid.UUID | None, limit: int
) -> list[AuditLog]:
    """Unscoped read for platform operators with server access (management CLI)."""
    statement = select(AuditLog)
    if action:
        statement = statement.where(AuditLog.action == action)
    if actor_user_id is not None:
        statement = statement.where(AuditLog.actor_user_id == actor_user_id)
    return list(db.scalars(statement.order_by(AuditLog.id.desc()).limit(limit)))
