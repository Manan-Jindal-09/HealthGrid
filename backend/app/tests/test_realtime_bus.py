"""Stage 5: Redis Pub/Sub bus, subscriber resilience and connection manager.

pytest-asyncio is not installed: async scenarios run inside ``asyncio.run``.
"""

import asyncio
import json
import uuid

import pytest
import redis

from app.core.config import get_settings
from app.core.permissions import UserRole
from app.realtime import channels, publisher
from app.realtime.manager import Connection, ConnectionManager
from app.realtime.schemas import BusMessage, EventEnvelope, EventType
from app.realtime.subscriber import RedisSubscriber


class FakeSocket:
    def __init__(self, *, fail: bool = False, delay: float = 0.0) -> None:
        self.sent: list[dict] = []
        self.closed: int | None = None
        self.fail = fail
        self.delay = delay

    async def send_text(self, text: str) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("socket gone")
        self.sent.append(json.loads(text))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = code


def _connection(socket: FakeSocket, user_id: uuid.UUID | None = None) -> Connection:
    return Connection(
        websocket=socket,  # type: ignore[arg-type]
        user_id=user_id or uuid.uuid4(),
        role=UserRole.PATIENT,
        hospital_id=None,
        session_id="s",
        token_version=0,
    )


def _bus(channel: str, event_id: uuid.UUID | None = None) -> str:
    envelope = EventEnvelope(event_type=EventType.RESOURCE_UPDATED, data={"x": 1})
    if event_id is not None:
        envelope.event_id = event_id
    return BusMessage(channels=[channel], envelope=envelope).model_dump_json()


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------


def test_channel_grammar() -> None:
    some = uuid.uuid4()
    assert channels.parse(f"request:{some}") == ("request", some)
    assert channels.parse(f"PUBLIC:HOSPITAL:{some}".lower()) == ("public:hospital", some)
    assert channels.parse("public:resources") == ("public:resources", None)
    for bad in ("request:1", "hgtest:rt:events", "user:*", f"hospital:{some}:x", "", "admin"):
        assert channels.parse(bad) is None, bad


# ---------------------------------------------------------------------------
# Manager
# ---------------------------------------------------------------------------


def test_manager_delivers_once_per_connection_and_cleans_up() -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        a, b = FakeSocket(), FakeSocket()
        ca, cb = _connection(a), _connection(b)
        manager.add(ca)
        manager.add(cb)
        manager.subscribe(ca, "public:resources")
        manager.subscribe(ca, "x")
        manager.subscribe(cb, "x")
        assert manager.deliver(["public:resources", "x"], '{"n": 1}') == 2
        await asyncio.sleep(0.05)
        assert a.sent == [{"n": 1}] and b.sent == [{"n": 1}]  # once, not twice
        manager.remove(ca)
        assert manager.channel_count("public:resources") == 0
        assert manager.channel_count("x") == 1
        manager.remove(cb)
        assert manager.connection_count == 0 and manager.channel_count("x") == 0

    asyncio.run(scenario())


def test_failed_socket_is_dropped_without_affecting_others() -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        broken, healthy = FakeSocket(fail=True), FakeSocket()
        cb, ch = _connection(broken), _connection(healthy)
        for c in (cb, ch):
            manager.add(c)
            manager.subscribe(c, "x")
        manager.deliver(["x"], '{"n": 1}')
        await asyncio.sleep(0.05)
        assert healthy.sent == [{"n": 1}]
        assert manager.connection_count == 1

    asyncio.run(scenario())


def test_slow_consumer_is_closed() -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        slow = FakeSocket(delay=10)
        connection = _connection(slow)
        manager.add(connection)
        manager.subscribe(connection, "x")
        for n in range(150):
            manager.deliver(["x"], json.dumps({"n": n}))
        await asyncio.sleep(0.05)
        assert slow.closed == 1013
        assert manager.connection_count == 0

    asyncio.run(scenario())


def test_per_user_connection_limit_returns_oldest() -> None:
    async def scenario() -> None:
        manager = ConnectionManager(max_per_user=2)
        user = uuid.uuid4()
        first = _connection(FakeSocket(), user)
        assert manager.add(first) is None
        assert manager.add(_connection(FakeSocket(), user)) is None
        assert manager.add(_connection(FakeSocket(), user)) is first
        await manager.close_all()
        assert manager.connection_count == 0

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Subscriber
# ---------------------------------------------------------------------------


