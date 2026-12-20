"""In-process registry of this worker's WebSocket connections.

Each worker has its own manager; Redis Pub/Sub fans every event out to all
workers, and each manager delivers to its local connections only.

Every connection gets a bounded outgoing queue and its own writer task, so a slow
or broken client never blocks delivery to others: if its queue overflows, that
connection is closed (it will reconnect and re-read state via REST).
"""

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from app.core.permissions import UserRole

logger = logging.getLogger("healthgrid.realtime")

QUEUE_SIZE = 100
CLOSE_SLOW_CONSUMER = 1013  # "try again later"


@dataclass(eq=False)
class Connection:
    websocket: WebSocket
    user_id: uuid.UUID
    role: UserRole
    hospital_id: uuid.UUID | None
    session_id: str
    token_version: int
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    channels: set[str] = field(default_factory=set)
    queue: asyncio.Queue[str | None] = field(default_factory=lambda: asyncio.Queue(QUEUE_SIZE))
    writer: asyncio.Task[None] | None = None


class ConnectionManager:
    def __init__(self, *, max_per_user: int = 5) -> None:
        self.max_per_user = max_per_user
        self._connections: dict[uuid.UUID, Connection] = {}
        self._by_channel: dict[str, set[uuid.UUID]] = {}
        self._by_user: dict[uuid.UUID, list[uuid.UUID]] = {}

    # ----- lifecycle -----

    def add(self, connection: Connection) -> Connection | None:
        """Register a connection. Returns the user's oldest connection if the per-user
        limit is exceeded (the caller closes it): many tabs never pile up sockets."""
        self._connections[connection.id] = connection
        owned = self._by_user.setdefault(connection.user_id, [])
        owned.append(connection.id)
        connection.writer = asyncio.create_task(self._write(connection))
        if len(owned) > self.max_per_user:
            return self._connections.get(owned[0])
        return None

    def remove(self, connection: Connection) -> None:
        if self._connections.pop(connection.id, None) is None:
            return
        for channel in connection.channels:
            members = self._by_channel.get(channel)
            if members is not None:
                members.discard(connection.id)
                if not members:
                    del self._by_channel[channel]
        connection.channels.clear()
        owned = self._by_user.get(connection.user_id, [])
        if connection.id in owned:
            owned.remove(connection.id)
        if not owned:
            self._by_user.pop(connection.user_id, None)
        if connection.writer is not None:
            connection.writer.cancel()

    def subscribe(self, connection: Connection, channel: str) -> None:
        connection.channels.add(channel)
        self._by_channel.setdefault(channel, set()).add(connection.id)

    def unsubscribe(self, connection: Connection, channel: str) -> None:
        connection.channels.discard(channel)
        members = self._by_channel.get(channel)
        if members is not None:
            members.discard(connection.id)
            if not members:
                del self._by_channel[channel]

    # ----- delivery -----

    def deliver(self, channels: list[str], message: str) -> int:
        """Queue ``message`` once per connection subscribed to ANY of ``channels``."""
        targets: set[uuid.UUID] = set()
        for channel in channels:
            targets |= self._by_channel.get(channel, set())
        for connection_id in targets:
            connection = self._connections.get(connection_id)
            if connection is not None:
                self.send(connection, message)
        return len(targets)

    def send(self, connection: Connection, message: str) -> None:
        try:
            connection.queue.put_nowait(message)
        except asyncio.QueueFull:
            logger.warning("Closing slow WebSocket consumer connection_id=%s", connection.id)
            self.remove(connection)
            asyncio.create_task(self._close(connection, CLOSE_SLOW_CONSUMER, "slow consumer"))

    async def _write(self, connection: Connection) -> None:
        try:
            while True:
                message = await connection.queue.get()
                if message is None:
                    return
                await connection.websocket.send_text(message)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - a dead socket must not affect anyone else
            logger.info("WebSocket send failed; dropping connection_id=%s", connection.id)
            self.remove(connection)

    @staticmethod
    async def _close(connection: Connection, code: int, reason: str) -> None:
        with contextlib.suppress(Exception):
            await connection.websocket.close(code=code, reason=reason)

    async def close_all(self, code: int = 1001, reason: str = "server shutting down") -> None:
        for connection in list(self._connections.values()):
            self.remove(connection)
            await self._close(connection, code, reason)

    # ----- introspection (tests, health) -----

    @property
    def connection_count(self) -> int:
        return len(self._connections)

    def channel_count(self, channel: str) -> int:
        return len(self._by_channel.get(channel, set()))
