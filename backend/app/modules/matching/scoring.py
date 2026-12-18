"""Suitability scoring. Every dimension is 0-100; ``None`` means "not applicable"
and the dimension is left out of the weighted mean (its weight is re-distributed):

    overall = sum(w_d * s_d for applicable d) / sum(w_d for applicable d)

Exception (algorithm 1.1): distance is never "not applicable" for one hospital while
other hospitals in the same run have a distance; a missing distance then scores 0, so
missing data can never raise a score.

Scores are computed only for hospitals that passed every hard filter, so a high
score can never override an eligibility failure.
"""

import math

from app.database.models import TrackingMode
from app.modules.matching.config import (
    COUNT_BASE_SCORE,
    EMERGENCY_OPERATIONAL_SCORES,
    FRESHNESS_SCORES,
    OPERATIONAL_SCORES,
    PROVISIONAL_EMERGENCY_SCORE,
    PROVISIONAL_RESOURCE_SCORE,
    SPECIALIST_SCORES,
    VERIFICATION_SCORES,
    Dimension,
    MatchingConfig,
)
from app.modules.matching.types import (
    Criteria,
    DepartmentMatch,
    RequirementResult,
    RequirementState,
)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def requirement_availability(item: RequirementResult, config: MatchingConfig) -> float:
    """Confirmed count resource: 60 + 40 x min(available, target) / target.
    Confirmed facility: by operational status. Provisional: a fixed low score."""
    if item.state is RequirementState.PROVISIONAL:
        return PROVISIONAL_RESOURCE_SCORE
    if item.state is not RequirementState.CONFIRMED or item.resource is None:
        return 0.0
    resource = item.resource
    if resource.tracking_mode is TrackingMode.STATUS:
        return (
            OPERATIONAL_SCORES[resource.operational_status] if resource.operational_status else 0.0
        )
    target = config.quantity_target
    ratio = min(resource.available_quantity, target) / target
    return COUNT_BASE_SCORE + (100 - COUNT_BASE_SCORE) * ratio


def distance_score(
    distance_km: float | None, config: MatchingConfig, *, required: bool = False
) -> float | None:
    """100 up to the preferred distance, then exponential decay:
    100 x exp(-(d - preferred) / decay). With the defaults (5 km, 15 km): 10 km -> 71.7,
    20 km -> 36.8, 50 km -> 5.0. No distance: 0 when other hospitals in the run have one
    (``required``), so a missing value never helps; otherwise not applicable."""
    if distance_km is None:
        return 0.0 if required else None
    excess = max(0.0, distance_km - config.preferred_distance_km)
    return 100 * math.exp(-excess / config.distance_decay_km)


def department_score(department: DepartmentMatch | None, criteria: Criteria) -> float | None:
    if department is None:
        return None  # nothing requested: no hospital is penalised
    parts: list[float] = []
    if criteria.department:
        parts.append(100.0 if department.matched_department else 0.0)
    if criteria.specialization:
        if department.specialists_on_duty:
            parts.append(SPECIALIST_SCORES["on_duty"])
        elif department.specialists_on_call:
            parts.append(SPECIALIST_SCORES["on_call"])
        else:
            parts.append(0.0)
    return _mean(parts)


def emergency_score(results: list[RequirementResult], criteria: Criteria) -> float | None:
    """Emergency-department readiness, for requests that need emergency care only.
    Based on the reported ED status, never on the hospital's type or name."""
    if not criteria.needs_emergency:
        return None
    emergency = [r for r in results if r.requirement.is_emergency]
    if not emergency:  # only the "emergency services" filter was set
        return 100.0
    item = emergency[0]
    if item.state is RequirementState.PROVISIONAL:
        return PROVISIONAL_EMERGENCY_SCORE
    if item.resource is None or item.resource.operational_status is None:
        return 0.0
    return EMERGENCY_OPERATIONAL_SCORES[item.resource.operational_status]


def dimension_scores(
    results: list[RequirementResult],
    department: DepartmentMatch | None,
    distance_km: float | None,
    criteria: Criteria,
    config: MatchingConfig,
    *,
    distance_required: bool = False,
) -> dict[Dimension, float | None]:
    used = [r for r in results if r.resource is not None]
    return {
        "resource_availability": _mean([requirement_availability(r, config) for r in results]),
        "distance": distance_score(distance_km, config, required=distance_required),
        "freshness": _mean([FRESHNESS_SCORES[r.freshness] for r in used if r.freshness]),
        "verification": _mean(
            [VERIFICATION_SCORES[r.resource.verification_status] for r in used if r.resource]
        ),
        "department_suitability": department_score(department, criteria),
        "emergency_capability": emergency_score(results, criteria),
    }


def effective_weights(
    scores: dict[Dimension, float | None], config: MatchingConfig
) -> dict[Dimension, float]:
    """Configured weights re-normalised over the applicable dimensions (sum = 1)."""
    applicable = {d: config.weights[d] for d, s in scores.items() if s is not None}
    total = sum(applicable.values())
    if total <= 0:
        return {d: 0.0 for d in scores}
    return {d: applicable.get(d, 0.0) / total for d in scores}


def overall_score(scores: dict[Dimension, float | None], config: MatchingConfig) -> float:
    weights = effective_weights(scores, config)
    value = sum(weights[d] * s for d, s in scores.items() if s is not None)
    return round(value, 1)
