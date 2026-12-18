"""Link discovered records to registered hospitals (database side of deduplication).

Runs in the caller's transaction:
- after each successful Overpass refresh, for records that are not linked yet, and
- when a hospital registers or changes its name or location.

Decisions come from ``deduplication.decide``. An automatic link needs one unambiguous
``LINK`` candidate; several candidates, or only similar names, make the record a
``possible_duplicate`` for verification staff. Records a person already decided on
(``linked`` by staff, ``not_duplicate``) are never changed automatically.
Distances are computed by PostGIS on geography points built from coordinates (a loaded
WKB element would be bound as geometry and give degrees, not metres).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.geo import geography_point
from app.database.models import DiscoveredHospital, DiscoveryLinkStatus, Hospital
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.discovery.deduplication import REVIEW_METRES, MatchDecision, decide

L = DiscoveryLinkStatus


@dataclass
class LinkCounts:
    linked: int = 0
    possible: int = 0


def _apply(
    db: Session,
    record: DiscoveredHospital,
    hospital_id: uuid.UUID,
    decision: MatchDecision,
    distance_m: float,
    counts: LinkCounts,
) -> None:
    now = datetime.now(UTC)
    if decision is MatchDecision.LINK:
        record.link_status = L.LINKED
        record.linked_hospital_id = hospital_id
        record.candidate_hospital_id = None
        record.link_method = "automatic"
        record.linked_at = now
        counts.linked += 1
        action, text = AuditAction.DISCOVERY_HOSPITAL_LINKED, "linked automatically"
    else:
        record.link_status = L.POSSIBLE_DUPLICATE
        record.candidate_hospital_id = hospital_id
        counts.possible += 1
        action, text = AuditAction.DISCOVERY_POSSIBLE_DUPLICATE, "flagged as a possible duplicate"
    audit.record(
        db,
        action,
        resource_type="discovered_hospital",
        resource_id=record.id,
        hospital_ids=(hospital_id,),
        description=f"External hospital record {text}.",
        metadata={
            "external_id": record.external_id,
            "source": record.source.value,
            "hospital_id": hospital_id,
            "distance_m": int(round(distance_m)),
        },
    )


def link_records(db: Session, record_ids: list[uuid.UUID]) -> LinkCounts:
    """Try to link the given discovered records (only those still ``unlinked``)."""
    counts = LinkCounts()
    if not record_ids:
        return counts
    records = db.scalars(
        select(DiscoveredHospital).where(
            DiscoveredHospital.id.in_(record_ids),
            DiscoveredHospital.link_status == L.UNLINKED,
            DiscoveredHospital.name.is_not(None),
        )
    ).all()
    for record in records:
        origin = geography_point(record.latitude, record.longitude)
        distance = func.ST_Distance(Hospital.location, origin)
        candidates = db.execute(
            select(Hospital.id, Hospital.name, distance)
            .where(func.ST_DWithin(Hospital.location, origin, REVIEW_METRES))
            .order_by(distance, Hospital.id)
        ).all()
        decided = [
            (hospital_id, decide(record.name, name, metres), metres)
            for hospital_id, name, metres in candidates
        ]
        links = [d for d in decided if d[1] is MatchDecision.LINK]
        possible = [d for d in decided if d[1] is MatchDecision.POSSIBLE]
        if len(links) == 1:
            _apply(db, record, links[0][0], MatchDecision.LINK, links[0][2], counts)
        elif links:  # two registered hospitals look identical: a person decides
            _apply(db, record, links[0][0], MatchDecision.POSSIBLE, links[0][2], counts)
        elif possible:
            _apply(db, record, possible[0][0], MatchDecision.POSSIBLE, possible[0][2], counts)
    return counts


def link_for_hospital(
    db: Session, hospital_id: uuid.UUID, name: str, latitude: float, longitude: float
) -> LinkCounts:
    """After a hospital registers or changes its name or location: check nearby
    discovered records that are unlinked (or already flagged against this hospital)."""
    counts = LinkCounts()
    origin = geography_point(latitude, longitude)
    distance = func.ST_Distance(DiscoveredHospital.location, origin)
    rows = db.execute(
        select(DiscoveredHospital, distance)
        .where(
            func.ST_DWithin(DiscoveredHospital.location, origin, REVIEW_METRES),
            DiscoveredHospital.name.is_not(None),
            (DiscoveredHospital.link_status == L.UNLINKED)
            | (
                (DiscoveredHospital.link_status == L.POSSIBLE_DUPLICATE)
                & (DiscoveredHospital.candidate_hospital_id == hospital_id)
            ),
        )
        .order_by(distance, DiscoveredHospital.id)
    ).all()
    for record, metres in rows:
        decision = decide(record.name, name, metres)
        if decision is MatchDecision.DIFFERENT:
            if record.candidate_hospital_id == hospital_id:  # the name no longer matches
                record.link_status = L.UNLINKED
                record.candidate_hospital_id = None
            continue
        if record.link_status is L.POSSIBLE_DUPLICATE and decision is MatchDecision.POSSIBLE:
            continue  # already waiting for staff
        _apply(db, record, hospital_id, decision, metres, counts)
    return counts
