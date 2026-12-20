"""Matching configuration: weights, score tables and thresholds in one place.

Weights and distance settings come from application settings (``MATCHING_*`` in
``.env``) so they can be tuned without code changes; the score tables below are part
of the algorithm itself. Change them only together with ``ALGORITHM_VERSION``.

All values are initial engineering assumptions, not medically validated parameters.
"""

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Literal

from app.core.config import get_settings
from app.database.models import OperationalStatus, ResourceVerificationStatus
from app.modules.resources.freshness import FreshnessStatus

# 1.1 (Stage 9): a missing distance scores 0 when other hospitals in the run have one,
# instead of being left out of the weighted mean (which could raise the score).
ALGORITHM_VERSION = "1.1"

Dimension = Literal[
    "resource_availability",
    "distance",
    "freshness",
    "verification",
    "department_suitability",
    "emergency_capability",
]

DIMENSION_LABELS: dict[Dimension, str] = {
    "resource_availability": "Resource availability",
    "distance": "Distance",
    "freshness": "Data freshness",
    "verification": "Verification confidence",
    "department_suitability": "Department / specialist",
    "emergency_capability": "Emergency capability",
}

# How recent the availability figures are (independent of verification).
FRESHNESS_SCORES: dict[FreshnessStatus, float] = {
    FreshnessStatus.FRESH: 100,
    FreshnessStatus.AGING: 70,
    FreshnessStatus.STALE: 20,
    FreshnessStatus.UNKNOWN: 0,
}

# Whether verification staff checked the resource's capacity (independent of freshness).
VERIFICATION_SCORES: dict[ResourceVerificationStatus, float] = {
    ResourceVerificationStatus.VERIFIED: 100,
    ResourceVerificationStatus.HOSPITAL_REPORTED: 60,
    ResourceVerificationStatus.PENDING_VERIFICATION: 50,
    ResourceVerificationStatus.DISPUTED: 0,
}

# Status-tracked facilities (emergency department, trauma care, ...).
OPERATIONAL_SCORES: dict[OperationalStatus, float] = {
    OperationalStatus.OPERATIONAL: 100,
    OperationalStatus.LIMITED: 70,
    OperationalStatus.UNAVAILABLE: 0,
}
EMERGENCY_OPERATIONAL_SCORES: dict[OperationalStatus, float] = {
    OperationalStatus.OPERATIONAL: 100,
    OperationalStatus.LIMITED: 60,
    OperationalStatus.UNAVAILABLE: 0,
}

# A count resource that is available scores at least this much; the rest of the
# score grows with the quantity up to MATCHING_QUANTITY_TARGET, then stays flat.
COUNT_BASE_SCORE = 60.0
# Score for a requirement whose availability could not be confirmed (provisional).
PROVISIONAL_RESOURCE_SCORE = 25.0
PROVISIONAL_EMERGENCY_SCORE = 30.0
SPECIALIST_SCORES = {"on_duty": 100.0, "on_call": 75.0}

MAX_EXCLUDED_LISTED = 20


@dataclass(frozen=True)
class MatchingConfig:
    weights: dict[Dimension, float]
    preferred_distance_km: float
    distance_decay_km: float
    default_radius_km: float
    max_radius_km: float
    default_results: int
    max_results: int
    candidate_limit: int
    quantity_target: int
    stale_policy: Literal["provisional", "exclude"]


def load_config() -> MatchingConfig:
    s = get_settings()
    return MatchingConfig(
        weights={
            "resource_availability": s.matching_weight_resource_availability,
            "distance": s.matching_weight_distance,
            "freshness": s.matching_weight_freshness,
            "verification": s.matching_weight_verification,
            "department_suitability": s.matching_weight_department,
            "emergency_capability": s.matching_weight_emergency,
        },
        preferred_distance_km=s.matching_preferred_distance_km,
        distance_decay_km=s.matching_distance_decay_km,
        default_radius_km=s.matching_default_radius_km,
        max_radius_km=s.matching_max_radius_km,
        default_results=s.matching_default_results,
        max_results=s.matching_max_results,
        candidate_limit=s.matching_candidate_limit,
        quantity_target=s.matching_quantity_target,
        stale_policy=s.matching_stale_policy,
    )


def config_version(config: MatchingConfig) -> str:
    """``ALGORITHM_VERSION`` plus a short hash of everything that shapes a score: the
    weights, the distance and quantity parameters, the stale policy and the score
    tables. Two runs with the same value were scored by the same rules."""
    payload = {
        "config": asdict(config),
        "tables": {
            "freshness": {k.value: v for k, v in FRESHNESS_SCORES.items()},
            "verification": {k.value: v for k, v in VERIFICATION_SCORES.items()},
            "operational": {k.value: v for k, v in OPERATIONAL_SCORES.items()},
            "emergency": {k.value: v for k, v in EMERGENCY_OPERATIONAL_SCORES.items()},
            "count_base": COUNT_BASE_SCORE,
            "provisional": [PROVISIONAL_RESOURCE_SCORE, PROVISIONAL_EMERGENCY_SCORE],
            "specialist": SPECIALIST_SCORES,
        },
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:8]
    return f"{ALGORITHM_VERSION}+{digest}"
