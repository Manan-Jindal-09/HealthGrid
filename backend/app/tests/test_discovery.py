"""Part 10: automatic hospital discovery (OpenStreetMap / Overpass), deduplication,
caching, fallback, ranking and privacy.

The real Overpass API is never called: ``overpass`` starts a local HTTP stub and points
``OVERPASS_API_URL`` at it. All hospitals here are synthetic.
"""

import json
import logging
import threading
import time
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qs

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key
from app.database.models import (
    AuditLog,
    DiscoveredHospital,
    DiscoveryLinkStatus,
    HospitalVerificationStatus,
    ResourceType,
)
from app.modules.discovery import cache, overpass
from app.modules.discovery import service as discovery_service
from app.modules.discovery.deduplication import MatchDecision, decide
from app.modules.discovery.normalization import normalize_name, parse_overpass
from app.modules.matching import discovery_mode
from app.modules.matching.config import load_config
from app.tests.helpers import (
    LoggedIn,
    create_emergency,
    create_hospital,
    create_user,
    login,
    patient_session,
    register_hospital,
    set_hospital_status,
    staff_session,
)
from app.tests.test_matching_api import add_resource

# Search point (rounded like the frontend does). Tile centre: 28.625, 77.375.
LAT, LON = 28.631, 77.374
KM_LAT = 1 / 111.2  # degrees latitude per km


def node(osm_id: int, lat: float, lon: float, **tags: str) -> dict[str, Any]:
    return {
        "type": "node",
        "id": osm_id,
        "lat": lat,
        "lon": lon,
        "tags": {"amenity": "hospital", **tags},
    }


def way(osm_id: int, lat: float, lon: float, **tags: str) -> dict[str, Any]:
    return {
        "type": "way",
        "id": osm_id,
        "center": {"lat": lat, "lon": lon},
        "tags": {"healthcare": "hospital", **tags},
    }


