"""The matching pipeline (pure functions, no database access):

    requirements -> hard filters -> dimension scores -> weighted score
                 -> ranking with stable tie-breaks -> explanations

Same input (including ``now``) always gives the same output.
"""

from dataclasses import dataclass
from datetime import datetime

from app.modules.matching import explanations, filters, scoring
from app.modules.matching.config import MatchingConfig
from app.modules.matching.types import Criteria, Eligibility, Evaluation, HospitalFacts


def evaluate(
    criteria: Criteria,
    hospital: HospitalFacts,
    config: MatchingConfig,
    now: datetime,
    *,
    distance_required: bool = False,
) -> Evaluation:
    eligibility, results, department, exclusions = filters.check_eligibility(
        criteria, hospital, config, now
    )
    evaluation = Evaluation(hospital, eligibility, results, department, exclusions)
    if eligibility is not Eligibility.EXCLUDED:
        evaluation.scores = scoring.dimension_scores(
            results,
            department,
            hospital.distance_km,
            criteria,
            config,
            distance_required=distance_required,
        )
        evaluation.overall_score = scoring.overall_score(evaluation.scores, config)
        explanations.explain(evaluation, config, now)
    return evaluation


def _dim(evaluation: Evaluation, name: str) -> float:
    value = evaluation.scores.get(name)  # type: ignore[call-overload]
    return -1.0 if value is None else value


def ranking_key(evaluation: Evaluation) -> tuple:
    """Higher score first; ties: availability, freshness, distance (nearer first),
    verification, then name and id so the order is fully deterministic."""
    distance = evaluation.hospital.distance_km
    return (
        -evaluation.overall_score,
        -_dim(evaluation, "resource_availability"),
        -_dim(evaluation, "freshness"),
        distance if distance is not None else float("inf"),
        -_dim(evaluation, "verification"),
        evaluation.hospital.name.casefold(),
        str(evaluation.hospital.id),
    )


@dataclass
class MatchOutcome:
    eligible: list[Evaluation]
    provisional: list[Evaluation]
    excluded: list[Evaluation]


def match(
    criteria: Criteria,
    hospitals: list[HospitalFacts],
    config: MatchingConfig,
    now: datetime,
) -> MatchOutcome:
    # Distance counts for everyone as soon as one hospital has one (missing -> 0).
    distance_required = any(h.distance_km is not None for h in hospitals)
    evaluations = [
        evaluate(criteria, hospital, config, now, distance_required=distance_required)
        for hospital in hospitals
    ]
    eligible = sorted(
        (e for e in evaluations if e.eligibility is Eligibility.ELIGIBLE), key=ranking_key
    )
    provisional = sorted(
        (e for e in evaluations if e.eligibility is Eligibility.PROVISIONAL), key=ranking_key
    )
    for group in (eligible, provisional):
        for index, evaluation in enumerate(group, start=1):
            evaluation.rank = index
    excluded = sorted(
        (e for e in evaluations if e.eligibility is Eligibility.EXCLUDED),
        key=lambda e: (
            e.hospital.distance_km if e.hospital.distance_km is not None else float("inf"),
            e.hospital.name.casefold(),
            str(e.hospital.id),
        ),
    )
    return MatchOutcome(eligible, provisional, excluded)
