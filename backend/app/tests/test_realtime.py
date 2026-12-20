"""Stage 5: WebSocket real-time synchronisation (end to end through Redis Pub/Sub).

Every test that expects "nothing received" first proves delivery to an
authorised client, then sends ``ping`` on the unauthorised one: the manager
queues an event to all local recipients at once, so if the unauthorised client
were a recipient the event would arrive before its ``pong``.
"""

import time
import uuid
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.core.permissions import UserRole
from app.database.models import HospitalVerificationStatus, User
from app.main import app
from app.modules.auth import sessions
from app.tests.helpers import (
    LoggedIn,
    create_emergency,
    create_hospital,
    create_resource,
    create_user,
    hospital_with_admin,
    login,
    patient_session,
    staff_session,
)

pytestmark = pytest.mark.integration

ORIGIN = {"origin": "http://localhost:5173"}


def ticket(api: TestClient, who: LoggedIn) -> str:
    response = api.post("/api/realtime/ticket", headers=who.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["expires_in"] == 30 and body["websocket_path"] == "/api/ws"
    return body["ticket"]


def wait_for_bus() -> None:
    subscriber = app.state.realtime_subscriber
    deadline = time.monotonic() + 5
    while not subscriber.connected:
        assert time.monotonic() < deadline, "Redis subscriber did not connect"
        time.sleep(0.05)


@contextmanager
def connect(api: TestClient, who: LoggedIn):  # type: ignore[no-untyped-def]
    wait_for_bus()
    with api.websocket_connect(f"/api/ws?ticket={ticket(api, who)}", headers=ORIGIN) as ws:
        ready = ws.receive_json()
        assert ready["event_type"] == "connection.ready", ready
        yield ws


def subscribe(ws: WebSocketTestSession, channel: str) -> dict[str, Any]:
    ws.send_json({"type": "subscribe", "channel": channel})
    return ws.receive_json()


def next_event(ws: WebSocketTestSession, *types: str) -> dict[str, Any]:
    """Next message whose type is one of ``types`` (skips pongs/others)."""
    for _ in range(10):
        message = ws.receive_json()
        if message["event_type"] in types:
            return message
    raise AssertionError(f"none of {types} received")


def assert_nothing_pending(ws: WebSocketTestSession) -> None:
    ws.send_json({"type": "ping"})
    message = ws.receive_json()
    assert message["event_type"] == "pong", f"unexpected event: {message}"


# ---------------------------------------------------------------------------
# Connection and authentication
# ---------------------------------------------------------------------------


def test_ticket_requires_authentication(api: TestClient) -> None:
    assert api.post("/api/realtime/ticket").status_code == 401


def test_authenticated_connection_ready_lists_default_channels(api: TestClient) -> None:
    patient = patient_session(api)
    wait_for_bus()
    with api.websocket_connect(f"/api/ws?ticket={ticket(api, patient)}", headers=ORIGIN) as ws:
        ready = ws.receive_json()
        assert ready["event_type"] == "connection.ready"
        assert ready["event_version"] == 1 and uuid.UUID(ready["event_id"])
        assert ready["data"]["channels"] == [f"user:{patient.user_id}"]
        assert ready["data"]["role"] == "patient"
        assert ready["data"]["freshness"] == {"fresh_max_minutes": 30, "aging_max_minutes": 120}
        assert ready["data"]["redis_connected"] is True
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["event_type"] == "pong"
        assert app.state.realtime_manager.connection_count == 1
    time.sleep(0.2)
    assert app.state.realtime_manager.connection_count == 0  # cleaned up on disconnect


def _rejected(api: TestClient, url: str, headers: dict[str, str] | None = None) -> int:
    with pytest.raises(WebSocketDisconnect) as caught:  # noqa: PT012, SIM117
        with api.websocket_connect(url, headers=headers or ORIGIN) as ws:
            error = ws.receive_json()
            assert error["event_type"] == "connection.error"
            assert error["data"]["code"] == "authentication_required"
            ws.receive_json()
    return caught.value.code


def test_connection_without_or_with_invalid_ticket_is_rejected(api: TestClient) -> None:
    assert _rejected(api, "/api/ws") == 4401
    assert _rejected(api, "/api/ws?ticket=not-a-real-ticket") == 4401


def test_ticket_is_single_use(api: TestClient) -> None:
    patient = patient_session(api)
    value = ticket(api, patient)
    with api.websocket_connect(f"/api/ws?ticket={value}", headers=ORIGIN) as ws:
        assert ws.receive_json()["event_type"] == "connection.ready"
    assert _rejected(api, f"/api/ws?ticket={value}") == 4401


def test_access_token_is_not_accepted_as_ticket(api: TestClient) -> None:
    patient = patient_session(api)
    assert _rejected(api, f"/api/ws?ticket={patient.access_token}") == 4401


def test_invalid_origin_is_rejected(api: TestClient) -> None:
    patient = patient_session(api)
    for headers in ({"origin": "https://evil.example"}, {}):
        with (
            pytest.raises(WebSocketDisconnect) as caught,
            api.websocket_connect(f"/api/ws?ticket={ticket(api, patient)}", headers=headers) as ws,
        ):
            ws.receive_json()
        assert caught.value.code == 4403


def test_revoked_session_cannot_connect(api: TestClient) -> None:
    patient = patient_session(api)
    value = ticket(api, patient)
    sessions.revoke_all_for_user(patient.user_id, reason="test")
    assert _rejected(api, f"/api/ws?ticket={value}") == 4401


def test_deactivated_user_cannot_connect(api: TestClient, db: Session) -> None:
    patient = patient_session(api)
    value = ticket(api, patient)
    user = db.get(User, patient.user_id)
    assert user is not None
    user.is_active = False
    db.commit()
    assert _rejected(api, f"/api/ws?ticket={value}") == 4401


def test_open_connection_closes_when_session_is_revoked(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ws_session_check_seconds", 0)
    patient = patient_session(api)
    with connect(api, patient) as ws:
        sessions.revoke_all_for_user(patient.user_id, reason="logout everywhere")
        time.sleep(0.01)
        ws.send_json({"type": "ping"})
        error = ws.receive_json()
        assert error["event_type"] == "connection.error"
        assert error["data"]["code"] == "session_ended"
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_json()
        assert caught.value.code == 4401


def test_malformed_and_oversized_messages(api: TestClient) -> None:
    patient = patient_session(api)
    with connect(api, patient) as ws:
        ws.send_text("{not json")
        error = ws.receive_json()
        assert error["event_type"] == "connection.error"
        assert error["data"]["code"] == "malformed_message"
        ws.send_json({"type": "subscribe", "channel": "x", "extra": 1})
        assert ws.receive_json()["data"]["code"] == "malformed_message"
        ws.send_text("x" * 5000)
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_json()
        assert caught.value.code == 1009


def test_too_many_connections_replace_the_oldest(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state.realtime_manager, "max_per_user", 1)
    patient = patient_session(api)
    with connect(api, patient) as first, connect(api, patient) as second:
        with pytest.raises(WebSocketDisconnect) as caught:
            first.receive_json()
        assert caught.value.code == 4409
        assert_nothing_pending(second)


# ---------------------------------------------------------------------------
# Subscription authorisation
# ---------------------------------------------------------------------------


def test_subscription_rules(api: TestClient, db: Session) -> None:
    approved = hospital_with_admin(db, api, email="a@h.example", name="Approved")
    other = hospital_with_admin(db, api, email="b@h.example", name="Other")
    pending = create_hospital(db, status=HospitalVerificationStatus.PENDING, name="Pending")
    patient = patient_session(api)
    intruder = patient_session(api, email="intruder@example.com")
    own = create_emergency(api, patient, hospital_id=approved.hospital_id)
    unassigned = create_emergency(api, patient)

    with connect(api, patient) as ws:
        ok = subscribe(ws, f"request:{own['id']}")
        assert ok["event_type"] == "subscription.confirmed"
        assert subscribe(ws, f"public:hospital:{approved.hospital_id}")["event_type"] == (
            "subscription.confirmed"
        )
        assert subscribe(ws, "public:resources")["event_type"] == "subscription.confirmed"
        for channel in (
            f"public:hospital:{pending.id}",  # not approved
            f"hospital:{approved.hospital_id}",  # private hospital channel
            "verification",
            f"user:{intruder.user_id}",
            f"request:{uuid.uuid4()}",
            "hgtest:rt:events",  # raw Redis channel names are never accepted
            "*",
        ):
            reply = subscribe(ws, channel)
            assert reply["event_type"] == "subscription.rejected", channel

    with connect(api, intruder) as ws:
        assert subscribe(ws, f"request:{own['id']}")["event_type"] == "subscription.rejected"

    with connect(api, approved.admin) as ws:
        assert subscribe(ws, f"request:{own['id']}")["event_type"] == "subscription.confirmed"
        # unassigned (submitted) requests are not visible to any hospital
        assert subscribe(ws, f"request:{unassigned['id']}")["event_type"] == (
            "subscription.rejected"
        )
        assert subscribe(ws, f"hospital:{other.hospital_id}")["event_type"] == (
            "subscription.rejected"
        )

    with connect(api, other.admin) as ws:
        assert subscribe(ws, f"request:{own['id']}")["event_type"] == "subscription.rejected"

    staff = staff_session(db, api)
    with connect(api, staff) as ws:
        assert subscribe(ws, "verification")["event_type"] == "subscription.confirmed"
        assert subscribe(ws, f"request:{own['id']}")["event_type"] == "subscription.rejected"
        assert subscribe(ws, f"hospital:{approved.hospital_id}")["event_type"] == (
            "subscription.rejected"
        )


def test_operator_gets_only_own_channel(api: TestClient, db: Session) -> None:
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="crew@example.com")
    operator = login(api, "crew@example.com")
    hospital = hospital_with_admin(db, api)
    with connect(api, operator) as ws:
        assert subscribe(ws, f"hospital:{hospital.hospital_id}")["event_type"] == (
            "subscription.rejected"
        )
        assert subscribe(ws, "verification")["event_type"] == "subscription.rejected"


# ---------------------------------------------------------------------------
# Resource events
# ---------------------------------------------------------------------------


def test_resource_events_reach_authorised_audiences(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    other = hospital_with_admin(db, api, email="other@h.example", name="Other")
    patient = patient_session(api)

    with (
        connect(api, hospital.admin) as admin_ws,
        connect(api, patient) as patient_ws,
        connect(api, other.admin) as other_ws,
    ):
        subscribe(patient_ws, f"public:hospital:{hospital.hospital_id}")
        created = create_resource(api, hospital.admin)

        admin_event = next_event(admin_ws, "resource.created")
        public_event = next_event(patient_ws, "resource.created")
        assert admin_event["data"]["resource_id"] == created["id"]
        assert admin_event["data"]["reserved_quantity"] == 2
        assert "reserved_quantity" not in public_event["data"]
        assert public_event["data"]["available_quantity"] == 2

        response = api.post(
            f"/api/resources/{created['id']}/update-availability",
            json={
                "version": created["version"],
                "total_quantity": 20,
                "occupied_quantity": 10,
                "reserved_quantity": 2,
                "out_of_service_quantity": 1,
                "change_reason": "Discharges",
                # client-sent availability is ignored (extra field -> 422 below)
            },
            headers=hospital.admin.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(patient_ws, "resource.availability_changed")
        data = event["data"]
        assert data["available_quantity"] == 7  # calculated by PostgreSQL
        assert data["occupied_quantity"] == 10
        assert data["version"] == created["version"] + 1
        assert data["verification_status"] == "hospital_reported"
        assert data["freshness_status"] == "fresh"
        assert set(data) >= {"hospital_id", "resource_type", "last_updated_at"}
        assert (
            next_event(admin_ws, "resource.availability_changed")["data"]["version"]
            == (data["version"])
        )
        assert_nothing_pending(other_ws)


def test_failed_update_publishes_nothing(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    created = create_resource(api, hospital.admin)
    with connect(api, hospital.admin) as ws:
        stale = api.post(
            f"/api/resources/{created['id']}/update-availability",
            json={
                "version": created["version"] + 5,
                "total_quantity": 1,
                "occupied_quantity": 0,
                "reserved_quantity": 0,
                "out_of_service_quantity": 0,
                "change_reason": "stale",
            },
            headers=hospital.admin.headers,
        )
        assert stale.status_code == 409
        over = api.post(
            f"/api/resources/{created['id']}/update-availability",
            json={
                "version": created["version"],
                "total_quantity": 1,
                "occupied_quantity": 5,
                "reserved_quantity": 0,
                "out_of_service_quantity": 0,
                "change_reason": "over-allocation",
            },
            headers=hospital.admin.headers,
        )
        assert over.status_code == 422
        assert_nothing_pending(ws)


def test_pending_hospital_resources_are_not_broadcast_publicly(
    api: TestClient, db: Session
) -> None:
    hospital = hospital_with_admin(db, api, status=HospitalVerificationStatus.PENDING)
    patient = patient_session(api)
    with connect(api, hospital.admin) as admin_ws, connect(api, patient) as patient_ws:
        subscribe(patient_ws, "public:resources")
        create_resource(api, hospital.admin)
        next_event(admin_ws, "resource.created")
        assert_nothing_pending(patient_ws)


# ---------------------------------------------------------------------------
# Emergency request events
# ---------------------------------------------------------------------------

PRIVATE_KEYS = {
    "description",
    "symptoms_summary",
    "contact_phone",
    "location",
    "latitude",
    "longitude",
    "location_address",
}


def test_request_lifecycle_events(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    other = hospital_with_admin(db, api, email="other@h.example", name="Other")
    patient = patient_session(api)
    stranger = patient_session(api, email="stranger@example.com")

    with (
        connect(api, patient) as patient_ws,
        connect(api, hospital.admin) as hospital_ws,
        connect(api, other.admin) as other_ws,
        connect(api, stranger) as stranger_ws,
    ):
        request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
        created = next_event(patient_ws, "emergency_request.created")
        incoming = next_event(hospital_ws, "emergency_request.created")
        for event in (created, incoming):
            assert event["data"]["request_id"] == request["id"]
            assert event["data"]["status"] == "pending_hospital_review"
            assert not PRIVATE_KEYS & set(event["data"])
        assert_nothing_pending(other_ws)
        assert_nothing_pending(stranger_ws)

        accepted = api.post(
            f"/api/hospitals/me/requests/{request['id']}/accept",
            json={"note": "Bed ready"},
            headers=hospital.admin.headers,
        )
        assert accepted.status_code == 200, accepted.text
        event = next_event(patient_ws, "emergency_request.accepted")
        assert event["data"]["previous_status"] == "pending_hospital_review"
        assert "Bed ready" not in str(event)  # notes are read via REST
        generic = next_event(patient_ws, "emergency_request.status_changed")
        assert generic["data"]["status"] == "accepted"
        next_event(hospital_ws, "emergency_request.accepted")

        completed = api.post(
            f"/api/hospitals/me/requests/{request['id']}/complete",
            json={},
            headers=hospital.admin.headers,
        )
        assert completed.status_code == 200, completed.text
        assert next_event(patient_ws, "emergency_request.completed")["data"]["status"] == (
            "completed"
        )
        assert_nothing_pending(other_ws)
        assert_nothing_pending(stranger_ws)


def test_decline_and_cancel_events(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    patient = patient_session(api)
    with connect(api, patient) as patient_ws, connect(api, hospital.admin) as hospital_ws:
        first = create_emergency(api, patient, hospital_id=hospital.hospital_id)
        next_event(hospital_ws, "emergency_request.created")
        response = api.post(
            f"/api/hospitals/me/requests/{first['id']}/decline",
            json={"reason": "No ICU bed free"},
            headers=hospital.admin.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(patient_ws, "emergency_request.declined")
        assert "No ICU bed free" not in str(event)

        second = create_emergency(api, patient, hospital_id=hospital.hospital_id)
        next_event(hospital_ws, "emergency_request.created")
        response = api.post(
            f"/api/emergency-requests/{second['id']}/cancel",
            json={"reason": "Feeling better"},
            headers=patient.headers,
        )
        assert response.status_code == 200, response.text
        assert (
            next_event(hospital_ws, "emergency_request.cancelled")["data"]["request_id"]
            == (second["id"])
        )
        assert next_event(patient_ws, "emergency_request.cancelled")


def test_unassigned_request_reaches_only_the_patient(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    patient = patient_session(api)
    with connect(api, patient) as patient_ws, connect(api, hospital.admin) as hospital_ws:
        request = create_emergency(api, patient)
        assert next_event(patient_ws, "emergency_request.created")["data"]["status"] == (
            "submitted"
        )
        assert_nothing_pending(hospital_ws)
        response = api.post(
            f"/api/emergency-requests/{request['id']}/select-hospital",
            json={"hospital_id": str(hospital.hospital_id)},
            headers=patient.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(hospital_ws, "emergency_request.status_changed")
        assert event["data"]["status"] == "pending_hospital_review"


# ---------------------------------------------------------------------------
# Verification events
# ---------------------------------------------------------------------------


def test_hospital_verification_events(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, status=HospitalVerificationStatus.PENDING)
    other = hospital_with_admin(db, api, email="other@h.example", name="Other")
    staff = staff_session(db, api)
    patient = patient_session(api)
    with (
        connect(api, hospital.admin) as admin_ws,
        connect(api, staff) as staff_ws,
        connect(api, other.admin) as other_ws,
        connect(api, patient) as patient_ws,
    ):
        subscribe(patient_ws, "public:resources")
        response = api.post(
            f"/api/verification/hospitals/{hospital.hospital_id}/review",
            json={"action": "start_review", "notes": "Internal note: call registrar"},
            headers=staff.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(admin_ws, "hospital.verification_changed")
        assert event["data"]["verification_status"] == "under_review"
        assert event["data"]["previous_status"] == "pending"
        assert "Internal note" not in str(event)
        assert next_event(staff_ws, "hospital.verification_changed")
        response = api.post(
            f"/api/verification/hospitals/{hospital.hospital_id}/review",
            json={"action": "reject", "rejection_reason": "Licence copy unreadable"},
            headers=staff.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(admin_ws, "hospital.verification_changed")
        assert event["data"]["verification_status"] == "rejected"
        assert "Licence" not in str(event)
        assert_nothing_pending(other_ws)
        assert_nothing_pending(patient_ws)


def test_resource_verification_events(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api)
    staff = staff_session(db, api)
    created = create_resource(api, hospital.admin)
    with connect(api, hospital.admin) as admin_ws, connect(api, staff) as staff_ws:
        response = api.post(
            f"/api/resources/{created['id']}/request-verification",
            json={"version": created["version"]},
            headers=hospital.admin.headers,
        )
        assert response.status_code == 200, response.text
        event = next_event(admin_ws, "resource.verification_changed")
        assert event["data"]["verification_status"] == "pending_verification"
        assert next_event(staff_ws, "resource.verification_changed")
        response = api.post(
            f"/api/verification/resources/{created['id']}/review",
            json={"decision": "dispute", "reason": "Counts do not match site visit",
                  "version": created["version"]},
            headers=staff.headers,
        )  # fmt: skip
        assert response.status_code == 200, response.text
        event = next_event(admin_ws, "resource.verification_changed")
        assert event["data"]["verification_status"] == "disputed"
        assert "site visit" not in str(event)
