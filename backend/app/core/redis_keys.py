"""One place that builds every Redis key, so all keys share the configured prefix.

Development uses "hg:..." in Redis DB 0; the test suite uses another prefix and
database, so tests can delete their keys without touching development data.
"""

from app.core.config import get_settings


def redis_key(*parts: str) -> str:
    return ":".join((get_settings().redis_key_prefix, *parts))
