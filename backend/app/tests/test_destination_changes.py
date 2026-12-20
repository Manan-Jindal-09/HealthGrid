# ruff: noqa: F811  (fixtures imported from test_ambulances)
"""Stage 9: ambulance destination-change workflow (request -> review -> destination
update), its permissions, concurrency, route recalculation, events and audit trail."""

import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.models import (
    AmbulanceAssignment,
    AmbulanceAssignmentHistory,
    AuditLog,
    DestinationChangeRequest,
    HospitalVerificationStatus,
)
from app.tests.helpers import (
    HospitalAdminSession,
    LoggedIn,
    create_hospital,
    hospital_with_admin,
    patient_session,
    set_hospital_status,
    staff_session,
    thread_client,
)
from app.tests.test_ambulances import (  # noqa: F401  (fixtures)
    Trip,
    act,
    drive,
    hospital,
    osrm,
    other_hospital,
    patient,
    trip,
)
from app.tests.test_realtime import (
    PRIVATE_KEYS,
    assert_nothing_pending,
    connect,
    next_event,
    subscribe,
)

pytestmark = pytest.mark.integration


def ask(api: TestClient, who: LoggedIn, trip: Trip, hospital_id: object, reason: str = "Closer"):  # type: ignore[no-untyped-def]
    return api.post(
        f"/api/ambulance-assignments/{trip.assignment['id']}/destination-change-requests",
        json={"proposed_hospital_id": str(hospital_id), "reason": f"{reason} hospital."},
        headers=who.headers,
    )


def review(api: TestClient, who: LoggedIn, change_id: str, action: str, reason: str | None = None):  # type: ignore[no-untyped-def]
    body = {"reason": reason} if reason else {}
    return api.post(
        f"/api/destination-change-requests/{change_id}/{action}", json=body, headers=who.headers
    )


