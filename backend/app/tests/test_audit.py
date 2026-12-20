"""Stage 9: centralized audit log (``audit_logs``): what is recorded, in which
transaction, what is never stored, who may read it, and that it is append-only."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import AuditLog, User
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.tests.helpers import (
    DEFAULT_PASSWORD,
    create_emergency,
    create_resource,
    create_user,
    hospital_with_admin,
    login,
    patient_session,
    register_hospital,
    staff_session,
)

pytestmark = pytest.mark.integration


def rows(db: Session, action: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)))


def all_text(row: AuditLog) -> str:
    return " ".join(
        str(v)
        for v in (row.description, row.details, row.user_agent, row.resource_id, row.request_id)
    )


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


def test_login_success_and_failure_are_recorded_safely(api: TestClient, db: Session) -> None:
    create_user(db, role=UserRole.PATIENT, email="audit-user@example.com")
    login(api, "audit-user@example.com")
    wrong = api.post(
        "/api/auth/login",
        json={"email": "audit-user@example.com", "password": "Wrong-Password-99"},
    )
    assert wrong.status_code == 401
    unknown = api.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": DEFAULT_PASSWORD}
    )
    assert unknown.status_code == 401

    [success] = rows(db, AuditAction.LOGIN_SUCCEEDED)
    assert success.outcome == "success" and success.actor_role is UserRole.PATIENT
    assert success.request_id  # attached from the request context

    failures = rows(db, AuditAction.LOGIN_FAILED)
    assert [f.details["cause"] for f in failures] == ["wrong_password", "unknown_account"]
    assert failures[1].actor_user_id is None
    for row in [success, *failures]:
        text_ = all_text(row)
        assert "Wrong-Password-99" not in text_ and DEFAULT_PASSWORD not in text_
        assert "audit-user@example.com" not in text_ and "nobody@example.com" not in text_
    # The fingerprint links attempts on one account without storing the address.
    assert failures[0].details["account_fingerprint"] == audit.account_fingerprint(
        "audit-user@example.com"
    )


def test_password_change_and_logout_are_recorded(api: TestClient, db: Session) -> None:
    who = patient_session(api, "changer@example.com")
    changed = api.post(
        "/api/auth/change-password",
        json={
            "current_password": DEFAULT_PASSWORD,
            "new_password": "Another-Strong-77-Pass",
            "new_password_confirm": "Another-Strong-77-Pass",
        },
        headers=who.headers,
    )
    assert changed.status_code in (200, 204), changed.text
    assert rows(db, AuditAction.PASSWORD_CHANGED)[0].actor_user_id == who.user_id
    assert rows(db, AuditAction.PATIENT_REGISTERED)[0].resource_id == str(who.user_id)
    again = login(api, "changer@example.com", "Another-Strong-77-Pass")
    assert api.post("/api/auth/logout", headers=again.headers).status_code in (200, 204)
    assert rows(db, AuditAction.LOGOUT)


def test_business_actions_are_recorded_with_hospital_scope(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, email="scope-admin@example.com", name="Scoped H")
    resource = create_resource(api, hospital.admin)
    updated = api.post(
        f"/api/resources/{resource['id']}/update-availability",
        json={
            "version": resource["version"],
            "total_quantity": 20,
            "occupied_quantity": 16,
            "reserved_quantity": 2,
            "out_of_service_quantity": 1,
            "change_reason": "Admission",
        },
        headers=hospital.admin.headers,
    )
    assert updated.status_code == 200, updated.text
    [row] = rows(db, AuditAction.RESOURCE_AVAILABILITY_UPDATED)
    assert row.hospital_ids == [hospital.hospital_id]
    assert row.details["before"]["available"] == 2 and row.details["after"]["available"] == 1
    assert "Admission" not in all_text(row)  # free-text reasons stay in resource history

    patient = patient_session(api, "scoped-patient@example.com")
    request = create_emergency(api, patient, hospital_id=hospital.hospital_id)
    [created] = rows(db, AuditAction.EMERGENCY_CREATED)
    assert created.resource_id == request["id"]
    text_ = all_text(created)
    assert "breathing" not in text_ and "+91" not in text_ and "Shaniwar" not in text_
    assert rows(db, AuditAction.EMERGENCY_HOSPITAL_SELECTED)[0].hospital_ids == [
        hospital.hospital_id
    ]


def test_failed_business_transaction_writes_no_success_event(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, email="stale-admin@example.com")
    resource = create_resource(api, hospital.admin)
    stale = api.post(
        f"/api/resources/{resource['id']}/update-availability",
        json={
            "version": resource["version"] + 5,
            "total_quantity": 20,
            "occupied_quantity": 1,
            "reserved_quantity": 0,
            "out_of_service_quantity": 0,
            "change_reason": "Stale",
        },
        headers=hospital.admin.headers,
    )
    assert stale.status_code == 409
    assert rows(db, AuditAction.RESOURCE_AVAILABILITY_UPDATED) == []


def test_record_rolls_back_with_its_transaction(db: Session) -> None:
    audit.record(
        db, AuditAction.HOSPITAL_PROFILE_UPDATED, resource_type="hospital", description="x"
    )
    db.rollback()
    assert rows(db, AuditAction.HOSPITAL_PROFILE_UPDATED) == []


@pytest.mark.parametrize(
    "metadata",
    [
        {"password": "x"},
        {"refresh_token": "x"},
        {"contact_phone": "x"},
        {"latitude": 18.5},
        {"nested": {"description": "x"}},
        {"note": "x"},
        {"long": "x" * 500},
    ],
)
def test_sensitive_metadata_is_refused(db: Session, metadata: dict) -> None:
    with pytest.raises(ValueError):
        audit.record(
            db,
            AuditAction.HOSPITAL_PROFILE_UPDATED,
            resource_type="hospital",
            description="x",
            metadata=metadata,
        )
    db.rollback()


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def test_hospital_admin_sees_only_own_hospital(api: TestClient, db: Session) -> None:
    a = hospital_with_admin(db, api, email="a-admin@example.com", name="A")
    b = hospital_with_admin(db, api, email="b-admin@example.com", name="B")
    create_resource(api, a.admin)
    create_resource(api, b.admin)
    seen = api.get("/api/audit-logs", headers=a.admin.headers)
    assert seen.status_code == 200, seen.text
    body = seen.json()
    resources = [e for e in body["items"] if e["action"] == "resource.created"]
    assert len(resources) == 1 and resources[0]["actor_label"] == "You"
    # Account and session events are never served through the web API.
    assert not [e for e in body["items"] if e["action"].startswith("auth.")]
    foreign = api.get(
        f"/api/audit-logs?resource_id={resources[0]['resource_id']}", headers=b.admin.headers
    )
    assert foreign.json()["total"] == 0


def test_verification_staff_sees_verification_events_only(api: TestClient, db: Session) -> None:
    staff = staff_session(db, api)
    register_hospital(api)
    hospital = hospital_with_admin(db, api, email="v-admin@example.com")
    create_resource(api, hospital.admin)
    items = api.get("/api/audit-logs", headers=staff.headers).json()["items"]
    actions = {e["action"] for e in items}
    assert "hospital.registered" in actions
    assert "resource.created" not in actions


@pytest.mark.parametrize("role", [UserRole.PATIENT, UserRole.AMBULANCE_OPERATOR])
def test_other_roles_cannot_read(api: TestClient, db: Session, role: UserRole) -> None:
    create_user(db, role=role, email=f"{role.value}@example.com")
    who = login(api, f"{role.value}@example.com")
    assert api.get("/api/audit-logs", headers=who.headers).status_code == 403
    assert api.get("/api/audit-logs").status_code == 401


def test_filters_and_pagination(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, email="page-admin@example.com")
    for index in range(3):
        create_resource(api, hospital.admin, resource_name=f"ICU wing {index}")
    page = api.get(
        "/api/audit-logs?action=resource.created&page_size=2", headers=hospital.admin.headers
    ).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["pages"] == 2
    ids = [e["id"] for e in page["items"]]
    assert ids == sorted(ids, reverse=True)  # newest first
    assert (
        api.get("/api/audit-logs?page_size=101", headers=hospital.admin.headers).status_code == 422
    )
    request_id = page["items"][0]["request_id"]
    by_request = api.get(
        f"/api/audit-logs?request_id={request_id}", headers=hospital.admin.headers
    ).json()
    assert [e["request_id"] for e in by_request["items"]] == [request_id]
    future = api.get("/api/audit-logs?date_from=2099-01-01", headers=hospital.admin.headers).json()
    assert future["total"] == 0


def test_request_id_header_is_stored(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, email="rid-admin@example.com")
    response = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "ventilator", "total_quantity": 2, "change_reason": "Added"},
        headers={**hospital.admin.headers, "X-Request-ID": "audit-test-123"},
    )
    assert response.status_code == 201, response.text
    assert rows(db, AuditAction.RESOURCE_CREATED)[-1].request_id == "audit-test-123"


# ---------------------------------------------------------------------------
# Append-only and retention
# ---------------------------------------------------------------------------


def test_no_update_or_delete_through_the_api(api: TestClient, db: Session) -> None:
    hospital = hospital_with_admin(db, api, email="ro-admin@example.com")
    for method in ("put", "patch", "delete"):
        response = getattr(api, method)("/api/audit-logs", headers=hospital.admin.headers)
        assert response.status_code == 405


def test_database_trigger_blocks_update_and_delete(db: Session) -> None:
    audit.record(
        db, AuditAction.HOSPITAL_PROFILE_UPDATED, resource_type="hospital", description="x"
    )
    db.commit()
    for statement in ("UPDATE audit_logs SET description = 'edited'", "DELETE FROM audit_logs"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(statement))
        db.rollback()
    assert len(rows(db, AuditAction.HOSPITAL_PROFILE_UPDATED)) == 1


def test_deleting_an_account_keeps_its_audit_history(api: TestClient, db: Session) -> None:
    staff = staff_session(db, api, "leaving@example.com")
    before = rows(db, AuditAction.LOGIN_SUCCEEDED)
    assert before and before[-1].actor_user_id == staff.user_id
    db.execute(delete(User).where(User.id == staff.user_id))
    db.commit()
    kept = rows(db, AuditAction.LOGIN_SUCCEEDED)
    assert kept[-1].actor_user_id == staff.user_id  # no foreign key, no cascade


def test_system_events_have_no_actor(db: Session) -> None:
    audit.record(
        db,
        AuditAction.EMERGENCY_EXPIRED,
        resource_type="emergency_request",
        resource_id=uuid.uuid4(),
        description="Expired.",
    )
    db.commit()
    [row] = rows(db, AuditAction.EMERGENCY_EXPIRED)
    assert row.actor_user_id is None and row.actor_role is None
