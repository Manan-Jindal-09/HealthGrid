"""Emergency requests submitted by patients and their append-only status history.

HealthGrid is not an emergency medical service. A request asks a hospital for help
and records what the patient reported; ``priority`` is the patient's own urgency
indication, never a clinical triage result.

Status state machine (enforced in ``app/modules/emergencies/service.py``)::

    submitted --select hospital--> pending_hospital_review
    pending_hospital_review --accept--> accepted --complete--> completed
    pending_hospital_review --decline (reason)--> declined
    submitted | pending_hospital_review | accepted --cancel (patient)--> cancelled
    submitted | pending_hospital_review --no response in time--> expired
"""

import uuid
from datetime import datetime
from enum import StrEnum

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values
from app.database.models.patient import BloodGroup, PatientSex


class EmergencyRequestType(StrEnum):
    GENERAL_EMERGENCY = "general_emergency"
    ICU_REQUIREMENT = "icu_requirement"
    HOSPITAL_ADMISSION = "hospital_admission"
    OXYGEN_SUPPORT = "oxygen_support"
    VENTILATOR_SUPPORT = "ventilator_support"
    DIAGNOSTIC_ASSISTANCE = "diagnostic_assistance"
    OTHER = "other"


class EmergencyPriority(StrEnum):
    """Patient-reported urgency. Not a clinical assessment."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EmergencyRequestStatus(StrEnum):
    SUBMITTED = "submitted"
    PENDING_HOSPITAL_REVIEW = "pending_hospital_review"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    EXPIRED = "expired"


ACTIVE_STATUSES = frozenset(
    {
        EmergencyRequestStatus.SUBMITTED,
        EmergencyRequestStatus.PENDING_HOSPITAL_REVIEW,
        EmergencyRequestStatus.ACCEPTED,
    }
)


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=enum_values)


class EmergencyRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "emergency_requests"

    # Short reference shown to people, e.g. "ER-261217-7F3K2Q".
    request_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id"), nullable=False, index=True
    )
    # NULL until the patient chooses a hospital (unassigned requests are visible to
    # no hospital; matching arrives in Stage 6).
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hospitals.id"))
    request_type: Mapped[EmergencyRequestType] = mapped_column(
        _enum(EmergencyRequestType, "emergency_request_type"), nullable=False
    )
    priority: Mapped[EmergencyPriority] = mapped_column(
        _enum(EmergencyPriority, "emergency_priority"), nullable=False
    )
    status: Mapped[EmergencyRequestStatus] = mapped_column(
        _enum(EmergencyRequestStatus, "emergency_request_status"),
        nullable=False,
        default=EmergencyRequestStatus.SUBMITTED,
        server_default=EmergencyRequestStatus.SUBMITTED.value,
    )
    description: Mapped[str | None] = mapped_column(Text)
    symptoms_summary: Mapped[str | None] = mapped_column(Text)
    additional_info: Mapped[str | None] = mapped_column(Text)
    # Resource categories the patient thinks are needed (list of resource_category values).
    required_resources: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    patient_location: Mapped[WKBElement] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=False
    )
    location_address: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False)

    # Medical details shared with the chosen hospital only with explicit consent,
    # copied from the profile at submission (what was shared stays auditable).
    shares_medical_info: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    shared_age_years: Mapped[int | None] = mapped_column(SmallInteger)
    shared_sex: Mapped[PatientSex | None] = mapped_column(_enum(PatientSex, "patient_sex"))
    shared_blood_group: Mapped[BloodGroup | None] = mapped_column(_enum(BloodGroup, "blood_group"))
    shared_medical_notes: Mapped[str | None] = mapped_column(Text)

    # Client-generated key: the same submission retried returns the same request.
    idempotency_key: Mapped[str | None] = mapped_column(String(64))

    hospital_note: Mapped[str | None] = mapped_column(Text)  # from the hospital on accept
    decline_reason: Mapped[str | None] = mapped_column(Text)
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    responded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stage 7: the patient asked for ambulance assistance (dispatch is the hospital's decision).
    ambulance_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    latitude: Mapped[float] = column_property(func.ST_Y(func.geometry(patient_location)))
    longitude: Mapped[float] = column_property(func.ST_X(func.geometry(patient_location)))

    __table_args__ = (
        UniqueConstraint(
            "patient_id", "idempotency_key", name="uq_emergency_requests_patient_idempotency"
        ),
        Index("ix_emergency_requests_patient_created", "patient_id", "created_at"),
        Index("ix_emergency_requests_hospital_status", "hospital_id", "status"),
        Index("ix_emergency_requests_status_expires", "status", "expires_at"),
        CheckConstraint(
            "status IN ('submitted', 'cancelled', 'expired') OR hospital_id IS NOT NULL",
            name="reviewed_requests_have_hospital",
        ),
        CheckConstraint(
            "status <> 'declined' OR decline_reason IS NOT NULL", name="decline_has_reason"
        ),
        CheckConstraint(
            "status <> 'cancelled' OR cancelled_at IS NOT NULL", name="cancel_has_timestamp"
        ),
        CheckConstraint(
            "jsonb_typeof(required_resources) = 'array'", name="required_resources_is_array"
        ),
        CheckConstraint(
            "shared_age_years IS NULL OR shared_age_years BETWEEN 0 AND 130",
            name="shared_age_range",
        ),
    )

    def __repr__(self) -> str:  # never include medical text in logs
        return f"<EmergencyRequest {self.request_number} status={self.status}>"


class EmergencyRequestHistory(Base):
    """Append-only status timeline. A database trigger rejects UPDATE and DELETE."""

    __tablename__ = "emergency_request_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    emergency_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emergency_requests.id"), nullable=False
    )
    previous_status: Mapped[EmergencyRequestStatus | None] = mapped_column(
        _enum(EmergencyRequestStatus, "emergency_request_status")
    )
    new_status: Mapped[EmergencyRequestStatus] = mapped_column(
        _enum(EmergencyRequestStatus, "emergency_request_status"), nullable=False
    )
    # NULL for automatic changes (expiry).
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_role: Mapped[UserRole | None] = mapped_column(_enum(UserRole, "user_role"))
    change_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_emergency_request_history_request_created", "emergency_request_id", "created_at"),
    )