def detail(api: TestClient, who: LoggedIn, trip: Trip) -> dict:
    response = api.get(f"/api/ambulance-assignments/{trip.assignment['id']}", headers=who.headers)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def receiving(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-c@example.com", name="Hospital C")


@pytest.fixture
def moving(api: TestClient, trip: Trip) -> Trip:
    drive(api, trip, "accept", "start")
    return trip


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------


def test_patient_requests_and_proposed_hospital_approves(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    trip = moving
    created = ask(api, trip.patient, trip, receiving.hospital_id)
    assert created.status_code == 201, created.text
    change = created.json()
    assert change["status"] == "pending"
    assert change["current_hospital"]["id"] == str(trip.hospital.hospital_id)
    assert change["proposed_hospital"]["name"] == "Hospital C"
    assert change["can_cancel"] is True and change["can_approve"] is False

    # Requesting does not move the trip.
    assert detail(api, trip.patient, trip)["hospital"]["id"] == str(trip.hospital.hospital_id)

    queue = api.get(
        "/api/hospitals/me/destination-change-requests?pending=true",
        headers=receiving.admin.headers,
    ).json()
    assert [c["id"] for c in queue] == [change["id"]]
    assert queue[0]["can_approve"] is True and queue[0]["trip"]["ambulance_number"]
    # The reviewing hospital sees the trip brief, never the patient's identity or text.
    assert not {"patient_contact", "patient_name", "description"} & set(queue[0]["trip"])

    approved = review(api, receiving.admin, change["id"], "approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["route_available"] is False  # no OSRM configured: never invented

    after = detail(api, trip.patient, trip)
    assert after["hospital"]["id"] == str(receiving.hospital_id)
    assert after["dispatching_hospital"]["id"] == str(trip.hospital.hospital_id)
    assert after["destination_changed_at"] is not None
    # History keeps the old destination.
    reasons = [h["reason"] for h in after["history"]]
    assert "Destination changed from Hospital A to Hospital C." in reasons

    route = api.get(
        f"/api/ambulance-assignments/{trip.assignment['id']}/route", headers=trip.patient.headers
    ).json()
    assert route["available"] is False and route["eta_minutes_to_hospital"] is None


def test_operator_and_dispatcher_can_request(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession
) -> None:
    by_operator = ask(api, moving.crew.session, moving, receiving.hospital_id)
    assert by_operator.status_code == 201, by_operator.text
    cancelled = review(api, moving.crew.session, by_operator.json()["id"], "cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    by_dispatcher = ask(api, moving.hospital.admin, moving, receiving.hospital_id)
    assert by_dispatcher.status_code == 201, by_dispatcher.text


def test_unrelated_users_cannot_request_or_read(
    api: TestClient,
    db: Session,
    moving: Trip,
    other_hospital: HospitalAdminSession,  # noqa: F811
    receiving: HospitalAdminSession,
) -> None:
    stranger = patient_session(api, "stranger@example.com")
    staff = staff_session(db, api)
    assert ask(api, stranger, moving, receiving.hospital_id).status_code == 404
    assert ask(api, other_hospital.admin, moving, receiving.hospital_id).status_code == 404
    assert ask(api, staff, moving, receiving.hospital_id).status_code in (403, 404)
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    for who in (stranger, other_hospital.admin):
        assert (
            api.get(f"/api/destination-change-requests/{change['id']}", headers=who.headers)
        ).status_code == 404
        assert review(api, who, change["id"], "approve").status_code in (403, 404)


def test_invalid_and_unapproved_hospitals_are_refused(
    api: TestClient, db: Session, moving: Trip
) -> None:
    assert ask(api, moving.patient, moving, uuid.uuid4()).status_code == 404
    pending = create_hospital(db, name="Pending H", status=HospitalVerificationStatus.PENDING)
    assert ask(api, moving.patient, moving, pending.id).status_code == 404
    same = ask(api, moving.patient, moving, moving.hospital.hospital_id)
    assert same.status_code == 409 and same.json()["error"]["code"] == "destination_unchanged"
    short = api.post(
        f"/api/ambulance-assignments/{moving.assignment['id']}/destination-change-requests",
        json={"proposed_hospital_id": str(pending.id), "reason": "x"},
        headers=moving.patient.headers,
    )
    assert short.status_code == 422


def test_duplicate_pending_request_is_refused(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession, db: Session
) -> None:
    other = create_hospital(db, name="Hospital D")
    assert ask(api, moving.patient, moving, receiving.hospital_id).status_code == 201
    second = ask(api, moving.crew.session, moving, other.id)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "destination_change_pending"


@pytest.mark.parametrize("finish", [("arrive_hospital",), ("arrive_hospital", "complete")])
def test_no_change_once_at_hospital_or_completed(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession, finish: tuple[str, ...]
) -> None:
    drive(api, moving, "arrive_pickup", "onboard", "depart", *finish)
    refused = ask(api, moving.patient, moving, receiving.hospital_id)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "destination_change_not_possible"


def test_no_change_on_cancelled_trip(
    api: TestClient, trip: Trip, receiving: HospitalAdminSession
) -> None:
    response = act(api, trip.hospital.admin, trip.assignment["id"], "cancel", "Not needed")
    assert response.status_code == 200, response.text
    assert ask(api, trip.patient, trip, receiving.hospital_id).status_code == 409


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------


def test_reject_requires_reason_and_keeps_destination(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    assert review(api, receiving.admin, change["id"], "reject").status_code in (409, 422)
    rejected = review(api, receiving.admin, change["id"], "reject", "No ICU bed free")
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert rejected.json()["review_reason"] == "No ICU bed free"
    assert detail(api, moving.patient, moving)["hospital"]["id"] == str(moving.hospital.hospital_id)
    again = review(api, receiving.admin, change["id"], "approve")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "destination_change_not_pending"


def test_dispatcher_may_veto_but_not_approve(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    assert review(api, moving.hospital.admin, change["id"], "approve").status_code == 403
    assert review(api, moving.patient, change["id"], "approve").status_code == 403
    assert review(api, moving.crew.session, change["id"], "approve").status_code == 403
    veto = review(api, moving.hospital.admin, change["id"], "reject", "Crew needed here")
    assert veto.status_code == 200 and veto.json()["status"] == "rejected"


def test_only_requester_cancels(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    assert review(api, moving.crew.session, change["id"], "cancel").status_code == 403
    assert review(api, moving.patient, change["id"], "cancel").status_code == 200


def test_proposed_hospital_unapproved_before_review(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    set_hospital_status(db, receiving.hospital_id, HospitalVerificationStatus.REJECTED)
    refused = review(api, receiving.admin, change["id"], "approve")
    assert refused.status_code in (403, 409)
    assert detail(api, moving.patient, moving)["hospital"]["id"] == str(moving.hospital.hospital_id)


def test_concurrent_approvals_change_destination_once(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    statuses: list[int] = []
    barrier = threading.Barrier(4)

    def send() -> None:
        with thread_client() as client:
            barrier.wait()
            response = client.post(
                f"/api/destination-change-requests/{change['id']}/approve",
                json={},
                headers=receiving.admin.headers,
            )
            statuses.append(response.status_code)

    threads = [threading.Thread(target=send) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [200, 409, 409, 409]
    moved = db.scalars(
        select(AmbulanceAssignmentHistory).where(
            AmbulanceAssignmentHistory.reason.like("Destination changed%")
        )
    ).all()
    assert len(moved) == 1


def test_trip_closing_supersedes_pending_change(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    drive(api, moving, "arrive_pickup", "onboard", "depart", "arrive_hospital", "complete")
    stored = db.get(DestinationChangeRequest, uuid.UUID(change["id"]))
    db.refresh(stored)
    assert stored is not None and stored.status.value == "superseded"
    assert review(api, receiving.admin, change["id"], "approve").status_code == 409


def test_receiving_hospital_sees_trip_without_patient_contact(
    api: TestClient, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    review(api, receiving.admin, change["id"], "approve")
    seen = detail(api, receiving.admin, moving)
    assert seen["patient_contact"] is None
    assert set(seen["allowed_actions"]) <= {"arrive_hospital", "complete"}
    listed = api.get("/api/hospitals/me/ambulance-assignments", headers=receiving.admin.headers)
    assert moving.assignment["id"] in [a["id"] for a in listed.json()]
    # A receiving hospital cannot cancel the dispatcher's trip.
    assert act(api, receiving.admin, moving.assignment["id"], "cancel", "x y z").status_code == 403


def test_destination_options_are_approved_hospitals_only(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    create_hospital(db, name="Rejected H", status=HospitalVerificationStatus.REJECTED)
    options = api.get(
        f"/api/ambulance-assignments/{moving.assignment['id']}/destination-options",
        headers=moving.patient.headers,
    )
    assert options.status_code == 200, options.text
    names = [o["name"] for o in options.json()]
    assert "Hospital C" in names and "Rejected H" not in names and "Hospital A" not in names


def test_distances_are_geodesic_metres(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    """Regression: a loaded WKB element was bound as geometry, so the trip brief showed
    planar degrees (about 0 km) instead of metres along the earth."""
    db.execute(
        text(
            "UPDATE hospitals SET location = ST_GeogFromText('SRID=4326;POINT(73.90 18.60)') "
            "WHERE id = :id"
        ),
        {"id": receiving.hospital_id},
    )
    db.commit()
    expected_km = db.scalar(
        text(
            "SELECT ST_Distance(a.pickup_location, h.location) / 1000 "
            "FROM ambulance_assignments a, hospitals h WHERE a.id = :a AND h.id = :h"
        ),
        {"a": moving.assignment["id"], "h": receiving.hospital_id},
    )
    assert expected_km > 5  # far enough that a degrees-vs-metres mix-up cannot pass

    options = api.get(
        f"/api/ambulance-assignments/{moving.assignment['id']}/destination-options",
        headers=moving.patient.headers,
    ).json()
    option = next(o for o in options if o["name"] == "Hospital C")
    assert option["straight_line_km"] == pytest.approx(expected_km, abs=0.01)

    ask(api, moving.patient, moving, receiving.hospital_id)
    listed = api.get(
        "/api/hospitals/me/destination-change-requests", headers=receiving.admin.headers
    ).json()
    brief = listed[0]["trip"]
    assert brief["distance_from"] == "pickup"
    assert brief["straight_line_km_to_proposed"] == pytest.approx(expected_km, abs=0.01)


# ---------------------------------------------------------------------------
# Route recalculation
# ---------------------------------------------------------------------------


def test_route_recalculated_with_osrm_after_approval(
    api: TestClient,
    moving: Trip,
    receiving: HospitalAdminSession,
    osrm: type,  # noqa: F811
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    approved = review(api, receiving.admin, change["id"], "approve")
    assert approved.json()["route_available"] is True
    route = api.get(
        f"/api/ambulance-assignments/{moving.assignment['id']}/route",
        headers=moving.crew.session.headers,
    ).json()
    assert route["provider"] == "osrm" and route["traffic_aware"] is False


def test_osrm_failure_keeps_approved_destination(
    api: TestClient,
    moving: Trip,
    receiving: HospitalAdminSession,
    osrm: type,  # noqa: F811
) -> None:
    osrm.mode = "noroute"
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    approved = review(api, receiving.admin, change["id"], "approve")
    assert approved.status_code == 200
    assert approved.json()["route_available"] is False
    assert detail(api, moving.patient, moving)["hospital"]["id"] == str(receiving.hospital_id)
    route = api.get(
        f"/api/ambulance-assignments/{moving.assignment['id']}/route",
        headers=moving.patient.headers,
    ).json()
    # Never invented when the road route fails.
    assert route["available"] is False and route["eta_minutes_to_hospital"] is None
    osrm.mode = "ok"  # explicit retry: the route endpoint recalculates on request
    retried = api.get(
        f"/api/ambulance-assignments/{moving.assignment['id']}/route",
        headers=moving.patient.headers,
    ).json()
    assert retried["available"] is True


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def test_events_reach_participants_without_private_data(
    api: TestClient,
    moving: Trip,
    receiving: HospitalAdminSession,
    other_hospital: HospitalAdminSession,  # noqa: F811
) -> None:
    with (
        connect(api, receiving.admin) as reviewer,
        connect(api, moving.patient) as patient_ws,
        connect(api, other_hospital.admin) as outsider,
    ):
        subscribe(patient_ws, f"assignment:{moving.assignment['id']}")
        change = ask(api, moving.patient, moving, receiving.hospital_id).json()
        for ws in (reviewer, patient_ws):
            event = next_event(ws, "destination_change.requested")
            assert event["data"]["destination_change_id"] == change["id"]
            assert not (PRIVATE_KEYS | {"reason"}) & set(event["data"])
        review(api, receiving.admin, change["id"], "approve")
        assert next_event(patient_ws, "destination_change.approved")
        updated = next_event(patient_ws, "ambulance.destination_updated")
        assert updated["data"]["destination_hospital_id"] == str(receiving.hospital_id)
        assert next_event(patient_ws, "ambulance.route_updated")["data"]["available"] is False
        assert_nothing_pending(outsider)


def test_unrelated_hospital_cannot_subscribe_to_trip(
    api: TestClient,
    moving: Trip,
    receiving: HospitalAdminSession,
    other_hospital: HospitalAdminSession,  # noqa: F811
) -> None:
    channel = f"assignment:{moving.assignment['id']}"
    with connect(api, other_hospital.admin) as ws:
        ws.send_json({"type": "subscribe", "channel": channel})
        assert ws.receive_json()["event_type"] == "subscription.rejected"
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    review(api, receiving.admin, change["id"], "approve")
    with connect(api, receiving.admin) as ws:  # destination hospital: now allowed
        ws.send_json({"type": "subscribe", "channel": channel})
        assert ws.receive_json()["event_type"] == "subscription.confirmed"


# ---------------------------------------------------------------------------
# Audit and history
# ---------------------------------------------------------------------------


def test_destination_change_is_audited_and_history_is_append_only(
    api: TestClient, db: Session, moving: Trip, receiving: HospitalAdminSession
) -> None:
    change = ask(api, moving.patient, moving, receiving.hospital_id).json()
    review(api, receiving.admin, change["id"], "approve")
    actions = db.scalars(
        select(AuditLog.action).where(
            AuditLog.action.like("destination_change.%")
            | (AuditLog.action == "ambulance.destination_updated")
        )
    ).all()
    assert sorted(actions) == [
        "ambulance.destination_updated",
        "destination_change.approved",
        "destination_change.requested",
    ]
    rows = db.scalars(select(AuditLog).where(AuditLog.action.like("destination_change.%"))).all()
    for row in rows:
        assert "reason" not in row.details  # free text never enters the audit log
        assert receiving.hospital_id in row.hospital_ids
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("UPDATE ambulance_assignment_history SET reason = 'x'"))
    db.rollback()
    assignment = db.get(AmbulanceAssignment, uuid.UUID(moving.assignment["id"]))
    db.refresh(assignment)
    assert assignment is not None and assignment.hospital_id == moving.hospital.hospital_id
