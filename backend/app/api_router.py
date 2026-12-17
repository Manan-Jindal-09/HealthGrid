"""Aggregates every module router under the API prefix (/api).

Versioning: the current API is version 1, served at /api/* and announced in
the ``X-API-Version`` response header and the OpenAPI document. A future
breaking change would be mounted as a separate router at /api/v2 without
touching existing clients.

Each new module adds exactly one ``include_router`` line here.
"""

from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.health.router import router as health_router
from app.modules.patients.router import router as patients_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(patients_router)
