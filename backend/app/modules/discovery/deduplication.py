"""Decide whether a discovered record and a registered hospital are the same facility
(pure, no I/O). Conservative on purpose: a wrong merge would hide a real hospital or show
one hospital's HealthGrid data under another's name, so uncertainty means "keep both".

Hierarchy (``linking.py`` applies it):

1. An existing link wins (``linked_hospital_id``).
2. A trustworthy official identifier. None is available today: OpenStreetMap has no
   consistently mapped Indian hospital registration number. The hook is kept but links
   nothing.
3. ``LINK``: identical normalised names and at most ``AUTO_LINK_METRES`` apart.
4. ``POSSIBLE``: similar names (token overlap >= ``SIMILAR_NAME_THRESHOLD`` or one name
   contained in the other), or identical names a little farther apart, within
   ``REVIEW_METRES``. Verification staff decide.
5. Otherwise: different facilities. The same brand farther away is a different branch.
"""

from enum import StrEnum

from app.modules.discovery.normalization import name_tokens

AUTO_LINK_METRES = 150.0
REVIEW_METRES = 500.0
SIMILAR_NAME_THRESHOLD = 0.5


class MatchDecision(StrEnum):
    LINK = "link"
    POSSIBLE = "possible"
    DIFFERENT = "different"


def name_similarity(a: str | None, b: str | None) -> float:
    """Jaccard overlap of the identifying words (0-1)."""
    left, right = set(name_tokens(a)), set(name_tokens(b))
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _contained(a: str | None, b: str | None) -> bool:
    left, right = set(name_tokens(a)), set(name_tokens(b))
    return bool(left and right) and (left <= right or right <= left)


def decide(
    discovered_name: str | None, hospital_name: str | None, distance_m: float
) -> MatchDecision:
    """Same facility, possibly the same, or different."""
    if distance_m > REVIEW_METRES or not discovered_name or not hospital_name:
        return MatchDecision.DIFFERENT
    same_name = name_tokens(discovered_name) == name_tokens(hospital_name) and bool(
        name_tokens(discovered_name)
    )
    if same_name and distance_m <= AUTO_LINK_METRES:
        return MatchDecision.LINK
    if same_name or _contained(discovered_name, hospital_name):
        return MatchDecision.POSSIBLE
    if name_similarity(discovered_name, hospital_name) >= SIMILAR_NAME_THRESHOLD:
        return MatchDecision.POSSIBLE
    return MatchDecision.DIFFERENT
