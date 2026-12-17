"""Human-readable reasons and warnings, generated only from structured results.

No free text is invented: every sentence below is a template filled with values the
engine computed from database records. Nothing here claims verification, admission or
availability that the data does not show.
"""

from datetime import datetime

from app.database.models import (
    OperationalStatus,
    ResourceVerificationStatus,
    TrackingMode,
)
from app.modules.matching.config import MatchingConfig
from app.modules.matching.types import (
    Evaluation,
    RequirementResult,
    RequirementState,
)
from app.modules.resources.freshness import FreshnessStatus

V = ResourceVerificationStatus


def _ago(when: datetime | None, now: datetime) -> str:
    if when is None:
        return "never"
    minutes = max(0, int((now - when).total_seconds() // 60))
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} h ago"
    return f"{hours // 24} days ago"


_SINGULAR = {"beds": "bed", "units": "unit", "cylinders": "cylinder", "machines": "machine"}


def _quantity(count: int, unit: str) -> str:
    return f"{count} {_SINGULAR.get(unit, unit) if count == 1 else unit}"


def _availability_text(item: RequirementResult) -> str:
    resource = item.resource
    assert resource is not None
    if resource.tracking_mode is TrackingMode.STATUS:
        status = resource.operational_status.value if resource.operational_status else "unknown"
        return f"{item.requirement.label}: reported {status}"
    quantity = _quantity(resource.available_quantity, resource.unit)
    return f"{item.requirement.label}: {quantity} reported available"


def _requirement_notes(
    item: RequirementResult, now: datetime, reasons: list[str], warnings: list[str]
) -> None:
    resource = item.resource
    if resource is None:
        return
    label = item.requirement.label
    when = _ago(resource.last_updated_at, now)
    if item.state is RequirementState.CONFIRMED:
        reasons.append(f"{_availability_text(item)} (updated {when}).")
        if item.freshness is FreshnessStatus.AGING:
            warnings.append(f"{label} availability is aging (last updated {when}).")
        if resource.tracking_mode is TrackingMode.COUNT and resource.available_quantity == 1:
            warnings.append(
                f"Only {_quantity(1, resource.unit)} reported available for {label}; it may be "
                "taken before arrival."
            )
        if (
            resource.tracking_mode is TrackingMode.STATUS
            and resource.operational_status is OperationalStatus.LIMITED
        ):
            warnings.append(f"{label} is reported as operating with limitations.")
    elif item.state is RequirementState.PROVISIONAL:
        if item.reason_code == "disputed":
            warnings.append(
                f"{label} figures are disputed by verification staff. Contact the hospital "
                "to confirm."
            )
        elif item.reason_code == "unknown_freshness":
            warnings.append(f"{label} availability is unknown. Contact the hospital to confirm.")
        else:
            warnings.append(
                f"{label} data is stale (last updated {when}); availability is not confirmed. "
                "Contact the hospital to confirm."
            )
    if item.state in (RequirementState.CONFIRMED, RequirementState.PROVISIONAL):
        if resource.verification_status is V.HOSPITAL_REPORTED:
            warnings.append(f"{label} figures are hospital-reported, not independently verified.")
        elif resource.verification_status is V.PENDING_VERIFICATION:
            warnings.append(f"{label} capacity is awaiting verification by HealthGrid staff.")


def explain(evaluation: Evaluation, config: MatchingConfig, now: datetime) -> None:
    """Fill ``evaluation.reasons`` and ``evaluation.warnings`` in a stable order."""
    reasons: list[str] = []
    warnings: list[str] = []
    for item in evaluation.requirements:
        _requirement_notes(item, now, reasons, warnings)

    used = [r.resource for r in evaluation.requirements if r.resource is not None]
    if used and all(r.verification_status is V.VERIFIED for r in used):
        reasons.append("Capacity of the matched resources was verified by HealthGrid staff.")

    distance = evaluation.hospital.distance_km
    if distance is None:
        warnings.append("Distance could not be calculated because no location was provided.")
    elif distance <= config.preferred_distance_km:
        reasons.append(f"{distance:.1f} km away (straight line), within the preferred distance.")
    else:
        reasons.append(f"{distance:.1f} km away (straight line).")

    department = evaluation.department
    if department is not None:
        if department.matched_department:
            reasons.append(f"Has an active {department.matched_department} department.")
        if department.requested_specialization:
            name = department.requested_specialization
            if department.specialists_on_duty:
                reasons.append(
                    f"{department.specialists_on_duty} matching {name} specialist(s) on duty."
                )
            elif department.specialists_on_call:
                reasons.append(f"Matching {name} specialist(s) on call (none on duty).")
                warnings.append(f"No {name} specialist is on duty right now; on call only.")

    if evaluation.hospital.emergency_services_available and any(
        r.requirement.is_emergency and r.state is RequirementState.CONFIRMED
        for r in evaluation.requirements
    ):
        reasons.append("Lists emergency services with an emergency department reporting status.")

    if not evaluation.requirements:
        warnings.append(
            "No resource requirement was given, so resource availability is not compared."
        )
    evaluation.reasons = reasons
    evaluation.warnings = warnings
