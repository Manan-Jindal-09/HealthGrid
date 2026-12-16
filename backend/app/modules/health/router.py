"""Root and health endpoints."""

from fastapi import APIRouter, Response, status

from app.modules.health import service
from app.modules.health.schemas import HealthResponse, RootResponse

# Mounted at "/" (no API prefix).
root_router = APIRouter(tags=["Root"])

# Mounted under the API prefix -> /api/health
router = APIRouter(tags=["Health"])


@root_router.get("/", response_model=RootResponse, summary="API welcome message")
def read_root() -> RootResponse:
    return RootResponse(message="Welcome to HealthGrid API", status="running")


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check API, PostgreSQL/PostGIS and Redis connectivity",
    responses={503: {"model": HealthResponse, "description": "A dependency is down."}},
)
def read_health(response: Response) -> HealthResponse:
    report = service.build_health_report()
    if report.status != "healthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report
