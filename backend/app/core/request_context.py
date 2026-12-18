"""Per-request context: correlation id, access log, body-size limit (Stage 8).

A plain ASGI middleware (not ``@app.middleware("http")``), so it also sees WebSocket
handshakes and can wrap ``receive`` to enforce the body limit while the body streams in.
"""

import contextlib
import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import PayloadTooLargeError, build_error_response

access_logger = logging.getLogger("healthgrid.access")

# Read by the logging filter, so every log line of a request carries its id.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# Client address and user agent, for authentication audit events only (Stage 9).
client_var: ContextVar[tuple[str | None, str | None]] = ContextVar("client", default=(None, None))

# Accept a caller's id (e.g. nginx $request_id) only if it is short and plain.
_VALID_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def current_request_id() -> str:
    return request_id_var.get()


def current_client() -> tuple[str | None, str | None]:
    """(ip, user agent) of the current HTTP request; (None, None) outside a request."""
    return client_var.get()


def _client(scope: Scope) -> tuple[str | None, str | None]:
    # scope["client"] is the peer address; behind nginx uvicorn's --proxy-headers already
    # replaced it with the forwarded client address.
    peer = scope.get("client")
    agent = None
    for name, value in scope.get("headers", []):
        if name == b"user-agent":
            agent = value.decode("latin-1")[:200]
            break
    return (peer[0] if peer else None), agent


def _incoming_id(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name == b"x-request-id":
            candidate = value.decode("latin-1")
            if _VALID_ID.fullmatch(candidate):
                return candidate
            break
    return uuid.uuid4().hex


def _content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        request_id = _incoming_id(scope)
        token = request_id_var.set(request_id)
        client_token = client_var.set(_client(scope))
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
        else:
            await self._http(scope, receive, send, request_id)
        # Not reset when an exception escapes: Starlette's outermost error handler runs
        # after this middleware and still needs the id (each request has its own context).
        request_id_var.reset(token)
        client_var.reset(client_token)

    async def _http(self, scope: Scope, receive: Receive, send: Send, request_id: str) -> None:
        started = time.perf_counter()
        status_code = 500
        header = (b"x-request-id", request_id.encode("latin-1"))

        too_large = False

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if too_large:
                return  # the app's reply to a body cut short; ours (413) is sent below
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append(header)
                headers.append((b"x-content-type-options", b"nosniff"))
                message["headers"] = headers
            await send(message)

        received = 0

        async def limited_receive() -> Message:
            # Streamed bodies (no Content-Length) are counted as they arrive. The framework
            # turns the exception into its own error reply, which send_with_id discards.
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    too_large = True
                    raise PayloadTooLargeError(self.max_body_bytes)
            return message

        try:
            length = _content_length(scope)
            if length is not None and length > self.max_body_bytes:
                response = build_error_response(PayloadTooLargeError(self.max_body_bytes))
                await response(scope, receive, send_with_id)
                return
            with contextlib.suppress(PayloadTooLargeError):  # answered just below
                await self.app(scope, limited_receive, send_with_id)
            if too_large:
                too_large = False
                response = build_error_response(PayloadTooLargeError(self.max_body_bytes))
                await response(scope, receive, send_with_id)
        finally:
            # Path only: query strings can carry search text or a WebSocket ticket.
            access_logger.info(
                "%s %s %s %.1fms",
                scope.get("method", "-"),
                scope.get("path", "-"),
                status_code,
                (time.perf_counter() - started) * 1000,
                extra={
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
