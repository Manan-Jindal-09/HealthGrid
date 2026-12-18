"""End-to-end user journeys (Stage 8).

Each test walks one complete journey through the public HTTP API and the WebSocket, the way
the portals use them: no direct database writes except creating the privileged accounts that
only the command-line tool can create (verification staff, ambulance operators). All data is
synthetic. Browser-level checks of the same journeys are recorded in docs/PROGRESS.md.
"""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import AmbulanceOperator, User
from app.tests.helpers import (
    DEFAULT_PASSWORD,
    LoggedIn,
    create_user,
    emergency_payload,
    hospital_payload,
    login,
    register_patient,
)
from app.tests.test_realtime import PRIVATE_KEYS, connect, next_event, subscribe

pytestmark = pytest.mark.integration


def _ok(response, status: int = 200) -> Any:  # type: ignore[no-untyped-def]
    assert response.status_code == status, response.text
    return response.json()


def _onboard_hospital(
    api: TestClient,
    db: Session,
    *,
    number: str = "SYN-J-0001",
    admin_email: str = "admin@j.example",
) -> tuple[str, LoggedIn]:
    """Journey 2, steps 1-5: register (pending) -> staff review -> approved."""
    body = _ok(
        api.post(
            "/api/auth/register/hospital",
            json=hospital_payload(
                registration_number=number,
                admin_email=admin_email,
                hospital_email=f"contact-{number.lower()}@j.example",
                name=f"Journey Hospital {number} (synthetic)",
            ),
        ),
        201,
    )
    hospital_id = body["hospital"]["id"]
    assert body["hospital"]["verification_status"] == "pending"
    admin = login(api, admin_email)

    # A pending hospital is invisible to patients.
    assert api.get(f"/api/hospitals/{hospital_id}").status_code == 404

    staff_email = f"staff-{number.lower()}@j.example"
    create_user(db, role=UserRole.VERIFICATION_STAFF, email=staff_email)
    staff = login(api, staff_email)
    # The hospital's own admin cannot approve it.
    review = f"/api/verification/hospitals/{hospital_id}/review"
    assert api.post(review, json={"action": "approve"}, headers=admin.headers).status_code == 403
    _ok(api.post(review, json={"action": "start_review"}, headers=staff.headers))
    approved = _ok(
        api.post(review, json={"action": "approve", "notes": "Synthetic."}, headers=staff.headers)
    )
    assert approved["verification_status"] == "approved"
    return hospital_id, admin


def _add_capacity(api: TestClient, admin: LoggedIn) -> dict[str, dict]:
    """Journey 2, steps 7-8: department, specialist, ICU beds and oxygen beds."""
    department = _ok(
        api.post(
            "/api/hospitals/me/departments",
            json={"name": "Critical Care", "floor_or_location": "Block C"},
            headers=admin.headers,
        ),
        201,
    )
    _ok(
        api.post(
            "/api/hospitals/me/specialists",
            json={
                "department_id": department["id"],
                "full_name": "Dr. Synthetic Intensivist",
                "specialization": "Critical care",
                "qualification": "Synthetic record",
                "experience_years": 9,
                "availability_status": "on_duty",
            },
            headers=admin.headers,
        ),
        201,
    )
    resources = {}
    for resource_type, total, occupied in (("icu_bed", 10, 6), ("oxygen_bed", 20, 5)):
        resources[resource_type] = _ok(
            api.post(
                "/api/hospitals/me/resources",
                json={
                    "resource_type": resource_type,
                    "total_quantity": total,
                    "occupied_quantity": occupied,
                    "change_reason": "Initial capacity (synthetic)",
                },
                headers=admin.headers,
            ),
            201,
        )
    return resources


def _patient(api: TestClient, email: str = "patient@j.example") -> LoggedIn:
    register_patient(api, email=email)
    return login(api, email)


def _assert_no_private_keys(payload: dict) -> None:
    text = json.dumps(payload)
    for key in PRIVATE_KEYS:
        assert f'"{key}"' not in text, (key, payload)


# ---------------------------------------------------------------------------
# Journey 1 - patient emergency request
# ---------------------------------------------------------------------------


