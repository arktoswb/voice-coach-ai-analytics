from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, FiniteFloat

from app.core.config import DashboardEntry, TimeseriesView
from app.core.database import utc_now
from app.core.deps import ConfigDep, MetricsStoreDep
from app.routers.analytics.factory import answer
from app.services.metrics import views

router = APIRouter()


class DashboardsResponse(BaseModel):
    title: str
    refresh_interval_seconds: float
    dashboards: list[DashboardEntry]


@router.get("/dashboards")
def list_dashboards(config: ConfigDep) -> DashboardsResponse:
    """The menu: the dashboards and their views, each with its entity, its
    defaults and, for a timeseries view, its graphs, and how often views
    refresh."""
    return DashboardsResponse(
        title=config.server.title,
        refresh_interval_seconds=config.change_feed.refresh_interval_seconds,
        dashboards=config.dashboards.dashboards,
    )


class SeriesRequest(BaseModel):
    # Added to the view's own filters.
    filters: list[str] = []
    # How many days back from now. Left out: the view's days. null: from the
    # first entry.
    days: int | None = Field(default=None, ge=1)
    # Values of the lines' parameters: by graph id, then line label, then
    # parameter id. One left out keeps its value from the config.
    parameters: dict[str, dict[str, dict[str, FiniteFloat]]] = {}


class SeriesResponse(BaseModel):
    filters: list[str]
    days: int | None
    # Each graph, with the values of its lines' parameters it used, by line
    # label.
    graphs: list[dict[str, Any]]


@router.post("/dashboards/{dashboard_id}/views/{view_id}/series")
def view_series(
    dashboard_id: str,
    view_id: str,
    request: SeriesRequest,
    config: ConfigDep,
    store: MetricsStoreDep,
) -> SeriesResponse:
    """The graphs of a timeseries view: each graph's lines over its buckets."""
    dashboard = config.dashboards.dashboard(dashboard_id)
    view = dashboard.view(view_id) if dashboard else None
    if view is None:
        raise HTTPException(status_code=404, detail=f"No view {dashboard_id}/{view_id}")
    if not isinstance(view, TimeseriesView):
        raise HTTPException(
            status_code=400, detail=f"{dashboard_id}/{view_id} is a {view.type} view"
        )
    days = request.days if "days" in request.model_fields_set else view.days
    values = answer(lambda: views.view_parameters(view, request.parameters))
    graphs = answer(
        lambda: views.view_series(
            store, config, view, request.filters, days, values, utc_now()
        )
    )
    return SeriesResponse(
        filters=[*view.filters, *request.filters],
        days=days,
        graphs=graphs,
    )
