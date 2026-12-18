"""Process-wide logging setup.

``LOG_FORMAT=text`` (development) or ``json`` (production: one JSON object per line).
Every record carries the request id of the request it belongs to (``-`` outside requests).
"""

import json
import logging
import re
from datetime import UTC, datetime

# WebSocket tickets travel in the query string (browsers cannot set headers on a
# WebSocket). They are single-use and expire after 30 s, but they still never
# belong in log files: Uvicorn logs the full path of every WebSocket handshake.
_TICKET = re.compile(r"(ticket=)[^&\s\"']+")

# Structured fields some log calls attach through ``extra=``.
_EXTRA_FIELDS = ("method", "path", "status", "duration_ms")


class RedactTicketFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(
                _TICKET.sub(r"\1[redacted]", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        if isinstance(record.msg, str) and "ticket=" in record.msg:
            record.msg = _TICKET.sub(r"\1[redacted]", record.msg)
        return True


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        from app.core.request_context import current_request_id

        record.request_id = current_request_id()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        for field in _EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


TEXT_FORMAT = "%(asctime)s %(levelname)-8s %(name)s [%(request_id)s] %(message)s"


def configure_logging(debug: bool, level: str = "INFO", fmt: str = "text") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if fmt == "json" else logging.Formatter(TEXT_FORMAT))
    # Handler filters run for records from every logger (logger filters do not propagate).
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactTicketFilter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_healthgrid", False):
            root.removeHandler(existing)
    handler._healthgrid = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    # Third-party libraries stay at INFO; only HealthGrid's own loggers follow LOG_LEVEL
    # (or DEBUG in debug mode), so library chatter does not drown out app logs.
    logging.getLogger("healthgrid").setLevel("DEBUG" if debug else level)
    # SQL echo is controlled by settings.sql_echo, not by DEBUG.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    # healthgrid.access logs each request once (path without query string).
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    redact = RedactTicketFilter()
    for name in ("uvicorn.error", "uvicorn.access", "uvicorn.websockets"):
        logger = logging.getLogger(name)
        # Uvicorn's own handlers bypass the root handler: keep redacting there too.
        if not any(isinstance(f, RedactTicketFilter) for f in logger.filters):
            logger.addFilter(redact)
