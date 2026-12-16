"""Aggregates every module router under the API prefix (/api).

Versioning: the current API is version 1, served at /api/* and announced in
the ``X-API-Version`` response header and the OpenAPI document. A future
breaking change would be mounted as a separate router at /api/v2 without
touching existing clients.

Each new module adds exactly one ``include_router`` line here.
"""

from fastapi import APIRouter

from app.modules.health.router import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
