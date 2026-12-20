"""Stage 7: ambulance fleet, dispatch, assignment state machine, GPS and routing.

All data is synthetic. GPS fixes come from this controlled test harness (``fix()``),
never from a real device.
"""

import json
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.database.models import (
    Ambulance,
    AmbulanceAssignment,
    AmbulanceAssignmentHistory,
    AmbulanceLocationHistory,
    AmbulanceOperator,
    OperatorStatus,
)
from app.modules.ambulances.tracking import purge_location_history
from app.modules.auth import service as auth_service
from app.tests.helpers import (
    DEFAULT_PASSWORD,
    HospitalAdminSession,
    LoggedIn,
    create_emergency,
    create_user,
    hospital_with_admin,
    login,
    patient_session,
    staff_session,
    thread_client,
)
from app.tests.test_realtime import (
    PRIVATE_KEYS,
    assert_nothing_pending,
    connect,
    next_event,
    subscribe,
)

pytestmark = pytest.mark.integration

PICKUP = (18.5204, 73.8567)  # emergency_payload() location
HOSPITAL_AT = (18.52, 73.85)  # create_hospital() default


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


@dataclass
class Crew:
    operator_id: uuid.UUID
    session: LoggedIn


def make_operator(db: Session, api: TestClient, email: str, hospital_id: uuid.UUID | None) -> Crew:
    user = create_user(db, role=UserRole.AMBULANCE_OPERATOR, email=email)
    operator = AmbulanceOperator(user_id=user.id, hospital_id=hospital_id)
    db.add(operator)
    db.commit()
    return Crew(operator_id=operator.id, session=login(api, email))


def add_ambulance(
    api: TestClient, admin: LoggedIn, number: str = "AMB-101", **overrides: Any
) -> dict:
    body = {
        "ambulance_number": number,
        "vehicle_registration_number": f"MH12 {number[-3:]} 1234",
        "ambulance_type": "als",
        "capacity": 2,
        "capabilities": ["oxygen", "stretcher", "defibrillator"],
        "base_latitude": 18.53,
        "base_longitude": 73.86,
        **overrides,
    }
    response = api.post("/api/hospitals/me/ambulances", json=body, headers=admin.headers)
    assert response.status_code == 201, response.text
    return response.json()


def ready_ambulance(
    db: Session,
    api: TestClient,
    hospital: HospitalAdminSession,
    number: str = "AMB-101",
    email: str = "crew@example.com",
) -> tuple[dict, Crew]:
    """An ambulance with an on-duty operator of the hospital's fleet."""
    crew = make_operator(db, api, email, hospital.hospital_id)
    ambulance = add_ambulance(api, hospital.admin, number)
    response = api.post(
        f"/api/hospitals/me/ambulances/{ambulance['id']}/crew",
        json={"operator_id": str(crew.operator_id)},
        headers=hospital.admin.headers,
    )
    assert response.status_code == 200, response.text
    duty = api.post("/api/operators/me/duty", json={"on_duty": True}, headers=crew.session.headers)
    assert duty.status_code == 200, duty.text
    return response.json(), crew


def accepted_request(api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession) -> dict:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    response = api.post(
        f"/api/hospitals/me/requests/{request['id']}/accept",
        json={},
        headers=hospital.admin.headers,
    )
    assert response.status_code == 200, response.text
    return request


def dispatch(
    api: TestClient,
    hospital: HospitalAdminSession,
    request_id: str,
    ambulance_id: str,
    **extra: Any,
):  # type: ignore[no-untyped-def]
    return api.post(
        f"/api/hospitals/me/requests/{request_id}/ambulance-assignments",
        json={"ambulance_id": ambulance_id, **extra},
        headers=hospital.admin.headers,
    )


def act(api: TestClient, who: LoggedIn, assignment_id: str, action: str, reason: str | None = None):  # type: ignore[no-untyped-def]
    body = {"reason": reason} if reason else {}
    return api.post(
        f"/api/ambulance-assignments/{assignment_id}/{action}", json=body, headers=who.headers
    )


def fix(
    latitude: float = 18.5300,
    longitude: float = 73.8600,
    *,
    seconds_ago: float = 0,
    accuracy: float = 12.0,
    **extra: Any,
) -> dict:
    """A synthetic GPS fix (test harness, not a device)."""
    return {
        "latitude": latitude,
        "longitude": longitude,
        "accuracy_meters": accuracy,
        "recorded_at": (datetime.now(UTC) - timedelta(seconds=seconds_ago)).isoformat(),
        **extra,
    }


def send_fix(api: TestClient, crew: Crew, assignment_id: str, body: dict):  # type: ignore[no-untyped-def]
    return api.post(
        f"/api/ambulance-assignments/{assignment_id}/location",
        json=body,
        headers=crew.session.headers,
    )


@dataclass
class Trip:
    hospital: HospitalAdminSession
    patient: LoggedIn
    crew: Crew
    ambulance: dict
    request: dict
    assignment: dict


