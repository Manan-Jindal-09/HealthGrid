"""Domain events published by business services after a successful commit.

Each function decides WHO may receive an event (channels) and WHAT each audience
may see (payload). Payloads are deliberately small: clients use them to update a
row or to know they should re-read the REST endpoint. Never include medical text,
patient phone numbers, exact patient coordinates or reviewer notes.
"""

import uuid
from typing import Any

from app.database.models import (
    EmergencyRequest,
    EmergencyRequestStatus,
    HealthcareResource,
    Hospital,
    HospitalVerificationStatus,
    TrackingMode,
)
from app.modules.resources.freshness import freshness_of
from app.realtime import channels
from app.realtime.publisher import publish
from app.realtime.schemas import EventType


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


def _public_resource(resource: HealthcareResource) -> dict[str, Any]:
    counted = resource.tracking_mode is TrackingMode.COUNT
    return {
        "hospital_id": str(resource.hospital_id),
        "resource_id": str(resource.id),
        "resource_type": resource.resource_type.value,
        "category": resource.category.value,
        "tracking_mode": resource.tracking_mode.value,
        "resource_name": resource.resource_name,
        "unit": resource.unit,
        "total_quantity": resource.total_quantity if counted else None,
        "occupied_quantity": resource.occupied_quantity if counted else None,
        "available_quantity": resource.available_quantity if counted else None,
        "operational_status": resource.operational_status.value
        if resource.operational_status
        else None,
        "verification_status": resource.verification_status.value,
        "freshness_status": freshness_of(resource.last_updated_at).value,
        "last_updated_at": _iso(resource.last_updated_at),
        "last_verified_at": _iso(resource.last_verified_at),
        "is_active": resource.is_active,
        "version": resource.version,
    }


def resource_changed(
    resource: HealthcareResource, hospital: Hospital, event_type: EventType
) -> None:
    """Hospital admins get the full breakdown; the public channels (only for approved
    hospitals) get the public view, with availability calculated by PostgreSQL."""
    public = _public_resource(resource)
    publish(
        [channels.hospital(hospital.id)],
        event_type,
        {
            **public,
            "reserved_quantity": resource.reserved_quantity,
            "out_of_service_quantity": resource.out_of_service_quantity,
        },
    )
    if hospital.verification_status is HospitalVerificationStatus.APPROVED and hospital.is_active:
        publish(
            [channels.public_hospital(hospital.id), channels.PUBLIC_RESOURCES], event_type, public
        )


def resource_verification_changed(resource: HealthcareResource, hospital: Hospital) -> None:
    resource_changed(resource, hospital, EventType.RESOURCE_VERIFICATION_CHANGED)
    publish(
        [channels.VERIFICATION],
        EventType.RESOURCE_VERIFICATION_CHANGED,
        {
            "hospital_id": str(hospital.id),
            "resource_id": str(resource.id),
            "verification_status": resource.verification_status.value,
        },
    )


# ---------------------------------------------------------------------------
# Emergency requests
# ---------------------------------------------------------------------------

_STATUS_EVENTS = {
    EmergencyRequestStatus.ACCEPTED: EventType.EMERGENCY_REQUEST_ACCEPTED,
    EmergencyRequestStatus.DECLINED: EventType.EMERGENCY_REQUEST_DECLINED,
    EmergencyRequestStatus.CANCELLED: EventType.EMERGENCY_REQUEST_CANCELLED,
    EmergencyRequestStatus.COMPLETED: EventType.EMERGENCY_REQUEST_COMPLETED,
}


