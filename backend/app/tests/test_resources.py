"""Healthcare resources: availability, validation, history, freshness, verification."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.database.models import (
    HealthcareResource,
    HealthcareResourceHistory,
    HospitalVerificationStatus,
)
from app.modules.resources.freshness import FreshnessStatus, freshness_of
from app.tests.helpers import (
    HospitalAdminSession,
    create_resource,
    hospital_with_admin,
    staff_session,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def hospital(api: TestClient, db: Session) -> HospitalAdminSession:
    return hospital_with_admin(db, api)


def _update(api: TestClient, who: HospitalAdminSession, resource: dict, **values: object):  # type: ignore[no-untyped-def]
    body = {"version": resource["version"], "change_reason": "Shift handover", **values}
    return api.post(
        f"/api/resources/{resource['id']}/update-availability", json=body, headers=who.admin.headers
    )


# ----- Creation and availability -----


def test_create_resource_calculates_availability(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    assert resource["available_quantity"] == 2  # 20 - 15 - 2 - 1
    assert resource["category"] == "icu_beds"
    assert resource["tracking_mode"] == "count"
    assert resource["resource_name"] == "ICU beds"
    assert resource["unit"] == "beds"
    assert resource["version"] == 1
    assert resource["verification_status"] == "hospital_reported"
    assert resource["freshness_status"] == "fresh"
    assert resource["data_source"] == "hospital_admin"


def test_client_cannot_send_available_quantity(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    response = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "icu_bed", "total_quantity": 5, "available_quantity": 500},
        headers=hospital.admin.headers,
    )
    assert response.status_code == 422
    resource = create_resource(api, hospital.admin)
    response = _update(
        api, hospital, resource, total_quantity=20, occupied_quantity=0, available_quantity=99
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "values",
    [
        {"total_quantity": -1},
        {"occupied_quantity": -3},
        {
            "total_quantity": 10,
            "occupied_quantity": 8,
            "reserved_quantity": 2,
            "out_of_service_quantity": 1,
        },
        {"total_quantity": 100_001},
    ],
)
def test_invalid_quantities_are_rejected(
    api: TestClient, hospital: HospitalAdminSession, values: dict
) -> None:
    body = {"resource_type": "general_bed", "total_quantity": 10, **values}
    response = api.post("/api/hospitals/me/resources", json=body, headers=hospital.admin.headers)
    assert response.status_code == 422


def test_database_enforces_consistency_even_without_the_api(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    for statement in (
        "UPDATE healthcare_resources SET occupied_quantity = 30 WHERE id = :id",
        "UPDATE healthcare_resources SET reserved_quantity = -1 WHERE id = :id",
    ):
        with pytest.raises(IntegrityError, match="ck_healthcare_resources"):
            db.execute(text(statement), {"id": resource["id"]})
        db.rollback()
    with pytest.raises(DBAPIError, match="generated column"):
        db.execute(
            text("UPDATE healthcare_resources SET available_quantity = 50 WHERE id = :id"),
            {"id": resource["id"]},
        )
    db.rollback()


def test_update_availability_records_history(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    response = _update(
        api,
        hospital,
        resource,
        total_quantity=20,
        occupied_quantity=17,
        reserved_quantity=1,
        out_of_service_quantity=1,
        change_reason="Two admissions",
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["available_quantity"] == 1
    assert updated["version"] == 2
    assert updated["last_updated_by_name"] == "Test hospital_admin"

    history = api.get(f"/api/resources/{resource['id']}/history", headers=hospital.admin.headers)
    entries = history.json()["items"]
    assert [e["change_type"] for e in entries] == ["availability_updated", "created"]
    latest = entries[0]
    assert (latest["previous_occupied"], latest["new_occupied"]) == (15, 17)
    assert (latest["previous_available"], latest["new_available"]) == (2, 1)
    assert latest["change_reason"] == "Two admissions"
    assert latest["changed_by_name"] == "Test hospital_admin"
    assert latest["resource_version"] == 2


def test_partial_quantities_default_to_zero_and_total_is_required(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    missing_total = _update(api, hospital, resource, occupied_quantity=3)
    assert missing_total.status_code == 422
    only_total = _update(api, hospital, resource, total_quantity=25)
    assert only_total.status_code == 200
    assert only_total.json()["available_quantity"] == 25


def test_reason_and_version_are_required(api: TestClient, hospital: HospitalAdminSession) -> None:
    resource = create_resource(api, hospital.admin)
    path = f"/api/resources/{resource['id']}/update-availability"
    no_reason = api.post(
        path, json={"version": 1, "total_quantity": 20}, headers=hospital.admin.headers
    )
    no_version = api.post(
        path, json={"change_reason": "x" * 5, "total_quantity": 20}, headers=hospital.admin.headers
    )
    assert no_reason.status_code == 422 and no_version.status_code == 422


def test_stale_version_gets_409(api: TestClient, hospital: HospitalAdminSession) -> None:
    resource = create_resource(api, hospital.admin)
    assert _update(api, hospital, resource, total_quantity=21).status_code == 200
    stale = _update(api, hospital, resource, total_quantity=22)  # still quotes version 1
    assert stale.status_code == 409
    error = stale.json()["error"]
    assert error["code"] == "resource_version_conflict"
    assert error["details"] == {"current_version": 2, "your_version": 1}


def test_facility_resources_use_status_not_counts(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    headers = hospital.admin.headers
    counted = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "emergency_department", "total_quantity": 3},
        headers=headers,
    )
    assert counted.status_code == 422
    facility = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "emergency_department", "operational_status": "operational"},
        headers=headers,
    )
    assert facility.status_code == 201
    body = facility.json()
    assert body["tracking_mode"] == "status" and body["category"] == "emergency_facilities"
    limited = _update(api, hospital, body, operational_status="limited")
    assert limited.status_code == 200 and limited.json()["operational_status"] == "limited"
    with_counts = _update(api, hospital, limited.json(), total_quantity=4)
    assert with_counts.status_code == 422


def test_duplicate_resource_and_other_equipment_naming(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    create_resource(api, hospital.admin)
    duplicate = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "icu_bed", "resource_name": "icu BEDS", "total_quantity": 1},
        headers=hospital.admin.headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "resource_already_exists"
    nameless = api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "other_equipment", "total_quantity": 2},
        headers=hospital.admin.headers,
    )
    assert nameless.status_code == 422
    named = create_resource(
        api,
        hospital.admin,
        resource_type="other_equipment",
        resource_name="Dialysis machines",
        total_quantity=4,
        occupied_quantity=1,
        reserved_quantity=0,
        out_of_service_quantity=0,
    )
    assert named["category"] == "other" and named["available_quantity"] == 3


def test_details_update_and_deactivation(api: TestClient, hospital: HospitalAdminSession) -> None:
    resource = create_resource(api, hospital.admin)
    path = f"/api/resources/{resource['id']}"
    headers = hospital.admin.headers
    renamed = api.patch(
        path,
        json={"version": 1, "change_reason": "Clearer name", "resource_name": "Adult ICU beds"},
        headers=headers,
    )
    assert renamed.status_code == 200 and renamed.json()["version"] == 2
    off = api.patch(
        path,
        json={"version": 2, "change_reason": "Ward closed", "is_active": False},
        headers=headers,
    )
    assert off.json()["is_active"] is False
    blocked = _update(api, hospital, off.json(), total_quantity=20)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "resource_inactive"
    types = [e["change_type"] for e in api.get(f"{path}/history", headers=headers).json()["items"]]
    assert types == ["deactivated", "details_updated", "created"]


# ----- History is append-only -----


def test_history_cannot_be_modified(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    create_resource(api, hospital.admin)
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(update(HealthcareResourceHistory).values(change_reason="forged"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM healthcare_resource_history"))
    db.rollback()
    # No API route can change or delete history either.
    for method in ("put", "patch", "delete"):
        response = api.request(
            method, "/api/hospitals/me/resources/history", headers=hospital.admin.headers
        )
        assert response.status_code == 405


def test_hospital_history_filters_and_pagination(
    api: TestClient, hospital: HospitalAdminSession
) -> None:
    icu = create_resource(api, hospital.admin)
    beds = create_resource(
        api,
        hospital.admin,
        resource_type="general_bed",
        total_quantity=50,
        occupied_quantity=10,
        reserved_quantity=0,
        out_of_service_quantity=0,
    )
    current = icu
    for occupied in (14, 13, 12):
        current = _update(
            api, hospital, current, total_quantity=20, occupied_quantity=occupied
        ).json()
    headers = hospital.admin.headers
    page = api.get("/api/hospitals/me/resources/history?page_size=2", headers=headers).json()
    assert page["total"] == 5 and page["pages"] == 3 and len(page["items"]) == 2
    only_beds = api.get(
        f"/api/hospitals/me/resources/history?resource_id={beds['id']}", headers=headers
    ).json()
    assert only_beds["total"] == 1
    today = datetime.now(UTC).date().isoformat()
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    assert (
        api.get(f"/api/hospitals/me/resources/history?from={today}", headers=headers).json()[
            "total"
        ]
        == 5
    )
    assert (
        api.get(f"/api/hospitals/me/resources/history?from={tomorrow}", headers=headers).json()[
            "total"
        ]
        == 0
    )
    created = api.get("/api/hospitals/me/resources/history?change_type=created", headers=headers)
    assert created.json()["total"] == 2


# ----- Freshness is independent of verification -----


def test_freshness_thresholds() -> None:
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert freshness_of(None, now=now) is FreshnessStatus.UNKNOWN
    assert freshness_of(now - timedelta(minutes=30), now=now) is FreshnessStatus.FRESH
    assert freshness_of(now - timedelta(minutes=31), now=now) is FreshnessStatus.AGING
    assert freshness_of(now - timedelta(minutes=120), now=now) is FreshnessStatus.AGING
    assert freshness_of(now - timedelta(minutes=121), now=now) is FreshnessStatus.STALE


def _age(db: Session, resource_id: str, minutes: int | None) -> None:
    value = None if minutes is None else datetime.now(UTC) - timedelta(minutes=minutes)
    db.execute(
        update(HealthcareResource)
        .where(HealthcareResource.id == resource_id)
        .values(last_updated_at=value)
    )
    db.commit()


def test_freshness_and_verification_are_reported_separately(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    headers = hospital.admin.headers
    for minutes, expected in ((45, "aging"), (180, "stale"), (None, "unknown")):
        _age(db, resource["id"], minutes)
        body = api.get(f"/api/resources/{resource['id']}", headers=headers).json()
        assert body["freshness_status"] == expected
        assert body["verification_status"] == "hospital_reported"  # never implied

    # A verified resource can still be stale.
    staff = staff_session(db, api)
    requested = api.post(
        f"/api/resources/{resource['id']}/request-verification",
        json={"version": 1},
        headers=headers,
    )
    assert requested.json()["verification_status"] == "pending_verification"
    verified = api.post(
        f"/api/verification/resources/{resource['id']}/review",
        json={"decision": "verify", "version": 1},
        headers=staff.headers,
    )
    assert verified.status_code == 200
    _age(db, resource["id"], 500)
    public = api.get(f"/api/hospitals/{hospital.hospital_id}/resources").json()[0]
    assert (public["verification_status"], public["freshness_status"]) == ("verified", "stale")

    # Re-confirming the same values makes it fresh but does not change verification.
    current = api.get(f"/api/resources/{resource['id']}", headers=headers).json()
    confirmed = _update(
        api,
        hospital,
        current,
        total_quantity=20,
        occupied_quantity=15,
        reserved_quantity=2,
        out_of_service_quantity=1,
        change_reason="No change",
    )
    assert confirmed.json()["freshness_status"] == "fresh"
    assert confirmed.json()["verification_status"] == "verified"


def test_freshness_filter_on_list(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    fresh = create_resource(api, hospital.admin)
    old = create_resource(
        api,
        hospital.admin,
        resource_type="ventilator",
        total_quantity=5,
        occupied_quantity=1,
        reserved_quantity=0,
        out_of_service_quantity=0,
    )
    _age(db, old["id"], 300)
    headers = hospital.admin.headers
    stale = api.get("/api/hospitals/me/resources?freshness=stale", headers=headers).json()
    assert [r["id"] for r in stale] == [old["id"]]
    fresh_list = api.get("/api/hospitals/me/resources?freshness=fresh", headers=headers).json()
    assert [r["id"] for r in fresh_list] == [fresh["id"]]
    summary = api.get("/api/hospitals/me/resources/summary", headers=headers).json()
    assert summary["freshness_counts"]["stale"] == 1
    assert [r["id"] for r in summary["needs_update"]] == [old["id"]]


# ----- Resource verification -----


def test_resource_verification_workflow(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    headers = hospital.admin.headers
    staff = staff_session(db, api)
    resource = create_resource(api, hospital.admin)
    path = f"/api/resources/{resource['id']}/request-verification"

    queue = api.get("/api/verification/resources", headers=staff.headers).json()
    assert queue["total"] == 0
    assert (
        api.post(path, json={"version": 1, "note": "Please verify"}, headers=headers).status_code
        == 200
    )
    again = api.post(path, json={"version": 1}, headers=headers)
    assert again.status_code == 409

    queue = api.get("/api/verification/resources", headers=staff.headers).json()
    assert [item["resource"]["id"] for item in queue["items"]] == [resource["id"]]

    review = f"/api/verification/resources/{resource['id']}/review"
    no_reason = api.post(review, json={"decision": "dispute", "version": 1}, headers=staff.headers)
    assert no_reason.status_code == 422
    disputed = api.post(
        review,
        json={"decision": "dispute", "version": 1, "reason": "Only 16 ICU beds were found."},
        headers=staff.headers,
    )
    assert disputed.status_code == 200
    assert disputed.json()["resource"]["verification_status"] == "disputed"
    mine = api.get(f"/api/resources/{resource['id']}", headers=headers).json()
    assert mine["verification_feedback"] == "Only 16 ICU beds were found."

    # Correcting the capacity keeps it disputed -> hospital_reported, then re-request.
    corrected = _update(
        api,
        hospital,
        mine,
        total_quantity=16,
        occupied_quantity=13,
        reserved_quantity=2,
        out_of_service_quantity=1,
    )
    assert corrected.json()["verification_status"] == "hospital_reported"
    api.post(path, json={"version": corrected.json()["version"]}, headers=headers)
    stale_review = api.post(
        review, json={"decision": "verify", "version": 1}, headers=staff.headers
    )
    assert stale_review.status_code == 409  # reviewer must look at the current version
    verified = api.post(
        review,
        json={"decision": "verify", "version": corrected.json()["version"]},
        headers=staff.headers,
    )
    assert verified.status_code == 200
    detail = verified.json()
    assert detail["resource"]["last_verified_at"] is not None
    assert [r["action"] for r in detail["reviews"]] == [
        "verified",
        "requested",
        "reset",
        "disputed",
        "requested",
    ]
    assert detail["reviews"][0]["total_quantity"] == 16  # snapshot of what was verified

    # Occupancy changes keep the verified status; a capacity change resets it.
    current = api.get(f"/api/resources/{resource['id']}", headers=headers).json()
    occupancy = _update(api, hospital, current, total_quantity=16, occupied_quantity=10)
    assert occupancy.json()["verification_status"] == "verified"
    capacity = _update(api, hospital, occupancy.json(), total_quantity=18, occupied_quantity=10)
    assert capacity.json()["verification_status"] == "hospital_reported"


def test_resource_verification_requires_an_approved_hospital(api: TestClient, db: Session) -> None:
    pending = hospital_with_admin(
        db, api, email="pending@example.com", status=HospitalVerificationStatus.PENDING
    )
    resource = create_resource(api, pending.admin)
    response = api.post(
        f"/api/resources/{resource['id']}/request-verification",
        json={"version": 1},
        headers=pending.admin.headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "hospital_not_approved"


def test_resource_review_history_is_append_only(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    resource = create_resource(api, hospital.admin)
    api.post(
        f"/api/resources/{resource['id']}/request-verification",
        json={"version": 1},
        headers=hospital.admin.headers,
    )
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE resource_verification_reviews SET notes = 'x'"))
    db.rollback()


# ----- Public views -----


def test_public_resources_hide_internal_fields(
    api: TestClient, db: Session, hospital: HospitalAdminSession
) -> None:
    create_resource(api, hospital.admin)
    api.post(
        "/api/hospitals/me/resources",
        json={"resource_type": "blood_bank", "operational_status": "operational"},
        headers=hospital.admin.headers,
    )
    public = api.get(f"/api/hospitals/{hospital.hospital_id}/resources").json()
    by_type = {r["resource_type"]: r for r in public}
    icu = by_type["icu_bed"]
    assert (icu["total_quantity"], icu["available_quantity"]) == (20, 2)
    # Occupied is public since Stage 4; reserved and out-of-service stay internal.
    assert icu["occupied_quantity"] == 15
    for internal in (
        "reserved_quantity",
        "out_of_service_quantity",
        "version",
        "verification_feedback",
        "last_updated_by_name",
        "data_source",
    ):
        assert internal not in icu
    blood = by_type["blood_bank"]
    assert blood["available_quantity"] is None and blood["operational_status"] == "operational"


def test_public_search(api: TestClient, db: Session) -> None:
    a = hospital_with_admin(db, api, email="a@example.com", name="Alpha Hospital")
    b = hospital_with_admin(db, api, email="b@example.com", name="Beta Hospital")
    hidden = hospital_with_admin(
        db,
        api,
        email="c@example.com",
        name="Pending Hospital",
        status=HospitalVerificationStatus.PENDING,
    )
    create_resource(api, a.admin)  # 2 available
    create_resource(
        api, b.admin, occupied_quantity=10, reserved_quantity=0, out_of_service_quantity=0
    )  # 10 available
    create_resource(api, hidden.admin, occupied_quantity=0)

    results = api.get("/api/resources/public/search?resource_type=icu_bed").json()
    assert {item["hospital_name"] for item in results["items"]} == {
        "Alpha Hospital",
        "Beta Hospital",
    }
    plenty = api.get("/api/resources/public/search?resource_type=icu_bed&min_available=5").json()
    assert [item["hospital_name"] for item in plenty["items"]] == ["Beta Hospital"]
    verified = api.get("/api/resources/public/search?verified_only=true").json()
    assert verified["total"] == 0
    catalogue = api.get("/api/resources/catalogue").json()
    assert {"icu_bed", "emergency_department", "oxygen_cylinder"} <= {
        entry["resource_type"] for entry in catalogue
    }


def test_summary_counts(api: TestClient, hospital: HospitalAdminSession, db: Session) -> None:
    create_resource(api, hospital.admin)
    create_resource(
        api,
        hospital.admin,
        resource_type="general_bed",
        total_quantity=40,
        occupied_quantity=30,
        reserved_quantity=0,
        out_of_service_quantity=0,
    )
    summary = api.get("/api/hospitals/me/resources/summary", headers=hospital.admin.headers).json()
    categories = {c["category"]: c for c in summary["categories"]}
    assert categories["icu_beds"]["available_quantity"] == 2
    assert categories["general_beds"]["available_quantity"] == 10
    assert categories["ventilators"]["resource_count"] == 0
    assert summary["active_resource_count"] == 2
    assert len(summary["recent_changes"]) == 2
    assert summary["fresh_within_minutes"] == 30 and summary["stale_after_minutes"] == 120
    assert db.scalar(select(HealthcareResource.version)) == 1
