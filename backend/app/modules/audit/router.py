"""Audit log (Stage 9).

    GET /api/audit-logs     hospital admins: events about their hospital;
                            verification staff: verification-domain events.

Read-only: there is no endpoint that changes or deletes an audit record.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.exceptions import PermissionDeniedError
from app.core.openapi import errors
from app.core.pagination import Page, Pagination
from app.core.permissions import Permission, has_permission
from app.database.connection import DbSession
from app.database.models import User
from app.modules.audit import service
from app.modules.audit.schemas import AuditEntry, AuditFilters
from app.modules.auth.dependencies import CurrentUser

router = APIRouter(tags=["audit"])


def _audit_reader(user: CurrentUser) -> User:
    if not (
        has_permission(user.role, Permission.AUDIT_READ_HOSPITAL)
        or has_permission(user.role, Permission.AUDIT_READ_VERIFICATION)
    ):
        raise PermissionDeniedError(
            "You do not have permission to read audit records.", code="permission_denied"
        )
    return user


Reader = Annotated[User, Depends(_audit_reader)]


@router.get(
    "/audit-logs",
    response_model=Page[AuditEntry],
    summary="Audit events I am allowed to see",
    responses=errors(401, 403, 422),
)
def list_audit_logs(
    user: Reader,
    db: DbSession,
    pagination: Pagination,
    actor_user_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    resource_type: Annotated[str | None, Query(max_length=40)] = None,
    resource_id: Annotated[str | None, Query(max_length=64)] = None,
    request_id: Annotated[str | None, Query(max_length=64)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[AuditEntry]:
    """Newest first, at most 100 per page. Actors are shown by role ("You" for your own
    actions). Account and session events are not available here."""
    filters = AuditFilters(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        date_from=date_from,
        date_to=date_to,
    )
    return service.list_entries(db, user, filters, pagination)
