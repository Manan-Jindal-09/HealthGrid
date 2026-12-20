"""Discovery mode: rank nearby hospitals using only facts known for every hospital
(Part 10, pure, no I/O).

The full matching engine needs resource data. Discovered hospitals (public map data)
have none, and the engine's hard filters could never confirm a resource for them. So
the discovery page's "sort by suitability" uses this separate, smaller mode. It reuses
the engine's distance formula and the configured weights for the two dimensions known
for every hospital:

    suitability = (w_distance x distance_score + w_emergency x emergency_score)
                  / (w_distance + w_emergency)

- ``distance_score``: ``scoring.distance_score`` (100 up to 5 km, then exponential decay).
- ``emergency_score``: 100 when emergency services are listed (a partner's own profile,
  or the external ``emergency=yes`` tag), otherwise 0. Unknown also scores 0, so missing
  data never raises a score (as in algorithm 1.1).

Resources, freshness and HealthGrid verification are **not** part of this score, so a
discovered hospital is neither rewarded nor silently penalised for data it cannot have.
Partners show their resource figures beside the score instead. This mode only orders a
list; it is not a recommendation, and it has no clinical validation.
"""

from dataclasses import dataclass

from app.modules.matching import scoring
from app.modules.matching.config import MatchingConfig

DISCOVERY_MODE_VERSION = "discovery-1"


@dataclass(frozen=True)
class DiscoveryScore:
    score: float
    distance_score: float
    emergency_score: float
    explanation: tuple[str, ...]


def score(distance_km: float, emergency: bool | None, config: MatchingConfig) -> DiscoveryScore:
    w_distance = config.weights["distance"]
    w_emergency = config.weights["emergency_capability"]
    distance_part = scoring.distance_score(distance_km, config, required=True) or 0.0
    emergency_part = 100.0 if emergency else 0.0
    total = w_distance + w_emergency
    overall = (w_distance * distance_part + w_emergency * emergency_part) / total if total else 0.0
    reasons = [f"{distance_km:.1f} km away (straight line)."]
    if emergency is True:
        reasons.append("Emergency services are listed.")
    elif emergency is False:
        reasons.append("Listed as having no emergency department.")
    else:
        reasons.append("Emergency services are not recorded; this does not add to the score.")
    reasons.append("Bed, ICU and other resource availability is not part of this score.")
    return DiscoveryScore(
        round(overall, 1), round(distance_part, 1), emergency_part, tuple(reasons)
    )
