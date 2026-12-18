"""Integration tests for the matching API: real PostGIS distances, ownership,
privacy, snapshots, OSRM routing (stub server), rate limiting and query counts."""

import json
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import engine
from app.database.models import (
    AuditLog,
    Department,
    HealthcareResource,
    Hospital,
    HospitalMatchingRun,
    HospitalVerificationStatus,
    OperationalStatus,
    ResourceType,
    ResourceVerificationStatus,
    Specialist,
    SpecialistAvailability,
)
from app.modules.resources.catalogue import kind_of
from app.tests.helpers import (
    LoggedIn,
    create_emergency,
    create_hospital,
    patient_session,
)

pytestmark = pytest.mark.integration

# Patient request location in helpers.emergency_payload: (18.5204, 73.8567), Pune.
LAT, LON = 18.5204, 73.8567
KM_PER_DEG_LAT = 111.2


def add_resource(
    db: Session,
    hospital: Hospital,
    resource_type: ResourceType = ResourceType.ICU_BED,
    *,
    total: int = 10,
    occupied: int = 5,
    minutes_ago: float | None = 5,
    verification: ResourceVerificationStatus = ResourceVerificationStatus.HOSPITAL_REPORTED,
    status: OperationalStatus | None = None,
) -> HealthcareResource:
    kind = kind_of(resource_type)
    is_status = kind.tracking_mode.value == "status"
    resource = HealthcareResource(
        hospital_id=hospital.id,
        resource_type=resource_type,
        category=kind.category,
        tracking_mode=kind.tracking_mode,
        resource_name=kind.label,
        unit=kind.unit,
        total_quantity=0 if is_status else total,
        occupied_quantity=0 if is_status else occupied,
        operational_status=(status or OperationalStatus.OPERATIONAL) if is_status else None,
        verification_status=verification,
        last_updated_at=None
        if minutes_ago is None
        else datetime.now(UTC) - timedelta(minutes=minutes_ago),
        is_simulated=True,
    )
    db.add(resource)
    db.commit()
    return resource


def hospital_at(db: Session, name: str, km_north: float, **kwargs: object) -> Hospital:
    return create_hospital(
        db, name=name, latitude=LAT + km_north / KM_PER_DEG_LAT, longitude=LON, **kwargs
    )


def icu_oxygen(db: Session, hospital: Hospital, **kwargs: object) -> None:
    add_resource(db, hospital, ResourceType.ICU_BED, **kwargs)  # type: ignore[arg-type]
    add_resource(db, hospital, ResourceType.OXYGEN_BED, **kwargs)  # type: ignore[arg-type]


@pytest.fixture
def patient(api: TestClient) -> LoggedIn:
    return patient_session(api)


def recommend(api: TestClient, who: LoggedIn, request_id: str, **body: object):
    return api.post(
        "/api/matching/recommendations",
        json={"emergency_request_id": request_id, **body},
        headers=who.headers,
    )