def test_journey_patient_emergency_request(api: TestClient, db: Session) -> None:
    hospital_id, admin = _onboard_hospital(api, db)
    patient = _patient(api)

    # Profile completion.
    profile = _ok(
        api.patch(
            "/api/patients/me",
            json={
                "city": "Pune",
                "emergency_contact_name": "Synthetic Contact",
                "emergency_contact_phone": "+91 90000 11111",
            },
            headers=patient.headers,
        )
    )
    assert profile["city"] == "Pune"

    # Discovery: the approved hospital is listed and its details are public.
    listing = _ok(api.get("/api/hospitals", params={"search": "Journey"}, headers=patient.headers))
    assert hospital_id in json.dumps(listing)
    _ok(api.get(f"/api/hospitals/{hospital_id}", headers=patient.headers))

    with connect(api, patient) as patient_ws, connect(api, admin) as admin_ws:
        request = _ok(
            api.post(
                "/api/emergency-requests",
                json=emergency_payload(hospital_id=hospital_id),
                headers=patient.headers,
            ),
            201,
        )
        assert request["status"] == "pending_hospital_review"  # never shown as accepted
        incoming = next_event(admin_ws, "emergency_request.created")
        assert incoming["data"]["request_id"] == request["id"]
        _assert_no_private_keys(incoming["data"])

        # The hospital sees it in its queue and reviews it.
        queue = _ok(api.get("/api/hospitals/me/requests", headers=admin.headers))
        assert request["id"] in json.dumps(queue)
        _ok(
            api.post(
                f"/api/hospitals/me/requests/{request['id']}/accept",
                json={"note": "Bed held (synthetic)."},
                headers=admin.headers,
            )
        )
        accepted = next_event(patient_ws, "emergency_request.accepted")
        assert accepted["data"]["status"] == "accepted"
        _assert_no_private_keys(accepted["data"])

    history = _ok(
        api.get(f"/api/emergency-requests/{request['id']}/history", headers=patient.headers)
    )
    statuses = [entry["new_status"] for entry in history]
    assert statuses[-1] == "accepted" and "pending_hospital_review" in statuses


def test_journey_patient_cancels_and_hospital_declines(api: TestClient, db: Session) -> None:
    hospital_id, admin = _onboard_hospital(api, db)
    patient = _patient(api)

    first = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=hospital_id),
            headers=patient.headers,
        ),
        201,
    )
    declined = _ok(
        api.post(
            f"/api/hospitals/me/requests/{first['id']}/decline",
            json={"reason": "No ICU bed free (synthetic)."},
            headers=admin.headers,
        )
    )
    assert declined["status"] == "declined"

    second = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=hospital_id),
            headers=patient.headers,
        ),
        201,
    )
    cancelled = _ok(
        api.post(
            f"/api/emergency-requests/{second['id']}/cancel",
            json={"reason": "Synthetic cancellation"},
            headers=patient.headers,
        )
    )
    assert cancelled["status"] == "cancelled"
    # A cancelled request cannot be accepted afterwards.
    late = api.post(
        f"/api/hospitals/me/requests/{second['id']}/accept", json={}, headers=admin.headers
    )
    assert late.status_code == 409


# ---------------------------------------------------------------------------
# Journey 2 - hospital onboarding and resource management
# ---------------------------------------------------------------------------


def test_journey_hospital_onboarding_and_resources(api: TestClient, db: Session) -> None:
    hospital_id, admin = _onboard_hospital(api, db)
    patient = _patient(api)

    profile = _ok(
        api.patch(
            "/api/hospitals/me", json={"description": "Updated (synthetic)."}, headers=admin.headers
        )
    )
    assert profile["description"] == "Updated (synthetic)."
    resources = _add_capacity(api, admin)
    icu = resources["icu_bed"]
    assert icu["available_quantity"] == 4  # computed by the database, never sent by a client

    with connect(api, patient) as patient_ws:
        assert (
            subscribe(patient_ws, f"public:hospital:{hospital_id}")["event_type"]
            == "subscription.confirmed"
        )
        updated = _ok(
            api.post(
                f"/api/resources/{icu['id']}/update-availability",
                json={
                    "version": icu["version"],
                    "total_quantity": 10,
                    "occupied_quantity": 8,
                    "change_reason": "Two admissions (synthetic)",
                },
                headers=admin.headers,
            )
        )
        assert updated["available_quantity"] == 2
        event = next_event(patient_ws, "resource.availability_changed")
        assert event["data"]["available_quantity"] == 2
        assert event["data"]["resource_id"] == icu["id"]

    # A stale version is refused (optimistic locking) and changes nothing.
    stale = api.post(
        f"/api/resources/{icu['id']}/update-availability",
        json={
            "version": icu["version"],
            "total_quantity": 10,
            "occupied_quantity": 1,
            "change_reason": "Stale write",
        },
        headers=admin.headers,
    )
    assert stale.status_code == 409

    history = _ok(api.get(f"/api/resources/{icu['id']}/history", headers=admin.headers))
    items = history["items"] if isinstance(history, dict) else history
    assert len(items) == 2  # created + one update; the refused write left no row

    public = _ok(api.get(f"/api/hospitals/{hospital_id}/resources", headers=patient.headers))
    text = json.dumps(public)
    assert "change_reason" not in text and "verification_notes" not in text


