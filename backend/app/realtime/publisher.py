"""Publish domain events to Redis Pub/Sub.

Call ONLY after ``db.commit()`` succeeded, so an event never describes a change
that was rolled back. Publishing is best effort: Redis Pub/Sub is not durable, a
failure is logged and never breaks the HTTP request. Clients recover missed
events by re-reading REST endpoints after reconnecting.
"""

import logging
from collections.abc import Iterable
from typing import Any

from redis.exceptions import RedisError

from app.core.redis_client import get_redis
from app.core.redis_keys import redis_key
from app.realtime.schemas import BusMessage, EventEnvelope, EventType

logger = logging.getLogger("healthgrid.realtime")


def bus_channel() -> str:
    """The single Redis channel carrying all events (prefix keeps tests isolated)."""
    return redis_key("rt", "events")


def publish(channels: Iterable[str], event_type: EventType, data: dict[str, Any]) -> bool:
    targets = sorted(set(channels))
    if not targets:
        return False
    message = BusMessage(channels=targets, envelope=EventEnvelope(event_type=event_type, data=data))
    try:
        get_redis().publish(bus_channel(), message.model_dump_json())
    except RedisError:
        # Never log the payload: it may contain request details.
        logger.warning("Real-time event not published (Redis unavailable) type=%s", event_type)
        return False
    logger.debug("Published %s to %d channel(s)", event_type, len(targets))
    return True
