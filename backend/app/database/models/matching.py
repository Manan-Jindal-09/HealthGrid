"""Hospital matching runs (Stage 6).

One row per matching run a patient asks for. The row keeps the criteria used and the
full ranked result as it was at that moment, so a recommendation can be reopened and
explained later. It is a *snapshot*: availability may have changed since, and the
API says so. No patient coordinates or medical text are stored here (the criteria
hold requirement categories and filters only).

Append-only: a database trigger rejects UPDATE and DELETE (migration 0005).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.database.mixins import UUIDPrimaryKeyMixin


class HospitalMatchingRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "hospital_matching_runs"

    emergency_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emergency_requests.id"), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(16), nullable=False)
    # Algorithm version plus a hash of the weights and parameters in force (Stage 9).
    # NULL for runs recorded before the column existed.
    config_version: Mapped[str | None] = mapped_column(String(32))
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    eligible_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    provisional_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    excluded_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ix_hospital_matching_runs_request_generated", "emergency_request_id", "generated_at"
        ),
        Index("ix_hospital_matching_runs_patient_generated", "patient_id", "generated_at"),
    )
