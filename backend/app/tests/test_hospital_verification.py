"""Hospital verification workflow, profile editing rules and the verification audit trail."""

import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.database.models import HospitalVerificationReview
from app.main import app
from app.tests.helpers import (
    CSRF_HEADERS,
    LoggedIn,
    login,
    register_hospital,
    staff_session,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def pending(api: TestClient) -> tuple[str, LoggedIn]:
    """A freshly registered (pending) hospital and its signed-in admin."""
    body = register_hospital(api)
    return body["hospital"]["id"], login(api, "admin@sunrise.example")


def _review(api: TestClient, who: LoggedIn, hospital_id: str, **body: object):  # type: ignore[no-untyped-def]
    return api.post(
        f"/api/verification/hospitals/{hospital_id}/review", json=body, headers=who.headers
    )


def test_full_approval_flow_is_recorded(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, _admin = pending
    staff = staff_session(db, api)

    queue = api.get("/api/verification/hospitals", headers=staff.headers).json()
    assert [item["id"] for item in queue["items"]] == [hospital_id]

    detail = api.get(f"/api/verification/hospitals/{hospital_id}", headers=staff.headers).json()
    assert detail["allowed_actions"] == ["start_review"]
    assert detail["administrators"][0]["email"] == "admin@sunrise.example"
    assert detail["registration_number"] == "MH-PUNE-2026-0001"

    assert _review(api, staff, hospital_id, action="start_review").status_code == 200
    response = _review(api, staff, hospital_id, action="approve", notes="Licence checked.")
    assert response.status_code == 200
    assert response.json()["verification_status"] == "approved"
    assert response.json()["verified_at"] is not None

    history = api.get(
        f"/api/verification/hospitals/{hospital_id}/history", headers=staff.headers
    ).json()
    assert [(h["action"], h["new_status"]) for h in history] == [
        ("submitted", "pending"),
        ("review_started", "under_review"),
        ("approved", "approved"),
    ]
    assert history[-1]["actor_name"] == "Test verification_staff"
    assert history[-1]["actor_role"] == "verification_staff"

    # Now public, without private fields.
    public = api.get(f"/api/hospitals/{hospital_id}")
    assert public.status_code == 200
    for private in ("registration_number", "email", "verification_notes", "rejection_reason"):
        assert private not in public.json()


def test_hospital_view_of_history_hides_reviewer_names(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, admin = pending
    staff = staff_session(db, api)
    _review(api, staff, hospital_id, action="start_review")
    overview = api.get("/api/hospitals/me/verification", headers=admin.headers).json()
    staff_entry = overview["history"][-1]
    assert staff_entry["actor_role"] == "verification_staff"
    assert staff_entry["actor_name"] is None


def test_rejection_requires_a_reason(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, admin = pending
    staff = staff_session(db, api)
    _review(api, staff, hospital_id, action="start_review")

    assert _review(api, staff, hospital_id, action="reject").status_code == 422
    assert (
        _review(api, staff, hospital_id, action="reject", rejection_reason="too short").status_code
        == 422
    )
    response = _review(
        api,
        staff,
        hospital_id,
        action="reject",
        rejection_reason="The registration number does not match any licence.",
    )
    assert response.status_code == 200
    me = api.get("/api/hospitals/me", headers=admin.headers).json()
    assert me["verification_status"] == "rejected"
    assert me["rejection_reason"] == "The registration number does not match any licence."
    # Rejected hospitals can no longer change their data.
    edit = api.patch("/api/hospitals/me", json={"phone": "+91 20 9999 0000"}, headers=admin.headers)
    assert edit.status_code == 403
    assert edit.json()["error"]["code"] == "hospital_rejected"


def test_changes_requested_needs_notes_then_admin_edits_and_resubmits(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, admin = pending
    staff = staff_session(db, api)
    _review(api, staff, hospital_id, action="start_review")

    # Editing is paused while under review.
    paused = api.patch("/api/hospitals/me", json={"name": "Renamed"}, headers=admin.headers)
    assert paused.status_code == 409
    assert paused.json()["error"]["code"] == "hospital_under_review"

    assert _review(api, staff, hospital_id, action="request_changes").status_code == 422
    response = _review(
        api, staff, hospital_id, action="request_changes", notes="Use the name on the licence."
    )
    assert response.status_code == 200

    me = api.get("/api/hospitals/me", headers=admin.headers).json()
    assert me["verification_status"] == "changes_requested"
    assert me["verification_notes"] == "Use the name on the licence."
    edit = api.patch(
        "/api/hospitals/me", json={"name": "Sunrise Hospital Pvt Ltd"}, headers=admin.headers
    )
    assert edit.status_code == 200 and edit.json()["name"] == "Sunrise Hospital Pvt Ltd"

    resubmit = api.post(
        "/api/hospitals/me/resubmit", json={"note": "Name corrected."}, headers=admin.headers
    )
    assert resubmit.status_code == 200
    assert resubmit.json()["verification_status"] == "pending"
    # A second resubmit is an invalid transition.
    again = api.post("/api/hospitals/me/resubmit", json={}, headers=admin.headers)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_status_transition"

    actions = [
        h["action"]
        for h in api.get("/api/hospitals/me/verification", headers=admin.headers).json()["history"]
    ]
    assert actions == ["submitted", "review_started", "changes_requested", "resubmitted"]


@pytest.mark.parametrize(
    ("setup", "action"),
    [
        ([], "approve"),  # must start the review first
        ([], "reject"),
        (["start_review"], "start_review"),
        (["start_review", "approve"], "start_review"),
        (["start_review", "approve"], "request_changes"),
    ],
)
def test_invalid_transitions_are_rejected(
    api: TestClient,
    db: Session,
    pending: tuple[str, LoggedIn],
    setup: list[str],
    action: str,
) -> None:
    hospital_id, _ = pending
    staff = staff_session(db, api)
    for step in setup:
        assert _review(api, staff, hospital_id, action=step).status_code == 200
    body: dict[str, object] = {"action": action}
    if action == "reject":
        body["rejection_reason"] = "A sufficiently long reason."
    if action == "request_changes":
        body["notes"] = "Some notes."
    response = _review(api, staff, hospital_id, **body)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_status_transition"


def test_hospital_admin_cannot_verify_own_hospital(
    api: TestClient, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, admin = pending
    for path in ("/api/verification/hospitals", f"/api/verification/hospitals/{hospital_id}"):
        assert api.get(path, headers=admin.headers).status_code == 403
    response = _review(api, admin, hospital_id, action="start_review")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    # ... nor through the profile endpoint:
    sneaky = api.patch(
        "/api/hospitals/me", json={"verification_status": "approved"}, headers=admin.headers
    )
    assert sneaky.status_code == 422
    me = api.get("/api/hospitals/me", headers=admin.headers).json()
    assert me["verification_status"] == "pending"


def test_identity_fields_lock_after_approval(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    hospital_id, admin = pending
    staff = staff_session(db, api)
    _review(api, staff, hospital_id, action="start_review")
    _review(api, staff, hospital_id, action="approve")

    locked = api.patch("/api/hospitals/me", json={"name": "New Name"}, headers=admin.headers)
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "identity_fields_locked"
    allowed = api.patch(
        "/api/hospitals/me",
        json={"phone": "+91 20 5555 0000", "latitude": 18.6, "longitude": 73.9},
        headers=admin.headers,
    )
    assert allowed.status_code == 200
    assert allowed.json()["latitude"] == pytest.approx(18.6)
    for field in ("registration_number", "is_active", "verified_at"):
        bad = api.patch("/api/hospitals/me", json={field: "X"}, headers=admin.headers)
        assert bad.status_code == 422


def test_verification_history_is_append_only_in_the_database(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    review = db.scalar(select(HospitalVerificationReview))
    assert review is not None
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(
            text("UPDATE hospital_verification_reviews SET review_notes = 'forged' WHERE id = :id"),
            {"id": review.id},
        )
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM hospital_verification_reviews"))
    db.rollback()


def test_two_reviewers_cannot_both_decide(
    api: TestClient, db: Session, pending: tuple[str, LoggedIn]
) -> None:
    """Row lock + status re-check: of two simultaneous decisions only one succeeds."""
    hospital_id, _ = pending
    staff_a = staff_session(db, api, "staff-a@example.com")
    staff_b = staff_session(db, api, "staff-b@example.com")
    _review(api, staff_a, hospital_id, action="start_review")

    results: list[int] = []
    barrier = threading.Barrier(2)

    def decide(who: LoggedIn, body: dict) -> None:
        with TestClient(app, headers=CSRF_HEADERS) as client:
            barrier.wait()
            response = client.post(
                f"/api/verification/hospitals/{hospital_id}/review", json=body, headers=who.headers
            )
            results.append(response.status_code)

    threads = [
        threading.Thread(target=decide, args=(staff_a, {"action": "approve"})),
        threading.Thread(
            target=decide,
            args=(staff_b, {"action": "reject", "rejection_reason": "Conflicting decision."}),
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 409]
    decisions = db.scalars(
        select(HospitalVerificationReview.action).where(
            HospitalVerificationReview.hospital_id == uuid.UUID(hospital_id)
        )
    ).all()
    assert len(decisions) == 3  # submitted, review_started, exactly one decision
