"""Aggregates every module router under the API prefix (/api).

Versioning: the current API is version 1, served at /api/* and announced in
the ``X-API-Version`` response header and the OpenAPI document. A future
breaking change would be mounted as a separate router at /api/v2 without
touching existing clients.

Each new module adds exactly one ``include_router`` line here.
"""

from fastapi import APIRouter

from app.modules.ambulances.router import destination_router as ambulance_destination_router
from app.modules.ambulances.router import fleet_router as ambulance_fleet_router
from app.modules.ambulances.router import operator_router as ambulance_operator_router
from app.modules.ambulances.router import patient_router as ambulance_patient_router
from app.modules.ambulances.router import trip_router as ambulance_trip_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.departments.router import router as departments_router
from app.modules.discovery.router import router as discovery_router
from app.modules.emergencies.router import hospital_router as hospital_requests_router
from app.modules.emergencies.router import router as emergencies_router
from app.modules.health.router import router as health_router
from app.modules.hospitals.router import router as hospitals_router
from app.modules.matching.router import router as matching_router
from app.modules.patients.router import router as patients_router
from app.modules.resources.router import router as resources_router
from app.modules.specialists.router import router as specialists_router
from app.modules.users.router import router as users_router
from app.modules.verification.router import router as verification_router
from app.realtime.router import router as realtime_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(patients_router)
# Order matters: "/hospitals/me/departments" (and specialists/resources) must be
# matched before the public "/hospitals/{hospital_id}/..." routes.
api_router.include_router(departments_router)
api_router.include_router(hospital_requests_router)
api_router.include_router(ambulance_fleet_router)
api_router.include_router(specialists_router)
api_router.include_router(resources_router)
api_router.include_router(hospitals_router)
api_router.include_router(verification_router)
api_router.include_router(emergencies_router)
api_router.include_router(realtime_router)
api_router.include_router(matching_router)
api_router.include_router(ambulance_operator_router)
api_router.include_router(ambulance_patient_router)
api_router.include_router(ambulance_trip_router)
api_router.include_router(ambulance_destination_router)
api_router.include_router(audit_router)
api_router.include_router(discovery_router)
