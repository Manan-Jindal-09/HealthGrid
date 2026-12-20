"""Centralized audit log (Stage 9).

Operational and security accountability, separate from application logs (which are
technical diagnostics). One row per important action: who (user id and role, or the
system), what (``action``), on what (``resource_type`` / ``resource_id``), which hospitals
it concerns (``hospital_ids``, used for access scoping), the outcome and the request id.

- No foreign keys on ``actor_user_id`` or ``hospital_ids``: rows must survive the deletion
  of the account or hospital they mention.
- Append-only: the ``reject_audit_modification()`` trigger rejects UPDATE and DELETE.
  This protects against application code and ordinary SQL sessions, not against a
  database owner who can drop the trigger.
- ``metadata`` is checked by ``app/modules/audit/service.py``: never passwords, tokens,
  phone numbers, e-mail addresses, coordinates or medical text.
- ``ip_address`` and ``user_agent`` are stored for authentication events only.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    Identity,
    Index,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import enum_values


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # NULL = system
    actor_role: Mapped[UserRole | None] = mapped_column(
        Enum(UserRole, name="user_role", values_callable=enum_values, create_type=False)
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64))
    # Every hospital the event concerns (a destination change can concern three).
    hospital_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), nullable=False, server_default=text("'{}'")
    )
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, server_default="success")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_action_created", "action", "created_at"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
        Index("ix_audit_logs_request_id", "request_id"),
        Index("ix_audit_logs_hospital_ids", "hospital_ids", postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action}>"
