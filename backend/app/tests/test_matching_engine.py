"""Unit tests for the pure matching engine (no database): requirement mapping,
eligibility filters, scoring, normalisation, ranking and explanations."""

import math
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.exceptions import ValidationFailedError
from app.database.models import (
    EmergencyRequestType,
    HospitalType,
    OperationalStatus,
    OwnershipType,
    ResourceType,
    ResourceVerificationStatus,
    SpecialistAvailability,
    TrackingMode,
)
from app.modules.matching import engine, scoring
from app.modules.matching.config import MatchingConfig
from app.modules.matching.requirements import extract_requirements, normalize_resource_type
from app.modules.matching.types import (
    Criteria,
    Eligibility,
    HospitalFacts,
    RequirementState,
    ResourceFacts,
    SpecialistFacts,
)
from app.modules.resources.catalogue import kind_of

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
V = ResourceVerificationStatus

CONFIG = MatchingConfig(
    weights={
        "resource_availability": 35,
        "distance": 25,
        "freshness": 15,
        "verification": 10,
        "department_suitability": 10,
        "emergency_capability": 5,
    },
    preferred_distance_km=5,
    distance_decay_km=15,
    default_radius_km=50,
    max_radius_km=200,
    default_results=10,
    max_results=25,
    candidate_limit=200,
    quantity_target=5,
    stale_policy="provisional",
)


def res(
    resource_type: ResourceType = ResourceType.ICU_BED,
    *,
    available: int = 3,
    minutes_ago: float | None = 5,
    verification: ResourceVerificationStatus = V.HOSPITAL_REPORTED,
    status: OperationalStatus | None = None,
) -> ResourceFacts:
    kind = kind_of(resource_type)
    is_status = kind.tracking_mode is TrackingMode.STATUS
    return ResourceFacts(
        id=uuid.uuid4(),
        resource_type=resource_type,
        category=kind.category,
        tracking_mode=kind.tracking_mode,
        name=kind.label,
        unit=kind.unit,
        total_quantity=0 if is_status else max(available, 10),
        available_quantity=0 if is_status else available,
        operational_status=(status or OperationalStatus.OPERATIONAL) if is_status else None,
        verification_status=verification,
        last_updated_at=None if minutes_ago is None else NOW - timedelta(minutes=minutes_ago),
        version=1,
    )


def hosp(
    name: str = "Synthetic General",
    *,
    distance: float | None = 3.0,
    resources: tuple[ResourceFacts, ...] = (),
    emergency: bool = True,
    departments: tuple[str, ...] = (),
    specialists: tuple[SpecialistFacts, ...] = (),
    hospital_id: uuid.UUID | None = None,
) -> HospitalFacts:
    return HospitalFacts(
        id=hospital_id or uuid.uuid4(),
        name=name,
        hospital_type=HospitalType.GENERAL,
        ownership_type=OwnershipType.GOVERNMENT,
        city="Pune",
        address_line="1 Synthetic Road",
        latitude=18.52,
        longitude=73.85,
        emergency_services_available=emergency,
        distance_km=distance,
        resources=resources,
        departments=departments,
        specialists=specialists,
    )


def criteria(
    request_type: EmergencyRequestType = EmergencyRequestType.ICU_REQUIREMENT,
    categories: list[str] | None = None,
    types: list[ResourceType] | None = None,
    **kwargs: object,
) -> Criteria:
    requirements, _ = extract_requirements(request_type, categories or [], types or [])
    return Criteria(requirements=tuple(requirements), **kwargs)  # type: ignore[arg-type]


def run(c: Criteria, *hospitals: HospitalFacts) -> engine.MatchOutcome:
    return engine.match(c, list(hospitals), CONFIG, NOW)


# ---------------------------------------------------------------------------
# Requirement mapping
# ---------------------------------------------------------------------------


