"""Overpass API client (OpenStreetMap). https://wiki.openstreetmap.org/wiki/Overpass_API

- The query is built only from validated numbers (no user text reaches it).
- One POST per call to ``OVERPASS_API_URL``, with a timeout and an identifying User-Agent.
- Retries only on timeouts, connection errors, 429 and 5xx, with exponential backoff
  (1 s, 2 s, ...), at most ``OVERPASS_MAX_RETRIES`` times.
- Never raises: the caller gets ``OverpassResult(ok=False, error=...)`` and falls back to
  stored data. Logs say which area tile and what failed, never a patient's location.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from app.core.config import get_settings
from app.modules.discovery.normalization import NormalizedHospital, parse_overpass

logger = logging.getLogger("healthgrid.discovery")

MAX_RESPONSE_BYTES = 20_000_000
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

# Patched in tests so retries do not wait.
_sleep = time.sleep


@dataclass(frozen=True)
class OverpassResult:
    ok: bool
    hospitals: list[NormalizedHospital] = field(default_factory=list)
    error: str | None = None
    attempts: int = 0


def build_query(latitude: float, longitude: float, radius_m: int, timeout_s: int) -> str:
    """Hospitals (``amenity=hospital`` or ``healthcare=hospital``) around a point.
    ``nwr`` covers nodes, ways and relations; ``out center`` gives ways and relations a
    point; ``meta`` adds the last edit time (editor names are dropped when parsing)."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordinates out of range.")
    if not (1 <= radius_m <= 100_000):
        raise ValueError("Radius out of range.")
    around = f"around:{int(radius_m)},{latitude:.4f},{longitude:.4f}"
    return (
        f"[out:json][timeout:{int(timeout_s)}];"
        "("
        f'nwr({around})["amenity"="hospital"];'
        f'nwr({around})["healthcare"="hospital"];'
        ");"
        "out center tags meta;"
    )


def _post(url: str, query: str, timeout: float, user_agent: str) -> Any:
    request = Request(
        url,
        data=urlencode({"data": query}).encode(),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": user_agent,
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked by caller
        return json.loads(response.read(MAX_RESPONSE_BYTES))


def fetch_hospitals(
    latitude: float, longitude: float, radius_m: int, *, tile: str
) -> OverpassResult:
    settings = get_settings()
    url = settings.overpass_api_url
    if urlsplit(url).scheme not in ("http", "https"):
        return OverpassResult(ok=False, error="invalid_url")
    # Server-side limit inside the query; the client waits a little longer than that.
    server_timeout = max(1, int(settings.overpass_timeout_seconds))
    client_timeout = settings.overpass_timeout_seconds * 1.25
    query = build_query(latitude, longitude, radius_m, server_timeout)
    attempts = 0
    error = "unknown"
    for attempt in range(settings.overpass_max_retries + 1):
        attempts = attempt + 1
        try:
            payload = _post(
                url,
                query,
                client_timeout,
                settings.overpass_user_agent,
            )
            hospitals = parse_overpass(payload)
            logger.info(
                "Overpass refresh ok tile=%s hospitals=%d attempts=%d",
                tile,
                len(hospitals),
                attempts,
            )
            return OverpassResult(ok=True, hospitals=hospitals, attempts=attempts)
        except HTTPError as exc:
            error = f"http_{exc.code}"
            retry = exc.code in RETRY_STATUS
        except (URLError, TimeoutError, OSError) as exc:
            error = "timeout" if isinstance(exc, TimeoutError) else "connection"
            retry = True
        except ValueError:
            error = "invalid_response"  # bad JSON or not an Overpass document
            retry = False
        if not retry or attempt == settings.overpass_max_retries:
            break
        _sleep(2**attempt)
    logger.warning("Overpass refresh failed tile=%s error=%s attempts=%d", tile, error, attempts)
    return OverpassResult(ok=False, error=error, attempts=attempts)
