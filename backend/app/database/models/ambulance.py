"""Ambulance fleet, operators, dispatch assignments and live location (Stage 7).

Ownership: every ambulance and every operator belongs to one hospital's fleet
(``hospital_id``). A hospital admin dispatches only its own ambulances, and only to
emergency requests its hospital has accepted. Operators are onboarded by invitation
(CLI) and attached to a fleet; they can never pick an ambulance or a request.

Assignment state machine (enforced in ``app/modules/ambulances/assignments.py``)::

    pending_operator_acceptance --accept--> accepted --start--> en_route_to_pickup
        --arrive--> arrived_at_pickup --onboard--> patient_onboard
        --depart--> en_route_to_hospital --arrive--> arrived_at_hospital
        --complete--> completed
    pending_operator_acceptance --reject (reason)--> rejected
    pending .. arrived_at_pickup --cancel (reason)--> cancelled

Destination (Stage 9): ``hospital_id`` is the dispatching hospital, which owns the
ambulance and the trip. ``destination_hospital_id`` is where the ambulance is going; it
starts equal to ``hospital_id`` and changes only through an approved
``destination_change_requests`` row (``app/modules/ambulances/destinations.py``).

Location: ``ambulances.current_location`` keeps only the latest accepted GPS fix;
``ambulance_location_history`` keeps a thinned trail per assignment, deleted after a
retention period (``LOCATION_HISTORY_RETENTION_DAYS``). Locations are recorded only
while an accepted assignment is active and the operator has turned sharing on.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class OperatorStatus(StrEnum):
    AVAILABLE = "available"  # on duty, free
    ASSIGNED = "assigned"  # has a pending or accepted assignment
    ON_TRIP = "on_trip"  # travelling
    OFFLINE = "offline"  # off duty
    SUSPENDED = "suspended"  # set by the hospital admin or platform staff only


class AmbulanceType(StrEnum):
    BLS = "bls"  # Basic Life Support
    ALS = "als"  # Advanced Life Support
    PATIENT_TRANSPORT = "patient_transport"
    OTHER = "other"


class AmbulanceStatus(StrEnum):
    AVAILABLE = "available"
    ASSIGNED = "assigned"
    EN_ROUTE_TO_PICKUP = "en_route_to_pickup"
    AT_PICKUP = "at_pickup"
    TRANSPORTING = "transporting"
    AT_HOSPITAL = "at_hospital"
    OUT_OF_SERVICE = "out_of_service"


class AmbulanceCapability(StrEnum):
    """Equipment recorded by the hospital. Nothing is assumed beyond this list."""

    BASIC_FIRST_AID = "basic_first_aid"
    OXYGEN = "oxygen"
    STRETCHER = "stretcher"
    CARDIAC_MONITOR = "cardiac_monitor"
    DEFIBRILLATOR = "defibrillator"
    ADVANCED_LIFE_SUPPORT = "advanced_life_support"
    WHEELCHAIR_ACCESS = "wheelchair_access"


class AssignmentStatus(StrEnum):
    PENDING_OPERATOR_ACCEPTANCE = "pending_operator_acceptance"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EN_ROUTE_TO_PICKUP = "en_route_to_pickup"
    ARRIVED_AT_PICKUP = "arrived_at_pickup"
    PATIENT_ONBOARD = "patient_onboard"
    EN_ROUTE_TO_HOSPITAL = "en_route_to_hospital"
    ARRIVED_AT_HOSPITAL = "arrived_at_hospital"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


A = AssignmentStatus
CLOSED_ASSIGNMENT_STATUSES = frozenset({A.REJECTED, A.COMPLETED, A.CANCELLED})
ACTIVE_ASSIGNMENT_STATUSES = frozenset(set(A) - CLOSED_ASSIGNMENT_STATUSES)
# Location sharing is allowed only after the operator accepted, until arrival.
TRACKING_STATUSES = frozenset(
    {
        A.ACCEPTED,
        A.EN_ROUTE_TO_PICKUP,
        A.ARRIVED_AT_PICKUP,
        A.PATIENT_ONBOARD,
        A.EN_ROUTE_TO_HOSPITAL,
        A.ARRIVED_AT_HOSPITAL,
    }
)
_ACTIVE_SQL = "status NOT IN ('rejected', 'completed', 'cancelled')"


class DestinationChangeStatus(StrEnum):
    PENDING = "pending"  # waiting for the proposed hospital's review
    APPROVED = "approved"  # destination changed
    REJECTED = "rejected"  # by the proposed hospital or the dispatching hospital
    CANCELLED = "cancelled"  # withdrawn by the requester
    SUPERSEDED = "superseded"  # trip closed or destination changed meanwhile


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=enum_values)


def _geography(*, index: bool = False) -> Geography:
    return Geography(geometry_type="POINT", srid=4326, spatial_index=index)


class AmbulanceOperator(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Operator profile. Name and phone stay on ``users`` (no duplicated personal data)."""

    __tablename__ = "ambulance_operators"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # Fleet the operator works for (set by invitation or the CLI, never by the operator).
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    license_number: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[OperatorStatus] = mapped_column(
        _enum(OperatorStatus, "operator_status"),
        nullable=False,
        default=OperatorStatus.OFFLINE,
        server_default=OperatorStatus.OFFLINE.value,
    )
    suspended_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "status <> 'suspended' OR suspended_reason IS NOT NULL",
            name="suspension_has_reason",
        ),
    )

    def __repr__(self) -> str:
        return f"<AmbulanceOperator id={self.id} status={self.status}>"


