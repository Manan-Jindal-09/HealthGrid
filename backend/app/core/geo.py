"""Shared geography helpers (WGS84 points stored as geography(Point, 4326))."""

from typing import Annotated, Any

from geoalchemy2.elements import WKTElement
from pydantic import BaseModel, Field
from sqlalchemy import func

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class GeoPointIn(BaseModel):
    latitude: Latitude
    longitude: Longitude


def point(latitude: float, longitude: float) -> WKTElement:
    """Value for a geography column. WKT order is (longitude latitude)."""
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


def geography_point(latitude: float, longitude: float) -> Any:
    """SQL expression for distance queries (bound as a parameter, never pasted into SQL)."""
    return func.ST_GeogFromText(f"SRID=4326;POINT({longitude:.7f} {latitude:.7f})")
