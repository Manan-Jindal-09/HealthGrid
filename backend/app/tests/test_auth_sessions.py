"""Login, refresh-token rotation, reuse detection, concurrency and logout."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.core.security import create_refresh_token, decode_access_token, decode_refresh_token
from app.database.models import User
from app.main import app
from app.modules.auth import sessions
from app.modules.auth.sessions import RotationOutcome
from app.tests.helpers import (
    CSRF_HEADERS,
    DEFAULT_PASSWORD,
    create_user,
    login,
    refresh_cookie,
    register_patient,
    use_refresh_cookie,
)

pytestmark = pytest.mark.integration

EMAIL = "patient@example.com"


def _set_cookie_header(response) -> str:  # type: ignore[no-untyped-def]
    return response.headers.get("set-cookie", "")


# ----- Login -----


def test_login_returns_access_token_and_sets_secure_refresh_cookie(
    api: TestClient, db: Session
) -> None:
    register_patient(api)
    response = api.post("/api/auth/login", json={"email": EMAIL, "password": DEFAULT_PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["user"]["email"] == EMAIL
    assert "password" not in response.text
    assert response.headers["cache-control"] == "no-store"

    cookie = _set_cookie_header(response)
    assert cookie.startswith("hg_refresh=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api/auth" in cookie
    assert "Max-Age" not in cookie  # not "remember me": browser-session cookie

    claims = decode_access_token(body["access_token"])
    assert claims.role == "patient"
    assert claims.expires_at - claims.issued_at == timedelta(minutes=15)
    refresh = decode_refresh_token(refresh_cookie(api) or "")
    assert refresh.family_id == claims.session_id

    user = db.scalar(select(User).where(User.email == EMAIL))
    assert user is not None and user.last_login_at is not None


def test_remember_me_sets_a_persistent_cookie_of_at_most_7_days(api: TestClient) -> None:
    register_patient(api)
    response = api.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": DEFAULT_PASSWORD, "remember_me": True},
    )
    cookie = _set_cookie_header(response)
    max_age = int(cookie.split("Max-Age=")[1].split(";")[0])
    assert 7 * 86400 - 60 <= max_age <= 7 * 86400


def test_login_is_case_insensitive_for_email(api: TestClient) -> None:
    register_patient(api)
    login(api, "PATIENT@Example.com")


def test_wrong_password_and_unknown_email_get_the_same_generic_error(api: TestClient) -> None:
    register_patient(api)
    wrong_password = api.post(
        "/api/auth/login", json={"email": EMAIL, "password": "Wrong-pass-123"}
    )
    unknown_email = api.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "Wrong-pass-123"}
    )
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert "hg_refresh" not in _set_cookie_header(wrong_password)


def test_inactive_account_cannot_log_in(api: TestClient, db: Session) -> None:
    create_user(db, role=UserRole.PATIENT, email="inactive@example.com", is_active=False)
    response = api.post(
        "/api/auth/login", json={"email": "inactive@example.com", "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"


def test_login_requires_the_anti_csrf_header(api: TestClient) -> None:
    register_patient(api)
    response = api.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": DEFAULT_PASSWORD},
        headers={"X-Requested-With": ""},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_check_failed"


def test_login_rejects_foreign_origin_but_accepts_frontend_origin(api: TestClient) -> None:
    register_patient(api)
    body = {"email": EMAIL, "password": DEFAULT_PASSWORD}
    evil = api.post("/api/auth/login", json=body, headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    ok = api.post("/api/auth/login", json=body, headers={"Origin": "http://localhost:5173"})
    assert ok.status_code == 200


# ----- Refresh and rotation -----


def test_refresh_rotates_the_cookie_and_returns_a_new_access_token(api: TestClient) -> None:
    register_patient(api)
    first = login(api, EMAIL)
    old_cookie = refresh_cookie(api)

    response = api.post("/api/auth/refresh")

    assert response.status_code == 200, response.text
    new_cookie = refresh_cookie(api)
    assert new_cookie and new_cookie != old_cookie
    assert response.json()["access_token"] != first.access_token
    assert (
        decode_refresh_token(new_cookie).family_id
        == decode_refresh_token(old_cookie or "").family_id
    )
    me = api.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"}
    )
    assert me.status_code == 200


def test_reusing_a_rotated_refresh_token_revokes_the_whole_session(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "refresh_reuse_grace_seconds", 0)
    register_patient(api)
    session = login(api, EMAIL)
    stolen = refresh_cookie(api)
    assert api.post("/api/auth/refresh").status_code == 200  # legitimate rotation
    latest_access = api.post("/api/auth/refresh").json()["access_token"]

    use_refresh_cookie(api, stolen or "")  # attacker replays old token
    replay = api.post("/api/auth/refresh")

    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "refresh_token_reused"
    assert 'hg_refresh=""' in _set_cookie_header(replay) or "Max-Age=0" in _set_cookie_header(
        replay
    )
    # Every token of the family is dead now, including the newest access token.
    for token in (session.access_token, latest_access):
        me = api.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 401
        assert me.json()["error"]["code"] == "session_revoked"


def test_parallel_refresh_inside_grace_window_gets_retryable_conflict(api: TestClient) -> None:
    register_patient(api)
    login(api, EMAIL)
    old = refresh_cookie(api)
    assert api.post("/api/auth/refresh").status_code == 200
    rotated = refresh_cookie(api)

    use_refresh_cookie(api, old or "")
    response = api.post("/api/auth/refresh")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "refresh_conflict"
    assert "hg_refresh" not in _set_cookie_header(response)  # cookie is NOT cleared
    use_refresh_cookie(api, rotated or "")
    assert api.post("/api/auth/refresh").status_code == 200  # the session survived


def test_concurrent_rotation_of_one_token_has_exactly_one_winner(api: TestClient) -> None:
    register_patient(api)
    login(api, EMAIL)
    claims = decode_refresh_token(refresh_cookie(api) or "")
    barrier = threading.Barrier(16)

    def attempt() -> RotationOutcome:
        barrier.wait()
        return sessions.rotate(
            user_id=claims.user_id, family_id=claims.family_id, presented_jti=claims.jti
        ).outcome

    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(16)))

    assert outcomes.count(RotationOutcome.OK) == 1
    assert outcomes.count(RotationOutcome.CONFLICT) == 15


def test_concurrent_http_refresh_requests_issue_only_one_new_token(api: TestClient) -> None:
    register_patient(api)
    login(api, EMAIL)
    cookie = refresh_cookie(api) or ""
    barrier = threading.Barrier(6)

    def attempt() -> int:
        # Separate clients (no lifespan) so the requests really run in parallel.
        client = TestClient(app, headers=CSRF_HEADERS, cookies={"hg_refresh": cookie})
        barrier.wait()
        return client.post("/api/auth/refresh").status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(lambda _: attempt(), range(6)))

    assert statuses.count(200) == 1
    assert statuses.count(409) == 5


def test_expired_refresh_token_is_rejected_and_cookie_cleared(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    claims = decode_refresh_token(refresh_cookie(api) or "")
    expired = create_refresh_token(
        user_id=session.user_id,
        family_id=claims.family_id,
        jti=claims.jti,
        token_version=0,
        expires_at=datetime.now(UTC) - timedelta(seconds=5),
        issued_at=datetime.now(UTC) - timedelta(days=7),
    )
    use_refresh_cookie(api, expired)

    response = api.post("/api/auth/refresh")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "refresh_token_expired"
    assert "hg_refresh" in _set_cookie_header(response)


def test_tampered_or_unknown_refresh_tokens_are_rejected(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    claims = decode_refresh_token(refresh_cookie(api) or "")

    use_refresh_cookie(api, (refresh_cookie(api) or "") + "x")
    assert api.post("/api/auth/refresh").json()["error"]["code"] == "refresh_token_invalid"

    forged_jti = create_refresh_token(
        user_id=session.user_id,
        family_id=claims.family_id,
        jti=uuid.uuid4().hex,  # validly signed, but never issued by the session store
        token_version=0,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    use_refresh_cookie(api, forged_jti)
    assert api.post("/api/auth/refresh").status_code == 401


def test_refresh_without_cookie_is_401(api: TestClient) -> None:
    response = api.post("/api/auth/refresh")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "refresh_token_missing"


def test_refresh_requires_the_anti_csrf_header(api: TestClient) -> None:
    register_patient(api)
    login(api, EMAIL)
    response = api.post("/api/auth/refresh", headers={"X-Requested-With": ""})
    assert response.status_code == 403


def test_deactivated_user_cannot_refresh(api: TestClient, db: Session) -> None:
    register_patient(api)
    login(api, EMAIL)
    user = db.scalar(select(User).where(User.email == EMAIL))
    assert user is not None
    user.is_active = False
    db.commit()

    response = api.post("/api/auth/refresh")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_invalid"


# ----- Logout -----


def test_logout_revokes_the_session_and_clears_the_cookie(api: TestClient) -> None:
    register_patient(api)
    session = login(api, EMAIL)
    cookie = refresh_cookie(api)

    response = api.post("/api/auth/logout")

    assert response.status_code == 200
    set_cookie = _set_cookie_header(response)
    assert "hg_refresh=" in set_cookie and "Max-Age=0" in set_cookie
    assert refresh_cookie(api) is None

    use_refresh_cookie(api, cookie or "")
    assert api.post("/api/auth/refresh").json()["error"]["code"] == "session_revoked"
    me = api.get("/api/auth/me", headers=session.headers)
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "session_revoked"


def test_logout_only_ends_its_own_session(api: TestClient) -> None:
    register_patient(api)
    phone = login(api, EMAIL)
    phone_cookie = refresh_cookie(api)
    api.cookies.clear()
    laptop = login(api, EMAIL)

    assert api.post("/api/auth/logout").status_code == 200

    assert api.get("/api/auth/me", headers=laptop.headers).status_code == 401
    assert api.get("/api/auth/me", headers=phone.headers).status_code == 200
    use_refresh_cookie(api, phone_cookie or "")
    assert api.post("/api/auth/refresh").status_code == 200


def test_logout_without_cookie_revokes_the_bearer_tokens_session(api: TestClient) -> None:
    """Part 11 (B-51): a sign-out that reaches the API without the refresh cookie (a
    Secure cookie over plain HTTP, a cleared cookie jar) still ends the session named by
    the access token, and only that session."""
    register_patient(api)
    other = login(api, EMAIL)
    other_cookie = refresh_cookie(api)
    api.cookies.clear()
    session = login(api, EMAIL)
    cookie = refresh_cookie(api)
    api.cookies.clear()  # the browser did not send the cookie

    response = api.post("/api/auth/logout", headers=session.headers)

    assert response.status_code == 200
    me = api.get("/api/auth/me", headers=session.headers)
    assert me.status_code == 401 and me.json()["error"]["code"] == "session_revoked"
    use_refresh_cookie(api, cookie or "")
    assert api.post("/api/auth/refresh").json()["error"]["code"] == "session_revoked"
    # The user's other session is untouched.
    assert api.get("/api/auth/me", headers=other.headers).status_code == 200
    use_refresh_cookie(api, other_cookie or "")
    assert api.post("/api/auth/refresh").status_code == 200


def test_logout_with_an_invalid_bearer_token_is_harmless(api: TestClient) -> None:
    response = api.post("/api/auth/logout", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 200


def test_logout_without_a_session_is_harmless(api: TestClient) -> None:
    response = api.post("/api/auth/logout")
    assert response.status_code == 200
