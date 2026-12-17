"""Concurrent resource updates: no over-allocation, no lost updates, exact history.

Each thread uses its own TestClient (its own database connection), and a barrier
releases them at the same moment, so the requests really overlap.
"""

import threading
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import HealthcareResource, HealthcareResourceHistory
from app.main import app
from app.tests.helpers import (
    CSRF_HEADERS,
    LoggedIn,
    create_hospital,
    create_resource,
    create_user,
    login,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def two_admins(api: TestClient, db: Session) -> tuple[LoggedIn, LoggedIn]:
    """Two administrators of the same (approved) hospital."""
    hospital = create_hospital(db, name="Concurrent Care Hospital")
    for email in ("admin-1@example.com", "admin-2@example.com"):
        create_user(db, role=UserRole.HOSPITAL_ADMIN, email=email, hospital_id=hospital.id)
    return login(api, "admin-1@example.com"), login(api, "admin-2@example.com")


def _run_together(*jobs) -> None:  # type: ignore[no-untyped-def]
    barrier = threading.Barrier(len(jobs))

    def wrap(job):  # type: ignore[no-untyped-def]
        def run() -> None:
            with TestClient(app, headers=CSRF_HEADERS) as client:
                barrier.wait()
                job(client)

        return run

    threads = [threading.Thread(target=wrap(job)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)


def _history_versions(db: Session, resource_id: str) -> list[int]:
    return list(
        db.scalars(
            select(HealthcareResourceHistory.resource_version)
            .where(HealthcareResourceHistory.resource_id == resource_id)
            .order_by(HealthcareResourceHistory.id)
        ).all()
    )


def test_spec_scenario_two_admins_same_version(
    api: TestClient, db: Session, two_admins: tuple[LoggedIn, LoggedIn]
) -> None:
    """ICU 20 total / 15 occupied / 2 reserved / 1 out of service = 2 available.
    Both admins start from version 1; only one change may win."""
    admin_1, admin_2 = two_admins
    resource = create_resource(api, admin_1)
    assert resource["available_quantity"] == 2
    path = f"/api/resources/{resource['id']}/update-availability"
    results: dict[str, int] = {}

    def admin_1_admits(client: TestClient) -> None:
        body = {
            "version": 1,
            "total_quantity": 20,
            "occupied_quantity": 17,
            "reserved_quantity": 2,
            "out_of_service_quantity": 1,
            "change_reason": "Two admissions",
        }
        results["admin_1"] = client.post(path, json=body, headers=admin_1.headers).status_code

    def admin_2_reserves(client: TestClient) -> None:
        body = {
            "version": 1,
            "total_quantity": 20,
            "occupied_quantity": 15,
            "reserved_quantity": 4,
            "out_of_service_quantity": 1,
            "change_reason": "Two incoming transfers",
        }
        results["admin_2"] = client.post(path, json=body, headers=admin_2.headers).status_code

    _run_together(admin_1_admits, admin_2_reserves)

    assert sorted(results.values()) == [200, 409], results
    db.expire_all()
    stored = db.get(HealthcareResource, resource["id"])
    assert stored is not None
    assert stored.version == 2
    assert stored.available_quantity == 0  # never -2 (both changes applied together)
    winner = "admin_1" if results["admin_1"] == 200 else "admin_2"
    expected = (17, 2) if winner == "admin_1" else (15, 4)
    assert (stored.occupied_quantity, stored.reserved_quantity) == expected
    assert _history_versions(db, resource["id"]) == [1, 2]  # no duplicate or missing rows


def test_many_writers_with_a_stale_version(
    api: TestClient, db: Session, two_admins: tuple[LoggedIn, LoggedIn]
) -> None:
    admin, _ = two_admins
    resource = create_resource(api, admin)
    path = f"/api/resources/{resource['id']}/update-availability"
    statuses: list[int] = []
    lock = threading.Lock()

    def writer(occupied: int):  # type: ignore[no-untyped-def]
        def job(client: TestClient) -> None:
            body = {
                "version": 1,
                "total_quantity": 20,
                "occupied_quantity": occupied,
                "change_reason": "Bulk update",
            }
            status = client.post(path, json=body, headers=admin.headers).status_code
            with lock:
                statuses.append(status)

        return job

    _run_together(*(writer(occupied) for occupied in range(5, 13)))
    assert Counter(statuses) == {200: 1, 409: 7}
    assert _history_versions(db, resource["id"]) == [1, 2]


def test_retrying_admissions_never_over_allocate_or_lose_updates(
    api: TestClient, db: Session, two_admins: tuple[LoggedIn, LoggedIn]
) -> None:
    """Eight admins each try to admit one patient into the last 2 ICU beds,
    reloading and retrying on 409. Exactly two admissions succeed; the other six
    are refused because no bed is left (422), and nothing is ever lost."""
    admin, _ = two_admins
    resource = create_resource(api, admin)
    outcomes: list[str] = []
    lock = threading.Lock()

    def admit(client: TestClient) -> None:
        for _attempt in range(40):
            current = client.get(f"/api/resources/{resource['id']}", headers=admin.headers).json()
            body = {
                "version": current["version"],
                "total_quantity": current["total_quantity"],
                "occupied_quantity": current["occupied_quantity"] + 1,
                "reserved_quantity": current["reserved_quantity"],
                "out_of_service_quantity": current["out_of_service_quantity"],
                "change_reason": "Admission",
            }
            response = client.post(
                f"/api/resources/{resource['id']}/update-availability",
                json=body,
                headers=admin.headers,
            )
            if response.status_code == 409:
                continue  # someone else was faster: reload and try again
            with lock:
                outcomes.append("admitted" if response.status_code == 200 else "full")
            return
        with lock:
            outcomes.append("gave_up")

    _run_together(*(admit for _ in range(8)))

    assert Counter(outcomes) == {"admitted": 2, "full": 6}, outcomes
    db.expire_all()
    stored = db.get(HealthcareResource, resource["id"])
    assert stored is not None
    assert (stored.occupied_quantity, stored.available_quantity, stored.version) == (17, 0, 3)
    assert _history_versions(db, resource["id"]) == [1, 2, 3]
    count = db.scalar(select(func.count()).select_from(HealthcareResourceHistory))
    assert count == 3
