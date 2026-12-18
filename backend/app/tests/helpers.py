"""Test helpers shared by several test modules (fixtures live in conftest.py)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.core.security import hash_password
from app.database.models import (
    Hospital,
    HospitalType,
    HospitalVerificationStatus,
    OwnershipType,
    User,
)

CSRF_HEADERS = {"X-Requested-With": "XMLHttpRequest"}


@contextmanager
def thread_client() -> Iterator[TestClient]:
    """A client for a worker thread in concurrency tests.

    It does not run the application lifespan. The test's main ``api`` client already
    started it, and a second shutdown would close the process-wide Redis pool while
    other threads still use it (a test-only race; production has one lifespan).
    """
    from app.main import app

    client = TestClient(app, headers=CSRF_HEADERS)
    try:
        yield client
    finally:
        client.close()


DEFAULT_PASSWORD = "Correct-Horse-42-Battery"


@dataclass
class LoggedIn:
    user_id: uuid.UUID
    access_token: str
    body: dict

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


def register_patient(
    api: TestClient,
    *,
    email: str = "patient@example.com",
    password: str = DEFAULT_PASSWORD,
    full_name: str = "Sample Patient",
) -> dict:
    response = api.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "role": "patient",
            "accept_terms": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def login(
    api: TestClient, email: str, password: str = DEFAULT_PASSWORD, *, remember: bool = False
) -> LoggedIn:
    response = api.post(
        "/api/auth/login", json={"email": email, "password": password, "remember_me": remember}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return LoggedIn(
        user_id=uuid.UUID(body["user"]["id"]), access_token=body["access_token"], body=body
    )


def create_user(
    db: Session,
    *,
    role: UserRole,
    email: str,
    password: str = DEFAULT_PASSWORD,
    hospital_id: uuid.UUID | None = None,
    is_active: bool = True,
) -> User:
    """Insert a user directly (privileged roles have no public sign-up).

    Hospital admins need ``hospital_id`` of an existing hospital (see
    ``create_hospital``); the foreign key and CHECK constraint enforce it.
    """
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=f"Test {role.value}",
        role=role,
        hospital_id=hospital_id,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def refresh_cookie(api: TestClient) -> str | None:
    return api.cookies.get(get_settings().refresh_cookie_name)


def use_refresh_cookie(api: TestClient, value: str | None) -> None:
    """Replace the client's cookie jar with exactly this refresh token (e.g. a stolen one)."""
    api.cookies.clear()
    if value is not None:
        api.cookies.set(get_settings().refresh_cookie_name, value)


# ---------------------------------------------------------------------------
# Stage 3: hospitals
# ---------------------------------------------------------------------------


def hospital_payload(
    *,
    registration_number: str = "MH-PUNE-2026-0001",
    hospital_email: str = "contact@sunrise.example",
    admin_email: str = "admin@sunrise.example",
    name: str = "Sunrise Multispecialty Hospital",
    **hospital_overrides: object,
) -> dict:
    """A valid POST /api/auth/register/hospital body (synthetic data)."""
    return {
        "hospital": {
            "name": name,
            "registration_number": registration_number,
            "hospital_type": "multispecialty_hospital",
            "ownership_type": "private",
            "description": "Synthetic test hospital.",
            "email": hospital_email,
            "phone": "+91 20 4000 1000",
            "emergency_phone": "+91 20 4000 1111",
            "website": "https://sunrise.example",
            "address_line": "12 Example Road, Shivajinagar",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411005",
            "latitude": 18.5308,
            "longitude": 73.8475,
            "open_24_hours": True,
            "emergency_services_available": True,
            **hospital_overrides,
        },
        "admin": {
            "full_name": "Asha Kulkarni",
            "email": admin_email,
            "phone": "+91 98765 43210",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
        },
        "accept_terms": True,
        "authorized_representative": True,
    }


