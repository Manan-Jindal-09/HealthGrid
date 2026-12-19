"""Patient profile (GET/PATCH /api/patients/me) and public hospital discovery."""

import math
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.database.models import HospitalType, HospitalVerificationStatus, OwnershipType
from app.tests.helpers import (
    create_hospital,
    create_resource,
    create_user,
    hospital_with_admin,
    login,
    patient_session,
)

pytestmark = pytest.mark.integration

PUNE = (18.5204, 73.8567)
MUMBAI = (19.0760, 72.8777)
NAGPUR = (21.1458, 79.0882)


def _haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


# ----- Patient profile -----


def test_profile_starts_empty_with_completion_hint(api: TestClient) -> None:
    patient = patient_session(api)
    profile = api.get("/api/patients/me", headers=patient.headers).json()
    assert profile["full_name"] == "Sample Patient"
    assert profile["default_location"] is None and profile["medical_notes"] is None
    assert profile["completion"]["percent"] == 0
    assert "default_location" in profile["completion"]["missing"]
    assert "medical_notes" not in profile["completion"]["missing"]  # never required


def test_update_own_profile(api: TestClient) -> None:
    patient = patient_session(api)
    body = {
        "full_name": "Asha Verma",
        "phone": "+91 98765 43210",
        "date_of_birth": "1988-04-12",
        "sex": "female",
        "blood_group": "O+",
        "address_line": "12 Example Lane",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411001",
        "emergency_contact_name": "Ravi Verma",
        "emergency_contact_phone": "+91 98765 00000",
        "medical_notes": "Allergic to penicillin.",
        "default_location": {"latitude": PUNE[0], "longitude": PUNE[1]},
    }
    response = api.patch("/api/patients/me", json=body, headers=patient.headers)
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["completion"] == {"percent": 100, "missing": []}
    assert profile["default_location"]["latitude"] == pytest.approx(PUNE[0])
    assert profile["blood_group"] == "O+"
    # Name and phone live on the user account and changed in the same transaction.
    me = api.get("/api/auth/me", headers=patient.headers).json()
    assert (me["full_name"], me["phone"]) == ("Asha Verma", "+91 98765 43210")

    cleared = api.patch(
        "/api/patients/me",
        json={"default_location": None, "medical_notes": None},
        headers=patient.headers,
    )
    assert cleared.json()["default_location"] is None
    assert cleared.json()["medical_notes"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"date_of_birth": (date.today() + timedelta(days=1)).isoformat()},
        {"date_of_birth": "1850-01-01"},
        {"blood_group": "Z+"},
        {"phone": "not a phone"},
        {"postal_code": "@@"},
        {"medical_notes": "x" * 1001},
        {"default_location": {"latitude": 95, "longitude": 10}},
        {"full_name": None},
        {"user_id": "8f8e6b6a-1c1d-4f7e-9a3b-2c2d3e4f5a6b"},
        {"role": "hospital_admin"},
        {"email": "new@example.com"},
    ],
)
def test_invalid_profile_updates_are_rejected(api: TestClient, body: dict) -> None:
    patient = patient_session(api)
    assert api.patch("/api/patients/me", json=body, headers=patient.headers).status_code == 422


def test_patient_cannot_reach_another_patients_profile(api: TestClient) -> None:
    first = patient_session(api, "first@example.com")
    second = patient_session(api, "second@example.com")
    api.patch("/api/patients/me", json={"medical_notes": "Private note"}, headers=first.headers)
    # There is no id in the URL: every patient only ever sees their own profile.
    other = api.get("/api/patients/me", headers=second.headers).json()
    assert other["medical_notes"] is None
    assert other["user_id"] == str(second.user_id)


@pytest.mark.parametrize("role", [UserRole.AMBULANCE_OPERATOR, UserRole.VERIFICATION_STAFF])
def test_other_roles_have_no_patient_profile(api: TestClient, db: Session, role: UserRole) -> None:
    create_user(db, role=role, email="other@example.com")
    who = login(api, "other@example.com")
    assert api.get("/api/patients/me", headers=who.headers).status_code == 403
    assert (
        api.patch("/api/patients/me", json={"city": "Pune"}, headers=who.headers).status_code == 403
    )


# ----- Discovery -----


@pytest.fixture
def three_hospitals(api: TestClient, db: Session) -> dict[str, str]:
    pune = hospital_with_admin(db, api, email="pune@example.com", name="Pune General")
    create_hospital(
        db,
        name="Mumbai Heart Institute",
        city="Mumbai",
        latitude=MUMBAI[0],
        longitude=MUMBAI[1],
        emergency_services=True,
        hospital_type=HospitalType.SUPER_SPECIALTY,
        ownership_type=OwnershipType.PRIVATE,
    )
    create_hospital(
        db, name="Nagpur Pending", city="Nagpur", latitude=NAGPUR[0], longitude=NAGPUR[1],
        status=HospitalVerificationStatus.PENDING,
    )  # fmt: skip
    headers = pune.admin.headers
    department = api.post(
        "/api/hospitals/me/departments", json={"name": "Neurology"}, headers=headers
    ).json()
    api.post(
        "/api/hospitals/me/specialists",
        json={"department_id": department["id"], "full_name": "Dr. Arjun Rao",
              "specialization": "Stroke neurology", "qualification": "DM",
              "experience_years": 9, "availability_status": "on_duty"},
        headers=headers,
    )  # fmt: skip
    create_resource(api, pune.admin)  # ICU: 2 available
    return {"pune": str(pune.hospital_id)}


