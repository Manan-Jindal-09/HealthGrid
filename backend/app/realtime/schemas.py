"""Event envelope, event catalogue and client message schemas."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EVENT_VERSION = 1


class EventType(StrEnum):
    # Connection lifecycle (sent by the server to one client)
    CONNECTION_READY = "connection.ready"
    CONNECTION_ERROR = "connection.error"
    SUBSCRIPTION_CONFIRMED = "subscription.confirmed"
    SUBSCRIPTION_REJECTED = "subscription.rejected"
    PONG = "pong"
    # Resources
    RESOURCE_CREATED = "resource.created"
    RESOURCE_UPDATED = "resource.updated"
    RESOURCE_AVAILABILITY_CHANGED = "resource.availability_changed"
    RESOURCE_VERIFICATION_CHANGED = "resource.verification_changed"
    # Emergency requests
    EMERGENCY_REQUEST_CREATED = "emergency_request.created"
    EMERGENCY_REQUEST_ACCEPTED = "emergency_request.accepted"
    EMERGENCY_REQUEST_DECLINED = "emergency_request.declined"
    EMERGENCY_REQUEST_CANCELLED = "emergency_request.cancelled"
    EMERGENCY_REQUEST_COMPLETED = "emergency_request.completed"
    EMERGENCY_REQUEST_STATUS_CHANGED = "emergency_request.status_changed"
    # Verification
    HOSPITAL_VERIFICATION_CHANGED = "hospital.verification_changed"
    # Ambulance coordination (Stage 7)
    AMBULANCE_REQUESTED = "ambulance.requested"
    AMBULANCE_UPDATED = "ambulance.updated"
    AMBULANCE_ASSIGNMENT_CREATED = "ambulance.assignment_created"
    AMBULANCE_ASSIGNMENT_ACCEPTED = "ambulance.assignment_accepted"
    AMBULANCE_ASSIGNMENT_REJECTED = "ambulance.assignment_rejected"
    AMBULANCE_EN_ROUTE_TO_PICKUP = "ambulance.en_route_to_pickup"
    AMBULANCE_ARRIVED_AT_PICKUP = "ambulance.arrived_at_pickup"
    AMBULANCE_PATIENT_ONBOARD = "ambulance.patient_onboard"
    AMBULANCE_EN_ROUTE_TO_HOSPITAL = "ambulance.en_route_to_hospital"
    AMBULANCE_ARRIVED_AT_HOSPITAL = "ambulance.arrived_at_hospital"
    AMBULANCE_TRIP_COMPLETED = "ambulance.trip_completed"
    AMBULANCE_ASSIGNMENT_CANCELLED = "ambulance.assignment_cancelled"
    AMBULANCE_LOCATION_UPDATED = "ambulance.location_updated"
    # Destination changes (Stage 9)
    DESTINATION_CHANGE_REQUESTED = "destination_change.requested"
    DESTINATION_CHANGE_APPROVED = "destination_change.approved"
    DESTINATION_CHANGE_REJECTED = "destination_change.rejected"
    DESTINATION_CHANGE_CANCELLED = "destination_change.cancelled"
    DESTINATION_CHANGE_SUPERSEDED = "destination_change.superseded"
    AMBULANCE_DESTINATION_UPDATED = "ambulance.destination_updated"
    AMBULANCE_ROUTE_UPDATED = "ambulance.route_updated"


class EventEnvelope(BaseModel):
    """Every message the server sends has this shape. ``event_id`` lets clients drop
    duplicates; ``event_version`` lets the schema evolve."""

    event_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    event_type: EventType
    event_version: int = EVENT_VERSION
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data: dict[str, Any] = Field(default_factory=dict)


class BusMessage(BaseModel):
    """What travels through Redis: the logical target channels plus the envelope.
    Never published to clients as-is; each worker delivers only to authorised
    connections subscribed to one of ``channels``."""

    model_config = ConfigDict(extra="forbid")

    channels: list[str] = Field(min_length=1, max_length=10)
    envelope: EventEnvelope


class ClientMessage(BaseModel):
    """Messages a browser may send. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["subscribe", "unsubscribe", "ping"]
    channel: str | None = Field(default=None, max_length=80)
