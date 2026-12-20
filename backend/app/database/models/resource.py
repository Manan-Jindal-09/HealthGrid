"""Healthcare resources (beds, ICU, ventilators, oxygen, equipment, facilities),
their append-only change history and their verification audit trail.

Availability is never accepted from a client:

    available_quantity = total - occupied - reserved - out_of_service

is a PostgreSQL *generated column*, and CHECK constraints keep every quantity
non-negative and the allocations within the total. Even a buggy service or a
manual SQL statement cannot store an inconsistent resource.

Two tracking modes exist, because not every facility is a bed count:

- ``count``: quantities (beds, ventilators, oxygen cylinders, scanners).
- ``status``: an operational status only (emergency department, trauma care,
  blood bank...). Quantities stay 0 and ``operational_status`` is required.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class ResourceCategory(StrEnum):
    GENERAL_BEDS = "general_beds"
    ICU_BEDS = "icu_beds"
    VENTILATORS = "ventilators"
    OXYGEN_SUPPORT = "oxygen_support"
    DIAGNOSTIC_EQUIPMENT = "diagnostic_equipment"
    EMERGENCY_FACILITIES = "emergency_facilities"
    OTHER = "other"


class ResourceType(StrEnum):
    """Specific resource kinds. Labels, units and categories live in
    ``app/modules/resources/catalogue.py``."""

    GENERAL_BED = "general_bed"
    ISOLATION_BED = "isolation_bed"
    ICU_BED = "icu_bed"
    NICU_BED = "nicu_bed"
    VENTILATOR = "ventilator"
    OXYGEN_BED = "oxygen_bed"
    OXYGEN_CYLINDER = "oxygen_cylinder"
    OXYGEN_CONCENTRATOR = "oxygen_concentrator"
    CT_SCANNER = "ct_scanner"
    MRI_SCANNER = "mri_scanner"
    X_RAY = "x_ray"
    ULTRASOUND = "ultrasound"
    EMERGENCY_DEPARTMENT = "emergency_department"
    TRAUMA_CARE = "trauma_care"
    CATH_LAB = "cath_lab"
    BLOOD_BANK = "blood_bank"
    AMBULANCE_SERVICE = "ambulance_service"  # facility record only, not dispatch
    OTHER_EQUIPMENT = "other_equipment"


class TrackingMode(StrEnum):
    COUNT = "count"
    STATUS = "status"


class OperationalStatus(StrEnum):
    OPERATIONAL = "operational"
    LIMITED = "limited"
    UNAVAILABLE = "unavailable"


class ResourceVerificationStatus(StrEnum):
    """Whether verification staff have checked the resource's *capacity* (what it
    is and how many exist). Day-to-day availability is always hospital-reported;
    how recent it is shows in the separate freshness status."""

    HOSPITAL_REPORTED = "hospital_reported"
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    DISPUTED = "disputed"


class ResourceDataSource(StrEnum):
    HOSPITAL_ADMIN = "hospital_admin"
    VERIFICATION_STAFF = "verification_staff"
    EXTERNAL_INTEGRATION = "external_integration"  # reserved for future HL7 FHIR feeds


class ResourceChangeType(StrEnum):
    CREATED = "created"
    AVAILABILITY_UPDATED = "availability_updated"
    DETAILS_UPDATED = "details_updated"
    DEACTIVATED = "deactivated"
    REACTIVATED = "reactivated"


class ResourceVerificationAction(StrEnum):
    REQUESTED = "requested"  # hospital admin asks for verification
    VERIFIED = "verified"  # verification staff
    DISPUTED = "disputed"  # verification staff, with a reason
    RESET = "reset"  # capacity changed after a decision: back to hospital_reported


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=enum_values)


AVAILABLE_QUANTITY_SQL = (
    "total_quantity - occupied_quantity - reserved_quantity - out_of_service_quantity"
)


class HealthcareResource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "healthcare_resources"

    hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    resource_type: Mapped[ResourceType] = mapped_column(
        _enum(ResourceType, "resource_type"), nullable=False
    )
    category: Mapped[ResourceCategory] = mapped_column(
        _enum(ResourceCategory, "resource_category"), nullable=False, index=True
    )
    tracking_mode: Mapped[TrackingMode] = mapped_column(
        _enum(TrackingMode, "resource_tracking_mode"), nullable=False
    )
    resource_name: Mapped[str] = mapped_column(CITEXT(), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)

    total_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    occupied_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reserved_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    out_of_service_quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # Generated by PostgreSQL; read-only for the application.
    available_quantity: Mapped[int] = mapped_column(
        Integer, Computed(AVAILABLE_QUANTITY_SQL, persisted=True)
    )
    operational_status: Mapped[OperationalStatus | None] = mapped_column(
        _enum(OperationalStatus, "resource_operational_status")
    )

    verification_status: Mapped[ResourceVerificationStatus] = mapped_column(
        _enum(ResourceVerificationStatus, "resource_verification_status"),
        nullable=False,
        default=ResourceVerificationStatus.HOSPITAL_REPORTED,
        server_default=ResourceVerificationStatus.HOSPITAL_REPORTED.value,
        index=True,
    )
    data_source: Mapped[ResourceDataSource] = mapped_column(
        _enum(ResourceDataSource, "resource_data_source"),
        nullable=False,
        default=ResourceDataSource.HOSPITAL_ADMIN,
        server_default=ResourceDataSource.HOSPITAL_ADMIN.value,
    )
    # When the availability values were last reported (drives the freshness status).
    last_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    # Optimistic locking: every change must quote the version it was based on.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    __table_args__ = (
        CheckConstraint("total_quantity >= 0", name="total_non_negative"),
        CheckConstraint("occupied_quantity >= 0", name="occupied_non_negative"),
        CheckConstraint("reserved_quantity >= 0", name="reserved_non_negative"),
        CheckConstraint("out_of_service_quantity >= 0", name="out_of_service_non_negative"),
        CheckConstraint(
            "occupied_quantity + reserved_quantity + out_of_service_quantity <= total_quantity",
            name="allocations_within_total",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(tracking_mode = 'count' AND operational_status IS NULL) OR "
            "(tracking_mode = 'status' AND operational_status IS NOT NULL "
            "AND total_quantity = 0 AND occupied_quantity = 0 "
            "AND reserved_quantity = 0 AND out_of_service_quantity = 0)",
            name="tracking_mode_fields",
        ),
        UniqueConstraint(
            "hospital_id",
            "resource_type",
            "resource_name",
            name="uq_healthcare_resources_hospital_type_name",
        ),
    )
    # Fetch generated values (available_quantity, timestamps) with RETURNING.
    __mapper_args__ = {"eager_defaults": True}


class HealthcareResourceHistory(Base):
    """Append-only record of every resource change (old and new values, who, why).

    Written in the same transaction as the change itself. A database trigger
    rejects UPDATE and DELETE on this table (migration 0003).
    """

    __tablename__ = "healthcare_resource_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("healthcare_resources.id"), nullable=False
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    change_type: Mapped[ResourceChangeType] = mapped_column(
        _enum(ResourceChangeType, "resource_change_type"), nullable=False
    )
    change_source: Mapped[ResourceDataSource] = mapped_column(
        _enum(ResourceDataSource, "resource_data_source"), nullable=False
    )
    previous_total: Mapped[int | None] = mapped_column(Integer)
    new_total: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_occupied: Mapped[int | None] = mapped_column(Integer)
    new_occupied: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_reserved: Mapped[int | None] = mapped_column(Integer)
    new_reserved: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_out_of_service: Mapped[int | None] = mapped_column(Integer)
    new_out_of_service: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_available: Mapped[int | None] = mapped_column(Integer)
    new_available: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_operational_status: Mapped[OperationalStatus | None] = mapped_column(
        _enum(OperationalStatus, "resource_operational_status")
    )
    new_operational_status: Mapped[OperationalStatus | None] = mapped_column(
        _enum(OperationalStatus, "resource_operational_status")
    )
    change_reason: Mapped[str] = mapped_column(Text, nullable=False)
    resource_version: Mapped[int] = mapped_column(Integer, nullable=False)  # after the change
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_healthcare_resource_history_resource_created", "resource_id", "created_at"),
        Index("ix_healthcare_resource_history_hospital_created", "hospital_id", "created_at"),
    )


class ResourceVerificationReview(Base):
    """Append-only audit trail of resource verification requests and decisions,
    with a snapshot of the values that were reviewed."""

    __tablename__ = "resource_verification_reviews"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("healthcare_resources.id"), nullable=False, index=True
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    actor_role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), nullable=False)
    action: Mapped[ResourceVerificationAction] = mapped_column(
        _enum(ResourceVerificationAction, "resource_verification_action"), nullable=False
    )
    previous_status: Mapped[ResourceVerificationStatus] = mapped_column(
        _enum(ResourceVerificationStatus, "resource_verification_status"), nullable=False
    )
    new_status: Mapped[ResourceVerificationStatus] = mapped_column(
        _enum(ResourceVerificationStatus, "resource_verification_status"), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)  # required for "disputed"
    resource_version: Mapped[int] = mapped_column(Integer, nullable=False)
    total_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    operational_status: Mapped[OperationalStatus | None] = mapped_column(
        _enum(OperationalStatus, "resource_operational_status")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