def test_request_type_and_selected_categories_become_requirements() -> None:
    requirements, notes = extract_requirements(
        EmergencyRequestType.ICU_REQUIREMENT, ["oxygen_support", "icu_beds", "other"], []
    )
    assert [r.key for r in requirements] == ["category:icu_beds", "category:oxygen_support"]
    assert requirements[0].source == "request_type"
    assert requirements[1].source == "patient_selected"
    assert ResourceType.OXYGEN_CYLINDER in requirements[1].resource_types
    assert notes and "Other equipment" in notes[0]


def test_icu_category_does_not_accept_neonatal_icu_and_emergency_means_ed() -> None:
    requirements, _ = extract_requirements(EmergencyRequestType.GENERAL_EMERGENCY, ["icu_beds"], [])
    by_key = {r.key: r for r in requirements}
    assert by_key["category:icu_beds"].resource_types == {ResourceType.ICU_BED}
    assert by_key["category:emergency_facilities"].resource_types == {
        ResourceType.EMERGENCY_DEPARTMENT
    }


@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("CT scan", ResourceType.CT_SCANNER),
        ("computed tomography", ResourceType.CT_SCANNER),
        ("ct_scanner", ResourceType.CT_SCANNER),
        ("Intensive-Care bed", ResourceType.ICU_BED),
        ("mechanical ventilator", ResourceType.VENTILATOR),
        ("X-Ray", ResourceType.X_RAY),
    ],
)
def test_aliases_normalise(alias: str, expected: ResourceType) -> None:
    assert normalize_resource_type(alias) is expected


@pytest.mark.parametrize("value", ["teleporter", "ambulance_service", "other_equipment"])
def test_unknown_or_unmatchable_types_are_rejected(value: str) -> None:
    with pytest.raises(ValidationFailedError):
        normalize_resource_type(value)


def test_specific_type_replaces_its_broader_category() -> None:
    requirements, _ = extract_requirements(
        EmergencyRequestType.DIAGNOSTIC_ASSISTANCE, [], [ResourceType.CT_SCANNER]
    )
    assert [r.key for r in requirements] == ["type:ct_scanner"]


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------


def test_required_resource_available_is_eligible() -> None:
    outcome = run(criteria(), hosp(resources=(res(),)))
    assert len(outcome.eligible) == 1
    assert outcome.eligible[0].requirements[0].state is RequirementState.CONFIRMED


def test_missing_and_unavailable_resources_exclude() -> None:
    missing = hosp("No ICU", resources=(res(ResourceType.GENERAL_BED),))
    full = hosp("Full ICU", resources=(res(available=0),))
    outcome = run(criteria(), missing, full)
    assert not outcome.eligible and not outcome.provisional
    codes = {e.hospital.name: [x.code for x in e.exclusions] for e in outcome.excluded}
    assert codes == {
        "No ICU": ["resource_no_record"],
        "Full ICU": ["resource_none_available"],
    }


@pytest.mark.parametrize(
    ("resource", "code"),
    [
        (res(minutes_ago=300), "stale"),
        (res(minutes_ago=None), "unknown_freshness"),
        (res(verification=V.DISPUTED), "disputed"),
    ],
)
def test_weak_data_is_provisional_never_confirmed(resource: ResourceFacts, code: str) -> None:
    outcome = run(criteria(), hosp(resources=(resource,)))
    assert not outcome.eligible
    assert len(outcome.provisional) == 1
    item = outcome.provisional[0].requirements[0]
    assert item.state is RequirementState.PROVISIONAL and item.reason_code == code
    assert outcome.provisional[0].warnings  # always explained


def test_exclude_policy_drops_stale_data() -> None:
    config = MatchingConfig(**{**CONFIG.__dict__, "stale_policy": "exclude"})
    outcome = engine.match(criteria(), [hosp(resources=(res(minutes_ago=300),))], config, NOW)
    assert not outcome.provisional and len(outcome.excluded) == 1
    assert outcome.excluded[0].exclusions[0].code == "resource_stale_excluded"


def test_aging_data_is_still_confirmed_but_warned() -> None:
    outcome = run(criteria(), hosp(resources=(res(minutes_ago=90),)))
    evaluation = outcome.eligible[0]
    assert any("aging" in w for w in evaluation.warnings)


