"""Synthetic sensitivity analysis of the matching weights (Stage 9).

Pure like the engine: fixed ids, fixed clock, synthetic hospitals only. Used by
``app/tests/test_matching_sensitivity.py`` and ``python -m app.cli matching-sensitivity``.
This is a check of the scoring rules on invented cases, NOT a clinical validation.

One request (ICU care, cardiology department, cardiologist) is matched against nine
synthetic hospitals that cover the review scenarios:

    A  near, confirmed resources (2 km, fresh, verified)
    B  distant but fresher and better verified (25 km)
    C  near with stale data (provisional, never "confirmed")
    D  near but without the mandatory department (excluded)
    E  partial availability (1 ICU bed, aging data)
    F  no verification data (hospital-reported only)
    G  stronger capability (10 beds, cardiologist on duty) but farther (18 km)
    H1, H2  identical facts (tie broken by name, then id)
"""

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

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
from app.modules.matching import engine
from app.modules.matching.config import Dimension, MatchingConfig
from app.modules.matching.requirements import extract_requirements
from app.modules.matching.types import Criteria, HospitalFacts, ResourceFacts, SpecialistFacts
from app.modules.resources.catalogue import kind_of

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
V = ResourceVerificationStatus
_NS = uuid.UUID("6f1c2a4e-0000-4000-8000-000000000009")

WEIGHT_SETS: dict[str, dict[Dimension, float]] = {
    "default (35/25/15/10/10/5)": {
        "resource_availability": 35,
        "distance": 25,
        "freshness": 15,
        "verification": 10,
        "department_suitability": 10,
        "emergency_capability": 5,
    },
    "distance-heavy (25/40/15/10/5/5)": {
        "resource_availability": 25,
        "distance": 40,
        "freshness": 15,
        "verification": 10,
        "department_suitability": 5,
        "emergency_capability": 5,
    },
    "availability-heavy (50/15/15/10/5/5)": {
        "resource_availability": 50,
        "distance": 15,
        "freshness": 15,
        "verification": 10,
        "department_suitability": 5,
        "emergency_capability": 5,
    },
    "data-quality-heavy (30/20/25/15/5/5)": {
        "resource_availability": 30,
        "distance": 20,
        "freshness": 25,
        "verification": 15,
        "department_suitability": 5,
        "emergency_capability": 5,
    },
}


