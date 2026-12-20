import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from app.core.permissions import UserRole


@dataclass(frozen=True)
class AuditFilters:
    actor_user_id: uuid.UUID | None = None
    action: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    request_id: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class AuditEntry(BaseModel):
    """One audit event as the web API shows it: actors by role, never by name or id;
    no IP address or user agent."""

    id: int
    created_at: datetime
    action: str
    resource_type: str
    resource_id: str | None
    actor_role: UserRole | None
    actor_label: str
    outcome: str
    description: str
    request_id: str | None
    details: dict[str, Any]