def emergency_request_changed(
    request: EmergencyRequest,
    patient_user_id: uuid.UUID,
    *,
    previous_status: EmergencyRequestStatus | None,
    created: bool = False,
) -> None:
    """Patient and assigned hospital only. The payload carries no description,
    symptoms, phone number or coordinates: clients re-read the request via REST."""
    data = {
        "request_id": str(request.id),
        "request_number": request.request_number,
        "status": request.status.value,
        "previous_status": previous_status.value if previous_status else None,
        "request_type": request.request_type.value,
        "priority": request.priority.value,
        "hospital_id": str(request.hospital_id) if request.hospital_id else None,
        "updated_at": _iso(request.updated_at),
    }
    targets = [channels.user(patient_user_id), channels.request(request.id)]
    if request.hospital_id is not None and request.status is not EmergencyRequestStatus.SUBMITTED:
        targets.append(channels.hospital(request.hospital_id))
    if created:
        event_type = EventType.EMERGENCY_REQUEST_CREATED
    else:
        event_type = _STATUS_EVENTS.get(request.status, EventType.EMERGENCY_REQUEST_STATUS_CHANGED)
    publish(targets, event_type, data)
    if not created and event_type is not EventType.EMERGENCY_REQUEST_STATUS_CHANGED:
        # Generic event too, so clients can listen to one type for every change.
        publish(targets, EventType.EMERGENCY_REQUEST_STATUS_CHANGED, data)


# ---------------------------------------------------------------------------
# Hospital verification
# ---------------------------------------------------------------------------


def hospital_verification_changed(
    hospital: Hospital, previous_status: HospitalVerificationStatus | None, action: str
) -> None:
    """To the hospital's own admins and to verification staff. Reviewer notes and
    rejection reasons are not included: admins read them via REST."""
    data = {
        "hospital_id": str(hospital.id),
        "hospital_name": hospital.name,
        "verification_status": hospital.verification_status.value,
        "previous_status": previous_status.value if previous_status else None,
        "action": action,
        "updated_at": _iso(hospital.updated_at),
    }
    publish(
        [channels.hospital(hospital.id), channels.VERIFICATION],
        EventType.HOSPITAL_VERIFICATION_CHANGED,
        data,
    )


# ---------------------------------------------------------------------------
# Ambulance coordination (Stage 7)
# ---------------------------------------------------------------------------

_ASSIGNMENT_EVENTS = {
    "pending_operator_acceptance": EventType.AMBULANCE_ASSIGNMENT_CREATED,
    "accepted": EventType.AMBULANCE_ASSIGNMENT_ACCEPTED,
    "rejected": EventType.AMBULANCE_ASSIGNMENT_REJECTED,
    "en_route_to_pickup": EventType.AMBULANCE_EN_ROUTE_TO_PICKUP,
    "arrived_at_pickup": EventType.AMBULANCE_ARRIVED_AT_PICKUP,
    "patient_onboard": EventType.AMBULANCE_PATIENT_ONBOARD,
    "en_route_to_hospital": EventType.AMBULANCE_EN_ROUTE_TO_HOSPITAL,
    "arrived_at_hospital": EventType.AMBULANCE_ARRIVED_AT_HOSPITAL,
    "completed": EventType.AMBULANCE_TRIP_COMPLETED,
    "cancelled": EventType.AMBULANCE_ASSIGNMENT_CANCELLED,
}


def ambulance_assignment_changed(
    *,
    assignment_id: uuid.UUID,
    request_id: uuid.UUID,
    hospital_id: uuid.UUID,
    ambulance_id: uuid.UUID,
    ambulance_number: str,
    status: str,
    previous_status: str | None,
    version: int,
    patient_user_id: uuid.UUID | None,
    operator_user_id: uuid.UUID | None,
    destination_hospital_id: uuid.UUID | None = None,
) -> None:
    """To the patient, the dispatching and destination hospitals and the operator. Ids
    and status only: no coordinates, no reasons, no medical details (clients re-read
    via REST)."""
    targets = [
        channels.assignment(assignment_id),
        channels.request(request_id),
        channels.hospital(hospital_id),
    ]
    if destination_hospital_id is not None and destination_hospital_id != hospital_id:
        targets.append(channels.hospital(destination_hospital_id))
    if patient_user_id is not None:
        targets.append(channels.user(patient_user_id))
    if operator_user_id is not None:
        targets.append(channels.user(operator_user_id))
    publish(
        targets,
        _ASSIGNMENT_EVENTS[status],
        {
            "assignment_id": str(assignment_id),
            "request_id": str(request_id),
            "hospital_id": str(hospital_id),
            "ambulance_id": str(ambulance_id),
            "ambulance_number": ambulance_number,
            "status": status,
            "previous_status": previous_status,
            "version": version,
        },
    )