def config_with(weights: dict[Dimension, float]) -> MatchingConfig:
    return MatchingConfig(
        weights=weights,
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


def _id(label: str) -> uuid.UUID:
    return uuid.uuid5(_NS, label)


def _icu(label: str, available: int, minutes_ago: float | None, verification: V) -> ResourceFacts:
    kind = kind_of(ResourceType.ICU_BED)
    return ResourceFacts(
        id=_id(f"{label}-icu"),
        resource_type=ResourceType.ICU_BED,
        category=kind.category,
        tracking_mode=TrackingMode.COUNT,
        name=kind.label,
        unit=kind.unit,
        total_quantity=max(available, 10),
        available_quantity=available,
        operational_status=None,
        verification_status=verification,
        last_updated_at=None if minutes_ago is None else NOW - timedelta(minutes=minutes_ago),
        version=1,
    )


def _ed(label: str, minutes_ago: float, verification: V) -> ResourceFacts:
    kind = kind_of(ResourceType.EMERGENCY_DEPARTMENT)
    return ResourceFacts(
        id=_id(f"{label}-ed"),
        resource_type=ResourceType.EMERGENCY_DEPARTMENT,
        category=kind.category,
        tracking_mode=TrackingMode.STATUS,
        name=kind.label,
        unit=kind.unit,
        total_quantity=0,
        available_quantity=0,
        operational_status=OperationalStatus.OPERATIONAL,
        verification_status=verification,
        last_updated_at=NOW - timedelta(minutes=minutes_ago),
        version=1,
    )


def _hospital(
    label: str,
    name: str,
    *,
    distance: float | None,
    icu: int = 3,
    minutes_ago: float | None = 10,
    verification: V = V.VERIFIED,
    department: bool = True,
    cardiologist: SpecialistAvailability = SpecialistAvailability.ON_CALL,
) -> HospitalFacts:
    return HospitalFacts(
        id=_id(label),
        name=name,
        hospital_type=HospitalType.GENERAL,
        ownership_type=OwnershipType.PRIVATE,
        city="Synthetic City",
        address_line="Synthetic Road",
        latitude=18.5,
        longitude=73.8,
        emergency_services_available=True,
        distance_km=distance,
        resources=(_icu(label, icu, minutes_ago, verification), _ed(label, 10, verification)),
        departments=("Cardiology", "Emergency") if department else ("Emergency",),
        specialists=(SpecialistFacts("Cardiologist", "Cardiology", cardiologist),),
    )


def scenario_hospitals() -> list[HospitalFacts]:
    return [
        _hospital("A", "A Near confirmed", distance=2),
        _hospital("B", "B Distant fresher", distance=25, icu=5, minutes_ago=1),
        _hospital("C", "C Near stale", distance=1.5, minutes_ago=300),
        _hospital("D", "D No cardiology department", distance=1, department=False),
        _hospital("E", "E Partial availability", distance=6, icu=1, minutes_ago=60),
        _hospital("F", "F Unverified data", distance=4, verification=V.HOSPITAL_REPORTED),
        _hospital(
            "G",
            "G Stronger but farther",
            distance=18,
            icu=10,
            cardiologist=SpecialistAvailability.ON_DUTY,
        ),
        _hospital("H1", "H Twin 1", distance=8),
        _hospital("H2", "H Twin 2", distance=8),
    ]


def scenario_criteria() -> Criteria:
    requirements, _ = extract_requirements(EmergencyRequestType.ICU_REQUIREMENT, [], [])
    return Criteria(
        requirements=tuple(requirements), department="Cardiology", specialization="Cardiologist"
    )


@dataclass(frozen=True)
class RankedRow:
    rank: int
    name: str
    score: float
    dimensions: dict[str, float | None]


@dataclass(frozen=True)
class WeightSetResult:
    label: str
    eligible: list[RankedRow]
    provisional: list[RankedRow]
    excluded: list[tuple[str, list[str]]]


def _rows(evaluations: list) -> list[RankedRow]:  # type: ignore[type-arg]
    return [
        RankedRow(
            rank=e.rank,
            name=e.hospital.name,
            score=e.overall_score,
            dimensions={k: (round(v, 1) if v is not None else None) for k, v in e.scores.items()},
        )
        for e in evaluations
    ]


def run(hospitals: list[HospitalFacts] | None = None) -> list[WeightSetResult]:
    pool = hospitals if hospitals is not None else scenario_hospitals()
    criteria = scenario_criteria()
    results = []
    for label, weights in WEIGHT_SETS.items():
        outcome = engine.match(criteria, pool, config_with(weights), NOW)
        results.append(
            WeightSetResult(
                label=label,
                eligible=_rows(outcome.eligible),
                provisional=_rows(outcome.provisional),
                excluded=[
                    (e.hospital.name, [x.code for x in e.exclusions]) for e in outcome.excluded
                ],
            )
        )
    return results


def missing_distance_pool() -> list[HospitalFacts]:
    """Two identical hospitals; one has no distance. Since algorithm 1.1 the one without a
    distance can never rank above the one 40 km away."""
    far = _hospital("M1", "M Far 40 km", distance=40)
    unknown = replace(
        _hospital("M2", "M Unknown distance", distance=None), name="M Unknown distance"
    )
    return [far, unknown]


def format_report(results: list[WeightSetResult]) -> str:
    lines = [
        "Synthetic matching sensitivity analysis (not clinical validation).",
        "Request: ICU care + Cardiology department + Cardiologist. Clock fixed at "
        f"{NOW.isoformat()}.",
    ]
    for result in results:
        lines.append("")
        lines.append(f"== Weights {result.label}")
        lines.append("Eligible (rank, score, hospital):")
        for row in result.eligible:
            lines.append(f"  {row.rank:>2}  {row.score:5.1f}  {row.name}")
        lines.append("Provisional (listed separately, never confirmed):")
        for row in result.provisional:
            lines.append(f"  {row.rank:>2}  {row.score:5.1f}  {row.name}")
        lines.append("Excluded (hard filters, independent of weights):")
        for name, codes in result.excluded:
            lines.append(f"      {name}: {', '.join(codes)}")
    return "\n".join(lines)
