"""HTTP-side session security: the refresh-token cookie and CSRF protection.

(Cryptographic primitives such as hashing and JWTs live in ``app/core/security.py``.)

Refresh cookie
--------------
* ``HttpOnly``: JavaScript cannot read it, so an XSS bug cannot steal it.
* ``SameSite=Strict``: the browser does not attach it to requests started by
  other sites.
* ``Path=/api/auth``: it is only sent to the auth endpoints (refresh, logout),
  not with every API call.
* ``Secure`` outside development: only sent over HTTPS.

CSRF (cross-site request forgery)
---------------------------------
A cookie is sent automatically by the browser, so endpoints that trust the
cookie (refresh, logout) and login (which sets it) also require:

1. ``X-Requested-With: XMLHttpRequest``. An HTML form on another site cannot
   set custom headers, and cross-origin JavaScript that sets one must first pass
   a CORS preflight, which our CORS policy refuses for unknown origins.
2. When the browser sends an ``Origin`` header, it must be an allowed frontend
   origin or the API's own origin.
"""

import time
from typing import Annotated

from fastapi import Header, Request, Response

from app.core.config import get_settings
from app.core.exceptions import PermissionDeniedError

CSRF_HEADER = "X-Requested-With"
CSRF_HEADER_VALUE = "XMLHttpRequest"


def set_refresh_cookie(
    response: Response, token: str, *, expires_at_ms: int, persistent: bool
) -> None:
    settings = get_settings()
    # persistent=False -> no Max-Age: a browser-session cookie, deleted when the browser closes.
    max_age = max(int(expires_at_ms / 1000 - time.time()), 0) if persistent else None
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        max_age=max_age,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.refresh_cookie_is_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.refresh_cookie_is_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def read_refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(get_settings().refresh_cookie_name)


def _allowed_origins(request: Request) -> set[str]:
    settings = get_settings()
    origins = {origin.rstrip("/") for origin in settings.cors_origins}
    origins.add(settings.frontend_url.rstrip("/"))
    # The API's own origin (e.g. Swagger UI at /docs) is same-origin by definition.
    host = request.headers.get("host")
    if host:
        origins.add(f"{request.url.scheme}://{host}")
    return origins


def require_csrf_header(
    request: Request,
    x_requested_with: Annotated[
        str | None,
        Header(
            description="Anti-CSRF header. Must be exactly `XMLHttpRequest`.",
            examples=[CSRF_HEADER_VALUE],
        ),
    ] = None,
) -> None:
    """FastAPI dependency guarding the cookie-based endpoints against CSRF."""
    if x_requested_with != CSRF_HEADER_VALUE:
        raise PermissionDeniedError(
            f"Missing or invalid {CSRF_HEADER} header.", code="csrf_check_failed"
        )
    origin = request.headers.get("origin")
    if origin is not None and origin.rstrip("/") not in _allowed_origins(request):
        raise PermissionDeniedError("Request origin is not allowed.", code="csrf_check_failed")
