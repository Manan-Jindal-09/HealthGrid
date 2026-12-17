"""Process-wide logging setup."""

import logging
import re

# WebSocket tickets travel in the query string (browsers cannot set headers on a
# WebSocket). They are single-use and expire after 30 s, but they still never
# belong in log files: Uvicorn logs the full path of every WebSocket handshake.
_TICKET = re.compile(r"(ticket=)[^&\s\"']+")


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


def configure_logging(debug: bool) -> None:
    # Third-party libraries stay at INFO; only HealthGrid's own loggers go to
    # DEBUG in debug mode, so library chatter does not drown out app logs.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    logging.getLogger("healthgrid").setLevel(logging.DEBUG if debug else logging.INFO)
    # SQL echo is controlled by settings.sql_echo, not by DEBUG.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    redact = RedactTicketFilter()
    for name in ("uvicorn.error", "uvicorn.access", "uvicorn.websockets"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTicketFilter) for f in logger.filters):
            logger.addFilter(redact)
