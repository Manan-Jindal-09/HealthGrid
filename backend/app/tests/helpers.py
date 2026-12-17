"""Test helpers shared by several test modules (fixtures live in conftest.py)."""

import uuid
from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.core.security import hash_password
from app.database.models import User

CSRF_HEADERS = {"X-Requested-With": "XMLHttpRequest"}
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

    Test-only: hospital admins get a random hospital UUID. The hospitals table
    (and its foreign key) arrive in Stage 3; no hospital rows are created here.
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
