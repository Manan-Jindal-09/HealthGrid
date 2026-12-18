"""Hospitals discovered from external public map data (Part 10).

A discovered hospital is a facility found in an external source (OpenStreetMap through the
Overpass API, or the synthetic demo source). It needs no HealthGrid registration to be shown
to patients. It never has HealthGrid resource data, cannot receive emergency requests, and
is never shown as verified.

Identity
--------
``(source, external_id)`` is unique. OpenStreetMap node, way and relation ids are separate
namespaces, so the external id keeps the element type: ``osm:node:123``, ``osm:way:123``,
``osm:relation:123``.

Link to a registered hospital
-----------------------------
``linked_hospital_id`` points to the registered ``hospitals`` row for the same facility.
A record linked to an approved, active partner is not listed separately (one listing per
facility). Linking is conservative (``modules/discovery/deduplication.py``). Uncertain
matches get ``link_status = possible_duplicate`` and ``candidate_hospital_id``, and only
verification staff can confirm or dismiss them.

Freshness
---------
``last_seen_at`` is the last successful refresh that returned the record.
``removed_from_source_at`` is set when a successful refresh of an area that contains the
record no longer returns it. Such records are hidden from patients.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class DiscoverySource(StrEnum):
    OPENSTREETMAP = "openstreetmap"
    SYNTHETIC = "synthetic"  # demo and test data only (is_simulated = true)


class DiscoveryLinkStatus(StrEnum):
    UNLINKED = "unlinked"
    LINKED = "linked"  # same facility as linked_hospital_id
    POSSIBLE_DUPLICATE = "possible_duplicate"  # waiting for verification staff
    NOT_DUPLICATE = "not_duplicate"  # staff decided: keep separate from candidate


class DiscoveredHospital(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "discovered_hospitals"

    source: Mapped[DiscoverySource] = mapped_column(
        Enum(DiscoverySource, name="discovery_source", values_callable=enum_values),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(80), nullable=False)
    # NULL when the source has no name: shown as "name not recorded", never invented.
    name: Mapped[str | None] = mapped_column(String(200))
    normalized_name: Mapped[str | None] = mapped_column(String(200), index=True)
    location: Mapped[WKBElement] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=False
    )
    address: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    postcode: Mapped[str | None] = mapped_column(String(16))
    # Public contact details only as mapped in the source.
    phone: Mapped[str | None] = mapped_column(String(64))
    website: Mapped[str | None] = mapped_column(String(255))
    facility_type: Mapped[str] = mapped_column(String(40), nullable=False, default="hospital")
    # The source's own emergency tag: "yes", "no", or NULL (unknown).
    emergency: Mapped[str | None] = mapped_column(String(16))
    specialties: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    operator_type: Mapped[str | None] = mapped_column(String(40))
    # Whitelisted source tags, for provenance (never patient data).
    external_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # 0-100: how complete the public record is (name, address, contact...). Not accuracy,
    # not HealthGrid verification.
    data_quality: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    removed_from_source_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    link_status: Mapped[DiscoveryLinkStatus] = mapped_column(
        Enum(DiscoveryLinkStatus, name="discovery_link_status", values_callable=enum_values),
        nullable=False,
        default=DiscoveryLinkStatus.UNLINKED,
        server_default=DiscoveryLinkStatus.UNLINKED.value,
        index=True,
    )
    linked_hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("hospitals.id", ondelete="SET NULL"), index=True
    )
    candidate_hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("hospitals.id", ondelete="SET NULL"), index=True
    )
    # "automatic" or "verification_staff"
    link_method: Mapped[str | None] = mapped_column(String(32))
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    linked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    # Flagged by verification staff (e.g. closed, not a hospital): still listed, with a warning.
    is_disputed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    latitude: Mapped[float] = column_property(func.ST_Y(func.geometry(location)))
    longitude: Mapped[float] = column_property(func.ST_X(func.geometry(location)))

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_discovered_hospitals_source_external"),
        CheckConstraint(
            "link_status <> 'linked' OR linked_hospital_id IS NOT NULL", name="linked_has_hospital"
        ),
        CheckConstraint(
            "link_status <> 'possible_duplicate' OR candidate_hospital_id IS NOT NULL",
            name="possible_duplicate_has_candidate",
        ),
        CheckConstraint("data_quality BETWEEN 0 AND 100", name="data_quality_range"),
        CheckConstraint(
            "source <> 'synthetic' OR is_simulated", name="synthetic_source_is_simulated"
        ),
        Index("ix_discovered_hospitals_visible", "removed_from_source_at", "is_disputed"),
    )
