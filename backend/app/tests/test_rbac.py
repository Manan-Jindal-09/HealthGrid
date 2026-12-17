"""Role-based access control and ownership checks.

This module tests the authorization *foundation* with a small test-only app
whose routes use the real dependencies (real tokens, real Redis sessions, real
database users and hospitals). The Stage 3 product endpoints are covered by
test_hospital_security.py and the other Stage 3 test modules.
"""

import uuid
from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import register_exception_handlers
from app.core.permissions import Permission, UserRole
from app.database.models import User
from app.modules.auth.dependencies import (
    CurrentUser,
    require_hospital_ownership,
    require_permission,
    require_role,
)
from app.tests.helpers import LoggedIn, create_hospital, create_user, login, register_patient

pytestmark = pytest.mark.integration

HOSPITAL_A = uuid.uuid4()
HOSPITAL_B = uuid.uuid4()

probe_app = FastAPI()
register_exception_handlers(probe_app)


@probe_app.get("/hospitals/{hospital_id}/resources")
def hospital_resources(
    hospital_id: uuid.UUID, user: Annotated[User, Depends(require_hospital_ownership)]
) -> dict:
    return {"hospital_id": str(hospital_id), "managed_by": str(user.id)}


@probe_app.post("/resources/update")
def update_resource(
    user: Annotated[User, Depends(require_permission(Permission.RESOURCE_MANAGE_OWN))],
) -> dict:
    return {"ok": True}


@probe_app.get("/verification/queue")
def verification_queue(
    user: Annotated[User, Depends(require_permission(Permission.VERIFICATION_HOSPITAL_REVIEW))],
) -> dict:
    return {"ok": True}


@probe_app.get("/operator/assignments")
def operator_assignments(
    user: Annotated[User, Depends(require_role(UserRole.AMBULANCE_OPERATOR))],
) -> dict:
    return {"ok": True}


@probe_app.get("/any-signed-in")
def any_signed_in(user: CurrentUser) -> dict:
    return {"role": user.role.value}


@pytest.fixture
def probe(clean_state: None) -> Iterator[TestClient]:
    yield TestClient(probe_app)


@pytest.fixture
def accounts(api: TestClient, db: Session) -> dict[str, LoggedIn]:
    register_patient(api)
    create_hospital(db, hospital_id=HOSPITAL_A, name="Hospital A")
    create_hospital(db, hospital_id=HOSPITAL_B, name="Hospital B")
    create_user(
        db, role=UserRole.HOSPITAL_ADMIN, email="admin-a@example.com", hospital_id=HOSPITAL_A
    )
    create_user(
        db, role=UserRole.HOSPITAL_ADMIN, email="admin-b@example.com", hospital_id=HOSPITAL_B
    )
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="operator@example.com")
    create_user(db, role=UserRole.VERIFICATION_STAFF, email="staff@example.com")
    return {
        "patient": login(api, "patient@example.com"),
        "admin_a": login(api, "admin-a@example.com"),
        "admin_b": login(api, "admin-b@example.com"),
        "operator": login(api, "operator@example.com"),
        "staff": login(api, "staff@example.com"),
    }


def _get(probe: TestClient, path: str, who: LoggedIn):  # type: ignore[no-untyped-def]
    return probe.get(path, headers=who.headers)


# ----- Real product endpoint: /api/patients/me (patient only) -----


@pytest.mark.parametrize(
    ("who", "status"),
    [("patient", 200), ("admin_a", 403), ("operator", 403), ("staff", 403)],
)
def test_patient_routes_are_patient_only(
    api: TestClient, accounts: dict[str, LoggedIn], who: str, status: int
) -> None:
    response = api.get("/api/patients/me", headers=accounts[who].headers)
    assert response.status_code == status
    if status == 403:
        assert response.json()["error"]["code"] == "role_not_allowed"


# ----- Hospital ownership -----


def test_hospital_admin_can_access_own_hospital(
    probe: TestClient, accounts: dict[str, LoggedIn]
) -> None:
    response = _get(probe, f"/hospitals/{HOSPITAL_A}/resources", accounts["admin_a"])
    assert response.status_code == 200
    assert response.json()["hospital_id"] == str(HOSPITAL_A)


def test_hospital_admin_cannot_access_another_hospital(
    probe: TestClient, accounts: dict[str, LoggedIn]
) -> None:
    response = _get(probe, f"/hospitals/{HOSPITAL_B}/resources", accounts["admin_a"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_hospital_owner"


@pytest.mark.parametrize("who", ["patient", "operator", "staff"])
def test_other_roles_cannot_access_hospital_management(
    probe: TestClient, accounts: dict[str, LoggedIn], who: str
) -> None:
    assert _get(probe, f"/hospitals/{HOSPITAL_A}/resources", accounts[who]).status_code == 403


@pytest.mark.parametrize(
    ("who", "status"),
    [("admin_a", 200), ("patient", 403), ("operator", 403), ("staff", 403)],
)
def test_only_hospital_admins_hold_resource_management_permission(
    probe: TestClient, accounts: dict[str, LoggedIn], who: str, status: int
) -> None:
    response = probe.post("/resources/update", headers=accounts[who].headers)
    assert response.status_code == status


# ----- Verification staff -----


@pytest.mark.parametrize(
    ("who", "status"),
    [("staff", 200), ("patient", 403), ("admin_a", 403), ("operator", 403)],
)
def test_verification_routes_are_staff_only(
    probe: TestClient, accounts: dict[str, LoggedIn], who: str, status: int
) -> None:
    assert _get(probe, "/verification/queue", accounts[who]).status_code == status


# ----- Ambulance operator -----


@pytest.mark.parametrize(
    ("who", "status"),
    [("operator", 200), ("patient", 403), ("admin_a", 403), ("staff", 403)],
)
def test_operator_routes_are_operator_only(
    probe: TestClient, accounts: dict[str, LoggedIn], who: str, status: int
) -> None:
    assert _get(probe, "/operator/assignments", accounts[who]).status_code == status


# ----- Account state -----


def test_unauthenticated_requests_are_401(probe: TestClient, clean_state: None) -> None:
    response = probe.get(f"/hospitals/{HOSPITAL_A}/resources")
    assert response.status_code == 401


def test_deactivated_user_with_a_still_valid_token_is_blocked(
    probe: TestClient, accounts: dict[str, LoggedIn], db: Session
) -> None:
    user = db.get(User, accounts["admin_a"].user_id)
    assert user is not None
    user.is_active = False  # e.g. changed directly in the database
    db.commit()
    response = _get(probe, "/any-signed-in", accounts["admin_a"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"


def test_soft_deleted_user_is_rejected(
    probe: TestClient, accounts: dict[str, LoggedIn], db: Session
) -> None:
    from datetime import UTC, datetime

    user = db.get(User, accounts["patient"].user_id)
    assert user is not None
    user.deleted_at = datetime.now(UTC)
    db.commit()
    assert _get(probe, "/any-signed-in", accounts["patient"]).status_code == 401
