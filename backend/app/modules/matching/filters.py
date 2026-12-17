"""Hard eligibility rules. A hospital that fails one is excluded whatever its score.

Policy for weak data (configurable with MATCHING_STALE_POLICY):

- Fresh or aging, not disputed, reporting availability: requirement CONFIRMED.
- Stale, never reported (unknown) or disputed but reporting availability:
  PROVISIONAL ("provisional" policy) or not usable at all ("exclude" policy).
  Provisional hospitals are listed separately, never as confirmed matches.
- Records exist but none reports availability: UNAVAILABLE -> excluded.
- No record at all: MISSING -> excluded. Missing data is never treated as zero
  *or* as available; it simply cannot satisfy a requirement.
"""

from datetime import datetime

from app.database.models import (
    OperationalStatus,
    ResourceVerificationStatus,
    SpecialistAvailability,
    TrackingMode,
)
from app.modules.matching.config import FRESHNESS_SCORES, VERIFICATION_SCORES, MatchingConfig
from app.modules.matching.requirements import Requirement
from app.modules.matching.types import (
    Criteria,
    DepartmentMatch,
    Eligibility,
    Exclusion,
    HospitalFacts,
    RequirementResult,
    RequirementState,
    ResourceFacts,
)
from app.modules.resources.freshness import FreshnessStatus, freshness_of

RECENT = frozenset({FreshnessStatus.FRESH, FreshnessStatus.AGING})


def is_usable(resource: ResourceFacts) -> bool:
    """Reports at least one unit (count) or an operational/limited facility (status)."""
    if resource.tracking_mode is TrackingMode.STATUS:
        return resource.operational_status in (
            OperationalStatus.OPERATIONAL,
            OperationalStatus.LIMITED,
        )
    return resource.available_quantity >= 1


def _preference(resource: ResourceFacts, now: datetime) -> tuple[float, ...]:
    """Best record first: more usable, more recent, better verified, then stable id."""
    operational = (
        2
        if resource.operational_status is OperationalStatus.OPERATIONAL
        else 1
        if resource.tracking_mode is TrackingMode.STATUS
        else 0
    )
    return (
        float(operational),
        float(resource.available_quantity),
        FRESHNESS_SCORES[freshness_of(resource.last_updated_at, now=now)],
        VERIFICATION_SCORES[resource.verification_status],
    )


def _best(resources: list[ResourceFacts], now: datetime) -> ResourceFacts:
    return sorted(resources, key=lambda r: (_preference(r, now), str(r.id)), reverse=True)[0]


def evaluate_requirement(
    requirement: Requirement,
    hospital: HospitalFacts,
    config: MatchingConfig,
    now: datetime,
) -> RequirementResult:
    candidates = [r for r in hospital.resources if r.resource_type in requirement.resource_types]
    if not candidates:
        return RequirementResult(requirement, RequirementState.MISSING, None, None, "no_record")

    def result(state: RequirementState, pool: list[ResourceFacts], code: str | None = None):
        best = _best(pool, now)
        return RequirementResult(
            requirement, state, best, freshness_of(best.last_updated_at, now=now), code
        )

    usable = [r for r in candidates if is_usable(r)]
    confirmed = [
        r
        for r in usable
        if freshness_of(r.last_updated_at, now=now) in RECENT
        and r.verification_status is not ResourceVerificationStatus.DISPUTED
    ]
    if confirmed:
        return result(RequirementState.CONFIRMED, confirmed)
    if usable:
        best = _best(usable, now)
        if best.verification_status is ResourceVerificationStatus.DISPUTED:
            code = "disputed"
        elif best.last_updated_at is None:
            code = "unknown_freshness"
        else:
            code = "stale"
        if config.stale_policy == "provisional":
            return result(RequirementState.PROVISIONAL, usable, code)
        return result(RequirementState.UNAVAILABLE, usable, f"{code}_excluded")
    return result(RequirementState.UNAVAILABLE, candidates, "none_available")


def _contains(haystack: str, needle: str) -> bool:
    return needle.casefold() in haystack.casefold()


def evaluate_department(criteria: Criteria, hospital: HospitalFacts) -> DepartmentMatch | None:
    if not criteria.department and not criteria.specialization:
        return None
    matched = None
    if criteria.department:
        matched = next((d for d in hospital.departments if _contains(d, criteria.department)), None)
    on_duty = on_call = off_duty = 0
    if criteria.specialization:
        for specialist in hospital.specialists:
            if not _contains(specialist.specialization, criteria.specialization):
                continue
            if criteria.department and not _contains(specialist.department, criteria.department):
                continue  # both given: the specialist must work in that department
            if specialist.availability is SpecialistAvailability.ON_DUTY:
                on_duty += 1
            elif specialist.availability is SpecialistAvailability.ON_CALL:
                on_call += 1
            else:
                off_duty += 1
    return DepartmentMatch(
        requested_department=criteria.department,
        matched_department=matched,
        requested_specialization=criteria.specialization,
        specialists_on_duty=on_duty,
        specialists_on_call=on_call,
        specialists_off_duty=off_duty,
    )


_STATE_MESSAGES = {
    "no_record": "No {label} record at this hospital.",
    "none_available": "No {label} currently reported available.",
    "stale_excluded": "{label} data is stale and stale data is not used for matching.",
    "unknown_freshness_excluded": "{label} availability has never been reported.",
    "disputed_excluded": "{label} figures are disputed by verification staff.",
}


def check_eligibility(
    criteria: Criteria, hospital: HospitalFacts, config: MatchingConfig, now: datetime
) -> tuple[Eligibility, list[RequirementResult], DepartmentMatch | None, list[Exclusion]]:
    results = [evaluate_requirement(r, hospital, config, now) for r in criteria.requirements]
    exclusions: list[Exclusion] = []
    for item in results:
        if item.state in (RequirementState.MISSING, RequirementState.UNAVAILABLE):
            code = item.reason_code or "none_available"
            exclusions.append(
                Exclusion(
                    f"resource_{code}",
                    _STATE_MESSAGES.get(code, _STATE_MESSAGES["none_available"]).format(
                        label=item.requirement.label
                    ),
                )
            )
    if criteria.needs_emergency and not hospital.emergency_services_available:
        exclusions.append(
            Exclusion("no_emergency_services", "The hospital does not list emergency services.")
        )
    department = evaluate_department(criteria, hospital)
    if department is not None:
        if criteria.department and department.matched_department is None:
            exclusions.append(
                Exclusion(
                    "department_missing",
                    f"No active department matching '{criteria.department}'.",
                )
            )
        if criteria.specialization and not (
            department.specialists_on_duty or department.specialists_on_call
        ):
            message = (
                f"'{criteria.specialization}' specialists are listed but none is on duty "
                "or on call."
                if department.specialists_off_duty
                else f"No specialist matching '{criteria.specialization}'."
            )
            exclusions.append(Exclusion("specialist_unavailable", message))
    if exclusions:
        return Eligibility.EXCLUDED, results, department, exclusions
    if any(item.state is RequirementState.PROVISIONAL for item in results):
        return Eligibility.PROVISIONAL, results, department, exclusions
    return Eligibility.ELIGIBLE, results, department, exclusions
