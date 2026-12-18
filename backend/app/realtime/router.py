"""Real-time endpoints.

    POST /api/realtime/ticket   (Bearer)  -> single-use ticket, valid 30 s
    WS   /api/ws?ticket=...                -> event stream

Close codes sent to clients:
    4401 authentication required / session ended (get a new ticket after refresh)
    4403 origin not allowed (handshake refused before accept -> HTTP 403)
    4408 idle timeout (no ping)       4409 replaced by a newer connection
    4429 too many subscription attempts   1009 message too big
    1013 slow consumer / overloaded   1001 server shutting down
"""

import asyncio
import contextlib
import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from app.core import rate_limit
from app.core.config import get_settings
from app.core.openapi import errors
from app.core.security import AccessTokenClaims
from app.modules.auth.dependencies import CurrentUser, get_access_token_claims
from app.realtime import authorization
from app.realtime.manager import Connection, ConnectionManager
from app.realtime.schemas import ClientMessage, EventEnvelope, EventType

logger = logging.getLogger("healthgrid.realtime")
router = APIRouter(tags=["realtime"])

TICKET_LIMIT = (30, 60)  # per user per minute
SUBSCRIBE_LIMIT = 30  # attempts per connection per minute
MAX_ERRORS = 5


class TicketResponse(BaseModel):
    ticket: str
    expires_in: int
    websocket_path: str = "/api/ws"


@router.post(
    "/realtime/ticket",
    response_model=TicketResponse,
    summary="Get a single-use WebSocket ticket",
    responses=errors(401, 403, 429),
)
def issue_ticket(
    user: CurrentUser, claims: Annotated[AccessTokenClaims, Depends(get_access_token_claims)]
) -> TicketResponse:
    """Exchange the Bearer access token for a ticket usable ONCE within 30 seconds to
    open ``/api/ws?ticket=...``. The access and refresh tokens never go in a URL."""
    rate_limit.hit(
        "ws-ticket:user", str(user.id), limit=TICKET_LIMIT[0], window_seconds=TICKET_LIMIT[1]
    )
    ticket, ttl = authorization.issue_ticket(user, claims.session_id)
    return TicketResponse(ticket=ticket, expires_in=ttl)


def _allowed_origins() -> set[str]:
    settings = get_settings()
    return {o.rstrip("/") for o in settings.cors_origins} | {settings.frontend_url.rstrip("/")}


