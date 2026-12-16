"""Process-wide logging setup."""

import logging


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
