"""Data freshness: how long ago a resource's availability was last reported.

Freshness is deliberately independent of verification:

- "fresh" does NOT mean verified; a hospital-reported value can be fresh.
- a verified resource can become stale when nobody updates it.

Thresholds come from settings (RESOURCE_FRESH_MAX_MINUTES / RESOURCE_AGING_MAX_MINUTES).
"""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import ColumnElement, and_, or_

from app.core.config import get_settings
from app.database.models import HealthcareResource


class FreshnessStatus(StrEnum):
    FRESH = "fresh"  # updated within RESOURCE_FRESH_MAX_MINUTES (30)
    AGING = "aging"  # older than that, up to RESOURCE_AGING_MAX_MINUTES (120)
    STALE = "stale"  # older than RESOURCE_AGING_MAX_MINUTES
    UNKNOWN = "unknown"  # never reported


def _thresholds() -> tuple[timedelta, timedelta]:
    settings = get_settings()
    return (
        timedelta(minutes=settings.resource_fresh_max_minutes),
        timedelta(minutes=settings.resource_aging_max_minutes),
    )


def freshness_of(
    last_updated_at: datetime | None, *, now: datetime | None = None
) -> FreshnessStatus:
    if last_updated_at is None:
        return FreshnessStatus.UNKNOWN
    fresh, aging = _thresholds()
    age = (now or datetime.now(UTC)) - last_updated_at
    if age <= fresh:
        return FreshnessStatus.FRESH
    if age <= aging:
        return FreshnessStatus.AGING
    return FreshnessStatus.STALE


def freshness_filter(
    status: FreshnessStatus, *, now: datetime | None = None
) -> ColumnElement[bool]:
    """SQL condition selecting resources with the given freshness status."""
    fresh, aging = _thresholds()
    now = now or datetime.now(UTC)
    updated = HealthcareResource.last_updated_at
    match status:
        case FreshnessStatus.UNKNOWN:
            return updated.is_(None)
        case FreshnessStatus.FRESH:
            return updated >= now - fresh
        case FreshnessStatus.AGING:
            return and_(updated < now - fresh, updated >= now - aging)
        case FreshnessStatus.STALE:
            return updated < now - aging
    return or_()  # unreachable; keeps type checkers satisfied
