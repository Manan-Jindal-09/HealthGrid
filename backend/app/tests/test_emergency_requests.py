"""Emergency requests: creation, idempotency, tracking, cancellation, hospital review,
expiry, history and authorization."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import (
    EmergencyRequest,
    EmergencyRequestHistory,
    HospitalVerificationStatus,
)
from app.main import app
from app.tests.helpers import (
    CSRF_HEADERS,
    HospitalAdminSession,
    LoggedIn,
    create_emergency,
    create_user,
    emergency_payload,
    hospital_with_admin,
    login,
    patient_session,
    staff_session,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def patient(api: TestClient) -> LoggedIn:
    return patient_session(api)


@pytest.fixture
def hospital(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-a@example.com", name="Hospital A")


@pytest.fixture
def other_hospital(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-b@example.com", name="Hospital B")


def _post(api: TestClient, who: LoggedIn, path: str, body: dict | None = None):  # type: ignore[no-untyped-def]
    return api.post(path, json=body or {}, headers=who.headers)


# ----- Creation -----


def test_create_without_hospital_stays_submitted(api: TestClient, patient: LoggedIn) -> None:
    request = create_emergency(api, patient)
    assert request["status"] == "submitted"
    assert request["hospital"] is None
    assert request["request_number"].startswith("ER-")
    assert request["required_resources"] == ["icu_beds", "oxygen_support"]
    assert request["latitude"] == pytest.approx(18.5204)
    assert request["allowed_actions"] == ["cancel", "select_hospital"]
    assert request["is_active"] is True and request["expires_at"] is not None
    assert [
        (h["previous_status"], h["new_status"], h["actor_label"]) for h in request["history"]
    ] == [(None, "submitted", "You")]


def test_create_with_approved_hospital_waits_for_review(
    api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    assert request["status"] == "pending_hospital_review"  # never "accepted" on submission
    assert request["hospital"]["name"] == "Hospital A"
    assert [h["new_status"] for h in request["history"]] == ["submitted", "pending_hospital_review"]
    assert request["allowed_actions"] == ["cancel"]


def test_unapproved_or_unknown_hospital_is_rejected(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    pending = hospital_with_admin(
        db, api, email="pending@example.com", status=HospitalVerificationStatus.PENDING
    )
    for hospital_id in (pending.hospital_id, uuid.uuid4()):
        response = api.post(
            "/api/emergency-requests",
            json=emergency_payload(hospital_id=str(hospital_id)),
            headers=patient.headers,
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "hospital_not_available"
    assert db.scalar(select(EmergencyRequest.id)) is None


@pytest.mark.parametrize(
    "change",
    [
        {"request_type": None},
        {"request_type": "diagnosis"},
        {"priority": "extreme"},
        {"location": None},
        {"location": {"latitude": 100, "longitude": 0}},
        {"contact_phone": "call me"},
        {"description": "x" * 1001},
        {"required_resources": ["teleporter"]},
        {"patient_id": "8f8e6b6a-1c1d-4f7e-9a3b-2c2d3e4f5a6b"},
        {"status": "accepted"},
    ],
)
def test_invalid_requests_are_rejected(
    api: TestClient, db: Session, patient: LoggedIn, change: dict
) -> None:
    body = emergency_payload(**change)
    response = api.post("/api/emergency-requests", json=body, headers=patient.headers)
    assert response.status_code == 422
    assert db.scalar(select(EmergencyRequest.id)) is None


def test_missing_required_fields(api: TestClient, patient: LoggedIn) -> None:
    for field in ("request_type", "priority", "location", "contact_phone"):
        body = emergency_payload()
        body.pop(field)
        assert (
            api.post("/api/emergency-requests", json=body, headers=patient.headers).status_code
            == 422
        )


def test_optional_text_may_be_omitted(api: TestClient, patient: LoggedIn) -> None:
    request = create_emergency(
        api, patient, description=None, symptoms_summary=None, required_resources=[]
    )
    assert request["description"] is None and request["required_resources"] == []


def test_idempotency_key_prevents_duplicates(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    headers = {**patient.headers, "Idempotency-Key": "submit-0001-abcdef"}
    first = api.post("/api/emergency-requests", json=emergency_payload(), headers=headers)
    second = api.post("/api/emergency-requests", json=emergency_payload(), headers=headers)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(db.scalars(select(EmergencyRequest.id)).all()) == 1


def test_parallel_retries_with_one_key_create_one_request(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    headers = {**patient.headers, "Idempotency-Key": "double-click-key-42"}
    statuses: list[int] = []
    ids: set[str] = set()
    barrier = threading.Barrier(4)

    def submit() -> None:
        with TestClient(app, headers=CSRF_HEADERS) as client:
            barrier.wait()
            response = client.post(
                "/api/emergency-requests", json=emergency_payload(), headers=headers
            )
            statuses.append(response.status_code)
            ids.add(response.json()["id"])

    threads = [threading.Thread(target=submit) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [200, 200, 200, 201]
    assert len(ids) == 1
    assert len(db.scalars(select(EmergencyRequest.id)).all()) == 1
    history = db.scalars(select(EmergencyRequestHistory.id)).all()
    assert len(history) == 1  # no duplicate history either


def test_active_request_limit(api: TestClient, patient: LoggedIn) -> None:
    for _ in range(3):
        create_emergency(api, patient)
    fourth = api.post("/api/emergency-requests", json=emergency_payload(), headers=patient.headers)
    assert fourth.status_code == 409
    assert fourth.json()["error"]["code"] == "too_many_active_requests"


def test_medical_info_is_shared_only_with_consent(
    api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    api.patch(
        "/api/patients/me",
        json={"date_of_birth": "1990-01-01", "blood_group": "B+", "medical_notes": "Asthma"},
        headers=patient.headers,
    )
    private = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    shared = create_emergency(
        api, patient, hospital_id=hospital.hospital_id, share_medical_info=True
    )
    headers = hospital.admin.headers
    no_consent = api.get(f"/api/hospitals/me/requests/{private['id']}", headers=headers).json()
    assert no_consent["shared_medical_info"] is None
    consent = api.get(f"/api/hospitals/me/requests/{shared['id']}", headers=headers).json()
    assert consent["shared_medical_info"]["blood_group"] == "B+"
    assert consent["shared_medical_info"]["medical_notes"] == "Asthma"
    assert consent["shared_medical_info"]["age_years"] >= 36


# ----- Patient tracking and cancellation -----


def test_patient_lists_and_views_own_requests(
    api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    first = create_emergency(api, patient)
    second = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    _post(api, patient, f"/api/emergency-requests/{first['id']}/cancel", {"reason": "Felt better"})

    all_requests = api.get("/api/emergency-requests/me", headers=patient.headers).json()
    assert [r["id"] for r in all_requests["items"]] == [second["id"], first["id"]]
    active = api.get("/api/emergency-requests/me?group=active", headers=patient.headers).json()
    assert [r["id"] for r in active["items"]] == [second["id"]]
    closed = api.get("/api/emergency-requests/me?group=closed", headers=patient.headers).json()
    assert [r["status"] for r in closed["items"]] == ["cancelled"]
    cancelled = api.get("/api/emergency-requests/me?status=cancelled", headers=patient.headers)
    assert cancelled.json()["total"] == 1

    detail = api.get(f"/api/emergency-requests/{first['id']}", headers=patient.headers).json()
    assert detail["status"] == "cancelled"
    assert detail["cancellation_reason"] == "Felt better"
    assert detail["allowed_actions"] == []
    history = api.get(f"/api/emergency-requests/{first['id']}/history", headers=patient.headers)
    times = [entry["created_at"] for entry in history.json()]
    assert times == sorted(times)
    assert [e["new_status"] for e in history.json()] == ["submitted", "cancelled"]


def test_patient_cannot_view_or_cancel_another_patients_request(
    api: TestClient, patient: LoggedIn
) -> None:
    other = patient_session(api, "other@example.com")
    request = create_emergency(api, other)
    base = f"/api/emergency-requests/{request['id']}"
    attempts = (
        ("get", base, None),
        ("get", f"{base}/history", None),
        ("post", f"{base}/cancel", {}),
        ("post", f"{base}/select-hospital", {"hospital_id": str(uuid.uuid4())}),
    )
    for method, path, body in attempts:
        response = api.request(method, path, json=body, headers=patient.headers)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "emergency_request_not_found"
    assert api.get("/api/emergency-requests/me", headers=patient.headers).json()["total"] == 0


def test_cancellation_only_in_allowed_states(
    api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    _post(api, hospital.admin, f"/api/hospitals/me/requests/{request['id']}/accept")
    # Accepted requests may still be cancelled by the patient...
    assert _post(api, patient, f"/api/emergency-requests/{request['id']}/cancel").status_code == 200
    # ...but not twice.
    again = _post(api, patient, f"/api/emergency-requests/{request['id']}/cancel")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_status_transition"

    done = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    _post(api, hospital.admin, f"/api/hospitals/me/requests/{done['id']}/accept")
    _post(api, hospital.admin, f"/api/hospitals/me/requests/{done['id']}/complete")
    assert _post(api, patient, f"/api/emergency-requests/{done['id']}/cancel").status_code == 409


def test_select_hospital_for_unassigned_request(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient)
    hospital_view = api.get("/api/hospitals/me/requests", headers=hospital.admin.headers)
    assert hospital_view.json()["total"] == 0  # unassigned requests are invisible to hospitals
    response = _post(
        api,
        patient,
        f"/api/emergency-requests/{request['id']}/select-hospital",
        {"hospital_id": str(hospital.hospital_id)},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "pending_hospital_review"
    assert (
        api.get("/api/hospitals/me/requests", headers=hospital.admin.headers).json()["total"] == 1
    )
    again = _post(
        api,
        patient,
        f"/api/emergency-requests/{request['id']}/select-hospital",
        {"hospital_id": str(hospital.hospital_id)},
    )
    assert again.status_code == 409


# ----- Hospital side -----


def test_hospital_accepts_and_completes(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    headers = hospital.admin.headers
    listing = api.get("/api/hospitals/me/requests", headers=headers).json()
    item = listing["items"][0]
    assert item["patient_name"] == "Sample Patient" and item["status"] == "pending_hospital_review"
    assert item["distance_km"] > 0

    detail = api.get(f"/api/hospitals/me/requests/{request['id']}", headers=headers).json()
    assert detail["patient"]["contact_phone"] == "+91 98765 43210"
    assert detail["allowed_actions"] == ["accept", "decline"]

    # Cannot complete before accepting.
    early = _post(api, hospital.admin, f"/api/hospitals/me/requests/{request['id']}/complete")
    assert early.status_code == 409

    accepted = _post(
        api,
        hospital.admin,
        f"/api/hospitals/me/requests/{request['id']}/accept",
        {"note": "Come to Emergency entrance B."},
    )
    assert accepted.status_code == 200 and accepted.json()["status"] == "accepted"
    completed = _post(api, hospital.admin, f"/api/hospitals/me/requests/{request['id']}/complete")
    assert completed.json()["status"] == "completed" and completed.json()["closed_at"]

    mine = api.get(f"/api/emergency-requests/{request['id']}", headers=patient.headers).json()
    assert mine["status"] == "completed"
    assert mine["hospital_note"] == "Come to Emergency entrance B."
    assert [(h["new_status"], h["actor_label"]) for h in mine["history"]] == [
        ("submitted", "You"),
        ("pending_hospital_review", "You"),
        ("accepted", "Hospital"),
        ("completed", "Hospital"),
    ]


def test_decline_requires_reason_and_is_shown_to_patient(
    api: TestClient, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    path = f"/api/hospitals/me/requests/{request['id']}/decline"
    assert _post(api, hospital.admin, path, {}).status_code == 422
    assert _post(api, hospital.admin, path, {"reason": "no"}).status_code == 422
    declined = _post(api, hospital.admin, path, {"reason": "No ICU bed available right now."})
    assert declined.json()["status"] == "declined"
    mine = api.get(f"/api/emergency-requests/{request['id']}", headers=patient.headers).json()
    assert mine["decline_reason"] == "No ICU bed available right now."
    assert mine["is_active"] is False
    # Declined is final.
    assert (
        _post(api, hospital.admin, f"/api/hospitals/me/requests/{request['id']}/accept").status_code
        == 409
    )


def test_hospital_cannot_touch_another_hospitals_requests(
    api: TestClient,
    patient: LoggedIn,
    hospital: HospitalAdminSession,
    other_hospital: HospitalAdminSession,
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    attempts = (
        ("get", "", None),
        ("post", "/accept", {}),
        ("post", "/decline", {"reason": "Not ours to decline."}),
        ("post", "/complete", {}),
    )
    for method, suffix, body in attempts:
        response = api.request(
            method,
            f"/api/hospitals/me/requests/{request['id']}{suffix}",
            json=body,
            headers=other_hospital.admin.headers,
        )
        assert response.status_code == 404, suffix
    assert (
        api.get("/api/hospitals/me/requests", headers=other_hospital.admin.headers).json()["total"]
        == 0
    )
    still = api.get(f"/api/emergency-requests/{request['id']}", headers=patient.headers).json()
    assert still["status"] == "pending_hospital_review"


def test_hospital_cannot_change_patient_or_hospital_of_a_request(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    response = _post(
        api,
        hospital.admin,
        f"/api/hospitals/me/requests/{request['id']}/accept",
        {"patient_id": str(uuid.uuid4()), "hospital_id": str(uuid.uuid4())},
    )
    assert response.status_code == 422
    stored = db.get(EmergencyRequest, uuid.UUID(request["id"]))
    assert stored is not None and stored.hospital_id == hospital.hospital_id


def test_simultaneous_cancel_and_decline_only_one_wins(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    results: dict[str, int] = {}
    barrier = threading.Barrier(2)

    def act(name: str, who: LoggedIn, path: str, body: dict) -> None:
        with TestClient(app, headers=CSRF_HEADERS) as client:
            barrier.wait()
            results[name] = client.post(path, json=body, headers=who.headers).status_code

    cancel_path = f"/api/emergency-requests/{request['id']}/cancel"
    # Cancel and decline exclude each other (accept-then-cancel would be legal).
    decline_path = f"/api/hospitals/me/requests/{request['id']}/decline"
    decline_body = {"reason": "No ICU bed right now."}
    threads = [
        threading.Thread(target=act, args=("cancel", patient, cancel_path, {})),
        threading.Thread(target=act, args=("decline", hospital.admin, decline_path, decline_body)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results.values()) == [200, 409], results
    history = db.scalars(
        select(EmergencyRequestHistory.new_status).where(
            EmergencyRequestHistory.emergency_request_id == uuid.UUID(request["id"])
        )
    ).all()
    assert len(history) == 3  # submitted, pending review, exactly one decision


# ----- Expiry and history integrity -----


def test_unanswered_requests_expire(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    db.execute(
        update(EmergencyRequest)
        .where(EmergencyRequest.id == uuid.UUID(request["id"]))
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    db.commit()
    accept = _post(api, hospital.admin, f"/api/hospitals/me/requests/{request['id']}/accept")
    assert accept.status_code == 409
    assert accept.json()["error"]["code"] == "emergency_request_expired"
    mine = api.get(f"/api/emergency-requests/{request['id']}", headers=patient.headers).json()
    assert mine["status"] == "expired"
    assert mine["history"][-1]["actor_label"] == "System"
    assert "No hospital response" in mine["history"][-1]["change_reason"]


def test_request_history_is_append_only(api: TestClient, db: Session, patient: LoggedIn) -> None:
    create_emergency(api, patient)
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE emergency_request_history SET change_reason = 'forged'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM emergency_request_history"))
    db.rollback()


# ----- Authorization -----

PATIENT_ENDPOINTS = [
    ("post", "/api/emergency-requests"),
    ("get", "/api/emergency-requests/me"),
    ("get", f"/api/emergency-requests/{uuid.uuid4()}"),
    ("post", f"/api/emergency-requests/{uuid.uuid4()}/cancel"),
]
HOSPITAL_ENDPOINTS = [
    ("get", "/api/hospitals/me/requests"),
    ("get", f"/api/hospitals/me/requests/{uuid.uuid4()}"),
    ("post", f"/api/hospitals/me/requests/{uuid.uuid4()}/accept"),
    ("post", f"/api/hospitals/me/requests/{uuid.uuid4()}/decline"),
]


def test_unauthenticated_access_is_refused(api: TestClient) -> None:
    for method, path in PATIENT_ENDPOINTS + HOSPITAL_ENDPOINTS:
        assert api.request(method, path, json={}).status_code == 401, path


def test_roles_are_enforced(
    api: TestClient, db: Session, patient: LoggedIn, hospital: HospitalAdminSession
) -> None:
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="operator@example.com")
    operator = login(api, "operator@example.com")
    staff = staff_session(db, api)
    for who in (operator, staff, hospital.admin):
        for method, path in PATIENT_ENDPOINTS:
            assert (
                api.request(method, path, json=emergency_payload(), headers=who.headers).status_code
                == 403
            )
    for who in (operator, staff, patient):
        for method, path in HOSPITAL_ENDPOINTS:
            assert (
                api.request(
                    method, path, json={"reason": "x" * 10}, headers=who.headers
                ).status_code
                == 403
            )


def test_malformed_ids_are_rejected(api: TestClient, patient: LoggedIn) -> None:
    for path in ("/api/emergency-requests/not-a-uuid", "/api/emergency-requests/1%20OR%201=1"):
        assert api.get(path, headers=patient.headers).status_code == 422