def register_hospital(api: TestClient, **overrides: object) -> dict:
    response = api.post("/api/auth/register/hospital", json=hospital_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def create_hospital(
    db: Session,
    *,
    hospital_id: uuid.UUID | None = None,
    name: str = "Test Hospital",
    registration_number: str | None = None,
    status: HospitalVerificationStatus = HospitalVerificationStatus.APPROVED,
    city: str = "Pune",
    latitude: float = 18.52,
    longitude: float = 73.85,
    emergency_services: bool = False,
    hospital_type: HospitalType = HospitalType.GENERAL,
    ownership_type: OwnershipType = OwnershipType.GOVERNMENT,
) -> Hospital:
    """Insert a hospital directly (approved by default), for tests that need one."""
    hospital_id = hospital_id or uuid.uuid4()
    approved = status is HospitalVerificationStatus.APPROVED
    hospital = Hospital(
        id=hospital_id,
        name=name,
        registration_number=registration_number or f"TEST-{hospital_id.hex[:12].upper()}",
        hospital_type=hospital_type,
        ownership_type=ownership_type,
        emergency_services_available=emergency_services,
        email=f"contact-{hospital_id.hex[:8]}@hospital.example",
        phone="+91 20 1234 5678",
        address_line="1 Test Street",
        city=city,
        state="Maharashtra",
        postal_code="411001",
        location=WKTElement(f"POINT({longitude} {latitude})", srid=4326),
        verification_status=status,
        verified_at=datetime.now(UTC) if approved else None,
        rejection_reason="Test rejection reason"
        if status is HospitalVerificationStatus.REJECTED
        else None,
    )
    db.add(hospital)
    db.commit()
    return hospital


def set_hospital_status(
    db: Session, hospital_id: uuid.UUID, status: HospitalVerificationStatus
) -> None:
    hospital = db.get(Hospital, hospital_id)
    assert hospital is not None
    hospital.verification_status = status
    if status is HospitalVerificationStatus.APPROVED:
        hospital.verified_at = datetime.now(UTC)
    if status is HospitalVerificationStatus.REJECTED:
        hospital.rejection_reason = "Rejected in test setup"
    db.commit()


@dataclass
class HospitalAdminSession:
    hospital_id: uuid.UUID
    admin: LoggedIn


def hospital_with_admin(
    db: Session,
    api: TestClient,
    *,
    email: str = "admin@hospital.example",
    status: HospitalVerificationStatus = HospitalVerificationStatus.APPROVED,
    name: str = "Test Hospital",
) -> HospitalAdminSession:
    """An (approved) hospital plus a signed-in administrator of it."""
    hospital = create_hospital(db, status=status, name=name)
    create_user(db, role=UserRole.HOSPITAL_ADMIN, email=email, hospital_id=hospital.id)
    return HospitalAdminSession(hospital_id=hospital.id, admin=login(api, email))


def staff_session(db: Session, api: TestClient, email: str = "staff@example.com") -> LoggedIn:
    create_user(db, role=UserRole.VERIFICATION_STAFF, email=email)
    return login(api, email)


def icu_payload(**overrides: object) -> dict:
    """The ICU example from the specification: 20 total, 15 occupied, 2 reserved,
    1 out of service -> 2 available."""
    return {
        "resource_type": "icu_bed",
        "total_quantity": 20,
        "occupied_quantity": 15,
        "reserved_quantity": 2,
        "out_of_service_quantity": 1,
        "change_reason": "Initial ICU capacity",
        **overrides,
    }


def create_resource(api: TestClient, who: LoggedIn, **overrides: object) -> dict:
    response = api.post(
        "/api/hospitals/me/resources", json=icu_payload(**overrides), headers=who.headers
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Stage 4: patients and emergency requests
# ---------------------------------------------------------------------------


def patient_session(api: TestClient, email: str = "patient@example.com") -> LoggedIn:
    register_patient(api, email=email)
    return login(api, email)


def emergency_payload(**overrides: object) -> dict:
    """A valid POST /api/emergency-requests body (synthetic data)."""
    return {
        "request_type": "icu_requirement",
        "priority": "high",
        "description": "Synthetic test: breathing difficulty.",
        "symptoms_summary": "Shortness of breath",
        "required_resources": ["icu_beds", "oxygen_support"],
        "location": {"latitude": 18.5204, "longitude": 73.8567},
        "location_address": "Near Shaniwar Wada, Pune",
        "contact_phone": "+91 98765 43210",
        "hospital_id": None,
        "share_medical_info": False,
        **overrides,
    }


def create_emergency(api: TestClient, who: LoggedIn, **overrides: object) -> dict:
    payload = emergency_payload(**overrides)
    if payload.get("hospital_id") is not None:
        payload["hospital_id"] = str(payload["hospital_id"])
    response = api.post("/api/emergency-requests", json=payload, headers=who.headers)
    assert response.status_code == 201, response.text
    return response.json()