@pytest.fixture
def hospital(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-a@example.com", name="Hospital A")


@pytest.fixture
def other_hospital(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-b@example.com", name="Hospital B")


@pytest.fixture
def patient(api: TestClient) -> LoggedIn:
    return patient_session(api)


@pytest.fixture
def trip(api: TestClient, db: Session, hospital: HospitalAdminSession, patient: LoggedIn) -> Trip:
    ambulance, crew = ready_ambulance(db, api, hospital)
    request = accepted_request(api, patient, hospital)
    response = dispatch(api, hospital, request["id"], ambulance["id"], note="Gate 2")
    assert response.status_code == 201, response.text
    return Trip(hospital, patient, crew, ambulance, request, response.json())


def drive(api: TestClient, trip: Trip, *actions: str) -> dict:
    body: dict = {}
    for action in actions:
        response = act(api, trip.crew.session, trip.assignment["id"], action)
        assert response.status_code == 200, (action, response.text)
        body = response.json()
    return body


# ---------------------------------------------------------------------------
# Fleet management
# ---------------------------------------------------------------------------


def test_create_list_and_update_ambulance(api: TestClient, hospital: HospitalAdminSession) -> None:
    created = add_ambulance(api, hospital.admin, "amb-7", capabilities=["oxygen", "oxygen"])
    assert created["ambulance_number"] == "AMB-7"
    assert created["status"] == "available"
    assert created["capabilities"] == ["oxygen"]  # de-duplicated
    assert created["operator"] is None and created["last_location"] is None
    assert created["base_location"] == {"latitude": 18.53, "longitude": 73.86}

    listed = api.get("/api/hospitals/me/ambulances", headers=hospital.admin.headers).json()
    assert [a["id"] for a in listed] == [created["id"]]

    updated = api.patch(
        f"/api/hospitals/me/ambulances/{created['id']}",
        json={"capabilities": ["oxygen", "wheelchair_access"], "capacity": 3},
        headers=hospital.admin.headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["capacity"] == 3
    assert updated.json()["version"] == created["version"] + 1


@pytest.mark.parametrize(
    "override",
    [
        {"ambulance_type": "helicopter"},
        {"capabilities": ["teleporter"]},
        {"capacity": 0},
        {"ambulance_number": "!!"},
        {"base_latitude": 95.0},
        {"base_latitude": 18.5, "base_longitude": None},
        {"status": "available"},  # status is not a client field
    ],
)
def test_invalid_ambulance_is_rejected(
    api: TestClient, hospital: HospitalAdminSession, override: dict
) -> None:
    body = {
        "ambulance_number": "AMB-1",
        "vehicle_registration_number": "MH12AB1234",
        "ambulance_type": "bls",
        **override,
    }
    response = api.post("/api/hospitals/me/ambulances", json=body, headers=hospital.admin.headers)
    assert response.status_code == 422, response.text


def test_duplicate_numbers_are_rejected(
    api: TestClient, hospital: HospitalAdminSession, other_hospital: HospitalAdminSession
) -> None:
    add_ambulance(api, hospital.admin, "AMB-101", vehicle_registration_number="MH12 AA 0001")
    same_reg = api.post(
        "/api/hospitals/me/ambulances",
        json={
            "ambulance_number": "AMB-999",
            "vehicle_registration_number": "mh12  aa 0001",
            "ambulance_type": "bls",
        },
        headers=other_hospital.admin.headers,
    )
    assert same_reg.status_code == 409
    assert same_reg.json()["error"]["code"] == "duplicate_registration"
    same_number = api.post(
        "/api/hospitals/me/ambulances",
        json={
            "ambulance_number": "AMB-101",
            "vehicle_registration_number": "MH12 BB 0002",
            "ambulance_type": "bls",
        },
        headers=hospital.admin.headers,
    )
    assert same_number.status_code == 409
    assert same_number.json()["error"]["code"] == "duplicate_ambulance_number"


def test_fleet_is_private_to_its_hospital(
    api: TestClient,
    db: Session,
    hospital: HospitalAdminSession,
    other_hospital: HospitalAdminSession,
    patient: LoggedIn,
) -> None:
    ambulance = add_ambulance(api, hospital.admin)
    path = f"/api/hospitals/me/ambulances/{ambulance['id']}"
    assert api.get(path, headers=other_hospital.admin.headers).status_code == 404
    assert (
        api.patch(path, json={"capacity": 4}, headers=other_hospital.admin.headers).status_code
        == 404
    )
    assert (
        api.get("/api/hospitals/me/ambulances", headers=other_hospital.admin.headers).json() == []
    )
    staff = staff_session(db, api)
    crew = make_operator(db, api, "crew@example.com", hospital.hospital_id)
    for who in (patient, staff, crew.session):
        assert api.get("/api/hospitals/me/ambulances", headers=who.headers).status_code == 403
    assert api.get("/api/hospitals/me/ambulances").status_code == 401


def test_crew_rules(
    api: TestClient,
    db: Session,
    hospital: HospitalAdminSession,
    other_hospital: HospitalAdminSession,
) -> None:
    ambulance = add_ambulance(api, hospital.admin)
    second = add_ambulance(api, hospital.admin, "AMB-102")
    mine = make_operator(db, api, "mine@example.com", hospital.hospital_id)
    theirs = make_operator(db, api, "theirs@example.com", other_hospital.hospital_id)
    crew_path = f"/api/hospitals/me/ambulances/{ambulance['id']}/crew"

    foreign = api.post(
        crew_path, json={"operator_id": str(theirs.operator_id)}, headers=hospital.admin.headers
    )
    assert foreign.status_code == 404
    ok = api.post(
        crew_path, json={"operator_id": str(mine.operator_id)}, headers=hospital.admin.headers
    )
    assert ok.status_code == 200 and ok.json()["operator"]["id"] == str(mine.operator_id)
    twice = api.post(
        f"/api/hospitals/me/ambulances/{second['id']}/crew",
        json={"operator_id": str(mine.operator_id)},
        headers=hospital.admin.headers,
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["code"] == "operator_already_assigned"

    suspended = api.post(
        f"/api/hospitals/me/ambulance-operators/{mine.operator_id}/suspend",
        json={"reason": "Licence renewal pending"},
        headers=hospital.admin.headers,
    )
    assert suspended.status_code == 200
    assert suspended.json()[0]["status"] == "suspended"
    assert suspended.json()[0]["ambulance_id"] is None  # crew detached on suspension
    again = api.post(
        crew_path, json={"operator_id": str(mine.operator_id)}, headers=hospital.admin.headers
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "operator_suspended"
    other_admin = api.post(
        f"/api/hospitals/me/ambulance-operators/{mine.operator_id}/reinstate",
        headers=other_hospital.admin.headers,
    )
    assert other_admin.status_code == 404
    back = api.post(
        f"/api/hospitals/me/ambulance-operators/{mine.operator_id}/reinstate",
        headers=hospital.admin.headers,
    )
    assert back.json()[0]["status"] == "offline"


def test_operator_self_service(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    loose = make_operator(db, api, "loose@example.com", None)
    me = api.get("/api/operators/me", headers=loose.session.headers).json()
    assert me["status"] == "offline" and me["hospital"] is None
    no_fleet = api.post(
        "/api/operators/me/duty", json={"on_duty": True}, headers=loose.session.headers
    )
    assert no_fleet.status_code == 409
    assert no_fleet.json()["error"]["code"] == "operator_without_fleet"

    crew = make_operator(db, api, "crew@example.com", hospital.hospital_id)
    on = api.post("/api/operators/me/duty", json={"on_duty": True}, headers=crew.session.headers)
    assert on.status_code == 200 and on.json()["status"] == "available"
    assert on.json()["hospital"]["id"] == str(hospital.hospital_id)

    edited = api.patch(
        "/api/operators/me",
        json={"phone": "+91 90000 00001", "license_number": "MH-DL-123"},
        headers=crew.session.headers,
    )
    assert edited.status_code == 200 and edited.json()["license_number"] == "MH-DL-123"
    for forbidden in (
        {"status": "available"},
        {"hospital_id": str(uuid.uuid4())},
        {"role": "hospital_admin"},
    ):
        response = api.patch("/api/operators/me", json=forbidden, headers=crew.session.headers)
        assert response.status_code == 422, forbidden


def test_profile_created_lazily_for_pre_stage7_operators(api: TestClient, db: Session) -> None:
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="old@example.com")
    session = login(api, "old@example.com")
    response = api.get("/api/operators/me", headers=session.headers)
    assert response.status_code == 200 and response.json()["status"] == "offline"


def test_invitation_attaches_operator_to_fleet(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    issued = auth_service.create_operator_invitation(
        db, email="newcrew@example.com", invited_by="test", hospital_id=hospital.hospital_id
    )
    created = api.post(
        "/api/auth/register/ambulance-operator",
        json={
            "invitation_token": issued.token,
            "full_name": "Synthetic Crew",
            "password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert created.status_code == 201, created.text
    operator = db.scalar(
        select(AmbulanceOperator).where(
            AmbulanceOperator.user_id == uuid.UUID(created.json()["id"])
        )
    )
    assert operator is not None and operator.hospital_id == hospital.hospital_id
    assert operator.status is OperatorStatus.OFFLINE
    listed = api.get("/api/hospitals/me/ambulance-operators", headers=hospital.admin.headers).json()
    assert [o["email"] for o in listed] == ["newcrew@example.com"]


# ---------------------------------------------------------------------------
# Patients ask; hospitals dispatch
# ---------------------------------------------------------------------------


def test_patient_can_request_but_never_assign(
    api: TestClient, db: Session, hospital: HospitalAdminSession, patient: LoggedIn
) -> None:
    unsent = create_emergency(api, patient)
    path = f"/api/emergency-requests/{unsent['id']}/ambulance"
    assert api.post(path, headers=patient.headers).status_code == 409  # not sent anywhere yet

    sent = api.post(
        f"/api/emergency-requests/{unsent['id']}/select-hospital",
        json={"hospital_id": str(hospital.hospital_id)},
        headers=patient.headers,
    )
    assert sent.status_code == 200
    asked = api.post(path, headers=patient.headers)
    assert asked.status_code == 200 and asked.json()["ambulance_requested_at"]
    assert asked.json()["assignment"] is None and asked.json()["can_request"] is False
    again = api.post(path, headers=patient.headers)
    assert again.json()["ambulance_requested_at"] == asked.json()["ambulance_requested_at"]

    detail = api.get(f"/api/hospitals/me/requests/{unsent['id']}", headers=hospital.admin.headers)
    assert detail.json()["ambulance"]["requested_at"] == asked.json()["ambulance_requested_at"]
    assert detail.json()["ambulance"]["assignment_id"] is None  # nothing auto-dispatched
    assert db.scalar(select(AmbulanceAssignment.id)) is None

    stranger = patient_session(api, email="stranger@example.com")
    assert api.get(path, headers=stranger.headers).status_code == 404
    assert api.post(path, headers=stranger.headers).status_code == 404
    ambulance, _ = ready_ambulance(db, api, hospital)
    patient_dispatch = api.post(
        f"/api/hospitals/me/requests/{unsent['id']}/ambulance-assignments",
        json={"ambulance_id": ambulance["id"]},
        headers=patient.headers,
    )
    assert patient_dispatch.status_code == 403


def test_dispatch_needs_an_accepted_request_of_own_hospital(
    api: TestClient,
    db: Session,
    hospital: HospitalAdminSession,
    other_hospital: HospitalAdminSession,
    patient: LoggedIn,
) -> None:
    ambulance, crew = ready_ambulance(db, api, hospital)
    pending = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    early = dispatch(api, hospital, pending["id"], ambulance["id"])
    assert early.status_code == 409 and early.json()["error"]["code"] == "request_not_dispatchable"
    other_request = accepted_request(api, patient_session(api, "p2@example.com"), other_hospital)
    assert dispatch(api, hospital, other_request["id"], ambulance["id"]).status_code == 404
    # Another hospital's ambulance cannot be used either.
    theirs, _ = ready_ambulance(db, api, other_hospital, "AMB-900", "crew2@example.com")
    accepted = api.post(
        f"/api/hospitals/me/requests/{pending['id']}/accept",
        json={},
        headers=hospital.admin.headers,
    )
    assert accepted.status_code == 200
    assert dispatch(api, hospital, pending["id"], theirs["id"]).status_code == 404
    operator_try = api.post(
        f"/api/hospitals/me/requests/{pending['id']}/ambulance-assignments",
        json={"ambulance_id": ambulance["id"]},
        headers=crew.session.headers,
    )
    assert operator_try.status_code == 403


def test_eligible_list_explains_and_never_picks(
    api: TestClient, db: Session, hospital: HospitalAdminSession, patient: LoggedIn
) -> None:
    near, _ = ready_ambulance(db, api, hospital, "AMB-1", "c1@example.com")
    far, _ = ready_ambulance(db, api, hospital, "AMB-2", "c2@example.com")
    api.patch(
        f"/api/hospitals/me/ambulances/{far['id']}",
        json={"base_latitude": 18.70, "base_longitude": 73.95},
        headers=hospital.admin.headers,
    )
    broken = add_ambulance(api, hospital.admin, "AMB-3")
    api.post(
        f"/api/hospitals/me/ambulances/{broken['id']}/service-status",
        json={"out_of_service": True},
        headers=hospital.admin.headers,
    )
    bls = add_ambulance(
        api, hospital.admin, "AMB-4", ambulance_type="bls", capabilities=["stretcher"]
    )
    request = accepted_request(api, patient, hospital)

    listed = api.get(
        f"/api/hospitals/me/requests/{request['id']}/eligible-ambulances?capability=oxygen",
        headers=hospital.admin.headers,
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [i["ambulance"]["ambulance_number"] for i in items[:2]] == ["AMB-1", "AMB-2"]
    assert items[0]["eligible"] and items[0]["location_source"] == "station"
    assert items[0]["distance_km"] < items[1]["distance_km"]
    by_number = {i["ambulance"]["ambulance_number"]: i for i in items}
    assert "Ambulance is out of service." in by_number["AMB-3"]["reasons"]
    assert by_number["AMB-4"]["missing_capabilities"] == ["oxygen"]
    assert "No operator is assigned to this ambulance." in by_number["AMB-4"]["reasons"]
    assert db.scalar(select(AmbulanceAssignment.id)) is None

    for ineligible in (broken, bls):
        refused = dispatch(api, hospital, request["id"], ineligible["id"])
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "ambulance_not_eligible"
    missing = dispatch(
        api, hospital, request["id"], near["id"], required_capabilities=["cardiac_monitor"]
    )
    assert missing.status_code == 409


def test_one_active_assignment_per_request_and_ambulance(
    api: TestClient, db: Session, trip: Trip
) -> None:
    second_ambulance, _ = ready_ambulance(db, api, trip.hospital, "AMB-202", "c2@example.com")
    same_request = dispatch(api, trip.hospital, trip.request["id"], second_ambulance["id"])
    assert same_request.status_code == 409
    other = accepted_request(api, patient_session(api, "p2@example.com"), trip.hospital)
    busy = dispatch(api, trip.hospital, other["id"], trip.ambulance["id"])
    assert busy.status_code == 409  # ambulance no longer "available"
    # Even forcing the ambulance back to "available" in the database, the partial
    # unique index refuses a second active assignment for it.
    db.execute(update(Ambulance).values(status="available"))
    db.execute(update(AmbulanceOperator).values(status="available"))
    db.commit()
    forced = dispatch(api, trip.hospital, other["id"], trip.ambulance["id"])
    assert forced.status_code == 409 and forced.json()["error"]["code"] == "assignment_conflict"


def test_concurrent_dispatch_of_one_ambulance(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    ambulance, _ = ready_ambulance(db, api, hospital)
    requests = [
        accepted_request(api, patient_session(api, f"p{i}@example.com"), hospital) for i in range(4)
    ]
    statuses: list[int] = []
    barrier = threading.Barrier(len(requests))

    def send(request_id: str) -> None:
        with thread_client() as client:
            barrier.wait()
            response = client.post(
                f"/api/hospitals/me/requests/{request_id}/ambulance-assignments",
                json={"ambulance_id": ambulance["id"]},
                headers=hospital.admin.headers,
            )
            statuses.append(response.status_code)

    threads = [threading.Thread(target=send, args=(r["id"],)) for r in requests]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [201, 409, 409, 409]
    assert len(db.scalars(select(AmbulanceAssignment.id)).all()) == 1
    assert len(db.scalars(select(AmbulanceAssignmentHistory.id)).all()) == 1


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def _statuses(db: Session, trip: Trip) -> tuple[str, str]:
    db.expire_all()
    ambulance = db.get(Ambulance, uuid.UUID(trip.ambulance["id"]))
    operator = db.get(AmbulanceOperator, trip.crew.operator_id)
    assert ambulance is not None and operator is not None
    return ambulance.status.value, operator.status.value


def test_full_trip_lifecycle(api: TestClient, db: Session, trip: Trip) -> None:
    assert trip.assignment["status"] == "pending_operator_acceptance"
    assert trip.assignment["allowed_actions"] == ["cancel"]  # hospital view
    assert _statuses(db, trip) == ("assigned", "assigned")
    crew_view = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}", headers=trip.crew.session.headers
    ).json()
    assert crew_view["allowed_actions"] == ["accept", "reject"]
    assert crew_view["patient_contact"]["contact_phone"]
    assert crew_view["dispatch_note"] == "Gate 2"
    assert not {"description", "symptoms_summary", "medical_notes"} & set(str(crew_view).split("'"))

    expected = {
        "accept": ("accepted", "assigned", "assigned"),
        "start": ("en_route_to_pickup", "en_route_to_pickup", "on_trip"),
        "arrive_pickup": ("arrived_at_pickup", "at_pickup", "on_trip"),
        "onboard": ("patient_onboard", "transporting", "on_trip"),
        "depart": ("en_route_to_hospital", "transporting", "on_trip"),
        "arrive_hospital": ("arrived_at_hospital", "at_hospital", "on_trip"),
        "complete": ("completed", "available", "available"),
    }
    for action, (status, ambulance_status, operator_status) in expected.items():
        body = drive(api, trip, action)
        assert body["status"] == status
        assert _statuses(db, trip) == (ambulance_status, operator_status)
    assert body["completed_at"] and body["is_active"] is False
    assert [h["new_status"] for h in body["history"]] == [
        "pending_operator_acceptance",
        *[status for status, _, _ in expected.values()],
    ]

    patient_view = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}", headers=trip.patient.headers
    ).json()
    assert patient_view["allowed_actions"] == []
    assert patient_view["patient_contact"] is None and patient_view["dispatch_note"] is None
    request = api.get(
        f"/api/emergency-requests/{trip.request['id']}", headers=trip.patient.headers
    ).json()
    assert request["ambulance"]["assignment_status"] == "completed"
    done = api.post(
        f"/api/hospitals/me/requests/{trip.request['id']}/complete",
        json={},
        headers=trip.hospital.admin.headers,
    )
    assert done.status_code == 200


def test_invalid_transitions_and_role_limits(api: TestClient, trip: Trip) -> None:
    aid = trip.assignment["id"]
    skipped = act(api, trip.crew.session, aid, "onboard")
    assert skipped.status_code == 409
    assert skipped.json()["error"]["code"] == "invalid_status_transition"
    assert act(api, trip.patient, aid, "cancel", "x" * 5).status_code == 403
    assert act(api, trip.hospital.admin, aid, "accept").status_code == 403
    assert act(api, trip.crew.session, aid, "cancel", "Not me").status_code == 403
    assert (
        api.post(
            f"/api/ambulance-assignments/{aid}/teleport", headers=trip.crew.session.headers
        ).status_code
        == 422
    )


def test_reject_requires_reason_and_frees_the_ambulance(
    api: TestClient, db: Session, trip: Trip
) -> None:
    aid = trip.assignment["id"]
    no_reason = act(api, trip.crew.session, aid, "reject")
    assert no_reason.status_code == 409 and no_reason.json()["error"]["code"] == "reason_required"
    rejected = act(api, trip.crew.session, aid, "reject", "Vehicle tyre puncture")
    assert rejected.status_code == 200
    assert rejected.json()["rejection_reason"] == "Vehicle tyre puncture"
    assert _statuses(db, trip) == ("available", "available")
    assert act(api, trip.crew.session, aid, "accept").status_code == 409
    # Reassignment is an explicit new dispatch.
    again = dispatch(api, trip.hospital, trip.request["id"], trip.ambulance["id"])
    assert again.status_code == 201
    hidden = api.get(f"/api/ambulance-assignments/{aid}", headers=trip.patient.headers).json()
    assert hidden["rejection_reason"] is None  # crew reasons stay with staff


def test_hospital_cancels_before_pickup_only(api: TestClient, db: Session, trip: Trip) -> None:
    drive(api, trip, "accept", "start", "arrive_pickup", "onboard")
    late = act(api, trip.hospital.admin, trip.assignment["id"], "cancel", "Changed plan")
    assert late.status_code == 409
    early_trip_request = accepted_request(
        api, patient_session(api, "p2@example.com"), trip.hospital
    )
    second, _ = ready_ambulance(db, api, trip.hospital, "AMB-303", "c3@example.com")
    created = dispatch(api, trip.hospital, early_trip_request["id"], second["id"]).json()
    cancelled = act(
        api, trip.hospital.admin, created["id"], "cancel", "Patient found own transport"
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"


def test_patient_cancellation_cascades_until_onboard(
    api: TestClient, db: Session, trip: Trip
) -> None:
    blocked = api.post(
        f"/api/hospitals/me/requests/{trip.request['id']}/complete",
        json={},
        headers=trip.hospital.admin.headers,
    )
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ambulance_trip_active"
    drive(api, trip, "accept", "start")
    cancelled = api.post(
        f"/api/emergency-requests/{trip.request['id']}/cancel",
        json={"reason": "Feeling better"},
        headers=trip.patient.headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    db.expire_all()
    assignment = db.get(AmbulanceAssignment, uuid.UUID(trip.assignment["id"]))
    assert assignment is not None and assignment.status.value == "cancelled"
    assert _statuses(db, trip) == ("available", "available")

    second_patient = patient_session(api, "p2@example.com")
    request = accepted_request(api, second_patient, trip.hospital)
    created = dispatch(api, trip.hospital, request["id"], trip.ambulance["id"]).json()
    for action in ("accept", "start", "arrive_pickup", "onboard"):
        assert act(api, trip.crew.session, created["id"], action).status_code == 200
    onboard = api.post(
        f"/api/emergency-requests/{request['id']}/cancel", json={}, headers=second_patient.headers
    )
    assert onboard.status_code == 409
    assert onboard.json()["error"]["code"] == "ambulance_trip_in_progress"


def test_unanswered_assignment_expires(api: TestClient, db: Session, trip: Trip) -> None:
    db.execute(
        update(AmbulanceAssignment).values(respond_by=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()
    late = act(api, trip.crew.session, trip.assignment["id"], "accept")
    assert late.status_code == 409 and late.json()["error"]["code"] == "assignment_expired"
    view = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}", headers=trip.hospital.admin.headers
    ).json()
    assert view["status"] == "cancelled" and "Not accepted within" in view["cancellation_reason"]
    assert view["history"][-1]["actor_label"] == "HealthGrid (automatic)"
    assert _statuses(db, trip) == ("available", "available")


def test_suspended_operator_cannot_accept(api: TestClient, db: Session, trip: Trip) -> None:
    db.execute(update(AmbulanceOperator).values(status="suspended", suspended_reason="Test"))
    db.commit()
    response = act(api, trip.crew.session, trip.assignment["id"], "accept")
    assert response.status_code == 409 and response.json()["error"]["code"] == "operator_suspended"
    busy = api.post(
        f"/api/hospitals/me/ambulance-operators/{trip.crew.operator_id}/suspend",
        json={"reason": "Should not work mid-trip"},
        headers=trip.hospital.admin.headers,
    )
    assert busy.status_code == 409


def test_trip_is_visible_only_to_its_participants(
    api: TestClient, db: Session, trip: Trip, other_hospital: HospitalAdminSession
) -> None:
    path = f"/api/ambulance-assignments/{trip.assignment['id']}"
    for who in (trip.patient, trip.hospital.admin, trip.crew.session):
        assert api.get(path, headers=who.headers).status_code == 200
    stranger = patient_session(api, "stranger@example.com")
    other_crew = make_operator(db, api, "other@example.com", trip.hospital.hospital_id)
    for who in (stranger, other_hospital.admin, other_crew.session):
        assert api.get(path, headers=who.headers).status_code == 404
        assert api.get(f"{path}/route", headers=who.headers).status_code == 404
    staff = staff_session(db, api)
    assert api.get(path, headers=staff.headers).status_code == 403
    assert api.get(path).status_code == 401
    assert (
        api.get(
            f"/api/ambulance-assignments/{uuid.uuid4()}", headers=trip.patient.headers
        ).status_code
        == 404
    )


def test_assignment_history_is_append_only(db: Session, trip: Trip) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE ambulance_assignment_history SET reason = 'forged'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM ambulance_assignment_history"))
    db.rollback()


def test_fleet_changes_blocked_during_a_trip(api: TestClient, trip: Trip) -> None:
    base = f"/api/hospitals/me/ambulances/{trip.ambulance['id']}"
    headers = trip.hospital.admin.headers
    assert (
        api.post(
            f"{base}/service-status", json={"out_of_service": True}, headers=headers
        ).status_code
        == 409
    )
    assert api.post(f"{base}/crew", json={"operator_id": None}, headers=headers).status_code == 409
    assert api.post(f"{base}/deactivate", headers=headers).status_code == 409
    assert api.patch(base, json={"capabilities": []}, headers=headers).status_code == 409
    duty = api.post(
        "/api/operators/me/duty", json={"on_duty": False}, headers=trip.crew.session.headers
    )
    assert duty.status_code == 409


# ---------------------------------------------------------------------------
# GPS
# ---------------------------------------------------------------------------


def test_gps_only_on_accepted_active_trips(api: TestClient, db: Session, trip: Trip) -> None:
    aid = trip.assignment["id"]
    before = send_fix(api, trip.crew, aid, fix())
    assert before.status_code == 409 and before.json()["error"]["code"] == "tracking_not_allowed"
    drive(api, trip, "accept")
    ok = send_fix(api, trip.crew, aid, fix(heading=90, speed_mps=8.5))
    assert ok.status_code == 200, ok.text
    assert ok.json()["accepted"] is True and ok.json()["next_interval_seconds"] == 5
    drive(api, trip, "start", "arrive_pickup", "onboard", "depart", "arrive_hospital", "complete")
    after = send_fix(api, trip.crew, aid, fix(seconds_ago=0))
    assert after.status_code == 409  # tracking stops with the trip
    view = api.get(f"/api/ambulance-assignments/{aid}", headers=trip.patient.headers).json()
    assert view["last_location"] is None and view["tracking_allowed"] is False


@pytest.mark.parametrize(
    "body",
    [
        fix(latitude=91),
        fix(longitude=-181),
        fix(accuracy=-1),
        fix(heading=361),
        fix(speed_mps=-2),
        {**fix(), "recorded_at": "2026-01-01T10:00:00"},  # no time zone
        {**fix(), "ambulance_id": str(uuid.uuid4())},  # unknown field
    ],
)
def test_gps_validation(api: TestClient, trip: Trip, body: dict) -> None:
    drive(api, trip, "accept")
    assert send_fix(api, trip.crew, trip.assignment["id"], body).status_code == 422


def test_gps_ordering_staleness_and_accuracy(api: TestClient, db: Session, trip: Trip) -> None:
    aid = trip.assignment["id"]
    drive(api, trip, "accept", "start")
    newer = send_fix(api, trip.crew, aid, fix(18.531, 73.861, seconds_ago=5)).json()
    assert newer["accepted"]
    older = send_fix(api, trip.crew, aid, fix(18.999, 73.999, seconds_ago=20)).json()
    assert older == {**older, "accepted": False, "reason": "out_of_order"}
    stale = send_fix(api, trip.crew, aid, fix(seconds_ago=600)).json()
    assert stale["accepted"] is False and stale["reason"] == "stale"
    vague = send_fix(api, trip.crew, aid, fix(accuracy=5000)).json()
    assert vague["accepted"] is False and vague["reason"] == "inaccurate"
    future = send_fix(api, trip.crew, aid, fix(seconds_ago=-300))
    assert future.status_code == 409 and future.json()["error"]["code"] == "gps_clock_skew"

    db.expire_all()
    ambulance = db.get(Ambulance, uuid.UUID(trip.ambulance["id"]))
    assert ambulance is not None
    assert round(ambulance.latitude or 0, 3) == 18.531  # the out-of-order fix was ignored
    hospital_view = api.get(
        f"/api/ambulance-assignments/{aid}", headers=trip.hospital.admin.headers
    ).json()
    assert hospital_view["last_location"]["latitude"] == 18.531
    assert hospital_view["last_location"]["is_stale"] is False


def test_gps_from_another_operator_is_refused(api: TestClient, db: Session, trip: Trip) -> None:
    drive(api, trip, "accept")
    other = make_operator(db, api, "other@example.com", trip.hospital.hospital_id)
    assert send_fix(api, other, trip.assignment["id"], fix()).status_code == 404
    response = api.post(
        f"/api/ambulance-assignments/{trip.assignment['id']}/location",
        json=fix(),
        headers=trip.hospital.admin.headers,
    )
    assert response.status_code == 403
    response = api.post(
        f"/api/ambulance-assignments/{trip.assignment['id']}/location",
        json=fix(),
        headers=trip.patient.headers,
    )
    assert response.status_code == 403


def test_trail_is_thinned_and_purged(
    api: TestClient, db: Session, trip: Trip, monkeypatch: pytest.MonkeyPatch
) -> None:
    aid = trip.assignment["id"]
    drive(api, trip, "accept", "start")
    # Five fixes 1 s apart, ~1 m apart: only the first is kept in the trail.
    for i in range(5):
        response = send_fix(
            api, trip.crew, aid, fix(18.53 + i * 0.00001, 73.86, seconds_ago=10 - i)
        )
        assert response.json()["accepted"]
    # A real move (~550 m) is kept.
    send_fix(api, trip.crew, aid, fix(18.535, 73.86, seconds_ago=1))
    assert len(db.scalars(select(AmbulanceLocationHistory.id)).all()) == 2
    trail = api.get(f"/api/ambulance-assignments/{aid}/trail", headers=trip.hospital.admin.headers)
    assert len(trail.json()) == 2
    assert (
        api.get(f"/api/ambulance-assignments/{aid}/trail", headers=trip.patient.headers).json()
        == []
    )

    db.execute(
        update(AmbulanceLocationHistory).values(
            server_received_at=datetime.now(UTC) - timedelta(days=31)
        )
    )
    db.commit()
    assert purge_location_history(db) == 2
    assert db.scalar(select(AmbulanceLocationHistory.id)) is None


def test_gps_rate_limit(api: TestClient, trip: Trip, monkeypatch: pytest.MonkeyPatch) -> None:
    drive(api, trip, "accept")
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(get_settings(), "gps_updates_per_minute", 2)
    codes = [
        send_fix(api, trip.crew, trip.assignment["id"], fix(seconds_ago=3 - i)).status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_patient_sees_approximate_position_and_staleness(
    api: TestClient, db: Session, trip: Trip
) -> None:
    drive(api, trip, "accept", "start")
    send_fix(api, trip.crew, trip.assignment["id"], fix(18.534567, 73.861234))
    view = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}", headers=trip.patient.headers
    ).json()
    assert view["last_location"]["latitude"] == 18.5346  # ~10 m
    assert view["last_location"]["is_stale"] is False
    db.execute(
        update(Ambulance).values(last_location_update=datetime.now(UTC) - timedelta(minutes=5))
    )
    db.commit()
    later = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}", headers=trip.patient.headers
    ).json()
    assert later["last_location"]["is_stale"] is True  # shown as last known, not live
    assert later["last_location"]["age_seconds"] >= 300


# ---------------------------------------------------------------------------
# Real-time events
# ---------------------------------------------------------------------------


def test_assignment_and_location_events_reach_only_participants(
    api: TestClient,
    db: Session,
    hospital: HospitalAdminSession,
    other_hospital: HospitalAdminSession,
    patient: LoggedIn,
) -> None:
    ambulance, crew = ready_ambulance(db, api, hospital)
    request = accepted_request(api, patient, hospital)
    stranger = patient_session(api, "stranger@example.com")
    with (
        connect(api, patient) as patient_ws,
        connect(api, hospital.admin) as hospital_ws,
        connect(api, crew.session) as crew_ws,
        connect(api, other_hospital.admin) as other_ws,
        connect(api, stranger) as stranger_ws,
    ):
        created = dispatch(api, hospital, request["id"], ambulance["id"]).json()
        for ws in (patient_ws, hospital_ws, crew_ws):
            event = next_event(ws, "ambulance.assignment_created")
            assert event["data"]["assignment_id"] == created["id"]
            assert event["data"]["status"] == "pending_operator_acceptance"
            assert not PRIVATE_KEYS & set(event["data"])
        channel = f"assignment:{created['id']}"
        for ws in (patient_ws, hospital_ws, crew_ws):
            assert subscribe(ws, channel)["event_type"] == "subscription.confirmed"
        for ws in (other_ws, stranger_ws):
            assert subscribe(ws, channel)["event_type"] == "subscription.rejected"

        assert act(api, crew.session, created["id"], "accept").status_code == 200
        for ws in (patient_ws, hospital_ws):
            assert next_event(ws, "ambulance.assignment_accepted")["data"]["status"] == "accepted"

        assert send_fix(api, crew, created["id"], fix(18.534567, 73.861234)).json()["accepted"]
        for ws in (patient_ws, hospital_ws, crew_ws):
            location = next_event(ws, "ambulance.location_updated")
            assert location["data"]["latitude"] == 18.5346
            assert location["data"]["assignment_id"] == created["id"]
            # The ambulance position is the payload; nothing about the patient.
            assert not (PRIVATE_KEYS - {"latitude", "longitude"}) & set(location["data"])
        assert_nothing_pending(other_ws)
        assert_nothing_pending(stranger_ws)


def test_failed_gps_update_publishes_nothing(api: TestClient, trip: Trip) -> None:
    drive(api, trip, "accept")
    with connect(api, trip.hospital.admin) as ws:
        subscribe(ws, f"assignment:{trip.assignment['id']}")
        assert (
            send_fix(api, trip.crew, trip.assignment["id"], fix(seconds_ago=900)).json()["accepted"]
            is False
        )
        assert_nothing_pending(ws)


def test_ambulance_request_event_reaches_hospital(
    api: TestClient, db: Session, hospital: HospitalAdminSession, patient: LoggedIn
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    with connect(api, hospital.admin) as ws:
        api.post(f"/api/emergency-requests/{request['id']}/ambulance", headers=patient.headers)
        event = next_event(ws, "ambulance.requested")
        assert event["data"]["request_id"] == request["id"]
        assert not PRIVATE_KEYS & set(event["data"])


def test_duty_change_refreshes_the_fleet_hospital(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    ambulance, crew = ready_ambulance(db, api, hospital)
    with connect(api, hospital.admin) as ws:
        off = api.post(
            "/api/operators/me/duty", json={"on_duty": False}, headers=crew.session.headers
        )
        assert off.status_code == 200
        event = next_event(ws, "ambulance.updated")
        assert event["data"]["ambulance_id"] == ambulance["id"]
        assert set(event["data"]) == {"hospital_id", "ambulance_id", "status", "version"}


# ---------------------------------------------------------------------------
# Routing (local stub speaking the OSRM route API)
# ---------------------------------------------------------------------------


class _RouteStub(BaseHTTPRequestHandler):
    calls: list[str] = []
    mode = "ok"

    def do_GET(self) -> None:  # noqa: N802
        type(self).calls.append(self.path)
        if self.mode == "slow":
            time.sleep(1.5)
        points = self.path.split("/route/v1/driving/")[1].split("?")[0].split(";")
        legs = [{"distance": 4000.0, "duration": 480.0} for _ in points[1:]]
        coordinates = [[float(p.split(",")[0]), float(p.split(",")[1])] for p in points]
        body: dict[str, Any] = {
            "code": "Ok" if self.mode != "noroute" else "NoRoute",
            "routes": [
                {"legs": legs, "geometry": {"type": "LineString", "coordinates": coordinates}}
            ],
        }
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


class _QuietServer(HTTPServer):
    def handle_error(self, request: object, client_address: object) -> None:
        pass


@pytest.fixture
def osrm(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_RouteStub]]:
    server = _QuietServer(("127.0.0.1", 0), _RouteStub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _RouteStub.calls = []
    _RouteStub.mode = "ok"
    monkeypatch.setattr(get_settings(), "osrm_base_url", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(get_settings(), "osrm_timeout_seconds", 0.5)
    yield _RouteStub
    server.shutdown()


def test_route_without_osrm_never_invents_an_eta(api: TestClient, trip: Trip) -> None:
    drive(api, trip, "accept", "start")
    send_fix(api, trip.crew, trip.assignment["id"], fix(18.54, 73.87))
    route = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}/route", headers=trip.patient.headers
    ).json()
    assert route["phase"] == "to_pickup" and route["provider"] is None
    assert route["available"] is False and route["traffic_aware"] is False
    assert route["eta_minutes_to_pickup"] is None and route["eta_minutes_to_hospital"] is None
    assert [(leg["from_label"], leg["to_label"]) for leg in route["legs"]] == [
        ("Ambulance", "Pickup"),
        ("Pickup", "Hospital"),
    ]
    assert all(
        leg["straight_line_km"] > 0 and leg["duration_minutes"] is None for leg in route["legs"]
    )
    assert "no travel time" in route["note"].lower()


def test_route_with_osrm_and_cache(api: TestClient, trip: Trip, osrm: type[_RouteStub]) -> None:
    path = f"/api/ambulance-assignments/{trip.assignment['id']}/route"
    drive(api, trip, "accept", "start")
    send_fix(api, trip.crew, trip.assignment["id"], fix(18.54, 73.87, seconds_ago=2))
    route = api.get(path, headers=trip.hospital.admin.headers).json()
    assert route["provider"] == "osrm" and route["available"] is True
    assert route["eta_minutes_to_pickup"] == 8.0 and route["eta_minutes_to_hospital"] == 16.0
    assert len(route["geometry"]) == 3 and "No live traffic" in route["note"]
    api.get(path, headers=trip.patient.headers)
    assert len(osrm.calls) == 1  # cached for the same ~100 m position
    send_fix(api, trip.crew, trip.assignment["id"], fix(18.56, 73.89, seconds_ago=1))
    api.get(path, headers=trip.patient.headers)
    assert len(osrm.calls) == 2  # moved: recalculated

    drive(api, trip, "arrive_pickup", "onboard", "depart")
    to_hospital = api.get(path, headers=trip.patient.headers).json()
    assert to_hospital["phase"] == "to_hospital"
    assert to_hospital["eta_minutes_to_pickup"] is None
    assert to_hospital["eta_minutes_to_hospital"] == 8.0


@pytest.mark.parametrize("mode", ["slow", "noroute"])
def test_route_falls_back_when_osrm_fails(
    api: TestClient, trip: Trip, osrm: type[_RouteStub], monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setattr(get_settings(), "route_cache_seconds", 0)
    osrm.mode = mode
    drive(api, trip, "accept")
    route = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}/route", headers=trip.patient.headers
    )
    assert route.status_code == 200
    assert route.json()["available"] is False and route.json()["eta_minutes_to_hospital"] is None


def test_route_without_gps_uses_pickup_to_hospital(api: TestClient, trip: Trip) -> None:
    route = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}/route",
        headers=trip.hospital.admin.headers,
    ).json()
    assert route["ambulance_position"] is None
    assert [(leg["from_label"], leg["to_label"]) for leg in route["legs"]] == [
        ("Pickup", "Hospital")
    ]
    assert route["pickup"] == {"latitude": PICKUP[0], "longitude": PICKUP[1]}
    assert route["destination"] == {"latitude": HOSPITAL_AT[0], "longitude": HOSPITAL_AT[1]}