def test_end_to_end_ranking_with_real_distances(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    near = hospital_at(db, "Synthetic Near", 2)
    mid = hospital_at(db, "Synthetic Mid", 12)
    far = hospital_at(db, "Synthetic Far", 80)  # outside the 50 km default radius
    no_icu = hospital_at(db, "Synthetic No ICU", 1)
    stale = hospital_at(db, "Synthetic Stale", 3)
    pending = hospital_at(db, "Synthetic Pending", 1, status=HospitalVerificationStatus.PENDING)
    for hospital in (near, mid, far, pending):
        icu_oxygen(db, hospital)
    add_resource(db, no_icu, ResourceType.OXYGEN_BED)
    icu_oxygen(db, stale, minutes_ago=600)

    request = create_emergency(api, patient)
    response = recommend(api, patient, request["id"])
    assert response.status_code == 200, response.text
    body = response.json()

    assert [r["hospital"]["name"] for r in body["results"]] == ["Synthetic Near", "Synthetic Mid"]
    assert [r["hospital"]["name"] for r in body["provisional_results"]] == ["Synthetic Stale"]
    assert [h["name"] for h in body["excluded_hospitals"]] == ["Synthetic No ICU"]
    assert body["excluded_hospitals"][0]["reason_codes"] == ["resource_no_record"]
    names = json.dumps(body)
    assert "Synthetic Far" not in names and "Synthetic Pending" not in names

    top = body["results"][0]
    assert top["rank"] == 1 and top["eligibility_status"] == "eligible"
    assert top["distance"] == {
        "distance_km": pytest.approx(2.0, abs=0.05),
        "source": "postgis",
        "straight_line": True,
    }
    assert top["eta"] is None and body["routing"]["available"] is False
    assert {d["key"] for d in top["score_breakdown"]} >= {"resource_availability", "distance"}
    assert all(r["state"] == "confirmed" for r in top["requirements"])
    assert body["selectable"] is True and body["algorithm_version"] == "1.1"
    assert body["config_version"].startswith("1.1+")
    run = db.get(HospitalMatchingRun, uuid.UUID(body["recommendation_id"]))
    assert run is not None and run.config_version == body["config_version"]
    logged = db.scalars(select(AuditLog).where(AuditLog.action == "matching.run_generated")).one()
    assert logged.details["config_version"] == body["config_version"]
    assert "latitude" not in str(logged.details) and "description" not in str(logged.details)
    assert body["criteria"]["radius_km"] == 50
    assert any("emergency services" in line for line in body["limitations"])
    assert body["provisional_results"][0]["eligibility_status"] == "provisional"


def test_patient_selects_a_recommended_hospital_through_existing_workflow(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    hospital = hospital_at(db, "Synthetic Choice", 2)
    icu_oxygen(db, hospital)
    request = create_emergency(api, patient)
    body = recommend(api, patient, request["id"]).json()
    chosen = body["results"][0]["hospital"]["id"]

    sent = api.post(
        f"/api/emergency-requests/{request['id']}/select-hospital",
        json={"hospital_id": chosen},
        headers=patient.headers,
    )
    assert sent.status_code == 200 and sent.json()["status"] == "pending_hospital_review"
    # The stored run now reports the live status: no longer selectable, never "accepted".
    again = api.get(
        f"/api/matching/recommendations/{body['recommendation_id']}", headers=patient.headers
    ).json()
    assert again["request_status"] == "pending_hospital_review" and again["selectable"] is False


def test_radius_hospital_type_and_no_results(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    icu_oxygen(db, hospital_at(db, "Synthetic 20km", 20))
    request = create_emergency(api, patient)
    narrow = recommend(api, patient, request["id"], max_radius_km=10).json()
    assert narrow["results"] == [] and narrow["candidates_considered"] == 0
    wide = recommend(api, patient, request["id"], max_radius_km=30).json()
    assert len(wide["results"]) == 1
    private_only = recommend(api, patient, request["id"], ownership_types=["private"]).json()
    assert private_only["results"] == []
    capped = recommend(api, patient, request["id"], max_radius_km=1000).json()
    assert capped["criteria"]["radius_km"] == get_settings().matching_max_radius_km


def test_department_specialist_and_resource_type_criteria(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    with_ct = hospital_at(db, "Synthetic CT", 3)
    no_ct = hospital_at(db, "Synthetic No CT", 2)
    for hospital in (with_ct, no_ct):
        icu_oxygen(db, hospital)
        department = Department(hospital_id=hospital.id, name="Cardiology")
        db.add(department)
        db.flush()
        db.add(
            Specialist(
                hospital_id=hospital.id,
                department_id=department.id,
                full_name="Dr Synthetic",
                specialization="Cardiologist",
                qualification="MD (synthetic)",
                experience_years=10,
                availability_status=SpecialistAvailability.ON_DUTY,
            )
        )
        db.commit()
    add_resource(db, with_ct, ResourceType.CT_SCANNER, total=1, occupied=0)
    request = create_emergency(api, patient)
    body = recommend(
        api,
        patient,
        request["id"],
        resource_types=["CT scan"],
        department="cardio",
        specialization="cardiologist",
    ).json()
    assert [r["hospital"]["name"] for r in body["results"]] == ["Synthetic CT"]
    match = body["results"][0]["department_match"]
    assert match["matched_department"] == "Cardiology" and match["specialists_on_duty"] == 1
    assert "Dr Synthetic" not in json.dumps(body)  # specialist names are not needed here
    assert body["excluded_hospitals"][0]["reason_codes"] == ["resource_no_record"]

    bad = recommend(api, patient, request["id"], resource_types=["teleporter"])
    assert bad.status_code == 422


def test_updated_availability_changes_the_next_run(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    a = hospital_at(db, "Synthetic A", 2)
    b = hospital_at(db, "Synthetic B", 4)
    icu_oxygen(db, a, total=10, occupied=9)  # 1 available
    icu_oxygen(db, b, total=10, occupied=0)  # 10 available
    request = create_emergency(api, patient)
    first = recommend(api, patient, request["id"]).json()
    first_order = [r["hospital"]["name"] for r in first["results"]]

    for resource in db.scalars(
        select(HealthcareResource).where(HealthcareResource.hospital_id == b.id)
    ):
        resource.occupied_quantity = 10  # B is now full
    db.commit()
    second = recommend(api, patient, request["id"]).json()
    assert [r["hospital"]["name"] for r in second["results"]] == ["Synthetic A"]
    assert "Synthetic B" in first_order
    assert second["recommendation_id"] != first["recommendation_id"]
    # The first snapshot is unchanged (stored, append-only).
    old = api.get(
        f"/api/matching/recommendations/{first['recommendation_id']}", headers=patient.headers
    ).json()
    assert [r["hospital"]["name"] for r in old["results"]] == first_order
    latest = api.get(f"/api/matching/requests/{request['id']}", headers=patient.headers).json()
    assert latest["recommendation_id"] == second["recommendation_id"]


def test_ownership_and_authentication(api: TestClient, db: Session, patient: LoggedIn) -> None:
    icu_oxygen(db, hospital_at(db, "Synthetic H", 2))
    request = create_emergency(api, patient)
    run = recommend(api, patient, request["id"]).json()

    other = patient_session(api, email="other.patient@example.com")
    assert recommend(api, other, request["id"]).status_code == 404
    assert recommend(api, other, str(uuid.uuid4())).status_code == 404
    for path in (
        f"/api/matching/recommendations/{run['recommendation_id']}",
        f"/api/matching/requests/{request['id']}",
    ):
        assert api.get(path, headers=other.headers).status_code == 404
        assert api.get(path).status_code == 401
    assert (
        api.post("/api/matching/recommendations", json={"emergency_request_id": request["id"]})
    ).status_code == 401
    unknown = api.get(f"/api/matching/requests/{uuid.uuid4()}", headers=patient.headers)
    assert unknown.status_code == 404


def test_other_roles_cannot_run_matching(api: TestClient, db: Session, patient: LoggedIn) -> None:
    from app.core.permissions import UserRole
    from app.tests.helpers import create_user, login

    request = create_emergency(api, patient)
    hospital = hospital_at(db, "Synthetic Admin Hospital", 1)
    create_user(db, role=UserRole.HOSPITAL_ADMIN, email="admin@h.example", hospital_id=hospital.id)
    create_user(db, role=UserRole.VERIFICATION_STAFF, email="staff@h.example")
    create_user(db, role=UserRole.AMBULANCE_OPERATOR, email="crew@h.example")
    for email in ("admin@h.example", "staff@h.example", "crew@h.example"):
        who = login(api, email)
        assert recommend(api, who, request["id"]).status_code == 403


def test_input_validation_and_closed_requests(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    request = create_emergency(api, patient)
    for body in (
        {"max_radius_km": -1},
        {"limit": 0},
        {"hospital_types": ["castle"]},
        {"patient_id": str(uuid.uuid4())},  # extra fields are rejected
        {"department": "x"},
    ):
        assert recommend(api, patient, request["id"], **body).status_code == 422, body
    api.post(
        f"/api/emergency-requests/{request['id']}/cancel", json={}, headers=patient.headers
    ).raise_for_status()
    closed = recommend(api, patient, request["id"])
    assert closed.status_code == 409 and closed.json()["error"]["code"] == "matching_not_available"


def test_response_and_stored_run_hold_no_private_patient_data(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    # Hospital coordinates are public; place it away from the patient's exact point.
    icu_oxygen(db, create_hospital(db, name="Synthetic Private", latitude=18.53, longitude=73.87))
    request = create_emergency(api, patient)
    body = recommend(api, patient, request["id"]).json()
    run = db.get(HospitalMatchingRun, uuid.UUID(body["recommendation_id"]))
    assert run is not None
    for blob in (json.dumps(body), json.dumps(run.result), json.dumps(run.criteria)):
        for secret in (
            "breathing difficulty",
            "Shortness",
            "98765",
            "Shaniwar",
            "18.5204",
            "73.8567",
            "verification_notes",
            "registration_number",
            "email",
        ):
            assert secret not in blob, secret


def test_matching_runs_are_append_only(api: TestClient, db: Session, patient: LoggedIn) -> None:
    request = create_emergency(api, patient)
    body = recommend(api, patient, request["id"]).json()
    with pytest.raises(DBAPIError):
        db.execute(
            text("UPDATE hospital_matching_runs SET eligible_count = 99 WHERE id = :id"),
            {"id": body["recommendation_id"]},
        )
    db.rollback()


def test_matching_is_rate_limited(
    api: TestClient, db: Session, patient: LoggedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(get_settings(), "matching_runs_per_10_minutes", 2)
    request = create_emergency(api, patient)
    codes = [recommend(api, patient, request["id"]).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ---------------------------------------------------------------------------
# OSRM routing (local stub server speaking the OSRM table API)
# ---------------------------------------------------------------------------


class _OsrmStub(BaseHTTPRequestHandler):
    calls: list[str] = []
    mode = "ok"

    def do_GET(self) -> None:  # noqa: N802
        type(self).calls.append(self.path)
        if self.mode == "slow":
            time.sleep(1.5)
        points = self.path.split("/table/v1/driving/")[1].split("?")[0].split(";")
        n = len(points)
        body = {
            "code": "Ok",
            "durations": [[0] + [600.0 * i for i in range(1, n)]],
            "distances": [[0] + [5000.0 * i for i in range(1, n)]],
        }
        if self.mode == "unroutable":
            body["durations"][0][1] = None
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


class _QuietServer(HTTPServer):
    def handle_error(self, request: object, client_address: object) -> None:
        pass  # the "slow" mode deliberately outlives the client's timeout


@pytest.fixture
def osrm(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_OsrmStub]]:
    server = _QuietServer(("127.0.0.1", 0), _OsrmStub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _OsrmStub.calls = []
    _OsrmStub.mode = "ok"
    monkeypatch.setattr(get_settings(), "osrm_base_url", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(get_settings(), "osrm_timeout_seconds", 0.5)
    yield _OsrmStub
    server.shutdown()


def test_osrm_eta_for_shortlist_with_cache(
    api: TestClient, db: Session, patient: LoggedIn, osrm: type[_OsrmStub]
) -> None:
    for i in range(7):
        icu_oxygen(db, hospital_at(db, f"Synthetic R{i}", 1 + i))
    request = create_emergency(api, patient)
    body = recommend(api, patient, request["id"]).json()
    etas = [r["eta"] for r in body["results"]]
    assert len(osrm.calls) == 1  # one table request for the whole shortlist
    assert sum(e is not None for e in etas) == get_settings().osrm_max_routes == 5
    assert etas[0] == {
        "duration_minutes": 10.0,
        "route_distance_km": 5.0,
        "source": "osrm",
        "traffic_aware": False,
    }
    assert body["routing"] == {
        "provider": "osrm",
        "available": True,
        "note": "Road-network estimate, no live traffic.",
    }
    first_scores = [r["overall_score"] for r in body["results"]]
    recommend(api, patient, request["id"])
    assert len(osrm.calls) == 1  # served from the short-lived cache
    assert "18.5204" not in osrm.calls[0]  # origin rounded to 3 decimals
    assert first_scores == [r["overall_score"] for r in body["results"]]


def test_routing_down_or_slow_never_breaks_matching(
    api: TestClient,
    db: Session,
    patient: LoggedIn,
    osrm: type[_OsrmStub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    icu_oxygen(db, hospital_at(db, "Synthetic Slow", 2))
    request = create_emergency(api, patient)
    osrm.mode = "slow"
    monkeypatch.setattr(get_settings(), "osrm_cache_seconds", 0)
    started = time.monotonic()
    slow = recommend(api, patient, request["id"]).json()
    assert time.monotonic() - started < 1.5
    assert slow["results"][0]["eta"] is None and slow["routing"]["available"] is False
    osrm.mode = "unroutable"
    unroutable = recommend(api, patient, request["id"]).json()
    assert unroutable["results"][0]["eta"] is None
    assert slow["results"][0]["overall_score"] == unroutable["results"][0]["overall_score"]
    monkeypatch.setattr(get_settings(), "osrm_base_url", "http://127.0.0.1:1")
    down = recommend(api, patient, request["id"])
    assert down.status_code == 200 and down.json()["results"][0]["eta"] is None


# ---------------------------------------------------------------------------
# Performance: query count independent of the number of hospitals
# ---------------------------------------------------------------------------


def _count_queries(callable_: object) -> tuple[int, object]:
    statements: list[str] = []

    def before(conn, cursor, statement, *args):  # type: ignore[no-untyped-def]
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before)
    try:
        result = callable_()  # type: ignore[operator]
    finally:
        event.remove(engine, "before_cursor_execute", before)
    return len(statements), result


def test_query_count_does_not_grow_with_hospitals(
    api: TestClient, db: Session, patient: LoggedIn
) -> None:
    request = create_emergency(api, patient)
    criteria = {"department": "Cardiology", "specialization": "Cardiologist"}

    def seed(count: int, offset: int) -> None:
        for i in range(count):
            hospital = hospital_at(db, f"Synthetic P{offset + i}", 0.5 + (offset + i) * 0.4)
            icu_oxygen(db, hospital, occupied=(offset + i) % 10)
            department = Department(hospital_id=hospital.id, name="Cardiology")
            db.add(department)
            db.flush()
            db.add(
                Specialist(
                    hospital_id=hospital.id,
                    department_id=department.id,
                    full_name="Dr Synthetic",
                    specialization="Cardiologist",
                    qualification="MD",
                    experience_years=5,
                    availability_status=SpecialistAvailability.ON_CALL,
                )
            )
        db.commit()

    seed(5, 0)
    small, response = _count_queries(lambda: recommend(api, patient, request["id"], **criteria))
    assert response.status_code == 200  # type: ignore[attr-defined]
    seed(75, 5)
    started = time.perf_counter()
    large, response = _count_queries(lambda: recommend(api, patient, request["id"], **criteria))
    elapsed_ms = (time.perf_counter() - started) * 1000
    body = response.json()  # type: ignore[attr-defined]
    assert body["candidates_considered"] == 80
    assert large == small, (small, large)
    print(  # recorded in docs/matching-engine.md (pytest -s)
        f"\nmatching perf: hospitals=80 resources=160 queries={large} "
        f"elapsed_ms={elapsed_ms:.0f} response_bytes={len(response.content)}"  # type: ignore[attr-defined]
    )
    total = db.scalar(select(func.count()).select_from(Hospital))
    assert total == 80