def ambulance_location_updated(data: dict[str, Any], assignment_id: uuid.UUID) -> None:
    """Only to subscribers of this trip's channel (patient, hospital, operator), each
    checked on subscription. Coordinates are rounded to ~10 m; no patient data."""
    publish([channels.assignment(assignment_id)], EventType.AMBULANCE_LOCATION_UPDATED, data)


def ambulance_requested(request: EmergencyRequest, patient_user_id: uuid.UUID) -> None:
    targets = [channels.user(patient_user_id), channels.request(request.id)]
    if request.hospital_id is not None:
        targets.append(channels.hospital(request.hospital_id))
    publish(
        targets,
        EventType.AMBULANCE_REQUESTED,
        {
            "request_id": str(request.id),
            "request_number": request.request_number,
            "hospital_id": str(request.hospital_id) if request.hospital_id else None,
            "ambulance_requested_at": _iso(request.ambulance_requested_at),
        },
    )


def ambulance_updated(
    hospital_id: uuid.UUID, ambulance_id: uuid.UUID, status: str, version: int
) -> None:
    """Fleet changes (status, crew, details) to the owning hospital's admins only."""
    publish(
        [channels.hospital(hospital_id)],
        EventType.AMBULANCE_UPDATED,
        {
            "hospital_id": str(hospital_id),
            "ambulance_id": str(ambulance_id),
            "status": status,
            "version": version,
        },
    )


# ---------------------------------------------------------------------------
# Destination changes (Stage 9)
# ---------------------------------------------------------------------------


def _trip_targets(
    assignment_id: uuid.UUID,
    hospital_ids: list[uuid.UUID],
    user_ids: list[uuid.UUID | None],
) -> list[str]:
    targets = [channels.assignment(assignment_id)]
    targets += [channels.hospital(h) for h in dict.fromkeys(hospital_ids)]
    targets += [channels.user(u) for u in dict.fromkeys(user_ids) if u is not None]
    return targets


def destination_change_changed(
    event_type: EventType,
    *,
    change_id: uuid.UUID,
    assignment_id: uuid.UUID,
    status: str,
    current_hospital: tuple[uuid.UUID, str],
    proposed_hospital: tuple[uuid.UUID, str],
    dispatching_hospital_id: uuid.UUID,
    version: int,
    user_ids: list[uuid.UUID | None],
) -> None:
    """To the trip's participants and the three hospitals concerned. Ids, status and
    hospital names only: never the reason text, coordinates or patient details. The
    proposed hospital learns only that a review is waiting."""
    publish(
        _trip_targets(
            assignment_id,
            [dispatching_hospital_id, current_hospital[0], proposed_hospital[0]],
            user_ids,
        ),
        event_type,
        {
            "destination_change_id": str(change_id),
            "assignment_id": str(assignment_id),
            "status": status,
            "current_hospital_id": str(current_hospital[0]),
            "current_hospital_name": current_hospital[1],
            "proposed_hospital_id": str(proposed_hospital[0]),
            "proposed_hospital_name": proposed_hospital[1],
            "version": version,
        },
    )


def ambulance_destination_updated(
    *,
    assignment_id: uuid.UUID,
    destination_hospital: tuple[uuid.UUID, str],
    previous_hospital_id: uuid.UUID,
    dispatching_hospital_id: uuid.UUID,
    version: int,
    user_ids: list[uuid.UUID | None],
) -> None:
    publish(
        _trip_targets(
            assignment_id,
            [dispatching_hospital_id, previous_hospital_id, destination_hospital[0]],
            user_ids,
        ),
        EventType.AMBULANCE_DESTINATION_UPDATED,
        {
            "assignment_id": str(assignment_id),
            "destination_hospital_id": str(destination_hospital[0]),
            "destination_hospital_name": destination_hospital[1],
            "previous_hospital_id": str(previous_hospital_id),
            "version": version,
        },
    )


def ambulance_route_updated(
    assignment_id: uuid.UUID, *, available: bool, provider: str | None
) -> None:
    """Route recalculated after a destination change. No geometry: clients re-read the
    route endpoint (which also answers when routing is unavailable)."""
    publish(
        [channels.assignment(assignment_id)],
        EventType.AMBULANCE_ROUTE_UPDATED,
        {"assignment_id": str(assignment_id), "available": available, "provider": provider},
    )
