from fastapi import APIRouter, HTTPException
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
    """The dashboards the web page lists, and how often it refreshes them."""
    return DashboardsResponse(
        title=config.server.title,
        refresh_interval_seconds=config.change_feed.refresh_interval_seconds,
        dashboards=config.dashboards.dashboards,
    )


@router.get("/dashboards/{dashboard_id}")
def get_dashboard(dashboard_id: str, config: ConfigDep) -> DashboardEntry:
    for dashboard in config.dashboards.dashboards:
        if dashboard.id == dashboard_id:
            return dashboard
    raise HTTPException(status_code=404, detail="No dashboard of this id.")
