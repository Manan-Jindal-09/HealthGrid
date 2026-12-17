"""Hospital onboarding: POST /api/auth/register/hospital and the admin's own hospital."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import (
    Hospital,
    HospitalReviewAction,
    HospitalVerificationReview,
    HospitalVerificationStatus,
    User,
)
from app.modules.hospitals import service as hospitals_service
from app.tests.helpers import (
    hospital_payload,
    login,
    register_hospital,
    register_patient,
)

pytestmark = pytest.mark.integration


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_registration_creates_pending_hospital_and_admin_atomically(
    api: TestClient, db: Session
) -> None:
    body = register_hospital(api, registration_number="  mh-pune  2026/0001 ")

    hospital = body["hospital"]
    assert hospital["verification_status"] == "pending"
    assert hospital["registration_number"] == "MH-PUNE 2026/0001"  # normalised
    assert hospital["latitude"] == pytest.approx(18.5308)
    assert hospital["longitude"] == pytest.approx(73.8475)
    assert hospital["verified_at"] is None
    admin = body["admin"]
    assert admin["role"] == "hospital_admin"
    assert admin["hospital_id"] == hospital["id"]
    assert "password_hash" not in str(body) and "password" not in admin

    user = db.scalar(select(User).where(User.email == "admin@sunrise.example"))
    assert user is not None and user.password_hash.startswith("$argon2id$")
    history = db.scalars(select(HospitalVerificationReview)).all()
    assert [(h.action, h.new_status, h.actor_id) for h in history] == [
        (HospitalReviewAction.SUBMITTED, HospitalVerificationStatus.PENDING, user.id)
    ]


def test_admin_can_sign_in_and_see_own_pending_hospital(api: TestClient) -> None:
    body = register_hospital(api)
    admin = login(api, "admin@sunrise.example")
    me = api.get("/api/hospitals/me", headers=admin.headers)
    assert me.status_code == 200
    assert me.json()["id"] == body["hospital"]["id"]
    assert me.json()["identity_editable"] is True
    assert me.json()["department_count"] == 0

    verification = api.get("/api/hospitals/me/verification", headers=admin.headers).json()
    assert verification["hospital"]["verification_status"] == "pending"
    assert [entry["action"] for entry in verification["history"]] == ["submitted"]


def test_pending_hospital_is_not_public(api: TestClient) -> None:
    body = register_hospital(api)
    assert api.get(f"/api/hospitals/{body['hospital']['id']}").status_code == 404
    assert api.get("/api/hospitals").json()["total"] == 0


def test_duplicate_registration_number_is_rejected(api: TestClient, db: Session) -> None:
    register_hospital(api)
    response = api.post(
        "/api/auth/register/hospital",
        json=hospital_payload(
            registration_number="mh-pune-2026-0001",  # same number, different case
            admin_email="other-admin@example.com",
        ),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "registration_number_taken"
    assert _count(db, Hospital) == 1
    assert _count(db, User) == 1


def test_existing_account_email_cannot_become_hospital_admin(api: TestClient, db: Session) -> None:
    register_patient(api, email="person@example.com")
    response = api.post(
        "/api/auth/register/hospital", json=hospital_payload(admin_email="person@example.com")
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"
    patient = db.scalar(select(User).where(User.email == "person@example.com"))
    assert patient is not None and patient.role is UserRole.PATIENT  # no role escalation
    assert _count(db, Hospital) == 0


def test_failed_transaction_leaves_no_partial_records(
    api: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate a race: the pre-check misses that the e-mail exists, so the admin
    INSERT fails inside the transaction after the hospital row was flushed."""
    register_patient(api, email="race@example.com")
    real_scalar = Session.scalar

    def scalar_hiding_existing_email(self, statement, *args, **kwargs):  # type: ignore[no-untyped-def]
        if "users.email" in str(statement):
            return None
        return real_scalar(self, statement, *args, **kwargs)

    monkeypatch.setattr(Session, "scalar", scalar_hiding_existing_email)
    response = api.post(
        "/api/auth/register/hospital", json=hospital_payload(admin_email="race@example.com")
    )
    monkeypatch.undo()

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"
    assert _count(db, Hospital) == 0  # the flushed hospital was rolled back
    assert _count(db, HospitalVerificationReview) == 0


@pytest.mark.parametrize(
    ("hospital_change", "admin_change", "top_change", "field"),
    [
        ({"latitude": 123}, {}, {}, "latitude"),
        ({"email": "not-an-email"}, {}, {}, "email"),
        ({"phone": "call me"}, {}, {}, "phone"),
        ({"hospital_type": "spaceship"}, {}, {}, "hospital_type"),
        ({"registration_number": "#"}, {}, {}, "registration_number"),
        ({}, {"password": "short1", "password_confirm": "short1"}, {}, "password"),
        ({}, {"password_confirm": "Something-Else-99"}, {}, "admin"),
        ({}, {}, {"accept_terms": False}, "accept_terms"),
        ({}, {}, {"authorized_representative": False}, "authorized_representative"),
    ],
)
def test_invalid_registration_input_is_rejected(
    api: TestClient,
    db: Session,
    hospital_change: dict,
    admin_change: dict,
    top_change: dict,
    field: str,
) -> None:
    body = hospital_payload()
    body["hospital"].update(hospital_change)
    body["admin"].update(admin_change)
    body.update(top_change)
    response = api.post("/api/auth/register/hospital", json=body)
    assert response.status_code == 422
    fields = [detail["field"] for detail in response.json()["error"]["details"]]
    assert any(field in f for f in fields), fields
    assert _count(db, Hospital) == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"admin": {"role": "verification_staff"}},
        {"hospital": {"verification_status": "approved"}},
        {"hospital": {"is_active": False}},
        {"hospital_id": "8f8e6b6a-1c1d-4f7e-9a3b-2c2d3e4f5a6b"},
    ],
)
def test_registration_cannot_choose_role_status_or_existing_hospital(
    api: TestClient, db: Session, extra: dict
) -> None:
    body = hospital_payload()
    for key, value in extra.items():
        if isinstance(value, dict):
            body[key].update(value)
        else:
            body[key] = value
    response = api.post("/api/auth/register/hospital", json=body)
    assert response.status_code == 422
    assert _count(db, Hospital) == 0


def test_registration_service_never_approves(api: TestClient, db: Session) -> None:
    register_hospital(api)
    hospital = db.scalar(select(Hospital))
    assert hospital is not None
    assert hospital.verification_status is HospitalVerificationStatus.PENDING
    assert hospital.verified_by is None
    assert hospitals_service.IDENTITY_EDITABLE_STATUSES  # documented rule exists