class Ambulance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ambulances"

    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False)
    ambulance_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    vehicle_registration_number: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True
    )
    ambulance_type: Mapped[AmbulanceType] = mapped_column(
        _enum(AmbulanceType, "ambulance_type"), nullable=False
    )
    capacity: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    capabilities: Mapped[list[AmbulanceCapability]] = mapped_column(
        ARRAY(_enum(AmbulanceCapability, "ambulance_capability")),
        nullable=False,
        server_default=text("'{}'"),
    )
    status: Mapped[AmbulanceStatus] = mapped_column(
        _enum(AmbulanceStatus, "ambulance_status"),
        nullable=False,
        default=AmbulanceStatus.AVAILABLE,
        server_default=AmbulanceStatus.AVAILABLE.value,
    )
    # One operator crews at most one ambulance at a time (UNIQUE).
    current_operator_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ambulance_operators.id", ondelete="SET NULL"), unique=True
    )
    # Station / parking position entered by the hospital (used when there is no recent GPS).
    base_location: Mapped[WKBElement | None] = mapped_column(_geography())
    # Latest accepted GPS fix, only from an active assignment.
    current_location: Mapped[WKBElement | None] = mapped_column(_geography(index=True))
    location_accuracy_m: Mapped[float | None] = mapped_column(Float)
    location_heading: Mapped[float | None] = mapped_column(Float)
    location_speed_mps: Mapped[float | None] = mapped_column(Float)
    location_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_location_update: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    latitude: Mapped[float | None] = column_property(func.ST_Y(func.geometry(current_location)))
    longitude: Mapped[float | None] = column_property(func.ST_X(func.geometry(current_location)))
    base_latitude: Mapped[float | None] = column_property(func.ST_Y(func.geometry(base_location)))
    base_longitude: Mapped[float | None] = column_property(func.ST_X(func.geometry(base_location)))

    __table_args__ = (
        Index("ix_ambulances_hospital_status", "hospital_id", "status"),
        CheckConstraint("capacity BETWEEN 1 AND 10", name="capacity_range"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "location_accuracy_m IS NULL OR location_accuracy_m >= 0", name="accuracy_non_negative"
        ),
    )

    def __repr__(self) -> str:
        return f"<Ambulance {self.ambulance_number} status={self.status}>"


class AmbulanceAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ambulance_assignments"

    emergency_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emergency_requests.id"), nullable=False
    )
    # Dispatching hospital: owns the ambulance and the trip.
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False)
    # Where the ambulance is going (changes only through an approved destination change).
    destination_hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    destination_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ambulance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ambulances.id"), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambulance_operators.id"), nullable=False
    )
    assigned_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[AssignmentStatus] = mapped_column(
        _enum(AssignmentStatus, "ambulance_assignment_status"),
        nullable=False,
        default=AssignmentStatus.PENDING_OPERATOR_ACCEPTANCE,
        server_default=AssignmentStatus.PENDING_OPERATOR_ACCEPTANCE.value,
    )
    pickup_location: Mapped[WKBElement] = mapped_column(_geography(), nullable=False)
    destination_location: Mapped[WKBElement] = mapped_column(_geography(), nullable=False)
    required_capabilities: Mapped[list[AmbulanceCapability]] = mapped_column(
        ARRAY(_enum(AmbulanceCapability, "ambulance_capability")),
        nullable=False,
        server_default=text("'{}'"),
    )
    dispatch_note: Mapped[str | None] = mapped_column(Text)  # for the operator, no medical text
    respond_by: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at_pickup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pickup_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    pickup_latitude: Mapped[float] = column_property(func.ST_Y(func.geometry(pickup_location)))
    pickup_longitude: Mapped[float] = column_property(func.ST_X(func.geometry(pickup_location)))
    destination_latitude: Mapped[float] = column_property(
        func.ST_Y(func.geometry(destination_location))
    )
    destination_longitude: Mapped[float] = column_property(
        func.ST_X(func.geometry(destination_location))
    )

    __table_args__ = (
        # At most one active assignment per ambulance, per operator and per request.
        Index(
            "uq_ambulance_assignments_active_ambulance",
            "ambulance_id",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        Index(
            "uq_ambulance_assignments_active_operator",
            "operator_id",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        Index(
            "uq_ambulance_assignments_active_request",
            "emergency_request_id",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        Index("ix_ambulance_assignments_hospital_status", "hospital_id", "status"),
        Index("ix_ambulance_assignments_request", "emergency_request_id", "created_at"),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejection_has_reason"
        ),
        CheckConstraint(
            "status <> 'cancelled' OR cancellation_reason IS NOT NULL",
            name="cancellation_has_reason",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    def __repr__(self) -> str:
        return f"<AmbulanceAssignment id={self.id} status={self.status}>"


class DestinationChangeRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A request to send an active trip to another hospital. Both hospital ids are kept
    for good, so the destination history is never overwritten."""

    __tablename__ = "destination_change_requests"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambulance_assignments.id"), nullable=False
    )
    emergency_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emergency_requests.id"), nullable=False
    )
    current_hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False
    )
    proposed_hospital_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hospitals.id"), nullable=False, index=True
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    requester_role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)  # never logged or published
    status: Mapped[DestinationChangeStatus] = mapped_column(
        _enum(DestinationChangeStatus, "destination_change_status"),
        nullable=False,
        default=DestinationChangeStatus.PENDING,
        server_default=DestinationChangeStatus.PENDING.value,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewer_role: Mapped[UserRole | None] = mapped_column(_enum(UserRole, "user_role"))
    review_reason: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __table_args__ = (
        # One open request per trip: concurrent requests fail on this index.
        Index(
            "uq_destination_change_requests_pending",
            "assignment_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_destination_change_requests_assignment", "assignment_id", "requested_at"),
        CheckConstraint(
            "proposed_hospital_id <> current_hospital_id", name="destination_actually_changes"
        ),
        CheckConstraint(
            "status <> 'rejected' OR review_reason IS NOT NULL", name="rejection_has_reason"
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR reviewed_at IS NOT NULL",
            name="review_has_time",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    def __repr__(self) -> str:
        return f"<DestinationChangeRequest id={self.id} status={self.status}>"


class AmbulanceAssignmentHistory(Base):
    """Append-only timeline. A database trigger rejects UPDATE and DELETE."""

    __tablename__ = "ambulance_assignment_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambulance_assignments.id"), nullable=False
    )
    previous_status: Mapped[AssignmentStatus | None] = mapped_column(
        _enum(AssignmentStatus, "ambulance_assignment_status")
    )
    new_status: Mapped[AssignmentStatus] = mapped_column(
        _enum(AssignmentStatus, "ambulance_assignment_status"), nullable=False
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_role: Mapped[UserRole | None] = mapped_column(_enum(UserRole, "user_role"))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_ambulance_assignment_history_assignment", "assignment_id", "created_at"),
    )


class AmbulanceLocationHistory(Base):
    """Thinned trip trail. Not an audit table: rows older than the retention period are
    deleted (``python -m app.cli purge-locations``)."""

    __tablename__ = "ambulance_location_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ambulance_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambulances.id", ondelete="CASCADE"), nullable=False
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ambulance_assignments.id", ondelete="CASCADE"), nullable=False
    )
    location: Mapped[WKBElement] = mapped_column(_geography(), nullable=False)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    speed_mps: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    server_received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    latitude: Mapped[float] = column_property(func.ST_Y(func.geometry(location)))
    longitude: Mapped[float] = column_property(func.ST_X(func.geometry(location)))

    __table_args__ = (
        Index("ix_ambulance_location_history_assignment", "assignment_id", "recorded_at"),
        Index("ix_ambulance_location_history_received", "server_received_at"),
    )
