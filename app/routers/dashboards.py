import json
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import DashboardEntry, SeriesGraph, TimeseriesView
from app.core.database import utc_now
from app.core.deps import ConfigDep, MetricsStoreDep
from app.routers.analytics.factory import answer
from app.services.metrics import views
from app.services.metrics.conditions import parse

router = APIRouter()


class DashboardsResponse(BaseModel):
    title: str
    refresh_interval_seconds: float
    # How often the dashboard reads GET /feed.
    feed_poll_seconds: float
    # The replay page a session's play button opens.
    replay_page_url: str
    dashboards: list[DashboardEntry]


@router.get("/dashboards")
def list_dashboards(config: ConfigDep) -> DashboardsResponse:
    """The menu: the dashboards and their views, each with its entity, its
    defaults and, for a timeseries view, its graphs, and how often views
    refresh."""
    return DashboardsResponse(
        title=config.server.title,
        refresh_interval_seconds=config.change_feed.refresh_interval_seconds,
        feed_poll_seconds=config.dashboard_server.feed_poll_seconds,
        replay_page_url=config.replay.page_url,
        dashboards=config.dashboards.dashboards,
    )


class SeriesRequest(BaseModel):
    # Added to the view's own filters.
    filters: list[str] = []
    # How many days back from now. Left out: the view's days. null: from the
    # first entry.
    days: int | None = Field(default=None, ge=1)
    # The graphs to compute, as a viewer changed or made them, with the
    # values of their lines' parameters. Left out: the view's own graphs.
    graphs: list[SeriesGraph] | None = Field(default=None, min_length=1)


def _ndjson(messages: Iterator[dict[str, Any]]) -> Iterator[str]:
    for message in messages:
        yield json.dumps(message, default=str) + "\n"


@router.post("/dashboards/{dashboard_id}/views/{view_id}/series")
def view_series(
    dashboard_id: str,
    view_id: str,
    request: SeriesRequest,
    config: ConfigDep,
    store: MetricsStoreDep,
) -> StreamingResponse:
    """The graphs of a timeseries view, streamed as NDJSON, one message per
    line: first a view message with the filters and days used and the graph
    ids, then for each graph its lines as each is computed and a graph
    message when it is done, then a done message. See view_series in
    app/services/metrics/views.py."""
    dashboard = config.dashboards.dashboard(dashboard_id)
    view = dashboard.view(view_id) if dashboard else None
    if view is None:
        raise HTTPException(status_code=404, detail=f"No view {dashboard_id}/{view_id}")
    if not isinstance(view, TimeseriesView):
        raise HTTPException(
            status_code=400, detail=f"{dashboard_id}/{view_id} is a {view.type} view"
        )
    days = request.days if "days" in request.model_fields_set else view.days
    graphs = request.graphs or view.graphs
    filters = [*view.filters, *request.filters]
    # A filter that cannot be parsed fails every line: answer 400 at once.
    answer(lambda: parse(filters))

    def messages() -> Iterator[dict[str, Any]]:
        yield {
            "kind": "view",
            "filters": filters,
            "days": days,
            "graphs": [g.id for g in graphs],
        }
        yield from views.view_series(
            store, config, view, graphs, request.filters, days, utc_now()
        )
        yield {"kind": "done"}

    return StreamingResponse(_ndjson(messages()), media_type="application/x-ndjson")
