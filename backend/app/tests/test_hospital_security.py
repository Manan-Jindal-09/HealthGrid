"""Authorization and data-exposure tests for the Stage 3 endpoints."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import HospitalVerificationStatus
from app.tests.helpers import (
    HospitalAdminSession,
    LoggedIn,
    create_resource,
    create_user,
    hospital_with_admin,
    login,
    register_hospital,
    register_patient,
    set_hospital_status,
    staff_session,
)

pytestmark = pytest.mark.integration

ANY_ID = "8f8e6b6a-1c1d-4f7e-9a3b-2c2d3e4f5a6b"

# Every hospital-management endpoint (method, path, body).
MANAGEMENT_ENDPOINTS: list[tuple[str, str, dict | None]] = [
    ("get", "/api/hospitals/me", None),
    ("patch", "/api/hospitals/me", {"phone": "+91 20 1111 2222"}),
    ("post", "/api/hospitals/me/resubmit", {}),
    ("get", "/api/hospitals/me/verification", None),
    ("get", "/api/hospitals/me/departments", None),
    ("post", "/api/hospitals/me/departments", {"name": "Cardiology"}),
    ("get", f"/api/departments/{ANY_ID}", None),
    ("get", "/api/hospitals/me/specialists", None),
    ("get", f"/api/specialists/{ANY_ID}", None),
    ("get", "/api/hospitals/me/resources", None),
    ("post", "/api/hospitals/me/resources", {"resource_type": "icu_bed", "total_quantity": 1}),
    ("get", "/api/hospitals/me/resources/summary", None),
    ("get", "/api/hospitals/me/resources/history", None),
    ("get", f"/api/resources/{ANY_ID}", None),
    (
        "post",
        f"/api/resources/{ANY_ID}/update-availability",
        {"version": 1, "total_quantity": 1, "change_reason": "test"},
    ),
]
VERIFICATION_ENDPOINTS: list[tuple[str, str, dict | None]] = [
    ("get", "/api/verification/hospitals", None),
    ("get", f"/api/verification/hospitals/{ANY_ID}", None),
    ("post", f"/api/verification/hospitals/{ANY_ID}/review", {"action": "start_review"}),
    ("get", "/api/verification/resources", None),
    ("post", f"/api/verification/resources/{ANY_ID}/review", {"decision": "verify", "version": 1}),
]


@pytest.fixture
def people(api: TestClient, db: Session) -> dict[str, LoggedIn]:
    register_patient(api)
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="operator@example.com")
    return {
        "patient": login(api, "patient@example.com"),
        "operator": login(api, "operator@example.com"),
        "staff": staff_session(db, api),
    }


def _call(api: TestClient, method: str, path: str, body: dict | None, who: LoggedIn | None):  # type: ignore[no-untyped-def]
    headers = who.headers if who else {}
    return api.request(method, path, json=body, headers=headers)


@pytest.mark.parametrize(("method", "path", "body"), MANAGEMENT_ENDPOINTS + VERIFICATION_ENDPOINTS)
def test_unauthenticated_requests_are_rejected(
    api: TestClient, clean_state: None, method: str, path: str, body: dict | None
) -> None:
    response = _call(api, method, path, body, None)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize("who", ["patient", "operator", "staff"])
def test_other_roles_cannot_use_hospital_management(
    api: TestClient, people: dict[str, LoggedIn], who: str
) -> None:
    for method, path, body in MANAGEMENT_ENDPOINTS:
        response = _call(api, method, path, body, people[who])
        assert response.status_code == 403, (who, method, path, response.text)


@pytest.mark.parametrize("who", ["patient", "operator"])
def test_other_roles_cannot_use_verification(
    api: TestClient, people: dict[str, LoggedIn], who: str
) -> None:
    for method, path, body in VERIFICATION_ENDPOINTS:
        assert _call(api, method, path, body, people[who]).status_code == 403


def test_hospital_admin_cannot_use_verification(api: TestClient, db: Session) -> None:
    admin = hospital_with_admin(db, api).admin
    for method, path, body in VERIFICATION_ENDPOINTS:
        assert _call(api, method, path, body, admin).status_code == 403


def test_hospital_a_cannot_touch_hospital_b_resources(api: TestClient, db: Session) -> None:
    a = hospital_with_admin(db, api, email="a@example.com", name="Hospital A")
    b = hospital_with_admin(db, api, email="b@example.com", name="Hospital B")
    resource_b = create_resource(api, b.admin)
    rid = resource_b["id"]
    attempts = [
        ("get", f"/api/resources/{rid}", None),
        (
            "patch",
            f"/api/resources/{rid}",
            {"version": 1, "change_reason": "x" * 5, "is_active": False},
        ),
        (
            "post",
            f"/api/resources/{rid}/update-availability",
            {"version": 1, "total_quantity": 99, "change_reason": "Takeover"},
        ),
        ("post", f"/api/resources/{rid}/request-verification", {"version": 1}),
        ("get", f"/api/resources/{rid}/history", None),
    ]
    for method, path, body in attempts:
        response = _call(api, method, path, body, a.admin)
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "resource_not_found"
    history = api.get(
        f"/api/hospitals/me/resources/history?resource_id={rid}", headers=a.admin.headers
    )
    assert history.json()["total"] == 0
    unchanged = api.get(f"/api/resources/{rid}", headers=b.admin.headers).json()
    assert unchanged["version"] == 1 and unchanged["total_quantity"] == 20


def test_manipulated_hospital_id_or_role_in_payloads_is_refused(
    api: TestClient, db: Session
) -> None:
    a = hospital_with_admin(db, api, email="a@example.com")
    b = hospital_with_admin(db, api, email="b@example.com")
    headers = a.admin.headers
    payloads = [
        (
            "/api/hospitals/me/resources",
            {"resource_type": "icu_bed", "total_quantity": 1, "hospital_id": str(b.hospital_id)},
        ),
        (
            "/api/hospitals/me/specialists",
            {
                "department_id": ANY_ID,
                "full_name": "Dr. X",
                "specialization": "Y",
                "qualification": "Z",
                "experience_years": 1,
                "hospital_id": str(b.hospital_id),
            },
        ),
    ]
    for path, body in payloads:
        assert api.post(path, json=body, headers=headers).status_code == 422
    for body in ({"role": "verification_staff"}, {"hospital_id": str(b.hospital_id)}):
        assert api.patch("/api/users/me", json=body, headers=headers).status_code == 422
        assert api.patch("/api/hospitals/me", json=body, headers=headers).status_code == 422
    me = api.get("/api/auth/me", headers=headers).json()
    assert me["role"] == "hospital_admin" and me["hospital_id"] == str(a.hospital_id)


def test_rejected_hospital_cannot_change_data(api: TestClient, db: Session) -> None:
    session = hospital_with_admin(db, api, status=HospitalVerificationStatus.REJECTED)
    headers = session.admin.headers
    blocked = [
        api.post("/api/hospitals/me/departments", json={"name": "Cardiology"}, headers=headers),
        api.post(
            "/api/hospitals/me/resources",
            json={"resource_type": "icu_bed", "total_quantity": 1},
            headers=headers,
        ),
    ]
    for response in blocked:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "hospital_rejected"
    assert api.get("/api/hospitals/me", headers=headers).status_code == 200  # can still read


def _crawl_public(api: TestClient, hospital_id: str) -> str:
    texts = []
    for path in (
        "/api/hospitals",
        f"/api/hospitals/{hospital_id}",
        f"/api/hospitals/{hospital_id}/departments",
        f"/api/hospitals/{hospital_id}/specialists",
        f"/api/hospitals/{hospital_id}/resources",
        "/api/resources/public/search",
    ):
        response = api.get(path)
        assert response.status_code == 200, path
        texts.append(response.text)
    return "\n".join(texts)


def test_public_endpoints_never_leak_private_data(api: TestClient, db: Session) -> None:
    body = register_hospital(api)
    hospital_id = body["hospital"]["id"]
    admin = login(api, "admin@sunrise.example")
    staff = staff_session(db, api)
    review = f"/api/verification/hospitals/{hospital_id}/review"
    api.post(review, json={"action": "start_review"}, headers=staff.headers)
    api.post(
        review, json={"action": "approve", "notes": "INTERNAL-NOTE-123"}, headers=staff.headers
    )
    department = api.post(
        "/api/hospitals/me/departments", json={"name": "Cardiology"}, headers=admin.headers
    ).json()
    api.post(
        "/api/hospitals/me/specialists",
        json={
            "department_id": department["id"],
            "full_name": "Dr. Private Phone",
            "specialization": "Cardiology",
            "qualification": "MBBS",
            "experience_years": 4,
            "phone": "+91 77777 66666",
        },
        headers=admin.headers,
    )
    resource = create_resource(api, admin)
    api.post(
        f"/api/resources/{resource['id']}/request-verification",
        json={"version": 1, "note": "ADMIN-NOTE-456"},
        headers=admin.headers,
    )

    public = _crawl_public(api, hospital_id)
    assert "Dr. Private Phone" in public and "Sunrise" in public  # the data is there...
    for secret in (
        "MH-PUNE-2026-0001",  # registration number
        "contact@sunrise.example",  # hospital e-mail
        "admin@sunrise.example",  # admin account
        "+91 77777 66666",  # specialist phone
        "INTERNAL-NOTE-123",
        "ADMIN-NOTE-456",
        "password",
        "argon2",
    ):
        assert secret not in public, secret


def test_hospital_list_only_shows_approved_hospitals(api: TestClient, db: Session) -> None:
    statuses = list(HospitalVerificationStatus)
    for status in statuses:
        hospital_with_admin(
            db, api, email=f"{status.value}@example.com", name=f"H-{status.value}", status=status
        )
    names = [h["name"] for h in api.get("/api/hospitals").json()["items"]]
    assert names == ["H-approved"]


def test_staff_can_inspect_unapproved_hospitals_only_through_verification(
    api: TestClient, db: Session
) -> None:
    session: HospitalAdminSession = hospital_with_admin(
        db, api, status=HospitalVerificationStatus.PENDING
    )
    staff = staff_session(db, api)
    assert api.get(f"/api/hospitals/{session.hospital_id}").status_code == 404
    detail = api.get(f"/api/verification/hospitals/{session.hospital_id}", headers=staff.headers)
    assert detail.status_code == 200
    set_hospital_status(db, session.hospital_id, HospitalVerificationStatus.APPROVED)
    assert api.get(f"/api/hospitals/{session.hospital_id}").status_code == 200
    assert (
        api.get(f"/api/verification/hospitals/{uuid.uuid4()}", headers=staff.headers).status_code
        == 404
    )
