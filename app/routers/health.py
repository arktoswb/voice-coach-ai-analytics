from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import VersionStatus
from app.core.deps import ConfigDep

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    version_status: VersionStatus


@router.get("/health")
def health(config: ConfigDep) -> HealthResponse:
    current = config.versions.current
    return HealthResponse(
        status="ok",
        service=config.server.service_name,
        version=current.version,
        version_status=current.status,
    )