class _OverpassStub(BaseHTTPRequestHandler):
    calls: ClassVar[list[str]] = []
    elements: ClassVar[list[dict[str, Any]]] = []
    mode: ClassVar[str] = "ok"

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        query = parse_qs(self.rfile.read(length).decode())["data"][0]
        type(self).calls.append(query)
        if self.mode == "slow":
            time.sleep(1.5)
        if self.mode == "error":
            self.send_response(503)
            self.end_headers()
            return
        data = (
            b"not json"
            if self.mode == "garbage"
            else json.dumps({"version": 0.6, "elements": self.elements}).encode()
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


class _QuietServer(HTTPServer):
    def handle_error(self, request: object, client_address: object) -> None:
        pass


@pytest.fixture
def overpass_stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_OverpassStub]]:
    server = _QuietServer(("127.0.0.1", 0), _OverpassStub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _OverpassStub.calls = []
    _OverpassStub.mode = "ok"
    _OverpassStub.elements = [
        node(101, LAT + 2 * KM_LAT, LON, name="Synthetic Lotus Hospital", emergency="yes"),
        way(202, LAT + 6 * KM_LAT, LON, name="Synthetic River Hospital"),
    ]
    settings = get_settings()
    monkeypatch.setattr(settings, "hospital_discovery_enabled", True)
    monkeypatch.setattr(settings, "overpass_api_url", f"http://127.0.0.1:{server.server_port}/api")
    monkeypatch.setattr(settings, "overpass_timeout_seconds", 0.5)
    monkeypatch.setattr(settings, "overpass_max_retries", 1)
    monkeypatch.setattr(overpass, "_sleep", lambda _seconds: None)
    yield _OverpassStub
    server.shutdown()


@pytest.fixture
def patient(api: TestClient) -> LoggedIn:
    return patient_session(api)


def search(api: TestClient, who: LoggedIn, **params: object):  # type: ignore[no-untyped-def]
    query = {"latitude": LAT, "longitude": LON, "radius_km": 25, **params}
    return api.get("/api/discovery/hospitals/nearby", params=query, headers=who.headers)


def ok(response) -> dict:  # type: ignore[no-untyped-def]
    assert response.status_code == 200, response.text
    return response.json()


def expire_area_cache() -> None:
    redis = get_redis()
    for key in redis.scan_iter(redis_key("discovery", "area", "*")):
        redis.delete(key)


# ---------------------------------------------------------------------------
# Parsing and normalisation (pure)
# ---------------------------------------------------------------------------


def test_parse_nodes_ways_and_relations() -> None:
    payload = {
        "elements": [
            node(
                1,
                28.6,
                77.3,
                name="A Hospital",
                phone="+91 11 1111;+91 11 2222",
                website="javascript:alert(1)",
                **{"addr:city": "Noida"},
            ),
            way(1, 28.61, 77.31, name="B Hospital", website="https://b.example"),
            {
                "type": "relation",
                "id": 1,
                "center": {"lat": 28.62, "lon": 77.32},
                "tags": {"amenity": "hospital", "name": "C"},
            },
        ]
    }
    parsed = {h.external_id: h for h in parse_overpass(payload)}
    # Same numeric id, three namespaces: three different records.
    assert set(parsed) == {"osm:node:1", "osm:way:1", "osm:relation:1"}
    a = parsed["osm:node:1"]
    assert (a.latitude, a.longitude, a.city) == (28.6, 77.3, "Noida")
    assert a.phone == "+91 11 1111"  # first of several values
    assert a.website is None  # never a non-http(s) link
    assert parsed["osm:way:1"].latitude == 28.61  # from the way's centre
    assert parsed["osm:way:1"].website == "https://b.example"
    assert parsed["osm:relation:1"].emergency is None  # unknown stays unknown


def test_missing_names_coordinates_and_non_hospitals() -> None:
    payload = {
        "elements": [
            node(1, 28.6, 77.3),  # no name: kept, name None
            {"type": "way", "id": 2, "tags": {"amenity": "hospital", "name": "No centre"}},
            node(3, 95.0, 77.3, name="Bad latitude"),
            {
                "type": "node",
                "id": 4,
                "lat": 28.6,
                "lon": 77.3,
                "tags": {"amenity": "clinic", "name": "A clinic"},
            },
            node(5, 28.6, 77.3, name="Closed", disused="yes"),
            {
                "type": "node",
                "id": 6,
                "lat": 28.6,
                "lon": 77.3,
                "tags": {"amenity": "pharmacy", "healthcare": "pharmacy"},
            },
            node(1, 28.6, 77.3, name="Duplicate id"),
        ]
    }
    parsed = parse_overpass(payload)
    assert [h.external_id for h in parsed] == ["osm:node:1"]
    assert parsed[0].name is None and parsed[0].normalized_name is None
    assert parsed[0].data_quality == 0
    with pytest.raises(ValueError):
        parse_overpass({"remark": "not overpass"})


def test_editor_identities_are_not_kept() -> None:
    element = node(7, 28.6, 77.3, name="X Hospital")
    element.update({"user": "some_mapper", "uid": 42, "timestamp": "2026-01-02T03:04:05Z"})
    parsed = parse_overpass({"elements": [element]})[0]
    assert "user" not in parsed.metadata and "uid" not in parsed.metadata
    assert parsed.source_updated_at is not None and parsed.source_updated_at.year == 2026


def test_query_is_built_from_validated_numbers() -> None:
    query = overpass.build_query(28.625, 77.375, 29_000, 20)
    assert 'nwr(around:29000,28.6250,77.3750)["amenity"="hospital"]' in query
    assert '["healthcare"="hospital"]' in query and query.endswith("out center tags meta;")
    with pytest.raises(ValueError):
        overpass.build_query(91, 0, 1000, 20)
    with pytest.raises(ValueError):
        overpass.build_query(0, 0, 0, 20)


def test_tile_query_covers_every_search_point_in_the_tile() -> None:
    tile = cache.tile_of(LAT, LON)
    centre = cache.tile_centre(tile)
    assert centre == (28.625, 77.375)
    radius_m = cache.query_radius_m(25, tile)
    # Farthest corner of the tile from its centre is within the extra margin.
    assert 25_000 + 3_500 < radius_m < 25_000 + 4_000


def test_name_normalisation_and_duplicate_decisions() -> None:
    assert normalize_name("The Sunrise Hospital Pvt. Ltd.") == "sunrise"
    assert normalize_name("Sunrise Medical Centre") == "sunrise medical centre"
    assert decide("Sunrise Hospital", "SUNRISE HOSPITAL", 80) is MatchDecision.LINK
    assert decide("Sunrise Hospital", "Sunrise Hospital", 300) is MatchDecision.POSSIBLE
    assert decide("Sunrise Hospital", "Sunrise Hospital", 2_000) is MatchDecision.DIFFERENT
    assert decide("Sunrise Hospital", "Sunrise Heart Institute", 100) is MatchDecision.POSSIBLE
    assert decide("Apollo City Hospital", "Max Super Speciality", 50) is MatchDecision.DIFFERENT
    assert decide(None, "Sunrise Hospital", 10) is MatchDecision.DIFFERENT


def test_discovery_mode_never_rewards_unknown_data() -> None:
    config = load_config()
    yes = discovery_mode.score(3.0, True, config)
    unknown = discovery_mode.score(3.0, None, config)
    no = discovery_mode.score(3.0, False, config)
    far = discovery_mode.score(30.0, True, config)
    assert yes.score > unknown.score == no.score
    assert yes.score > far.score
    assert any("not part of this score" in reason for reason in unknown.explanation)


# ---------------------------------------------------------------------------
# API: discovery without registration
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_patient_discovers_hospitals_that_never_registered(
    api: TestClient, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    body = ok(search(api, patient))
    assert body["provider"]["status"] == "fresh"
    assert "OpenStreetMap" in body["provider"]["attribution"]
    assert [i["name"] for i in body["items"]] == [
        "Synthetic Lotus Hospital",
        "Synthetic River Hospital",
    ]
    first = body["items"][0]
    assert first["kind"] == "discovered" and first["discovery_status"] == "discovered_unverified"
    assert first["resources_known"] is False and first["resource_summary"] == []
    assert first["can_receive_requests"] is False
    assert first["emergency"] == "yes" and body["items"][1]["emergency"] == "unknown"
    assert first["sources"][0]["external_id"] == "osm:node:101"
    assert first["sources"][0]["url"] == "https://www.openstreetmap.org/node/101"
    assert first["distance_km"] == pytest.approx(2.0, abs=0.05)
    assert body["counts"] == {"discovered_unverified": 2}
    # Only the tile centre went upstream, never the patient's point.
    assert len(overpass_stub.calls) == 1
    assert "28.6250,77.3750" in overpass_stub.calls[0]
    assert "28.631" not in overpass_stub.calls[0]


@pytest.mark.integration
def test_search_validation_and_access(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    assert search(api, patient, latitude=91).status_code == 422
    assert search(api, patient, longitude=-181).status_code == 422
    assert search(api, patient, radius_km=7).status_code == 422
    assert search(api, patient, radius_km=100).status_code == 422
    assert search(api, patient, sort="best").status_code == 422
    assert (
        api.get(
            "/api/discovery/hospitals/nearby", params={"latitude": LAT, "longitude": LON}
        ).status_code
        == 401
    )
    create_user(db, email="op@example.com", role=UserRole.AMBULANCE_OPERATOR)
    operator = login(api, "op@example.com")
    assert search(api, operator).status_code == 403
    assert overpass_stub.calls == []


@pytest.mark.integration
def test_radius_filter_and_name_search(
    api: TestClient, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    small = ok(search(api, patient, radius_km=5))
    assert [i["name"] for i in small["items"]] == ["Synthetic Lotus Hospital"]
    wide = ok(search(api, patient, radius_km=10))
    assert len(wide["items"]) == 2
    named = ok(search(api, patient, radius_km=10, q="river"))
    assert [i["name"] for i in named["items"]] == ["Synthetic River Hospital"]
    emergency = ok(search(api, patient, radius_km=10, emergency_only=True))
    assert [i["name"] for i in emergency["items"]] == ["Synthetic Lotus Hospital"]
    clinics = ok(search(api, patient, radius_km=10, facility_type="clinic"))
    assert clinics["items"] == []


# ---------------------------------------------------------------------------
# Caching and provider failures
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_cache_hit_reuse_and_expiry(
    api: TestClient, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    ok(search(api, patient, radius_km=25))
    again = ok(search(api, patient, radius_km=25))
    assert again["provider"]["status"] == "cached"
    smaller = ok(search(api, patient, radius_km=10, latitude=LAT + 0.004))  # same tile
    assert smaller["provider"]["status"] == "cached"
    assert len(overpass_stub.calls) == 1
    expire_area_cache()
    assert ok(search(api, patient))["provider"]["status"] == "fresh"
    assert len(overpass_stub.calls) == 2
    # Keys contain tile indexes, never the patient's coordinates.
    keys = [
        k.decode() if isinstance(k, bytes) else k
        for k in get_redis().scan_iter(redis_key("discovery", "*"))
    ]
    assert keys and not any("28.63" in key or "77.37" in key for key in keys)


@pytest.mark.integration
def test_provider_error_retries_then_serves_stale_data(
    api: TestClient, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    ok(search(api, patient))
    expire_area_cache()
    overpass_stub.mode = "error"
    body = ok(search(api, patient))
    assert len(overpass_stub.calls) == 3  # first success, then 1 try + 1 retry
    assert body["provider"]["status"] == "stale"
    assert body["provider"]["refreshed_at"] is not None
    assert "may be out of date" in body["provider"]["message"]
    assert len(body["items"]) == 2  # stored records still shown


@pytest.mark.integration
def test_timeout_without_stored_data_is_unavailable(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    overpass_stub.mode = "slow"
    create_hospital(db, name="Synthetic Partner", latitude=LAT + KM_LAT, longitude=LON)
    body = ok(search(api, patient))
    assert body["provider"]["status"] == "unavailable"
    assert body["provider"]["refreshed_at"] is None
    # HealthGrid partners still work without the provider.
    assert [i["discovery_status"] for i in body["items"]] == ["verified_partner"]


@pytest.mark.integration
def test_invalid_provider_response_is_not_a_success(
    api: TestClient, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    overpass_stub.mode = "garbage"
    body = ok(search(api, patient))
    assert body["provider"]["status"] == "unavailable"
    assert len(overpass_stub.calls) == 1  # a bad document is not retried


@pytest.mark.integration
def test_single_flight_and_upstream_budget(
    api: TestClient,
    patient: LoggedIn,
    overpass_stub: type[_OverpassStub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tile = cache.tile_of(LAT, LON)
    assert cache.acquire_lock(tile)  # another worker is refreshing this tile
    body = ok(search(api, patient))
    # Someone else is refreshing this area: stored data now, the client asks again later.
    assert body["provider"]["status"] == "refreshing"
    cache.release_lock(tile)
    monkeypatch.setattr(get_settings(), "overpass_max_requests_per_minute", 1)
    assert cache.take_upstream_budget()  # budget used up by someone else
    body = ok(search(api, patient))
    assert "busy" in body["provider"]["message"]
    assert overpass_stub.calls == []


@pytest.mark.integration
def test_background_refresh_never_blocks_the_request(
    api: TestClient,
    patient: LoggedIn,
    overpass_stub: type[_OverpassStub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "hospital_discovery_background_refresh", True)
    monkeypatch.setattr(get_settings(), "overpass_timeout_seconds", 3.0)
    overpass_stub.mode = "slow"  # 1.5 s upstream
    started = time.monotonic()
    first = ok(search(api, patient))
    assert time.monotonic() - started < 1.2  # answered without waiting for the provider
    assert first["provider"]["status"] == "refreshing"
    assert "updates by itself" in first["provider"]["message"]
    assert first["items"] == []
    again = ok(search(api, patient))  # second search while the refresh runs: no second call
    assert again["provider"]["status"] == "refreshing"
    discovery_service.wait_for_refreshes(10)
    assert len(overpass_stub.calls) == 1
    done = ok(search(api, patient))
    assert done["provider"]["status"] == "cached"
    assert len(done["items"]) == 2


@pytest.mark.integration
def test_discovery_disabled_still_lists_partners(
    api: TestClient,
    db: Session,
    patient: LoggedIn,
    overpass_stub: type[_OverpassStub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "hospital_discovery_enabled", False)
    create_hospital(db, name="Synthetic Partner", latitude=LAT + KM_LAT, longitude=LON)
    body = ok(search(api, patient))
    assert body["provider"]["status"] == "disabled"
    assert [i["kind"] for i in body["items"]] == ["partner"]
    assert overpass_stub.calls == []


@pytest.mark.integration
def test_records_no_longer_in_the_source_are_hidden(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    ok(search(api, patient))
    overpass_stub.elements = overpass_stub.elements[:1]
    expire_area_cache()
    body = ok(search(api, patient))
    assert [i["name"] for i in body["items"]] == ["Synthetic Lotus Hospital"]
    removed = db.scalar(
        select(DiscoveredHospital).where(DiscoveredHospital.external_id == "osm:way:202")
    )
    assert removed is not None and removed.removed_from_source_at is not None


# ---------------------------------------------------------------------------
# Deduplication and linking
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_approved_partner_is_listed_once_with_both_sources(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    partner = create_hospital(
        db,
        name="Synthetic Lotus Hospital",
        latitude=LAT + 2 * KM_LAT + 0.0005,
        longitude=LON,
        emergency_services=True,
    )
    add_resource(db, partner, ResourceType.ICU_BED)
    body = ok(search(api, patient))
    lotus = [i for i in body["items"] if i["name"] == "Synthetic Lotus Hospital"]
    assert len(lotus) == 1
    item = lotus[0]
    assert item["kind"] == "partner" and item["discovery_status"] == "verified_partner"
    assert item["partner_hospital_id"] == str(partner.id)
    assert [s["source"] for s in item["sources"]] == ["healthgrid", "openstreetmap"]
    assert item["resources_known"] is True and item["resource_summary"]
    assert item["can_receive_requests"] is True
    record = db.scalar(
        select(DiscoveredHospital).where(DiscoveredHospital.external_id == "osm:node:101")
    )
    assert record is not None and record.link_status is DiscoveryLinkStatus.LINKED
    assert record.link_method == "automatic"
    assert (
        db.scalar(select(AuditLog).where(AuditLog.action == "discovery.hospital_linked"))
        is not None
    )


@pytest.mark.integration
def test_result_limit_never_drops_partners(
    api: TestClient,
    db: Session,
    patient: LoggedIn,
    overpass_stub: type[_OverpassStub],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "hospital_discovery_max_results", 10)
    overpass_stub.elements = [
        node(1000 + n, LAT + (0.2 + n * 0.1) * KM_LAT, LON, name=f"Synthetic Near {n}")
        for n in range(15)
    ]
    create_hospital(db, name="Synthetic Far Partner", latitude=LAT + 9 * KM_LAT, longitude=LON)
    body = ok(search(api, patient))
    assert body["total"] == 16 and len(body["items"]) == 10
    assert body["items"][-1]["name"] == "Synthetic Far Partner"  # kept, still in distance order
    assert [i["kind"] for i in body["items"]].count("discovered") == 9


@pytest.mark.integration
def test_same_brand_far_away_stays_separate(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    create_hospital(db, name="Synthetic Lotus Hospital", latitude=LAT + 8 * KM_LAT, longitude=LON)
    body = ok(search(api, patient))
    statuses = sorted((i["name"], i["discovery_status"]) for i in body["items"])
    assert ("Synthetic Lotus Hospital", "discovered_unverified") in statuses
    assert ("Synthetic Lotus Hospital", "verified_partner") in statuses  # the other branch


@pytest.mark.integration
def test_possible_duplicate_is_reviewed_by_staff(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    partner = create_hospital(
        db, name="Synthetic River Heart Hospital", latitude=LAT + 6 * KM_LAT + 0.002, longitude=LON
    )
    body = ok(search(api, patient))
    river = next(i for i in body["items"] if i["name"] == "Synthetic River Hospital")
    assert river["possible_duplicate_of"] == "Synthetic River Heart Hospital"
    assert len(body["items"]) == 3  # uncertain: both listed

    staff = staff_session(db, api)
    reviews = api.get("/api/discovery/link-reviews", headers=staff.headers).json()
    assert [r["candidate_hospital_id"] for r in reviews] == [str(partner.id)]
    assert api.get("/api/discovery/link-reviews", headers=patient.headers).status_code == 403
    decided = api.post(
        f"/api/discovery/link-reviews/{reviews[0]['id']}",
        json={"decision": "link"},
        headers=staff.headers,
    )
    assert decided.status_code == 204, decided.text
    again = api.post(
        f"/api/discovery/link-reviews/{reviews[0]['id']}",
        json={"decision": "link"},
        headers=staff.headers,
    )
    assert again.status_code == 409
    after = ok(search(api, patient))
    assert len(after["items"]) == 2
    assert (
        next(i for i in after["items"] if i["kind"] == "partner")["name"]
        == "Synthetic River Heart Hospital"
    )
    assert (
        db.scalar(select(AuditLog).where(AuditLog.action == "discovery.link_confirmed")) is not None
    )


@pytest.mark.integration
def test_pending_candidate_names_are_never_shown(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    create_hospital(
        db,
        name="Synthetic River Heart Hospital",
        latitude=LAT + 6 * KM_LAT + 0.002,
        longitude=LON,
        status=HospitalVerificationStatus.PENDING,
    )
    river = next(
        i for i in ok(search(api, patient))["items"] if i["name"] == "Synthetic River Hospital"
    )
    assert river["possible_duplicate_of"] is None


@pytest.mark.integration
def test_registration_links_existing_record_and_approval_merges_it(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    ok(search(api, patient))  # the external record exists first
    registered = register_hospital(
        api, name="Synthetic Lotus Hospital", latitude=LAT + 2 * KM_LAT + 0.0003, longitude=LON
    )
    hospital_id = registered["hospital"]["id"]
    pending = ok(search(api, patient))
    lotus = next(i for i in pending["items"] if i["name"] == "Synthetic Lotus Hospital")
    assert lotus["discovery_status"] == "registered_pending_verification"
    assert lotus["can_receive_requests"] is False
    set_hospital_status(db, uuid.UUID(hospital_id), HospitalVerificationStatus.APPROVED)
    approved = ok(search(api, patient))
    lotus_items = [i for i in approved["items"] if i["name"] == "Synthetic Lotus Hospital"]
    assert [i["discovery_status"] for i in lotus_items] == ["verified_partner"]


@pytest.mark.integration
def test_disputed_records_are_labelled(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    item = ok(search(api, patient))["items"][0]
    staff = staff_session(db, api)
    flagged = api.post(
        f"/api/discovery/hospitals/{item['id']}/dispute",
        json={"disputed": True},
        headers=staff.headers,
    )
    assert flagged.status_code == 204
    assert (
        api.post(
            f"/api/discovery/hospitals/{item['id']}/dispute",
            json={"disputed": True},
            headers=patient.headers,
        ).status_code
        == 403
    )
    assert ok(search(api, patient))["items"][0]["discovery_status"] == "disputed"


# ---------------------------------------------------------------------------
# Detail page, ranking and matching
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_discovered_detail_shows_public_data_only(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    item = ok(search(api, patient))["items"][1]
    detail = api.get(
        f"/api/discovery/hospitals/{item['id']}",
        params={"latitude": LAT, "longitude": LON},
        headers=patient.headers,
    )
    body = ok(detail)
    assert body["name"] == "Synthetic River Hospital"
    assert body["address"] is None and body["phone"] is None  # unknown, not invented
    assert body["resources_known"] is False and body["can_receive_requests"] is False
    assert body["external_tags"]["healthcare"] == "hospital"
    assert body["distance_km"] == pytest.approx(6.0, abs=0.05)
    assert "OpenStreetMap" in body["attribution"]
    missing = api.get(
        "/api/discovery/hospitals/00000000-0000-0000-0000-000000000000", headers=patient.headers
    )
    assert missing.status_code == 404


@pytest.mark.integration
def test_suitability_sort_uses_distance_and_listed_emergency_only(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    overpass_stub.elements = [
        node(1, LAT + 6 * KM_LAT, LON, name="Synthetic Unknown ER"),
        node(2, LAT + 6.2 * KM_LAT, LON, name="Synthetic Listed ER", emergency="yes"),
    ]
    by_distance = ok(search(api, patient))
    assert [i["name"] for i in by_distance["items"]] == [
        "Synthetic Unknown ER",
        "Synthetic Listed ER",
    ]
    by_suitability = ok(search(api, patient, sort="suitability"))
    assert [i["name"] for i in by_suitability["items"]] == [
        "Synthetic Listed ER",
        "Synthetic Unknown ER",
    ]
    first = by_suitability["items"][0]["suitability"]
    assert first["mode_version"] == "discovery-1"
    assert any("not part of this score" in reason for reason in first["explanation"])


@pytest.mark.integration
def test_matching_lists_unregistered_hospitals_separately(
    api: TestClient, db: Session, patient: LoggedIn, overpass_stub: type[_OverpassStub]
) -> None:
    request_lat, request_lon = 18.5204, 73.8567  # helpers.emergency_payload
    overpass_stub.elements = [
        node(
            301,
            request_lat + 1 * KM_LAT,
            request_lon,
            name="Synthetic Unregistered",
            phone="+91 20 9999 0000",
        ),
    ]
    partner = create_hospital(
        db, name="Synthetic Partner", latitude=request_lat + 3 * KM_LAT, longitude=request_lon
    )
    add_resource(db, partner, ResourceType.ICU_BED)
    add_resource(db, partner, ResourceType.OXYGEN_BED)
    request = create_emergency(api, patient)
    response = api.post(
        "/api/matching/recommendations",
        json={"emergency_request_id": request["id"]},
        headers=patient.headers,
    )
    body = ok(response)
    assert [r["hospital"]["name"] for r in body["results"]] == ["Synthetic Partner"]
    nearby = body["nearby_not_on_healthgrid"]
    assert [n["name"] for n in nearby] == ["Synthetic Unregistered"]
    assert nearby[0]["discovery_status"] == "discovered_unverified"
    assert body["discovery"]["status"] == "fresh"
    assert any("not on HealthGrid" in note for note in body["limitations"])
    # The stored run carries no contact details of the unregistered hospital.
    stored = api.get(
        f"/api/matching/recommendations/{body['recommendation_id']}", headers=patient.headers
    ).json()
    assert "+91 20 9999 0000" not in json.dumps(stored)
    assert stored["nearby_not_on_healthgrid"][0]["external_id"] == "osm:node:301"


@pytest.mark.integration
def test_patient_location_never_logged(
    api: TestClient,
    patient: LoggedIn,
    overpass_stub: type[_OverpassStub],
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        ok(search(api, patient))
        ok(search(api, patient, latitude=LAT + 0.001))
    # Server-side loggers only (the test client logs its own request URLs).
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("healthgrid"))
    assert "Overpass refresh ok" in text
    assert "28.631" not in text and "77.374" not in text and "28.632" not in text