# ---------------------------------------------------------------------------
# Journey 3 - intelligent hospital matching
# ---------------------------------------------------------------------------


def test_journey_matching_and_selection(api: TestClient, db: Session) -> None:
    good_id, good_admin = _onboard_hospital(
        api, db, number="SYN-J-0001", admin_email="a1@j.example"
    )
    _add_capacity(api, good_admin)
    _onboard_hospital(api, db, number="SYN-J-0002", admin_email="a2@j.example")  # no resources
    patient = _patient(api)

    request = _ok(
        api.post("/api/emergency-requests", json=emergency_payload(), headers=patient.headers), 201
    )
    result = _ok(
        api.post(
            "/api/matching/recommendations",
            json={"emergency_request_id": request["id"]},
            headers=patient.headers,
        )
    )

    ranked = [r["hospital"]["id"] for r in result["results"]]
    assert ranked == [good_id]  # the hospital without ICU/oxygen records is filtered out
    top = result["results"][0]
    assert 0 <= top["overall_score"] <= 100
    assert top["matching_reasons"] and top["score_breakdown"]
    assert top["distance"]["straight_line"] is True and top["eta"] is None  # no OSRM: no ETA
    assert any(h["reason_codes"] for h in result["excluded_hospitals"])
    assert "verified" not in " ".join(top["matching_reasons"]).lower()  # hospital-reported only
    # Hospital coordinates are public (map); the patient's medical text and contact are not.
    text = json.dumps(result)
    for key in ("description", "symptoms_summary", "contact_phone", "location_address"):
        assert f'"{key}"' not in text, key

    # Same inputs, same order (deterministic).
    again = _ok(
        api.post(
            "/api/matching/recommendations",
            json={"emergency_request_id": request["id"]},
            headers=patient.headers,
        )
    )
    assert [r["hospital"]["id"] for r in again["results"]] == ranked

    # The patient chooses; nothing is assigned automatically.
    assert request["status"] == "submitted"  # no hospital chosen yet
    chosen = _ok(
        api.post(
            f"/api/emergency-requests/{request['id']}/select-hospital",
            json={"hospital_id": good_id},
            headers=patient.headers,
        )
    )
    assert chosen["status"] == "pending_hospital_review"


# ---------------------------------------------------------------------------
# Journey 4 - ambulance coordination
# ---------------------------------------------------------------------------


def _operator(db: Session, api: TestClient, email: str, hospital_id: str) -> LoggedIn:
    user = create_user(db, role=UserRole.AMBULANCE_OPERATOR, email=email)
    db.add(AmbulanceOperator(user_id=user.id, hospital_id=hospital_id))
    db.commit()
    return login(api, email)


