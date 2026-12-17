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
