"""Turn external map data into HealthGrid's discovered-hospital shape (pure, no I/O).

OpenStreetMap elements come from the Overpass API (``out center tags meta``):

- node:     ``{"type": "node", "id": 1, "lat": .., "lon": .., "tags": {...}}``
- way:      ``{"type": "way", "id": 2, "center": {"lat": .., "lon": ..}, "tags": {...}}``
- relation: like a way (``center`` computed by Overpass)

Rules
-----
- Only elements tagged ``amenity=hospital`` or ``healthcare=hospital`` are kept (clinics,
  pharmacies and doctors are not hospitals and are not shown as hospitals).
- Elements without usable coordinates are dropped. A missing name stays ``None``.
- Nothing is invented: unknown values stay ``None``. Only whitelisted tags are kept,
  and editor details (user names, uids) are never stored.
- ``external_id`` keeps the OSM element type: node, way and relation ids are separate
  namespaces (``osm:way:123`` is not ``osm:node:123``).
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

OSM_TYPES = ("node", "way", "relation")
HOSPITAL_TAGS = (("amenity", "hospital"), ("healthcare", "hospital"))
# Elements marked as no longer in use are not hospitals any more.
LIFECYCLE_EXCLUDE = ("disused", "abandoned", "demolished", "construction")

# Tags kept for provenance. Everything else (including mapper identities) is dropped.
KEPT_TAGS = frozenset(
    {
        "name",
        "name:en",
        "official_name",
        "operator",
        "operator:type",
        "amenity",
        "healthcare",
        "healthcare:speciality",
        "emergency",
        "opening_hours",
        "beds",
        "ref",
        "wikidata",
        "addr:full",
        "addr:housenumber",
        "addr:street",
        "addr:suburb",
        "addr:district",
        "addr:city",
        "addr:state",
        "addr:postcode",
        "addr:country",
        "phone",
        "contact:phone",
        "website",
        "contact:website",
    }
)

# Words that do not identify a facility. Deliberately short: words like "medical",
# "centre" or a city name stay, so different facilities keep different names.
GENERIC_NAME_WORDS = frozenset(
    {"hospital", "hospitals", "the", "pvt", "ltd", "private", "limited", "and"}
)

MAX_SPECIALTIES = 15


@dataclass(frozen=True)
class NormalizedHospital:
    source: str
    external_id: str
    name: str | None
    normalized_name: str | None
    latitude: float
    longitude: float
    address: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    postcode: str | None = None
    phone: str | None = None
    website: str | None = None
    facility_type: str = "hospital"
    emergency: str | None = None
    specialties: tuple[str, ...] = ()
    operator_type: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)
    data_quality: int = 0
    source_updated_at: datetime | None = None


def name_tokens(name: str | None) -> tuple[str, ...]:
    """Lower-case words of a name without accents, punctuation or generic words."""
    if not name:
        return ()
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = text.replace("&", " and ")
    words = re.findall(r"[a-z0-9]+", text)
    return tuple(word for word in words if word not in GENERIC_NAME_WORDS)


def normalize_name(name: str | None) -> str | None:
    tokens = name_tokens(name)
    return " ".join(tokens) or None


def _clean(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value[:limit] if value else None


def _first(value: str | None, limit: int) -> str | None:
    """OSM allows several values separated by ';'. Keep the first one."""
    return _clean(value.split(";")[0], limit) if value else None


def _website(tags: dict[str, Any]) -> str | None:
    url = _first(tags.get("website") or tags.get("contact:website"), 255)
    if url and re.match(r"^https?://", url, re.IGNORECASE):
        return url
    return None  # never a javascript: or other scheme


def _address(tags: dict[str, Any]) -> str | None:
    if tags.get("addr:full"):
        return _clean(tags["addr:full"], 300)
    street = " ".join(
        part for part in (tags.get("addr:housenumber"), tags.get("addr:street")) if part
    )
    parts = [p for p in (street, tags.get("addr:suburb")) if p]
    return _clean(", ".join(parts), 300) if parts else None


def _is_hospital(tags: dict[str, Any]) -> bool:
    if not any(tags.get(key) == value for key, value in HOSPITAL_TAGS):
        return False
    return not any(str(tags.get(word, "")).lower() == "yes" for word in LIFECYCLE_EXCLUDE)


def _coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    if element.get("type") == "node":
        lat, lon = element.get("lat"), element.get("lon")
    else:
        center = element.get("center") or {}
        lat, lon = center.get("lat"), center.get("lon")
    if not isinstance(lat, int | float) or not isinstance(lon, int | float):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return float(lat), float(lon)


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def data_quality(hospital: NormalizedHospital) -> int:
    """0-100: how complete the public record is. Not accuracy, not verification."""
    score = 0
    score += 30 if hospital.name else 0
    score += 20 if hospital.address else 0
    score += 10 if hospital.city else 0
    score += 15 if hospital.phone else 0
    score += 10 if hospital.website else 0
    score += 10 if hospital.emergency else 0
    score += 5 if hospital.specialties else 0
    return score


def normalize_osm_element(element: dict[str, Any]) -> NormalizedHospital | None:
    """One OSM element, or None if it is not a usable hospital record."""
    osm_type, osm_id = element.get("type"), element.get("id")
    if osm_type not in OSM_TYPES or not isinstance(osm_id, int) or osm_id <= 0:
        return None
    tags = element.get("tags") or {}
    if not isinstance(tags, dict) or not _is_hospital(tags):
        return None
    coordinates = _coordinates(element)
    if coordinates is None:
        return None
    name = _clean(tags.get("name") or tags.get("name:en") or tags.get("official_name"), 200)
    emergency = str(tags.get("emergency", "")).lower()
    specialties = tuple(
        dict.fromkeys(
            s.strip().lower()[:40]
            for s in str(tags.get("healthcare:speciality", "")).split(";")
            if s.strip()
        )
    )[:MAX_SPECIALTIES]
    postcode = _clean(tags.get("addr:postcode"), 16)
    hospital = NormalizedHospital(
        source="openstreetmap",
        external_id=f"osm:{osm_type}:{osm_id}",
        name=name,
        normalized_name=normalize_name(name),
        latitude=coordinates[0],
        longitude=coordinates[1],
        address=_address(tags),
        city=_clean(tags.get("addr:city") or tags.get("addr:district"), 100),
        state=_clean(tags.get("addr:state"), 100),
        country=_clean(tags.get("addr:country"), 100),
        postcode=postcode,
        phone=_first(tags.get("phone") or tags.get("contact:phone"), 64),
        website=_website(tags),
        emergency=emergency if emergency in ("yes", "no") else None,
        specialties=specialties,
        operator_type=_clean(tags.get("operator:type"), 40),
        metadata={k: str(v)[:200] for k, v in tags.items() if k in KEPT_TAGS},
        source_updated_at=_timestamp(element.get("timestamp")),
    )
    return _with_quality(hospital)


def _with_quality(hospital: NormalizedHospital) -> NormalizedHospital:
    return NormalizedHospital(**{**hospital.__dict__, "data_quality": data_quality(hospital)})


def parse_overpass(payload: Any) -> list[NormalizedHospital]:
    """All usable hospitals in an Overpass JSON response, one per external id."""
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise ValueError("Not an Overpass JSON response.")
    seen: dict[str, NormalizedHospital] = {}
    for element in payload["elements"]:
        if isinstance(element, dict):
            hospital = normalize_osm_element(element)
            if hospital is not None:
                seen.setdefault(hospital.external_id, hospital)
    return list(seen.values())
