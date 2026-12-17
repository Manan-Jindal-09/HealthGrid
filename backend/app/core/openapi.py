"""OpenAPI documentation helpers: the shared error body and per-endpoint error lists."""

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    """Every error uses this envelope: ``{"error": {"code", "message", "details"}}``."""

    error: ErrorDetail


_DESCRIPTIONS = {
    400: "Business rule violated (see error.code).",
    401: "Not signed in, or the access token is invalid/expired.",
    403: "Signed in, but this role or account may not do this.",
    404: "Not found (or not visible to you).",
    409: "Conflicts with the current state (duplicate, stale version, invalid status change).",
    422: "Validation failed (error.details lists the fields).",
    429: "Too many attempts.",
}


def errors(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """``responses=`` value documenting the listed error status codes."""
    return {
        code: {"model": ErrorResponse, "description": _DESCRIPTIONS[code]} for code in status_codes
    }