def test_journey_ambulance_coordination(api: TestClient, db: Session) -> None:
    hospital_id, admin = _onboard_hospital(api, db)
    patient = _patient(api)
    crew = _operator(db, api, "crew@j.example", hospital_id)

    ambulance = _ok(
        api.post(
            "/api/hospitals/me/ambulances",
            json={
                "ambulance_number": "SYN-J-AMB-1",
                "vehicle_registration_number": "MH12 JJ 0001",
                "ambulance_type": "als",
                "capabilities": ["oxygen", "stretcher"],
            },
            headers=admin.headers,
        ),
        201,
    )
    operators = _ok(api.get("/api/hospitals/me/ambulance-operators", headers=admin.headers))
    operator_id = operators[0]["id"] if isinstance(operators, list) else operators["items"][0]["id"]
    _ok(
        api.post(
            f"/api/hospitals/me/ambulances/{ambulance['id']}/crew",
            json={"operator_id": operator_id},
            headers=admin.headers,
        )
    )
    _ok(api.post("/api/operators/me/duty", json={"on_duty": True}, headers=crew.headers))

    request = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=hospital_id),
            headers=patient.headers,
        ),
        201,
    )
    _ok(
        api.post(
            f"/api/emergency-requests/{request['id']}/ambulance", json={}, headers=patient.headers
        )
    )
    # The patient only asked: nothing was dispatched, and no dispatch before acceptance.
    early = api.post(
        f"/api/hospitals/me/requests/{request['id']}/ambulance-assignments",
        json={"ambulance_id": ambulance["id"]},
        headers=admin.headers,
    )
    assert early.status_code == 409
    _ok(
        api.post(
            f"/api/hospitals/me/requests/{request['id']}/accept", json={}, headers=admin.headers
        )
    )

    with connect(api, crew) as crew_ws:
        assignment = _ok(
            api.post(
                f"/api/hospitals/me/requests/{request['id']}/ambulance-assignments",
                json={"ambulance_id": ambulance["id"]},
                headers=admin.headers,
            ),
            201,
        )
        assert (
            next_event(crew_ws, "ambulance.assignment_created")["data"]["assignment_id"]
            == (assignment["id"])
        )
    trip = f"/api/ambulance-assignments/{assignment['id']}"
    assert assignment["request"]["id"] == request["id"]  # bound to the right request

    # No location before the operator accepts.
    fix = {"latitude": 18.53, "longitude": 73.86, "accuracy_meters": 10}

    def send(body: dict):  # type: ignore[no-untyped-def]
        return api.post(
            f"{trip}/location",
            json={**body, "recorded_at": datetime.now(UTC).isoformat()},
            headers=crew.headers,
        )

    assert send(fix).status_code == 409
    _ok(api.post(f"{trip}/accept", json={}, headers=crew.headers))
    _ok(api.post(f"{trip}/start", json={}, headers=crew.headers))

    with connect(api, patient) as patient_ws:
        subscribe(patient_ws, f"assignment:{assignment['id']}")
        assert _ok(send(fix))["accepted"] is True
        moved = next_event(patient_ws, "ambulance.location_updated")
        assert moved["data"]["assignment_id"] == assignment["id"]

    # The patient sees the trip without crew contact or trail; the hospital sees the same trip.
    patient_view = _ok(api.get(trip, headers=patient.headers))
    assert patient_view.get("patient_contact") is None
    assert _ok(api.get(f"{trip}/trail", headers=patient.headers)) == []
    _ok(api.get(trip, headers=admin.headers))

    for action in ("arrive_pickup", "onboard", "depart", "arrive_hospital", "complete"):
        _ok(api.post(f"{trip}/{action}", json={}, headers=crew.headers))
    assert _ok(api.get(trip, headers=patient.headers))["status"] == "completed"

    # Tracking stops with the trip.
    after = send(fix)
    assert after.status_code == 409 and after.json()["error"]["code"] == "tracking_not_allowed"

    done = _ok(
        api.post(
            f"/api/hospitals/me/requests/{request['id']}/complete", json={}, headers=admin.headers
        )
    )
    assert done["status"] == "completed"


# ---------------------------------------------------------------------------
# Journey 5 - security and access control across modules
# ---------------------------------------------------------------------------