def test_department_and_specialist_requirements() -> None:
    cardio = (SpecialistFacts("Cardiologist", "Cardiology", SpecialistAvailability.OFF_DUTY),)
    c = criteria(department="cardio", specialization="cardiologist")
    no_dept = hosp("No dept", resources=(res(),))
    off_duty = hosp("Off duty", resources=(res(),), departments=("Cardiology",), specialists=cardio)
    on_call = hosp(
        "On call",
        resources=(res(),),
        departments=("Cardiology",),
        specialists=(
            SpecialistFacts("Cardiologist", "Cardiology", SpecialistAvailability.ON_CALL),
        ),
    )
    outcome = run(c, no_dept, off_duty, on_call)
    assert [e.hospital.name for e in outcome.eligible] == ["On call"]
    excluded = {e.hospital.name: {x.code for x in e.exclusions} for e in outcome.excluded}
    assert excluded["No dept"] == {"department_missing", "specialist_unavailable"}
    assert excluded["Off duty"] == {"specialist_unavailable"}
    assert any("none is on duty" in x.message for e in outcome.excluded for x in e.exclusions)


def test_emergency_requests_need_listed_emergency_services_and_an_ed() -> None:
    ed = res(ResourceType.EMERGENCY_DEPARTMENT)
    c = criteria(EmergencyRequestType.GENERAL_EMERGENCY)
    not_listed = hosp("Not listed", resources=(ed,), emergency=False)
    no_ed = hosp("No ED", resources=(res(),), emergency=True)
    ok = hosp("Has ED", resources=(ed,), emergency=True)
    outcome = run(c, not_listed, no_ed, ok)
    assert [e.hospital.name for e in outcome.eligible] == ["Has ED"]
    codes = {e.hospital.name: {x.code for x in e.exclusions} for e in outcome.excluded}
    assert codes["Not listed"] == {"no_emergency_services"}
    assert codes["No ED"] == {"resource_no_record"}


def test_unavailable_facility_status_excludes() -> None:
    ed = res(ResourceType.EMERGENCY_DEPARTMENT, status=OperationalStatus.UNAVAILABLE)
    outcome = run(criteria(EmergencyRequestType.GENERAL_EMERGENCY), hosp(resources=(ed,)))
    assert outcome.excluded and outcome.excluded[0].exclusions[0].code == "resource_none_available"


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def test_weighted_score_matches_the_formula() -> None:
    # ICU 3 available (fresh, hospital-reported) at 10 km; no department, no emergency.
    evaluation = run(criteria(), hosp(distance=10, resources=(res(available=3),))).eligible[0]
    availability = 60 + 40 * 3 / 5  # 84
    distance = 100 * math.exp(-(10 - 5) / 15)  # 71.65
    freshness, verification = 100, 60
    expected = (35 * availability + 25 * distance + 15 * freshness + 10 * verification) / 85
    assert evaluation.scores["department_suitability"] is None
    assert evaluation.scores["emergency_capability"] is None
    assert evaluation.overall_score == round(expected, 1)


def test_more_units_beyond_the_target_do_not_score_higher() -> None:
    five = run(criteria(), hosp(resources=(res(available=5),))).eligible[0]
    fifty = run(criteria(), hosp(resources=(res(available=50),))).eligible[0]
    assert five.scores["resource_availability"] == fifty.scores["resource_availability"] == 100


@pytest.mark.parametrize(
    ("km", "expected"), [(0, 100.0), (5, 100.0), (20, 36.8), (50, 5.0), (None, None)]
)
def test_distance_score_decay(km: float | None, expected: float | None) -> None:
    value = scoring.distance_score(km, CONFIG)
    assert (value is None) if expected is None else round(value, 1) == expected  # type: ignore[arg-type]


def test_freshness_and_verification_are_scored_independently() -> None:
    verified_aging = run(
        criteria(), hosp(resources=(res(minutes_ago=90, verification=V.VERIFIED),))
    ).eligible[0]
    reported_fresh = run(criteria(), hosp(resources=(res(minutes_ago=1),))).eligible[0]
    assert verified_aging.scores["freshness"] == 70 and verified_aging.scores["verification"] == 100
    assert reported_fresh.scores["freshness"] == 100 and reported_fresh.scores["verification"] == 60


