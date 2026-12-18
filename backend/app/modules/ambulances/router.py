"""Ambulance fleet, dispatch, trips and GPS (Stage 7).

Hospital administrators (own fleet, ``ambulance:fleet_manage_own`` / ``ambulance:dispatch_own``):
    GET/POST   /api/hospitals/me/ambulances
    GET/PATCH  /api/hospitals/me/ambulances/{id}
    POST       /api/hospitals/me/ambulances/{id}/crew | service-status | deactivate | reactivate
    GET        /api/hospitals/me/ambulance-operators
    POST       /api/hospitals/me/ambulance-operators/{id}/suspend | reinstate
    GET        /api/hospitals/me/requests/{id}/eligible-ambulances
    POST       /api/hospitals/me/requests/{id}/ambulance-assignments    dispatch (explicit)
    GET        /api/hospitals/me/ambulance-assignments

Operators (own profile and own assignments only):
    GET/PATCH  /api/operators/me
    POST       /api/operators/me/duty
    GET        /api/operators/me/assignments

Patients (own requests only):
    GET/POST   /api/emergency-requests/{id}/ambulance      status / ask for an ambulance

Every participant of one trip (404 for anyone else):
    GET   /api/ambulance-assignments/{id}
    POST  /api/ambulance-assignments/{id}/{action}          state machine, role-checked
    POST  /api/ambulance-assignments/{id}/location          assigned operator only
    GET   /api/ambulance-assignments/{id}/route
    GET   /api/ambulance-assignments/{id}/trail             operator and hospital

Destination changes (Stage 9, see ``destinations.py`` for the permission matrix):
    GET   /api/ambulance-assignments/{id}/destination-options
    GET   /api/ambulance-assignments/{id}/destination-change-requests
    POST  /api/ambulance-assignments/{id}/destination-change-requests
    GET   /api/destination-change-requests/{id}
    POST  /api/destination-change-requests/{id}/approve | reject | cancel
    GET   /api/hospitals/me/destination-change-requests
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.exceptions import PermissionDeniedError
from app.core.openapi import errors
from app.core.permissions import Permission, has_permission
from app.database.connection import DbSession
from app.database.models import AmbulanceCapability, AmbulanceType, User
from app.modules.ambulances import assignments, destinations, fleet, tracking
from app.modules.ambulances.schemas import (
    ActionReason,
    AmbulanceCreate,
    AmbulanceOut,
    AmbulanceUpdate,
    AssignmentAction,
    AssignmentDetail,
    AssignmentSummary,
    CrewUpdate,
    DestinationChangeCreate,
    DestinationChangeOut,
    DestinationOption,
    DestinationReview,
    DispatchRequest,
    DutyUpdate,
    EligibleAmbulances,
    FleetOperatorOut,
    GeoPoint,
    LocationResult,
    LocationUpdate,
    OperatorProfileOut,
    OperatorProfileUpdate,
    PatientAmbulanceStatus,
    RouteOut,
    ServiceStatusUpdate,
    SuspendRequest,
)
from app.modules.auth.dependencies import CurrentUser, require_own_hospital, require_permission

fleet_router = APIRouter(prefix="/hospitals/me", tags=["ambulance fleet and dispatch"])
operator_router = APIRouter(prefix="/operators/me", tags=["ambulance operator"])
patient_router = APIRouter(prefix="/emergency-requests", tags=["emergency requests"])
trip_router = APIRouter(prefix="/ambulance-assignments", tags=["ambulance trips"])
destination_router = APIRouter(
    prefix="/destination-change-requests", tags=["ambulance destination changes"]
)

FleetManager = Annotated[User, Depends(require_own_hospital(Permission.AMBULANCE_FLEET_MANAGE_OWN))]
Dispatcher = Annotated[User, Depends(require_own_hospital(Permission.AMBULANCE_DISPATCH_OWN))]
Operator = Annotated[User, Depends(require_permission(Permission.AMBULANCE_READ_OWN))]
Locator = Annotated[User, Depends(require_permission(Permission.AMBULANCE_LOCATION_UPDATE_OWN))]
PatientRequester = Annotated[User, Depends(require_permission(Permission.AMBULANCE_REQUEST))]

_TRIP_PERMISSIONS = (
    Permission.AMBULANCE_REQUEST,
    Permission.AMBULANCE_READ_OWN,
    Permission.AMBULANCE_DISPATCH_OWN,
)


def _trip_participant(user: CurrentUser) -> User:
    """Roles that can be part of a trip. Ownership of the specific trip is checked in
    the service (anything that is not the caller's answers 404)."""
    if not any(has_permission(user.role, p) for p in _TRIP_PERMISSIONS):
        raise PermissionDeniedError(
            "You do not have permission to perform this action.", code="permission_denied"
        )
    return user


Participant = Annotated[User, Depends(_trip_participant)]


# ---------------------------------------------------------------------------
# Fleet
# ---------------------------------------------------------------------------


@fleet_router.get(
    "/ambulances",
    response_model=list[AmbulanceOut],
    summary="My hospital's ambulances",
    responses=errors(401, 403),
)
def list_ambulances(user: FleetManager, db: DbSession) -> list[AmbulanceOut]:
    return fleet.list_fleet(db, user)


@fleet_router.post(
    "/ambulances",
    response_model=AmbulanceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register an ambulance in my fleet",
    responses=errors(401, 403, 409, 422),
)
def create_ambulance(data: AmbulanceCreate, user: FleetManager, db: DbSession) -> AmbulanceOut:
    """Ambulance and vehicle registration numbers are unique across HealthGrid.
    Capabilities are what the hospital records; HealthGrid does not verify equipment."""
    return fleet.create_ambulance(db, user, data)


@fleet_router.get(
    "/ambulances/{ambulance_id}",
    response_model=AmbulanceOut,
    summary="One of my ambulances",
    responses=errors(401, 403, 404),
)
def get_ambulance(ambulance_id: uuid.UUID, user: FleetManager, db: DbSession) -> AmbulanceOut:
    return fleet.get_ambulance(db, user, ambulance_id)


@fleet_router.patch(
    "/ambulances/{ambulance_id}",
    response_model=AmbulanceOut,
    summary="Edit ambulance details",
    responses=errors(401, 403, 404, 409, 422),
)
def update_ambulance(
    ambulance_id: uuid.UUID, data: AmbulanceUpdate, user: FleetManager, db: DbSession
) -> AmbulanceOut:
    return fleet.update_ambulance(db, user, ambulance_id, data)


@fleet_router.post(
    "/ambulances/{ambulance_id}/crew",
    response_model=AmbulanceOut,
    summary="Set or clear the ambulance's operator",
    responses=errors(401, 403, 404, 409, 422),
)
def set_crew(
    ambulance_id: uuid.UUID, data: CrewUpdate, user: FleetManager, db: DbSession
) -> AmbulanceOut:
    return fleet.set_crew(db, user, ambulance_id, data)


@fleet_router.post(
    "/ambulances/{ambulance_id}/service-status",
    response_model=AmbulanceOut,
    summary="Mark out of service or back in service",
    responses=errors(401, 403, 404, 409, 422),
)
def set_service_status(
    ambulance_id: uuid.UUID, data: ServiceStatusUpdate, user: FleetManager, db: DbSession
) -> AmbulanceOut:
    return fleet.set_service_status(db, user, ambulance_id, out_of_service=data.out_of_service)


@fleet_router.post(
    "/ambulances/{ambulance_id}/deactivate",
    response_model=AmbulanceOut,
    summary="Deactivate an ambulance (kept for history)",
    responses=errors(401, 403, 404, 409),
)
def deactivate(ambulance_id: uuid.UUID, user: FleetManager, db: DbSession) -> AmbulanceOut:
    return fleet.set_active(db, user, ambulance_id, active=False)


@fleet_router.post(
    "/ambulances/{ambulance_id}/reactivate",
    response_model=AmbulanceOut,
    summary="Reactivate an ambulance",
    responses=errors(401, 403, 404, 409),
)
def reactivate(ambulance_id: uuid.UUID, user: FleetManager, db: DbSession) -> AmbulanceOut:
    return fleet.set_active(db, user, ambulance_id, active=True)


@fleet_router.get(
    "/ambulance-operators",
    response_model=list[FleetOperatorOut],
    summary="Operators attached to my hospital's fleet",
    responses=errors(401, 403),
)
def list_operators(user: FleetManager, db: DbSession) -> list[FleetOperatorOut]:
    """Operators join through an invitation (``python -m app.cli invite-operator``)."""
    return fleet.list_fleet_operators(db, user)


@fleet_router.post(
    "/ambulance-operators/{operator_id}/suspend",
    response_model=list[FleetOperatorOut],
    summary="Suspend an operator from assignments",
    responses=errors(401, 403, 404, 409, 422),
)
def suspend_operator(
    operator_id: uuid.UUID, data: SuspendRequest, user: FleetManager, db: DbSession
) -> list[FleetOperatorOut]:
    return fleet.suspend_operator(db, user, operator_id, data.reason)


@fleet_router.post(
    "/ambulance-operators/{operator_id}/reinstate",
    response_model=list[FleetOperatorOut],
    summary="Lift an operator's suspension",
    responses=errors(401, 403, 404, 409),
)
def reinstate_operator(
    operator_id: uuid.UUID, user: FleetManager, db: DbSession
) -> list[FleetOperatorOut]:
    return fleet.reinstate_operator(db, user, operator_id)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------


@fleet_router.get(
    "/requests/{request_id}/eligible-ambulances",
    response_model=EligibleAmbulances,
    summary="Ambulances of my fleet for an accepted request",
    responses=errors(401, 403, 404, 409),
)
def eligible_ambulances(
    request_id: uuid.UUID,
    user: Dispatcher,
    db: DbSession,
    ambulance_type: AmbulanceType | None = None,
    capability: Annotated[list[AmbulanceCapability] | None, Query()] = None,
) -> EligibleAmbulances:
    """Every ambulance of the fleet with the reasons it can or cannot go, suitable ones
    first, then by distance to the pickup (recent GPS, else the station). This is a
    list for a dispatcher to choose from: nothing is assigned automatically."""
    return assignments.eligible_ambulances(
        db, user, request_id, ambulance_type=ambulance_type, capabilities=capability or []
    )


@fleet_router.post(
    "/requests/{request_id}/ambulance-assignments",
    response_model=AssignmentDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Dispatch an ambulance to an accepted request",
    responses=errors(401, 403, 404, 409, 422),
)
def dispatch(
    request_id: uuid.UUID, data: DispatchRequest, user: Dispatcher, db: DbSession
) -> AssignmentDetail:
    """Creates a ``pending_operator_acceptance`` assignment for the ambulance's operator.
    One active assignment per ambulance, operator and request (409 otherwise)."""
    return assignments.dispatch(db, user, request_id, data)


@fleet_router.get(
    "/destination-change-requests",
    response_model=list[DestinationChangeOut],
    summary="Destination changes my hospital is asked to review or is concerned by",
    responses=errors(401, 403),
)
def hospital_destination_changes(
    user: Dispatcher, db: DbSession, pending: bool = False
) -> list[DestinationChangeOut]:
    """Proposed to my hospital (approve or reject), or about a trip my hospital dispatched
    or is the destination of. Pending requests first."""
    return destinations.list_for_hospital(db, user, pending_only=pending)


@fleet_router.get(
    "/ambulance-assignments",
    response_model=list[AssignmentSummary],
    summary="My hospital's ambulance trips",
    responses=errors(401, 403),
)
def hospital_assignments(
    user: Dispatcher, db: DbSession, active: bool | None = None
) -> list[AssignmentSummary]:
    return assignments.list_for_hospital(db, user, active=active)


# ---------------------------------------------------------------------------
# Operator self-service
# ---------------------------------------------------------------------------


@operator_router.get(
    "", response_model=OperatorProfileOut, summary="My operator profile", responses=errors(401, 403)
)
def operator_me(user: Operator, db: DbSession) -> OperatorProfileOut:
    return fleet.operator_me(db, user)


@operator_router.patch(
    "",
    response_model=OperatorProfileOut,
    summary="Edit my phone or licence number",
    responses=errors(401, 403, 422),
)
def update_operator_me(
    data: OperatorProfileUpdate, user: Operator, db: DbSession
) -> OperatorProfileOut:
    return fleet.update_operator_me(db, user, data)


@operator_router.post(
    "/duty",
    response_model=OperatorProfileOut,
    summary="Go on or off duty",
    responses=errors(401, 403, 409, 422),
)
def set_duty(data: DutyUpdate, user: Operator, db: DbSession) -> OperatorProfileOut:
    return fleet.set_duty(db, user, on_duty=data.on_duty)


@operator_router.get(
    "/assignments",
    response_model=list[AssignmentSummary],
    summary="My assignments",
    responses=errors(401, 403),
)
def operator_assignments(user: Operator, db: DbSession) -> list[AssignmentSummary]:
    return assignments.list_for_operator(db, user)


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------


@patient_router.get(
    "/{request_id}/ambulance",
    response_model=PatientAmbulanceStatus,
    summary="Ambulance status of my request",
    responses=errors(401, 403, 404),
)
def patient_ambulance(
    request_id: uuid.UUID, user: PatientRequester, db: DbSession
) -> PatientAmbulanceStatus:
    return assignments.patient_status(db, user, request_id)


@patient_router.post(
    "/{request_id}/ambulance",
    response_model=PatientAmbulanceStatus,
    summary="Ask the hospital for an ambulance",
    responses=errors(401, 403, 404, 409),
)
def request_ambulance(
    request_id: uuid.UUID, user: PatientRequester, db: DbSession
) -> PatientAmbulanceStatus:
    """Records the request and notifies the hospital. The hospital decides whether to
    dispatch one of its ambulances; nothing is assigned automatically. For a
    life-threatening emergency, call local emergency services."""
    return assignments.request_ambulance(db, user, request_id)


# ---------------------------------------------------------------------------
# Trips
# ---------------------------------------------------------------------------


@trip_router.get(
    "/{assignment_id}",
    response_model=AssignmentDetail,
    summary="One ambulance trip",
    responses=errors(401, 403, 404),
)
def get_assignment(assignment_id: uuid.UUID, user: Participant, db: DbSession) -> AssignmentDetail:
    """Fields depend on the viewer: patients get an approximate ambulance position and
    no crew notes; operators get the pickup and the patient's name and phone, never
    medical details."""
    return assignments.get_assignment(db, user, assignment_id)


@trip_router.post(
    "/{assignment_id}/location",
    response_model=LocationResult,
    summary="Send the ambulance's GPS position",
    responses=errors(401, 403, 404, 409, 422, 429),
)
def post_location(
    assignment_id: uuid.UUID, data: LocationUpdate, user: Locator, db: DbSession
) -> LocationResult:
    """Accepted only from the assigned operator while the trip is active. Old or
    out-of-order fixes return ``accepted: false`` and change nothing."""
    return tracking.record_location(db, user, assignment_id, data)


@trip_router.get(
    "/{assignment_id}/route",
    response_model=RouteOut,
    summary="Route and estimated travel time",
    responses=errors(401, 403, 404),
)
def get_route(assignment_id: uuid.UUID, user: Participant, db: DbSession) -> RouteOut:
    """OSRM road route when configured (no live traffic), otherwise straight-line
    distances and no ETA. Never a fabricated time."""
    return tracking.route_for(db, user, assignment_id)


@trip_router.get(
    "/{assignment_id}/trail",
    response_model=list[GeoPoint],
    summary="Recorded trail of the trip",
    responses=errors(401, 403, 404),
)
def get_trail(assignment_id: uuid.UUID, user: Participant, db: DbSession) -> list[GeoPoint]:
    return tracking.trail(db, user, assignment_id)


@trip_router.get(
    "/{assignment_id}/destination-options",
    response_model=list[DestinationOption],
    summary="Hospitals this trip could be sent to instead",
    responses=errors(401, 403, 404),
)
def destination_options(
    assignment_id: uuid.UUID,
    user: Participant,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> list[DestinationOption]:
    """Approved, active hospitals other than the current destination, nearest first
    (straight-line distance; not a travel time)."""
    return destinations.destination_options(db, user, assignment_id, query=q)


@trip_router.get(
    "/{assignment_id}/destination-change-requests",
    response_model=list[DestinationChangeOut],
    summary="Destination change requests of a trip",
    responses=errors(401, 403, 404),
)
def list_destination_changes(
    assignment_id: uuid.UUID, user: Participant, db: DbSession
) -> list[DestinationChangeOut]:
    return destinations.list_for_assignment(db, user, assignment_id)


@trip_router.post(
    "/{assignment_id}/destination-change-requests",
    response_model=DestinationChangeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Ask for another destination hospital",
    responses=errors(401, 403, 404, 409, 422),
)
def request_destination_change(
    assignment_id: uuid.UUID, data: DestinationChangeCreate, user: Participant, db: DbSession
) -> DestinationChangeOut:
    """Patient, operator, dispatching or current destination hospital. The destination
    changes only when the proposed hospital approves. One pending request per trip."""
    return destinations.request_change(db, user, assignment_id, data)


@trip_router.post(
    "/{assignment_id}/{action}",
    response_model=AssignmentDetail,
    summary="Change the trip status",
    responses=errors(401, 403, 404, 409, 422),
)
def assignment_action(
    assignment_id: uuid.UUID,
    action: AssignmentAction,
    user: Participant,
    db: DbSession,
    data: ActionReason | None = None,
) -> AssignmentDetail:
    """Operators: accept, reject (reason), start, arrive_pickup, onboard, depart,
    arrive_hospital, complete. Hospitals: cancel (reason, before the patient is on
    board), arrive_hospital, complete. Patients cannot change a trip."""
    return assignments.act(db, user, assignment_id, action, data.reason if data else None)


# ---------------------------------------------------------------------------
# Destination change reviews (Stage 9)
# ---------------------------------------------------------------------------


@destination_router.get(
    "/{change_id}",
    response_model=DestinationChangeOut,
    summary="One destination change request",
    responses=errors(401, 403, 404),
)
def get_destination_change(
    change_id: uuid.UUID, user: Participant, db: DbSession
) -> DestinationChangeOut:
    """Trip participants and the proposed hospital. The proposed hospital sees no patient
    identity, coordinates or medical details."""
    return destinations.get_change(db, user, change_id)


@destination_router.post(
    "/{change_id}/approve",
    response_model=DestinationChangeOut,
    summary="Approve: my hospital receives the patient",
    responses=errors(401, 403, 404, 409, 422),
)
def approve_destination_change(
    change_id: uuid.UUID, user: Dispatcher, db: DbSession, data: DestinationReview | None = None
) -> DestinationChangeOut:
    """Proposed hospital only. Changes the trip's destination, keeps the old one in the
    history and recalculates the route (``route_available`` false when road routing is
    unavailable; no ETA is invented)."""
    return destinations.approve(db, user, change_id, data.reason if data else None)


@destination_router.post(
    "/{change_id}/reject",
    response_model=DestinationChangeOut,
    summary="Reject a destination change (reason required)",
    responses=errors(401, 403, 404, 409, 422),
)
def reject_destination_change(
    change_id: uuid.UUID, data: DestinationReview, user: Dispatcher, db: DbSession
) -> DestinationChangeOut:
    """Proposed hospital, or the dispatching hospital when someone else asked."""
    return destinations.reject(db, user, change_id, data.reason)


@destination_router.post(
    "/{change_id}/cancel",
    response_model=DestinationChangeOut,
    summary="Withdraw my destination change request",
    responses=errors(401, 403, 404, 409),
)
def cancel_destination_change(
    change_id: uuid.UUID, user: Participant, db: DbSession
) -> DestinationChangeOut:
    return destinations.cancel(db, user, change_id)