def test_journey_cross_tenant_access_is_denied(api: TestClient, db: Session) -> None:
    hospital_a, admin_a = _onboard_hospital(api, db, number="SYN-J-000A", admin_email="a@j.example")
    _hospital_b, admin_b = _onboard_hospital(
        api, db, number="SYN-J-000B", admin_email="b@j.example"
    )
    resources_a = _add_capacity(api, admin_a)
    alice = _patient(api, "alice@j.example")
    bob = _patient(api, "bob@j.example")

    request = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=hospital_a),
            headers=alice.headers,
        ),
        201,
    )

    # Another patient, the other hospital and anonymous callers get 404/401, never data.
    assert (
        api.get(f"/api/emergency-requests/{request['id']}", headers=bob.headers).status_code == 404
    )
    assert (
        api.get(f"/api/hospitals/me/requests/{request['id']}", headers=admin_b.headers).status_code
        == 404
    )
    assert api.get(f"/api/emergency-requests/{request['id']}").status_code == 401

    # Hospital B cannot change hospital A's resources, even with a valid version.
    icu = resources_a["icu_bed"]
    foreign = api.post(
        f"/api/resources/{icu['id']}/update-availability",
        json={
            "version": icu["version"],
            "total_quantity": 10,
            "occupied_quantity": 0,
            "change_reason": "Tampering",
        },
        headers=admin_b.headers,
    )
    assert foreign.status_code == 404

    # Patients and hospital admins cannot approve hospitals.
    review = f"/api/verification/hospitals/{hospital_a}/review"
    for who in (alice, admin_b):
        assert (
            api.post(review, json={"action": "start_review"}, headers=who.headers).status_code
            == 403
        )

    # Public registration cannot create privileged accounts.
    body = {
        "full_name": "Sneaky (synthetic)",
        "email": "sneaky@j.example",
        "password": DEFAULT_PASSWORD,
        "accept_terms": True,
    }
    # The same body is accepted as a patient; only the privileged role is refused.
    sneaky = api.post("/api/auth/register", json={**body, "role": "hospital_admin"})
    assert sneaky.json()["error"]["details"][0]["field"] == "body.role", sneaky.text
    assert sneaky.status_code == 422
    assert db.query(User).filter(User.email == "sneaky@j.example").count() == 0

    # WebSocket: another patient's request channel and another hospital's channel are refused.
    with connect(api, bob) as ws:
        assert subscribe(ws, f"request:{request['id']}")["event_type"] == "subscription.rejected"
        assert subscribe(ws, f"hospital:{hospital_a}")["event_type"] == "subscription.rejected"

    # Public hospital data never contains patient data.
    public = json.dumps(_ok(api.get(f"/api/hospitals/{hospital_a}", headers=bob.headers)))
    assert "alice@j.example" not in public and request["id"] not in public


# ---------------------------------------------------------------------------
# Journey 6 - destination change during an ambulance trip (Stage 9)
# ---------------------------------------------------------------------------


