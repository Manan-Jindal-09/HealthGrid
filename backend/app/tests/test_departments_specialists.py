"""Department and specialist management, including cross-hospital protection."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import HospitalVerificationStatus
from app.tests.helpers import HospitalAdminSession, hospital_with_admin

pytestmark = pytest.mark.integration


@pytest.fixture
def hospital_a(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-a@example.com", name="Hospital A")


@pytest.fixture
def hospital_b(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api, email="admin-b@example.com", name="Hospital B")


def _department(api: TestClient, who: HospitalAdminSession, name: str = "Cardiology") -> dict:
    response = api.post(
        "/api/hospitals/me/departments",
        json={"name": name, "floor_or_location": "Block B"},
        headers=who.admin.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _specialist(
    api: TestClient, who: HospitalAdminSession, department_id: str, **overrides: object
) -> dict:
    body = {
        "department_id": department_id,
        "full_name": "Dr. Meera Iyer",
        "specialization": "Interventional cardiology",
        "qualification": "MBBS, MD, DM",
        "experience_years": 12,
        "consultation_fee": "800.00",
        "phone": "+91 98765 00001",
        "availability_status": "on_call",
        **overrides,
    }
    response = api.post("/api/hospitals/me/specialists", json=body, headers=who.admin.headers)
    assert response.status_code == 201, response.text
    return response.json()


# ----- Departments -----


def test_department_crud(api: TestClient, hospital_a: HospitalAdminSession) -> None:
    headers = hospital_a.admin.headers
    created = _department(api, hospital_a)
    assert created["hospital_id"] == str(hospital_a.hospital_id)
    assert created["specialist_count"] == 0 and created["is_active"] is True

    updated = api.patch(
        f"/api/departments/{created['id']}",
        json={"description": "Adult cardiology", "floor_or_location": None},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Adult cardiology"
    assert updated.json()["floor_or_location"] is None

    listed = api.get("/api/hospitals/me/departments?q=cardio", headers=headers).json()
    assert [d["name"] for d in listed] == ["Cardiology"]

    deactivated = api.patch(
        f"/api/departments/{created['id']}", json={"is_active": False}, headers=headers
    )
    assert deactivated.json()["is_active"] is False
    active_only = api.get("/api/hospitals/me/departments?include_inactive=false", headers=headers)
    assert active_only.json() == []

    assert api.delete(f"/api/departments/{created['id']}", headers=headers).status_code == 204
    assert api.get(f"/api/departments/{created['id']}", headers=headers).status_code == 404
    # The name is free again after a (soft) delete.
    assert _department(api, hospital_a)["name"] == "Cardiology"


def test_department_names_are_unique_per_hospital(
    api: TestClient, hospital_a: HospitalAdminSession, hospital_b: HospitalAdminSession
) -> None:
    _department(api, hospital_a, "Cardiology")
    duplicate = api.post(
        "/api/hospitals/me/departments",
        json={"name": "CARDIOLOGY"},
        headers=hospital_a.admin.headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "department_name_taken"
    # Another hospital may use the same name.
    assert _department(api, hospital_b, "Cardiology")["hospital_id"] == str(hospital_b.hospital_id)


def test_department_with_active_specialists_cannot_be_removed(
    api: TestClient, hospital_a: HospitalAdminSession
) -> None:
    headers = hospital_a.admin.headers
    department = _department(api, hospital_a)
    specialist = _specialist(api, hospital_a, department["id"])

    for response in (
        api.patch(
            f"/api/departments/{department['id']}", json={"is_active": False}, headers=headers
        ),
        api.delete(f"/api/departments/{department['id']}", headers=headers),
    ):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "department_has_active_specialists"

    api.patch(f"/api/specialists/{specialist['id']}", json={"is_active": False}, headers=headers)
    assert api.delete(f"/api/departments/{department['id']}", headers=headers).status_code == 204


def test_cross_hospital_department_access_is_blocked(
    api: TestClient, hospital_a: HospitalAdminSession, hospital_b: HospitalAdminSession
) -> None:
    department_b = _department(api, hospital_b, "Neurology")
    path = f"/api/departments/{department_b['id']}"
    headers = hospital_a.admin.headers
    assert api.get(path, headers=headers).status_code == 404
    assert api.patch(path, json={"name": "Hijacked"}, headers=headers).status_code == 404
    assert api.delete(path, headers=headers).status_code == 404
    still = api.get(path, headers=hospital_b.admin.headers).json()
    assert still["name"] == "Neurology"
    assert api.get("/api/hospitals/me/departments", headers=headers).json() == []


def test_department_create_ignores_no_hospital_id_from_client(
    api: TestClient, hospital_a: HospitalAdminSession, hospital_b: HospitalAdminSession
) -> None:
    response = api.post(
        "/api/hospitals/me/departments",
        json={"name": "Oncology", "hospital_id": str(hospital_b.hospital_id)},
        headers=hospital_a.admin.headers,
    )
    assert response.status_code == 422  # unknown fields are refused outright


# ----- Specialists -----


def test_specialist_crud_and_filters(api: TestClient, hospital_a: HospitalAdminSession) -> None:
    headers = hospital_a.admin.headers
    cardiology = _department(api, hospital_a, "Cardiology")
    neurology = _department(api, hospital_a, "Neurology")
    meera = _specialist(api, hospital_a, cardiology["id"])
    _specialist(
        api,
        hospital_a,
        neurology["id"],
        full_name="Dr. Arjun Rao",
        specialization="Neurology",
        availability_status="on_duty",
    )
    assert meera["department_name"] == "Cardiology"
    assert meera["consultation_fee"] == "800.00"

    by_department = api.get(
        f"/api/hospitals/me/specialists?department_id={neurology['id']}", headers=headers
    ).json()
    assert [s["full_name"] for s in by_department["items"]] == ["Dr. Arjun Rao"]
    on_call = api.get(
        "/api/hospitals/me/specialists?availability_status=on_call", headers=headers
    ).json()
    assert [s["full_name"] for s in on_call["items"]] == ["Dr. Meera Iyer"]

    moved = api.patch(
        f"/api/specialists/{meera['id']}",
        json={"department_id": neurology["id"], "availability_status": "on_duty"},
        headers=headers,
    )
    assert moved.status_code == 200
    assert moved.json()["department_name"] == "Neurology"
    assert moved.json()["availability_status"] == "on_duty"

    assert api.delete(f"/api/specialists/{meera['id']}", headers=headers).status_code == 204
    assert api.get(f"/api/specialists/{meera['id']}", headers=headers).status_code == 404
    total = api.get("/api/hospitals/me/specialists", headers=headers).json()["total"]
    assert total == 1


@pytest.mark.parametrize(
    "change",
    [
        {"experience_years": -1},
        {"experience_years": 71},
        {"consultation_fee": "-5"},
        {"consultation_fee": "12.345"},
        {"phone": "not a phone"},
        {"full_name": "X"},
        {"availability_status": "sleeping"},
    ],
)
def test_specialist_validation(
    api: TestClient, hospital_a: HospitalAdminSession, change: dict
) -> None:
    department = _department(api, hospital_a)
    body = {
        "department_id": department["id"],
        "full_name": "Dr. Valid Name",
        "specialization": "Cardiology",
        "qualification": "MBBS",
        "experience_years": 5,
        **change,
    }
    response = api.post(
        "/api/hospitals/me/specialists", json=body, headers=hospital_a.admin.headers
    )
    assert response.status_code == 422


def test_specialist_cannot_use_another_hospitals_department(
    api: TestClient, hospital_a: HospitalAdminSession, hospital_b: HospitalAdminSession
) -> None:
    department_b = _department(api, hospital_b, "Neurology")
    response = api.post(
        "/api/hospitals/me/specialists",
        json={
            "department_id": department_b["id"],
            "full_name": "Dr. Intruder",
            "specialization": "Neurology",
            "qualification": "MBBS",
            "experience_years": 3,
        },
        headers=hospital_a.admin.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_department"

    department_a = _department(api, hospital_a, "Cardiology")
    specialist = _specialist(api, hospital_a, department_a["id"])
    moved = api.patch(
        f"/api/specialists/{specialist['id']}",
        json={"department_id": department_b["id"]},
        headers=hospital_a.admin.headers,
    )
    assert moved.status_code == 400
    # Other hospitals cannot read or change this specialist.
    path = f"/api/specialists/{specialist['id']}"
    assert api.get(path, headers=hospital_b.admin.headers).status_code == 404
    assert (
        api.patch(path, json={"full_name": "Dr. X"}, headers=hospital_b.admin.headers).status_code
        == 404
    )


def test_database_rejects_cross_hospital_department_assignment(
    api: TestClient,
    db: Session,
    hospital_a: HospitalAdminSession,
    hospital_b: HospitalAdminSession,
) -> None:
    """Even raw SQL cannot attach a specialist to another hospital's department."""
    department_b = _department(api, hospital_b, "Neurology")
    with pytest.raises(IntegrityError, match="fk_specialists_department_same_hospital"):
        db.execute(
            text(
                "INSERT INTO specialists (hospital_id, department_id, full_name, specialization,"
                " qualification, experience_years) VALUES (:h, :d, 'X', 'Y', 'Z', 1)"
            ),
            {"h": hospital_a.hospital_id, "d": uuid.UUID(department_b["id"])},
        )
    db.rollback()


