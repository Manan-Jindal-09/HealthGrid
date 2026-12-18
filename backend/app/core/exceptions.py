"""Consistent JSON error responses for the whole API.

Every error leaves the API in the same shape:

    {"error": {"code": "not_found", "message": "...", "details": ...}}

Modules raise ``AppError`` (or a subclass) for expected business errors.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("healthgrid.errors")


class AppError(Exception):
    """Base class for expected, user-facing application errors.

    ``code`` is a stable machine-readable identifier the frontend can switch on;
    pass ``code=`` to refine it (e.g. "token_expired" instead of "unauthorized").
    """

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers
        if code is not None:
            self.code = code


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"


class UnauthorizedError(AppError):
    """401: missing, invalid or expired credentials. Tells clients to use a Bearer token."""

    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"

    def __init__(self, message: str, *, code: str | None = None, details: Any = None) -> None:
        super().__init__(
            message, code=code, details=details, headers={"WWW-Authenticate": "Bearer"}
        )


class ValidationFailedError(AppError):
    """422 for business validation that needs data from the database, in the same
    shape as request validation errors."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "validation_error"

    def __init__(self, message: str, *, field: str = "body") -> None:
        super().__init__(
            "Request validation failed.", details=[{"field": field, "message": message}]
        )


class RateLimitExceededError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_requests"

    def __init__(self, *, retry_after_seconds: int) -> None:
        super().__init__(
            "Too many attempts. Please wait before trying again.",
            details={"retry_after_seconds": retry_after_seconds},
            headers={"Retry-After": str(retry_after_seconds)},
        )


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "payload_too_large"

    def __init__(self, limit_bytes: int) -> None:
        super().__init__("The request body is too large.", details={"max_bytes": limit_bytes})


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


def _error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return {"error": body}


def build_error_response(exc: AppError) -> JSONResponse:
    """The JSON error response for an AppError. Routers use it directly when they
    must also change the response, e.g. clear a cookie on a failed refresh."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc.code, exc.message, exc.details),
        headers=exc.headers,
    )


_HTTP_STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    429: "too_many_requests",
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return build_error_response(exc)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(code, str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Only the field path and message are returned. The rejected input is never
        # echoed back, so a mistyped password cannot leak into responses or logs.
        details = [
            {
                "field": ".".join(str(part) for part in err["loc"]),
                "message": str(err["msg"]).removeprefix("Value error, "),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_body("validation_error", "Request validation failed.", details),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Log the full traceback server-side; never leak internals to clients.
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        from app.core.request_context import current_request_id

        # The request id lets support find the server-side log line; nothing else leaks.
        request_id = current_request_id()
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_body(
                "internal_error", "An unexpected error occurred.", {"request_id": request_id}
            ),
            headers={"X-Request-ID": request_id},
        )