def test_journey_destination_change(api: TestClient, db: Session) -> None:
    first_id, first = _onboard_hospital(api, db)
    second_id, second = _onboard_hospital(
        api, db, number="SYN-J-0002", admin_email="admin2@j.example"
    )
    patient = _patient(api)
    crew = _operator(db, api, "crew@j.example", first_id)
    ambulance = _ok(
        api.post(
            "/api/hospitals/me/ambulances",
            json={
                "ambulance_number": "SYN-J-AMB-2",
                "vehicle_registration_number": "MH12 JJ 0002",
                "ambulance_type": "als",
                "capabilities": ["oxygen"],
            },
            headers=first.headers,
        ),
        201,
    )
    operators = _ok(api.get("/api/hospitals/me/ambulance-operators", headers=first.headers))
    operator_id = operators[0]["id"] if isinstance(operators, list) else operators["items"][0]["id"]
    _ok(
        api.post(
            f"/api/hospitals/me/ambulances/{ambulance['id']}/crew",
            json={"operator_id": operator_id},
            headers=first.headers,
        )
    )
    _ok(api.post("/api/operators/me/duty", json={"on_duty": True}, headers=crew.headers))
    request = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=first_id),
            headers=patient.headers,
        ),
        201,
    )
    _ok(
        api.post(
            f"/api/hospitals/me/requests/{request['id']}/accept", json={}, headers=first.headers
        )
    )
    assignment = _ok(
        api.post(
            f"/api/hospitals/me/requests/{request['id']}/ambulance-assignments",
            json={"ambulance_id": ambulance["id"]},
            headers=first.headers,
        ),
        201,
    )
    trip = f"/api/ambulance-assignments/{assignment['id']}"
    for action in ("accept", "start"):
        _ok(api.post(f"{trip}/{action}", json={}, headers=crew.headers))

    options = _ok(api.get(f"{trip}/destination-options", headers=patient.headers))
    assert second_id in [o["hospital_id"] for o in options]

    with connect(api, crew) as crew_ws:
        subscribe(crew_ws, f"assignment:{assignment['id']}")
        change = _ok(
            api.post(
                f"{trip}/destination-change-requests",
                json={"proposed_hospital_id": second_id, "reason": "Family is closer to it."},
                headers=patient.headers,
            ),
            201,
        )
        requested = next_event(crew_ws, "destination_change.requested")
        _assert_no_private_keys(requested["data"])
        # The destination is unchanged until the proposed hospital approves.
        assert _ok(api.get(trip, headers=crew.headers))["hospital"]["id"] == first_id

        queue = _ok(
            api.get(
                "/api/hospitals/me/destination-change-requests?pending=true", headers=second.headers
            )
        )
        assert [c["id"] for c in queue] == [change["id"]]
        approved = _ok(
            api.post(
                f"/api/destination-change-requests/{change['id']}/approve",
                json={},
                headers=second.headers,
            )
        )
        assert approved["status"] == "approved" and approved["route_available"] is False
        updated = next_event(crew_ws, "ambulance.destination_updated")
        assert updated["data"]["destination_hospital_id"] == second_id

    for who in (patient, crew):
        view = _ok(api.get(trip, headers=who.headers))
        assert view["hospital"]["id"] == second_id
        assert view["dispatching_hospital"]["id"] == first_id
    route = _ok(api.get(f"{trip}/route", headers=crew.headers))
    assert route["available"] is False and route["eta_minutes_to_hospital"] is None

    # The receiving hospital sees the trip without patient contact, and records the arrival.
    receiving_view = _ok(api.get(trip, headers=second.headers))
    assert receiving_view["patient_contact"] is None
    for action in ("arrive_pickup", "onboard", "depart"):
        _ok(api.post(f"{trip}/{action}", json={}, headers=crew.headers))
    _ok(api.post(f"{trip}/arrive_hospital", json={}, headers=second.headers))
    _ok(api.post(f"{trip}/complete", json={}, headers=crew.headers))
    history = _ok(api.get(trip, headers=first.headers))["history"]
    assert any("Destination changed from" in (h["reason"] or "") for h in history)


# ---------------------------------------------------------------------------
# Journey 7 - audit history (Stage 9)
# ---------------------------------------------------------------------------


def test_journey_audit_history(api: TestClient, db: Session) -> None:
    hospital_id, admin = _onboard_hospital(api, db)
    resources = _add_capacity(api, admin)
    icu = resources["icu_bed"]
    _ok(
        api.post(
            f"/api/resources/{icu['id']}/update-availability",
            json={
                "version": icu["version"],
                "total_quantity": 10,
                "occupied_quantity": 7,
                "change_reason": "Admission (synthetic)",
            },
            headers=admin.headers,
        )
    )
    patient = _patient(api)
    request = _ok(
        api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=hospital_id),
            headers=patient.headers,
        ),
        201,
    )
    _ok(
        api.post(
            f"/api/hospitals/me/requests/{request['id']}/accept", json={}, headers=admin.headers
        )
    )

    log = _ok(api.get("/api/audit-logs?page_size=100", headers=admin.headers))
    actions = {entry["action"] for entry in log["items"]}
    assert {
        "hospital.registered",
        "hospital.verification_reviewed",
        "resource.created",
        "resource.availability_updated",
        "emergency.created",
        "emergency.accepted",
    } <= actions
    # "description" here is the event summary; the patient's own text never appears.
    dumped = json.dumps(log)
    for private in ("breathing", "Shortness of breath", "Shaniwar", "+91", "18.52", "73.85"):
        assert private not in dumped, private

    staff = login(api, "staff-syn-j-0001@j.example")
    staff_log = _ok(api.get("/api/audit-logs", headers=staff.headers))
    assert {e["action"] for e in staff_log["items"]} <= {
        "hospital.registered",
        "hospital.resubmitted",
        "hospital.verification_reviewed",
        "resource.verification_requested",
        "resource.verification_reviewed",
    }
    assert api.get("/api/audit-logs", headers=patient.headers).status_code == 403