def test_discovery_shows_only_approved_hospitals_with_summaries(
    api: TestClient, three_hospitals: dict[str, str]
) -> None:
    page = api.get("/api/hospitals").json()
    names = [h["name"] for h in page["items"]]
    assert names == ["Mumbai Heart Institute", "Pune General"]  # pending one hidden
    pune = next(h for h in page["items"] if h["name"] == "Pune General")
    assert pune["departments"] == ["Neurology"]
    assert (pune["specialist_count"], pune["on_duty_specialist_count"]) == (1, 1)
    icu = next(c for c in pune["resource_summary"] if c["category"] == "icu_beds")
    assert (icu["available_quantity"], icu["total_quantity"], icu["freshness_status"]) == (
        2,
        20,
        "fresh",
    )
    assert pune["distance_km"] is None  # no location sent
    assert pune["last_resource_update_at"] is not None


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("q=heart", ["Mumbai Heart Institute"]),
        ("q=pune", ["Pune General"]),
        ("hospital_type=super_specialty_hospital", ["Mumbai Heart Institute"]),
        ("ownership_type=government", ["Pune General"]),
        ("emergency_services=true", ["Mumbai Heart Institute"]),
        ("department=neuro", ["Pune General"]),
        ("specialization=stroke", ["Pune General"]),
        ("resource_category=icu_beds", ["Pune General"]),
        ("resource_category=ventilators", []),
        ("verified_resources=true", []),
        ("city=nagpur", []),
    ],
)
def test_discovery_filters(
    api: TestClient, three_hospitals: dict[str, str], query: str, expected: list[str]
) -> None:
    page = api.get(f"/api/hospitals?{query}").json()
    assert [h["name"] for h in page["items"]] == expected


def test_distance_sorting_and_radius(api: TestClient, three_hospitals: dict[str, str]) -> None:
    # Standing in Mumbai: Mumbai first, Pune ~120 km away.
    page = api.get(f"/api/hospitals?lat={MUMBAI[0]}&lng={MUMBAI[1]}").json()
    assert [h["name"] for h in page["items"]] == ["Mumbai Heart Institute", "Pune General"]
    pune = page["items"][1]
    # Hospital helper location is (18.52, 73.85); geography distance is on the spheroid.
    assert pune["distance_km"] == pytest.approx(_haversine_km(MUMBAI, (18.52, 73.85)), rel=0.01)
    assert page["items"][0]["distance_km"] == pytest.approx(0, abs=0.01)

    near = api.get(f"/api/hospitals?lat={MUMBAI[0]}&lng={MUMBAI[1]}&radius_km=50").json()
    assert [h["name"] for h in near["items"]] == ["Mumbai Heart Institute"]
    nearby = api.get(f"/api/hospitals/nearby?lat={PUNE[0]}&lng={PUNE[1]}&radius_km=200").json()
    assert [h["name"] for h in nearby] == ["Pune General", "Mumbai Heart Institute"]
    detail = api.get(
        f"/api/hospitals/{three_hospitals['pune']}?lat={MUMBAI[0]}&lng={MUMBAI[1]}"
    ).json()
    assert detail["distance_km"] == pytest.approx(pune["distance_km"], abs=0.01)


@pytest.mark.parametrize(
    "query", ["lat=18.5", "lng=73.8", "lat=91&lng=10", "lat=10&lng=181", "radius_km=0&lat=1&lng=1"]
)
def test_invalid_location_queries(
    api: TestClient, three_hospitals: dict[str, str], query: str
) -> None:
    assert api.get(f"/api/hospitals?{query}").status_code == 422


def test_missing_location_is_fine_and_pagination_works(
    api: TestClient, three_hospitals: dict[str, str]
) -> None:
    page = api.get("/api/hospitals?page_size=1").json()
    assert (page["total"], page["pages"], len(page["items"])) == (2, 2, 1)
    second = api.get("/api/hospitals?page_size=1&page=2").json()
    assert second["items"][0]["name"] != page["items"][0]["name"]
    assert api.get("/api/hospitals?page_size=101").status_code == 422


def test_public_hospital_detail_never_includes_patient_data(
    api: TestClient, three_hospitals: dict[str, str]
) -> None:
    patient = patient_session(api)
    api.patch(
        "/api/patients/me",
        json={"medical_notes": "SECRET-NOTE", "phone": "+91 90000 11111"},
        headers=patient.headers,
    )
    text = "".join(
        api.get(path).text
        for path in (
            "/api/hospitals",
            f"/api/hospitals/{three_hospitals['pune']}",
            f"/api/hospitals/{three_hospitals['pune']}/resources",
            f"/api/hospitals/nearby?lat={PUNE[0]}&lng={PUNE[1]}",
        )
    )
    assert "SECRET-NOTE" not in text and "90000 11111" not in text


def test_search_text_wildcards_match_literally(api: TestClient, db: Session) -> None:
    """Part 11 (B-53): ``%`` and ``_`` typed into a search box are literal characters,
    not LIKE wildcards (``q=%`` used to list every hospital)."""
    create_hospital(db, name="Alpha Care (synthetic)", city="Pune")
    create_hospital(db, name="Beta_Clinic (synthetic)", city="Pune")

    def names(**params: str) -> list[str]:
        response = api.get("/api/hospitals", params=params)
        assert response.status_code == 200, response.text
        return sorted(item["name"] for item in response.json()["items"])

    assert names(q="%") == []
    # "_" is literal: "Beta_Clinic" contains "a_C", "Alpha Care" only matched the old wildcard.
    assert names(q="a_c") == ["Beta_Clinic (synthetic)"]
    assert names(q="Beta_C") == ["Beta_Clinic (synthetic)"]
    assert names(q="alpha") == ["Alpha Care (synthetic)"]
    assert names(city="P%") == []
    assert len(names(city="pune")) == 2  # exact city match stays case-insensitive