def test_subscriber_drops_malformed_and_duplicate_messages() -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        socket = FakeSocket()
        connection = _connection(socket)
        manager.add(connection)
        manager.subscribe(connection, "public:resources")
        subscriber = RedisSubscriber(manager)
        assert subscriber.handle("not json") == 0
        assert subscriber.handle('{"channels": [], "envelope": {}}') == 0
        assert subscriber.handle('{"channels": ["x"], "envelope": {"event_type": "nope"}}') == 0
        event_id = uuid.uuid4()
        assert subscriber.handle(_bus("public:resources", event_id)) == 1
        assert subscriber.handle(_bus("public:resources", event_id)) == 0  # duplicate
        await asyncio.sleep(0.05)
        assert len(socket.sent) == 1
        assert socket.sent[0]["event_id"] == str(event_id)

    asyncio.run(scenario())


@pytest.mark.integration
def test_every_worker_receives_published_events(clean_state: None) -> None:
    """Two managers stand in for two Uvicorn workers sharing one Redis."""

    async def scenario() -> None:
        workers = []
        for _ in range(2):
            manager = ConnectionManager()
            socket = FakeSocket()
            connection = _connection(socket)
            manager.add(connection)
            manager.subscribe(connection, "public:resources")
            subscriber = RedisSubscriber(manager)
            subscriber.start()
            assert await subscriber.wait_ready()
            workers.append((subscriber, socket))
        await asyncio.sleep(0.1)  # SUBSCRIBE acknowledged
        assert publisher.publish(["public:resources"], EventType.RESOURCE_UPDATED, {"id": "r1"})
        for _ in range(50):
            if all(socket.sent for _, socket in workers):
                break
            await asyncio.sleep(0.05)
        for subscriber, socket in workers:
            assert [m["data"] for m in socket.sent] == [{"id": "r1"}]
            await subscriber.stop()

    asyncio.run(scenario())


@pytest.mark.integration
def test_subscriber_reconnects_after_redis_interruption(
    clean_state: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        socket = FakeSocket()
        connection = _connection(socket)
        manager.add(connection)
        manager.subscribe(connection, "public:resources")
        subscriber = RedisSubscriber(manager)
        real_client = subscriber._client
        calls = {"n": 0}

        def flaky_client():  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if calls["n"] == 1:  # first attempt: Redis "down" (closed port)
                import redis.asyncio as aioredis
                from redis.asyncio.retry import Retry
                from redis.backoff import NoBackoff

                return aioredis.Redis(
                    host="127.0.0.1",
                    port=1,
                    socket_connect_timeout=0.2,
                    retry=Retry(NoBackoff(), 0),
                )
            return real_client()

        monkeypatch.setattr(subscriber, "_client", flaky_client)
        subscriber.start()
        await asyncio.sleep(0.3)
        assert subscriber.connected is False  # degraded, app keeps running
        assert await subscriber.wait_ready(timeout=5)
        assert subscriber.connected is True and calls["n"] >= 2
        await asyncio.sleep(0.1)
        publisher.publish(["public:resources"], EventType.RESOURCE_UPDATED, {"after": "reconnect"})
        for _ in range(50):
            if socket.sent:
                break
            await asyncio.sleep(0.05)
        assert socket.sent and socket.sent[0]["data"] == {"after": "reconnect"}
        await subscriber.stop()

    asyncio.run(scenario())


def test_publish_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    down = redis.Redis(host=settings.redis_host, port=1, socket_connect_timeout=0.2)
    monkeypatch.setattr(publisher, "get_redis", lambda: down)
    assert publisher.publish(["public:resources"], EventType.RESOURCE_UPDATED, {}) is False
    assert publisher.publish([], EventType.RESOURCE_UPDATED, {}) is False


@pytest.mark.integration
def test_rest_keeps_working_when_redis_publish_fails(
    api, db, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    from app.tests.helpers import create_resource, hospital_with_admin

    hospital = hospital_with_admin(db, api)
    settings = get_settings()
    down = redis.Redis(host=settings.redis_host, port=1, socket_connect_timeout=0.2)
    monkeypatch.setattr(publisher, "get_redis", lambda: down)
    created = create_resource(api, hospital.admin)  # 201 although the event is lost
    assert created["available_quantity"] == 2


def test_websocket_tickets_are_redacted_from_server_logs() -> None:
    import logging

    from app.core.logging_config import RedactTicketFilter

    record = logging.LogRecord(
        "uvicorn.error", logging.INFO, __file__, 1,
        '%s - "WebSocket %s" [accepted]', ("127.0.0.1:5000", "/api/ws?ticket=abc_DEF-123"), None,
    )  # fmt: skip
    assert RedactTicketFilter().filter(record)
    assert "abc_DEF-123" not in record.getMessage()
    assert "ticket=[redacted]" in record.getMessage()