def test_missing_location_renormalises_and_warns() -> None:
    evaluation = run(criteria(), hosp(distance=None, resources=(res(available=5),))).eligible[0]
    weights = scoring.effective_weights(evaluation.scores, CONFIG)
    assert evaluation.scores["distance"] is None and weights["distance"] == 0
    assert math.isclose(sum(weights.values()), 1.0)
    # 35*100 + 15*100 + 10*60 over 60
    assert evaluation.overall_score == round((3500 + 1500 + 600) / 60, 1)
    assert any("Distance could not be calculated" in w for w in evaluation.warnings)


def test_department_dimension_counts_only_when_requested() -> None:
    plain = run(criteria(), hosp(resources=(res(),))).eligible[0]
    assert plain.scores["department_suitability"] is None
    with_dept = run(
        criteria(department="Emergency"),
        hosp(resources=(res(),), departments=("Emergency Medicine",)),
    ).eligible[0]
    assert with_dept.scores["department_suitability"] == 100


def test_mandatory_filter_beats_a_perfect_score() -> None:
    perfect_but_missing = hosp(
        "Perfect", distance=0.1, resources=(res(ResourceType.GENERAL_BED, available=50),)
    )
    far_but_matching = hosp("Far", distance=45, resources=(res(available=1),))
    outcome = run(criteria(), perfect_but_missing, far_but_matching)
    assert [e.hospital.name for e in outcome.eligible] == ["Far"]


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------


def test_ranking_and_stable_tie_breaks() -> None:
    near = hosp("Bravo", distance=2, resources=(res(available=5),))
    far = hosp("Alpha", distance=30, resources=(res(available=5),))
    twin_a = hosp("Twin", distance=2, resources=(res(available=5),), hospital_id=uuid.UUID(int=1))
    twin_b = hosp("Twin", distance=2, resources=(res(available=5),), hospital_id=uuid.UUID(int=2))
    outcome = run(criteria(), far, twin_b, near, twin_a)
    names = [(e.hospital.name, e.rank) for e in outcome.eligible]
    assert names == [("Bravo", 1), ("Twin", 2), ("Twin", 3), ("Alpha", 4)]
    assert outcome.eligible[1].hospital.id == uuid.UUID(int=1)


def test_results_are_deterministic() -> None:
    hospitals = [
        hosp(f"H{i}", distance=i * 1.5, resources=(res(available=i % 6 + 1, minutes_ago=i * 7),))
        for i in range(12)
    ]
    first = run(criteria(), *hospitals)
    second = run(criteria(), *reversed(hospitals))
    assert [e.hospital.id for e in first.eligible] == [e.hospital.id for e in second.eligible]
    assert [e.overall_score for e in first.eligible] == [e.overall_score for e in second.eligible]


# ---------------------------------------------------------------------------
# Explanations
# ---------------------------------------------------------------------------


def test_explanations_reflect_the_data_only() -> None:
    reported = run(criteria(), hosp(resources=(res(available=1),))).eligible[0]
    assert any("ICU beds: 1 bed reported available" in r for r in reported.reasons)
    assert any("hospital-reported, not independently verified" in w for w in reported.warnings)
    assert any("Only 1 bed reported available for ICU beds" in w for w in reported.warnings)
    assert not any("verified by HealthGrid" in r for r in reported.reasons)

    verified = run(
        criteria(), hosp(resources=(res(available=4, verification=V.VERIFIED),))
    ).eligible[0]
    assert any("verified by HealthGrid staff" in r for r in verified.reasons)
    assert not any("not independently verified" in w for w in verified.warnings)


def test_unknown_availability_warning() -> None:
    evaluation = run(criteria(), hosp(resources=(res(minutes_ago=None),))).provisional[0]
    assert any("availability is unknown" in w for w in evaluation.warnings)
    assert evaluation.eligibility is Eligibility.PROVISIONAL