def test_specialist_needs_an_active_department(
    api: TestClient, hospital_a: HospitalAdminSession
) -> None:
    headers = hospital_a.admin.headers
    department = _department(api, hospital_a)
    api.patch(f"/api/departments/{department['id']}", json={"is_active": False}, headers=headers)
    response = api.post(
        "/api/hospitals/me/specialists",
        json={
            "department_id": department["id"],
            "full_name": "Dr. Late Joiner",
            "specialization": "Cardiology",
            "qualification": "MBBS",
            "experience_years": 2,
        },
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_department"


# ----- Public views -----


def test_public_departments_and_specialists_hide_private_data(
    api: TestClient, db: Session, hospital_a: HospitalAdminSession
) -> None:
    department = _department(api, hospital_a)
    _specialist(api, hospital_a, department["id"])
    hospital_id = hospital_a.hospital_id

    departments = api.get(f"/api/hospitals/{hospital_id}/departments")
    assert departments.status_code == 200
    assert departments.json()[0]["specialist_count"] == 1

    specialists = api.get(f"/api/hospitals/{hospital_id}/specialists").json()
    assert specialists["total"] == 1
    public = specialists["items"][0]
    assert public["full_name"] == "Dr. Meera Iyer"
    assert "phone" not in public and "hospital_id" not in public
    on_duty = api.get(f"/api/hospitals/{hospital_id}/specialists?availability_status=on_duty")
    assert on_duty.json()["total"] == 0


def test_public_data_of_unapproved_hospitals_is_hidden(api: TestClient, db: Session) -> None:
    pending = hospital_with_admin(
        db, api, email="pending@example.com", status=HospitalVerificationStatus.PENDING
    )
    _department(api, pending)
    for suffix in ("", "/departments", "/specialists", "/resources"):
        response = api.get(f"/api/hospitals/{pending.hospital_id}{suffix}")
        assert response.status_code == 404, suffix
        assert response.json()["error"]["code"] == "hospital_not_found"