def _envelope(event_type: EventType, **data: object) -> str:
    return EventEnvelope(event_type=event_type, data=data).model_dump_json()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ticket: str | None = None) -> None:
    settings = get_settings()
    manager: ConnectionManager = websocket.app.state.realtime_manager
    origin = (websocket.headers.get("origin") or "").rstrip("/")
    if origin not in _allowed_origins():
        # Refused before the handshake completes: browsers see HTTP 403.
        await websocket.close(code=4403)
        return
    await websocket.accept()
    identity = await run_in_threadpool(authorization.authenticate_ticket, ticket)
    if identity is None:
        await websocket.send_text(
            _envelope(EventType.CONNECTION_ERROR, code="authentication_required",
                      message="Invalid or expired ticket. Request a new one.")
        )  # fmt: skip
        await websocket.close(code=4401, reason="authentication required")
        return

    connection = Connection(
        websocket=websocket,
        user_id=identity.user_id,
        role=identity.role,
        hospital_id=identity.hospital_id,
        session_id=identity.session_id,
        token_version=identity.token_version,
    )
    displaced = manager.add(connection)
    if displaced is not None:
        manager.remove(displaced)
        with contextlib.suppress(Exception):
            await displaced.websocket.close(code=4409, reason="replaced by a newer connection")
    for channel in authorization.default_channels(identity):
        manager.subscribe(connection, channel)
    subscriber = websocket.app.state.realtime_subscriber
    manager.send(
        connection,
        _envelope(
            EventType.CONNECTION_READY,
            connection_id=str(connection.id),
            role=identity.role.value,
            channels=sorted(connection.channels),
            heartbeat_seconds=settings.ws_heartbeat_seconds,
            freshness={
                "fresh_max_minutes": settings.resource_fresh_max_minutes,
                "aging_max_minutes": settings.resource_aging_max_minutes,
            },
            redis_connected=subscriber.connected,
        ),
    )
    logger.info("WebSocket connected connection_id=%s role=%s", connection.id, identity.role)

    close_code, close_reason = 1000, "bye"
    last_check = time.monotonic()
    window_start, attempts, error_count = time.monotonic(), 0, 0
    try:
        while True:
            try:
                message = await asyncio.wait_for(
                    websocket.receive(), timeout=settings.ws_idle_timeout_seconds
                )
            except TimeoutError:
                close_code, close_reason = 4408, "idle timeout"
                break
            if message["type"] == "websocket.disconnect":
                close_code = 0
                break
            raw = message.get("text")
            if raw is None or len(raw.encode()) > settings.ws_max_message_bytes:
                close_code, close_reason = 1009, "message too big or not text"
                break

            # >=: a threshold of 0 checks every message (time.monotonic() on Windows has
            # ~15.6 ms resolution, so elapsed time can be exactly 0).
            if time.monotonic() - last_check >= settings.ws_session_check_seconds:
                last_check = time.monotonic()
                if not await run_in_threadpool(authorization.still_valid, identity):
                    manager.send(connection, _envelope(
                        EventType.CONNECTION_ERROR, code="session_ended",
                        message="Your session has ended. Sign in again."))  # fmt: skip
                    close_code, close_reason = 4401, "session ended"
                    break

            try:
                client = ClientMessage.model_validate_json(raw)
            except ValidationError:
                error_count += 1
                manager.send(connection, _envelope(
                    EventType.CONNECTION_ERROR, code="malformed_message",
                    message="Expected {type: subscribe|unsubscribe|ping, channel?}."))  # fmt: skip
                if error_count >= MAX_ERRORS:
                    close_code, close_reason = 4400, "too many malformed messages"
                    break
                continue

            if client.type == "ping":
                manager.send(connection, _envelope(EventType.PONG))
                continue
            channel = (client.channel or "").strip().lower()
            if client.type == "unsubscribe":
                if channel not in authorization.default_channels(identity):
                    manager.unsubscribe(connection, channel)
                continue

            # subscribe
            if time.monotonic() - window_start > 60:
                window_start, attempts = time.monotonic(), 0
            attempts += 1
            if attempts > SUBSCRIBE_LIMIT:
                close_code, close_reason = 4429, "too many subscription attempts"
                break
            if channel in connection.channels:
                manager.send(
                    connection, _envelope(EventType.SUBSCRIPTION_CONFIRMED, channel=channel)
                )
                continue
            allowed = len(
                connection.channels
            ) < settings.ws_max_subscriptions and await run_in_threadpool(
                authorization.can_subscribe, identity, channel
            )
            if allowed:
                manager.subscribe(connection, channel)
                manager.send(
                    connection, _envelope(EventType.SUBSCRIPTION_CONFIRMED, channel=channel)
                )
            else:
                rejected = _envelope(
                    EventType.SUBSCRIPTION_REJECTED, channel=channel, code="not_allowed"
                )
                manager.send(connection, rejected)
    except Exception:  # noqa: BLE001 - never leak details; log and close
        logger.exception("WebSocket error connection_id=%s", connection.id)
        close_code, close_reason = 1011, "internal error"
    finally:
        # Let queued messages (e.g. the session-ended notice) go out first.
        with contextlib.suppress(Exception):
            await asyncio.wait_for(_drain(connection), timeout=1.0)
        manager.remove(connection)
        if close_code:
            with contextlib.suppress(Exception):
                await websocket.close(code=close_code, reason=close_reason)
        logger.info("WebSocket closed connection_id=%s code=%s", connection.id, close_code)


async def _drain(connection: Connection) -> None:
    while not connection.queue.empty():
        await asyncio.sleep(0.01)
