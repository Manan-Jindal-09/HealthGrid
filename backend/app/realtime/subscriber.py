"""Background task: read events from Redis Pub/Sub and hand them to the manager.

- Reconnects with capped exponential backoff when Redis goes away (REST keeps
  working meanwhile; ``connected`` reports the degraded state).
- Validates every message against ``BusMessage``; malformed ones are dropped.
- Drops duplicates by ``event_id`` (bounded memory).
"""

import asyncio
import contextlib
import logging
import random
from collections import OrderedDict

import redis.asyncio as aioredis
from pydantic import ValidationError
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.redis_client import redis_password
from app.realtime.manager import ConnectionManager
from app.realtime.publisher import bus_channel
from app.realtime.schemas import BusMessage

logger = logging.getLogger("healthgrid.realtime")

SEEN_EVENTS = 2000


class RedisSubscriber:
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self.connected = False
        self.delivered = 0
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()

    def _client(self) -> aioredis.Redis:
        settings = get_settings()
        return aioredis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            db=settings.redis_db,
            password=redis_password(),
            decode_responses=True,
            socket_connect_timeout=settings.redis_timeout_seconds,
            # No library retries: this loop has its own backoff and must notice
            # an outage quickly (the default policy stalls ~7 s per attempt).
            retry=Retry(NoBackoff(), 0),
            health_check_interval=30,
        )

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="realtime-subscriber")

    async def wait_ready(self, timeout: float = 5.0) -> bool:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._ready.wait(), timeout)
        return self._ready.is_set()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        self.connected = False

    def handle(self, raw: str) -> int:
        """Validate, de-duplicate and deliver one bus message. Returns recipients."""
        try:
            message = BusMessage.model_validate_json(raw)
        except ValidationError:
            logger.warning("Dropped malformed real-time message")
            return 0
        event_id = str(message.envelope.event_id)
        if event_id in self._seen:
            return 0
        self._seen[event_id] = None
        if len(self._seen) > SEEN_EVENTS:
            self._seen.popitem(last=False)
        count = self.manager.deliver(message.channels, message.envelope.model_dump_json())
        self.delivered += count
        return count

    async def _run(self) -> None:
        attempt = 0
        while True:
            client = self._client()
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.subscribe(bus_channel())
                self.connected = True
                self._ready.set()
                if attempt:
                    logger.info("Real-time subscriber reconnected to Redis")
                attempt = 0
                while True:
                    message = await pubsub.get_message(timeout=1.0)
                    if message is not None and message.get("type") == "message":
                        self.handle(message["data"])
            except asyncio.CancelledError:
                raise
            except (RedisError, OSError):
                self.connected = False
                attempt += 1
                delay = min(30.0, 0.5 * 2 ** min(attempt, 6)) * random.uniform(0.8, 1.2)
                logger.warning("Real-time subscriber lost Redis; retrying in %.1fs", delay)
                await asyncio.sleep(delay)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
                with contextlib.suppress(Exception):
                    await client.aclose()
