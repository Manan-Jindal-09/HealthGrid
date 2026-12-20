"""HealthGrid FastAPI application entry point.

Run from the ``backend`` directory:
    uvicorn app.main:app --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api_router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.redis_client import close_redis
from app.core.request_context import RequestContextMiddleware
from app.database.connection import engine
from app.modules.health.router import root_router
from app.realtime.manager import ConnectionManager
from app.realtime.subscriber import RedisSubscriber

logger = logging.getLogger("healthgrid")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.environment
    )
    # Real-time: one connection manager and one Redis subscriber per worker process.
    manager = ConnectionManager(max_per_user=settings.ws_max_connections_per_user)
    subscriber = RedisSubscriber(manager)
    app.state.realtime_manager = manager
    app.state.realtime_subscriber = subscriber
    subscriber.start()
    yield
    await manager.close_all()
    await subscriber.stop()
    close_redis()
    engine.dispose()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.debug, settings.log_level, settings.log_format)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Unified Healthcare Resource Intelligence & Emergency Coordination Platform. "
            "All hospital, patient and ambulance data in development is synthetic."
        ),
        # Off in production unless API_DOCS_ENABLED=true.
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,  # the refresh token travels in an HttpOnly cookie
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        # X-Requested-With is the anti-CSRF header required by login/refresh/logout.
        # Idempotency-Key lets a retried emergency request return the original one.
        allow_headers=["Authorization", "Content-Type", "X-Requested-With", "Idempotency-Key"],
        expose_headers=["X-API-Version", "Retry-After", "X-Request-ID"],
    )

    @app.middleware("http")
    async def add_api_version_header(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-API-Version"] = settings.api_version
        return response

    # Added last = outermost: request id, access log and body limit cover every response,
    # CORS preflights and errors included.
    app.add_middleware(RequestContextMiddleware, max_body_bytes=settings.max_request_body_bytes)

    register_exception_handlers(app)
    app.include_router(root_router)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
