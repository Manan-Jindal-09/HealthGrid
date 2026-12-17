"""Patient registration, ambulance-operator onboarding and database constraints."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cli import main as cli_main
from app.core.permissions import UserRole
from app.database.models import Patient, User
from app.modules.auth import service
from app.tests.helpers import DEFAULT_PASSWORD, create_user, login, register_patient

pytestmark = pytest.mark.integration

VALID_BODY = {
    "full_name": "Sample Patient",
    "email": "patient@example.com",
    "password": "SecurePassword123",
    "role": "patient",
    "accept_terms": True,
}


# ----- Patient registration -----


def test_patient_registration_creates_user_and_patient_profile(
    api: TestClient, db: Session
) -> None:
    response = api.post("/api/auth/register", json=VALID_BODY)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "patient@example.com"
    assert body["role"] == "patient"
    assert body["hospital_id"] is None
    assert body["is_active"] is True
    assert "password" not in response.text and "hash" not in response.text

    user = db.scalar(select(User).where(User.email == "patient@example.com"))
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert user.terms_accepted_at is not None
    patient = db.scalar(select(Patient).where(Patient.user_id == user.id))
    assert patient is not None


def test_email_is_normalized_and_duplicates_are_rejected_case_insensitively(
    api: TestClient,
) -> None:
    first = api.post("/api/auth/register", json={**VALID_BODY, "email": "Asha@Example.com"})
    assert first.status_code == 201
    assert first.json()["email"] == "asha@example.com"

    duplicate = api.post("/api/auth/register", json={**VALID_BODY, "email": "ASHA@example.COM"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_already_registered"


@pytest.mark.parametrize("email", ["not-an-email", "a@b", "@example.com", ""])
def test_invalid_email_is_rejected(api: TestClient, email: str) -> None:
    response = api.post("/api/auth/register", json={**VALID_BODY, "email": email})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("password", ["short1", "allletters-nonumber", "password1234"])
def test_weak_password_is_rejected_without_echoing_it(api: TestClient, password: str) -> None:
    response = api.post("/api/auth/register", json={**VALID_BODY, "password": password})
    assert response.status_code == 422
    fields = [detail["field"] for detail in response.json()["error"]["details"]]
    assert "body.password" in fields
    assert password not in response.text


@pytest.mark.parametrize(
    "role", ["hospital_admin", "ambulance_operator", "verification_staff", "admin"]
)
def test_privileged_or_unknown_roles_cannot_self_register(api: TestClient, role: str) -> None:
    response = api.post("/api/auth/register", json={**VALID_BODY, "role": role})
    assert response.status_code == 422
    assert "Only patient accounts" in response.text


def test_hospital_ownership_cannot_be_claimed_at_registration(api: TestClient) -> None:
    response = api.post("/api/auth/register", json={**VALID_BODY, "hospital_id": str(uuid.uuid4())})
    assert response.status_code == 422


def test_terms_must_be_accepted(api: TestClient) -> None:
    response = api.post("/api/auth/register", json={**VALID_BODY, "accept_terms": False})
    assert response.status_code == 422


def test_registered_patient_can_read_own_patient_profile(api: TestClient) -> None:
    register_patient(api)
    session = login(api, "patient@example.com")
    response = api.get("/api/patients/me", headers=session.headers)
    assert response.status_code == 200
    profile = response.json()
    assert profile["user_id"] == str(session.user_id)
    assert profile["default_location"] is None


# ----- Ambulance-operator onboarding (invitation only) -----


def test_operator_registration_requires_and_consumes_an_invitation(
    api: TestClient, db: Session
) -> None:
    issued = service.create_operator_invitation(db, email="Driver1@Example.com", invited_by="test")

    check = api.post("/api/auth/invitations/verify", json={"invitation_token": issued.token})
    assert check.status_code == 200
    assert check.json()["email"] == "driver1@example.com"
    assert check.json()["role"] == "ambulance_operator"

    body = {
        "invitation_token": issued.token,
        "full_name": "Ravi Kumar",
        "phone": "+91 98765 43210",
        "password": DEFAULT_PASSWORD,
        "accept_terms": True,
    }
    created = api.post("/api/auth/register/ambulance-operator", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "ambulance_operator"
    assert created.json()["email"] == "driver1@example.com"

    reused = api.post("/api/auth/register/ambulance-operator", json=body)
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_invitation"

    session = login(api, "driver1@example.com")
    assert session.body["user"]["role"] == "ambulance_operator"


def test_operator_registration_rejects_unknown_invitation(api: TestClient) -> None:
    response = api.post(
        "/api/auth/register/ambulance-operator",
        json={
            "invitation_token": "x" * 43,
            "full_name": "Someone",
            "password": DEFAULT_PASSWORD,
            "accept_terms": True,
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_invitation"


def test_operator_cannot_choose_email_or_role(api: TestClient, db: Session) -> None:
    issued = service.create_operator_invitation(db, email="driver2@example.com", invited_by="test")
    response = api.post(
        "/api/auth/register/ambulance-operator",
        json={
            "invitation_token": issued.token,
            "full_name": "Someone",
            "password": DEFAULT_PASSWORD,
            "accept_terms": True,
            "email": "other@example.com",
            "role": "hospital_admin",
        },
    )
    assert response.status_code == 422


def test_cli_prints_a_single_use_invitation_link(
    clean_state: None, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_main(["invite-operator", "--email", "driver3@example.com"])
    output = capsys.readouterr().out
    assert "driver3@example.com" in output
    assert "http://localhost:5173/register/operator#invite=" in output


def test_cli_creates_verification_staff_from_stdin_password(
    clean_state: None, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(DEFAULT_PASSWORD + "\n"))
    cli_main(
        [
            "create-verification-staff",
            "--email",
            "staff@example.com",
            "--full-name",
            "Staff Member",
            "--password-stdin",
        ]
    )
    user = db.scalar(select(User).where(User.email == "staff@example.com"))
    assert user is not None and user.role is UserRole.VERIFICATION_STAFF


# ----- Database constraints -----


def test_database_requires_hospital_for_hospital_admins(db: Session) -> None:
    with pytest.raises(IntegrityError, match="hospital_admin_requires_hospital"):
        create_user(db, role=UserRole.HOSPITAL_ADMIN, email="admin@example.com")
    db.rollback()


def test_database_forbids_hospital_for_other_roles(db: Session) -> None:
    with pytest.raises(IntegrityError, match="hospital_admin_requires_hospital"):
        create_user(db, role=UserRole.PATIENT, email="p@example.com", hospital_id=uuid.uuid4())
    db.rollback()
