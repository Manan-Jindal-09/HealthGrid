"""Stage 9 review of the matching weights on synthetic scenarios (no database).

These checks prove properties of the scoring rules under several plausible weight sets:
hard filters are independent of the weights, missing or stale data never helps, and
ties are deterministic. They are not a clinical validation of the weights."""

from dataclasses import replace

from app.modules.matching import engine
from app.modules.matching import sensitivity as s
from app.modules.matching.config import ALGORITHM_VERSION, config_version

DEFAULT = s.WEIGHT_SETS["default (35/25/15/10/10/5)"]


def names(rows: list[s.RankedRow]) -> list[str]:
    return [row.name for row in rows]


def test_hard_filters_do_not_depend_on_weights() -> None:
    for result in s.run():
        assert [name for name, _ in result.excluded] == ["D No cardiology department"]
        assert names(result.provisional) == ["C Near stale"]  # stale: never confirmed
        assert "C Near stale" not in names(result.eligible)


def test_near_confirmed_hospital_ranks_first_under_every_weight_set() -> None:
    for result in s.run():
        assert result.eligible[0].name == "A Near confirmed", result.label


def test_weights_shift_distance_against_capability_as_expected() -> None:
    by_label = {r.label: names(r.eligible) for r in s.run()}
    distance_heavy = by_label["distance-heavy (25/40/15/10/5/5)"]
    availability_heavy = by_label["availability-heavy (50/15/15/10/5/5)"]
    far_strong = "G Stronger but farther"
    assert availability_heavy.index(far_strong) < distance_heavy.index(far_strong)


def test_identical_hospitals_tie_break_deterministically() -> None:
    for result in s.run():
        twins = [row for row in result.eligible if row.name.startswith("H Twin")]
        assert [t.name for t in twins] == ["H Twin 1", "H Twin 2"]
        assert twins[0].score == twins[1].score
        assert twins[1].rank == twins[0].rank + 1
    shuffled = list(reversed(s.scenario_hospitals()))
    assert [names(r.eligible) for r in s.run(shuffled)] == [names(r.eligible) for r in s.run()]


def test_missing_verification_scores_lower_than_verified() -> None:
    [default] = [r for r in s.run() if r.label.startswith("default")]
    scores = {row.name: row for row in default.eligible}
    assert scores["F Unverified data"].dimensions["verification"] < 100
    assert scores["A Near confirmed"].dimensions["verification"] == 100


def test_partial_availability_scores_lower_than_full() -> None:
    [default] = [r for r in s.run() if r.label.startswith("default")]
    scores = {row.name: row for row in default.eligible}
    assert (
        scores["E Partial availability"].dimensions["resource_availability"]
        < scores["A Near confirmed"].dimensions["resource_availability"]
    )


def test_missing_distance_never_beats_a_known_one() -> None:
    """M-2 (algorithm 1.1): without a distance the hospital used to be scored on the other
    dimensions only, which could place it above a hospital 40 km away."""
    outcome = engine.match(
        s.scenario_criteria(), s.missing_distance_pool(), s.config_with(DEFAULT), s.NOW
    )
    order = [e.hospital.name for e in outcome.eligible]
    assert order == ["M Far 40 km", "M Unknown distance"]
    unknown = outcome.eligible[1]
    assert unknown.scores["distance"] == 0.0


def test_distance_stays_not_applicable_when_nobody_has_one() -> None:
    pool = [replace(h, distance_km=None) for h in s.missing_distance_pool()]
    outcome = engine.match(s.scenario_criteria(), pool, s.config_with(DEFAULT), s.NOW)
    assert all(e.scores["distance"] is None for e in outcome.eligible)


def test_config_version_tracks_weights() -> None:
    default = config_version(s.config_with(DEFAULT))
    other = config_version(s.config_with(s.WEIGHT_SETS["distance-heavy (25/40/15/10/5/5)"]))
    assert (
        default.startswith(f"{ALGORITHM_VERSION}+") and len(default) == len(ALGORITHM_VERSION) + 9
    )
    assert default != other
    assert default == config_version(s.config_with(dict(DEFAULT)))


def test_report_states_it_is_not_clinical_validation() -> None:
    assert "not clinical validation" in s.format_report(s.run())
