"""Hospitals, their departments and specialists, and the hospital verification history.

Ownership model
---------------
Every department, specialist and resource row carries ``hospital_id``. A hospital
admin (``users.hospital_id``) may only touch rows whose ``hospital_id`` equals
their own; the services check this on every request.

Specialists reference their department through the composite foreign key
``(department_id, hospital_id) -> departments (id, hospital_id)``, so the
database itself refuses a specialist whose department belongs to another hospital.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class HospitalType(StrEnum):
    GENERAL = "general_hospital"
    MULTISPECIALTY = "multispecialty_hospital"
    SUPER_SPECIALTY = "super_specialty_hospital"
    CLINIC = "clinic"
    MEDICAL_COLLEGE = "medical_college_hospital"
    GOVERNMENT = "government_hospital"
    OTHER = "other"


class OwnershipType(StrEnum):
    GOVERNMENT = "government"
    PRIVATE = "private"
    TRUST = "trust"
    OTHER = "other"


class HospitalVerificationStatus(StrEnum):
    """pending -> under_review -> approved | rejected | changes_requested;
    changes_requested -> pending when the hospital resubmits."""

    PENDING = "pending"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


class HospitalReviewAction(StrEnum):
    SUBMITTED = "submitted"  # registration (hospital admin)
    REVIEW_STARTED = "review_started"  # verification staff
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"
    RESUBMITTED = "resubmitted"  # hospital admin, after changes were requested


class SpecialistAvailability(StrEnum):
    ON_DUTY = "on_duty"
    ON_CALL = "on_call"
    OFF_DUTY = "off_duty"


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=enum_values)


class Hospital(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hospitals"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Normalised (trimmed, upper-case) official registration number. UNIQUE: one
    # registration can never be claimed by a second hospital record.
    registration_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    hospital_type: Mapped[HospitalType] = mapped_column(
        _enum(HospitalType, "hospital_type"), nullable=False
    )
    ownership_type: Mapped[OwnershipType] = mapped_column(
        _enum(OwnershipType, "hospital_ownership"), nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text)

    # Official contact details. ``email`` is private (verification correspondence);
    # phone numbers and website are shown publicly once the hospital is approved.
    email: Mapped[str] = mapped_column(CITEXT(), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    emergency_phone: Mapped[str | None] = mapped_column(String(32))
    website: Mapped[str | None] = mapped_column(String(255))

    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[str] = mapped_column(String(16), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False, server_default="India")
    # geography(Point, 4326) like patients.default_location. Latitude/longitude are
    # read back with ST_Y/ST_X (see the column properties below), never stored twice.
    location: Mapped[WKBElement] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=False
    )

    open_24_hours: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    operating_hours: Mapped[str | None] = mapped_column(String(255))  # e.g. "OPD Mon-Sat 9-17"
    emergency_services_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    # ----- Verification (changed only by the verification workflow) -----
    verification_status: Mapped[HospitalVerificationStatus] = mapped_column(
        _enum(HospitalVerificationStatus, "hospital_verification_status"),
        nullable=False,
        default=HospitalVerificationStatus.PENDING,
        server_default=HospitalVerificationStatus.PENDING.value,
        index=True,
    )
    # Latest message from verification staff to the hospital (never public).
    verification_notes: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # True only for synthetic demo records (database/seed_data.py). Shown as a label.
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    # Read-only coordinates computed by PostGIS when the row is loaded.
    latitude: Mapped[float] = column_property(func.ST_Y(func.geometry(location)))
    longitude: Mapped[float] = column_property(func.ST_X(func.geometry(location)))

    __table_args__ = (
        CheckConstraint(
            "verification_status <> 'rejected' OR rejection_reason IS NOT NULL",
            name="rejection_has_reason",
        ),
        CheckConstraint(
            "verification_status <> 'approved' OR verified_at IS NOT NULL",
            name="approval_has_timestamp",
        ),
    )

    def __repr__(self) -> str:
        return f"<Hospital id={self.id} status={self.verification_status}>"


class HospitalVerificationReview(Base):
    """Append-only history of every hospital verification step (who, what, when, why).

    A database trigger rejects UPDATE and DELETE on this table (migration 0003).
    """

    __tablename__ = "hospital_verification_reviews"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    # The person who acted: the hospital admin for submissions, verification
    # staff for review decisions.
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    actor_role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), nullable=False)
    action: Mapped[HospitalReviewAction] = mapped_column(
        _enum(HospitalReviewAction, "hospital_review_action"), nullable=False
    )
    previous_status: Mapped[HospitalVerificationStatus | None] = mapped_column(
        _enum(HospitalVerificationStatus, "hospital_verification_status")
    )
    new_status: Mapped[HospitalVerificationStatus] = mapped_column(
        _enum(HospitalVerificationStatus, "hospital_verification_status"), nullable=False
    )
    review_notes: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Department(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "departments"

    hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(CITEXT(), nullable=False)  # case-insensitive
    description: Mapped[str | None] = mapped_column(Text)
    floor_or_location: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # soft delete

    __table_args__ = (
        # Target of the specialists composite foreign key.
        UniqueConstraint("id", "hospital_id", name="uq_departments_id_hospital_id"),
        # One (not deleted) department per name within a hospital.
        Index(
            "uq_departments_hospital_id_name",
            "hospital_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )


class Specialist(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "specialists"

    hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialization: Mapped[str] = mapped_column(String(120), nullable=False)
    qualification: Mapped[str] = mapped_column(String(200), nullable=False)
    experience_years: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    consultation_fee: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # INR
    phone: Mapped[str | None] = mapped_column(String(32))  # private: hospital admins only
    availability_status: Mapped[SpecialistAvailability] = mapped_column(
        _enum(SpecialistAvailability, "specialist_availability"),
        nullable=False,
        default=SpecialistAvailability.OFF_DUTY,
        server_default=SpecialistAvailability.OFF_DUTY.value,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # The department must belong to the same hospital as the specialist.
        ForeignKeyConstraint(
            ["department_id", "hospital_id"],
            ["departments.id", "departments.hospital_id"],
            name="fk_specialists_department_same_hospital",
        ),
        CheckConstraint("experience_years BETWEEN 0 AND 70", name="experience_years_range"),
        CheckConstraint("consultation_fee >= 0", name="consultation_fee_non_negative"),
    )
