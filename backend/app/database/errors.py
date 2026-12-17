"""Helpers to turn database constraint violations into clear API errors."""

from sqlalchemy.exc import IntegrityError


def violated_constraint(exc: IntegrityError) -> str | None:
    """Name of the constraint PostgreSQL reported (psycopg 3 exposes it in ``diag``)."""
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
