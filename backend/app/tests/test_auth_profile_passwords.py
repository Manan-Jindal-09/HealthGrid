"""Current user, profile management, password change and password reset."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, decode_refresh_token
from app.database.models import User
from app.tests.helpers import (
    DEFAULT_PASSWORD,
    login,
    refresh_cookie,
    register_patient,
    use_refresh_cookie,
)

pytestmark = pytest.mark.integration

EMAIL = "patient@example.com"
NEW_PASSWORD = "Brand-New-Passw0rd-77"


# ----- /api/auth/me -----


def test_me_returns_identity_status_and_permissions(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    response = api.get("/api/auth/me", headers=session.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(session.user_id)
    assert body["role"] == "patient"
    assert body["hospital_id"] is None
    assert body["is_active"] is True
    assert body["is_email_verified"] is False
    assert "emergency:create" in body["permissions"]
    assert "resource:manage_own" not in body["permissions"]
    assert "password_hash" not in response.text


def test_me_without_token_is_401_with_bearer_challenge(api: TestClient) -> None:
    response = api.get("/api/auth/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "not_authenticated"


def test_expired_access_token_is_401_token_expired(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    sid = decode_refresh_token(refresh_cookie(api) or "").family_id
    expired, _ = create_access_token(
        user_id=session.user_id,
        role="patient",
        token_version=0,
        session_id=sid,
        expires_delta=timedelta(seconds=-1),
    )
    response = api.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"


def test_token_with_changed_role_claim_is_rejected(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    sid = decode_refresh_token(refresh_cookie(api) or "").family_id
    # Even a correctly signed token is refused when its role no longer matches the database.
    escalated, _ = create_access_token(
        user_id=session.user_id, role="hospital_admin", token_version=0, session_id=sid
    )
    response = api.get("/api/auth/me", headers={"Authorization": f"Bearer {escalated}"})
    assert response.status_code == 401


# ----- /api/users/me -----


def test_get_and_update_own_profile(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)

    assert api.get("/api/users/me", headers=session.headers).json()["full_name"] == "Sample Patient"
    response = api.patch(
        "/api/users/me",
        json={"full_name": "  Asha Verma  ", "phone": "+91 98765 43210"},
        headers=session.headers,
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Asha Verma"
    assert response.json()["phone"] == "+91 98765 43210"

    cleared = api.patch("/api/users/me", json={"phone": None}, headers=session.headers)
    assert cleared.json()["phone"] is None
    assert cleared.json()["full_name"] == "Asha Verma"


@pytest.mark.parametrize(
    "forbidden_change",
    [
        {"role": "hospital_admin"},
        {"hospital_id": "8f8e6b6a-1c1d-4f7e-9a3b-2c2d3e4f5a6b"},
        {"is_email_verified": True},
        {"is_active": True},
        {"email": "new@example.com"},
        {"token_version": 0},
    ],
)
def test_users_cannot_change_protected_fields(
    api: TestClient, db: Session, forbidden_change: dict
) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    response = api.patch(
        "/api/users/me",
        json={"full_name": "Valid Name", **forbidden_change},
        headers=session.headers,
    )
    assert response.status_code == 422
    user = db.scalar(select(User).where(User.id == session.user_id))
    assert user is not None
    assert user.role.value == "patient" and user.hospital_id is None
    assert user.full_name == "Sample Patient"  # nothing was applied


@pytest.mark.parametrize("body", [{"phone": "call me maybe"}, {"full_name": None}, {}])
def test_invalid_profile_updates_are_rejected(api: TestClient, body: dict) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    response = api.patch("/api/users/me", json=body, headers=session.headers)
    assert response.status_code == 422


# ----- Change password -----


def test_change_password_signs_out_every_session(api: TestClient) -> None:
    register_patient(api)
    other_device = login(api, EMAIL)
    other_cookie = refresh_cookie(api)
    session = login(api, EMAIL)

    response = api.post(
        "/api/auth/change-password",
        json={
            "current_password": DEFAULT_PASSWORD,
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
        headers=session.headers,
    )

    assert response.status_code == 200
    assert "Max-Age=0" in response.headers["set-cookie"]
    for token_session in (session, other_device):
        assert api.get("/api/auth/me", headers=token_session.headers).status_code == 401
    use_refresh_cookie(api, other_cookie)
    assert api.post("/api/auth/refresh").status_code == 401

    old = api.post("/api/auth/login", json={"email": EMAIL, "password": DEFAULT_PASSWORD})
    assert old.status_code == 401
    login(api, EMAIL, NEW_PASSWORD)


def test_change_password_with_wrong_current_password_is_400(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    response = api.post(
        "/api/auth/change-password",
        json={
            "current_password": "Not-The-Password-1",
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
        headers=session.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_current_password"
    assert api.get("/api/auth/me", headers=session.headers).status_code == 200


@pytest.mark.parametrize(
    ("new_password", "confirm"),
    [
        (NEW_PASSWORD, "Different-Passw0rd-1"),
        (DEFAULT_PASSWORD, DEFAULT_PASSWORD),
        ("weak", "weak"),
    ],
)
def test_change_password_validation(api: TestClient, new_password: str, confirm: str) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    response = api.post(
        "/api/auth/change-password",
        json={
            "current_password": DEFAULT_PASSWORD,
            "new_password": new_password,
            "new_password_confirm": confirm,
        },
        headers=session.headers,
    )
    assert response.status_code == 422


def test_change_password_requires_authentication(api: TestClient) -> None:
    response = api.post(
        "/api/auth/change-password",
        json={
            "current_password": DEFAULT_PASSWORD,
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
    )
    assert response.status_code == 401


# ----- Password reset -----


def _request_reset(api: TestClient, email: str = EMAIL) -> dict:
    response = api.post("/api/auth/password-reset/request", json={"email": email})
    assert response.status_code == 202
    return response.json()


def _confirm_reset(api: TestClient, token: str, password: str = NEW_PASSWORD):  # type: ignore[no-untyped-def]
    return api.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": password, "new_password_confirm": password},
    )


def test_password_reset_development_flow(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)

    body = _request_reset(api)
    assert body["delivery"] == "development_response"
    assert body["dev_reset_url"].startswith("http://localhost:5173/reset-password#token=")

    assert _confirm_reset(api, body["dev_reset_token"]).status_code == 200
    assert api.get("/api/auth/me", headers=session.headers).status_code == 401  # signed out
    login(api, EMAIL, NEW_PASSWORD)


def test_reset_response_does_not_reveal_whether_an_account_exists(api: TestClient) -> None:
    register_patient(api)
    known = _request_reset(api)
    unknown = _request_reset(api, "nobody@example.com")
    assert known["message"] == unknown["message"]
    assert known["delivery"] == unknown["delivery"]
    assert unknown["dev_reset_token"] is None


def test_reset_token_is_single_use(api: TestClient) -> None:
    register_patient(api)
    token = _request_reset(api)["dev_reset_token"]
    assert _confirm_reset(api, token).status_code == 200
    second = _confirm_reset(api, token, "Another-Passw0rd-99")
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_reset_token"


def test_newer_reset_request_invalidates_the_older_token(api: TestClient) -> None:
    register_patient(api)
    older = _request_reset(api)["dev_reset_token"]
    newer = _request_reset(api)["dev_reset_token"]
    assert _confirm_reset(api, older).status_code == 400
    assert _confirm_reset(api, newer).status_code == 200


def test_reset_token_dies_when_password_changes_first(api: TestClient) -> None:
    register_patient(api)
    token = _request_reset(api)["dev_reset_token"]
    session = login(api, EMAIL)
    api.post(
        "/api/auth/change-password",
        json={
            "current_password": DEFAULT_PASSWORD,
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
        headers=session.headers,
    )
    assert _confirm_reset(api, token, "Another-Passw0rd-99").status_code == 400


def test_reset_token_is_never_returned_outside_development(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "password_reset_dev_expose_token", False)
    register_patient(api)
    body = _request_reset(api)
    assert body["delivery"] == "not_configured"
    assert body["dev_reset_token"] is None and body["dev_reset_url"] is None


def test_invalid_reset_token_is_rejected(api: TestClient) -> None:
    response = _confirm_reset(api, "z" * 43)
    assert response.status_code == 400
