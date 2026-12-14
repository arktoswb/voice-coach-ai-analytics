from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import DashboardEntry
from app.core.deps import ConfigDep

router = APIRouter()


class DashboardsResponse(BaseModel):
    title: str
    refresh_interval_seconds: float
    dashboards: list[DashboardEntry]


@router.get("/dashboards")
def list_dashboards(config: ConfigDep) -> DashboardsResponse:
    """The menu: the dashboards and their views, and how often views refresh."""
    return DashboardsResponse(
        title=config.server.title,
        refresh_interval_seconds=config.change_feed.refresh_interval_seconds,
        dashboards=config.dashboards.dashboards,
    )
