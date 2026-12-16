"""The router of one metrics entity, under /analytics/<entity>:

- POST table: rows sliced and summed up, as the table view shows them.
- POST table/csv: the same table as CSV.
- GET schema: the entity's fields and the options the other endpoints take.
- POST slices: the fields the entries that match some filters can be sliced
  or grouped by, for a viewer to pick from. A time series line asks with the
  view's filters and its own.
- POST logs: entries one by one, or grouped, a page at a time.
- POST logs/csv: every entry the filters keep, with all its fields, as CSV.
- GET logs/{entry_id}: one entry with its details, by its name, which
  may hold "/".
- POST timeseries: lines over time buckets.

Thin: each parses the request, asks app/services/metrics/views.py, and
answers. A condition that cannot be parsed answers 400.
"""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.core.config import (
    AbsentMetrics,
    Aggregate,
    Granularity,
    SeriesLine,
    SortOrder,
)
from app.core.database import utc_now
from app.core.deps import ConfigDep, MetricsStoreDep
from app.services.metrics import views
from app.services.metrics.logs import LogsParams
from app.services.metrics.table import TableParams


class TableRequest(BaseModel):
    filters: list[str] = []
    slices: list[str] = []
    # Empty: every field.
    columns: list[str] = []
    sort_by: str | None = None
    sort_order: SortOrder = SortOrder.DESC
    absent_metrics: AbsentMetrics = AbsentMetrics.ALL_OR_NOTHING

    def params(self) -> TableParams:
        return TableParams(
            filters=self.filters,
            slices=self.slices,
            columns=self.columns,
            sort_by=self.sort_by,
            sort_order=self.sort_order,
            absent_metrics=self.absent_metrics,
        )


class LogsRequest(BaseModel):
    filters: list[str] = []
    groups: list[str] = []
    offset: int = Field(default=0, ge=0)
    # Default: logs_page.default of the metrics config.
    limit: int | None = Field(default=None, ge=1)


class LogsCsvRequest(BaseModel):
    filters: list[str] = []


class SlicesRequest(BaseModel):
    filters: list[str] = []
    # Fields already sliced by, left out of the answer.
    slices: list[str] = []


class TimeseriesRequest(BaseModel):
    filters: list[str] = []
    granularity: Granularity
    # How many days back from now. None: from the first entry.
    days: int | None = Field(default=None, ge=1)
    lines: list[SeriesLine] = Field(min_length=1)


def answer[T](compute: Callable[[], T]) -> T:
    """The computed answer, or 400 when the request's conditions are wrong."""
    try:
        return compute()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def make_router(entity: str) -> APIRouter:
    router = APIRouter(prefix=f"/analytics/{entity}", tags=[f"analytics {entity}"])

    @router.post("/table")
    def table(
        request: TableRequest, config: ConfigDep, store: MetricsStoreDep
    ) -> dict[str, Any]:
        return answer(
            lambda: views.table(store, config, entity, request.params()).public()
        )

    @router.post("/table/csv")
    def table_csv(
        request: TableRequest, config: ConfigDep, store: MetricsStoreDep
    ) -> Response:
        found = answer(lambda: views.table(store, config, entity, request.params()))
        return Response(
            content=found.csv(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{entity}.csv"'},
        )

    @router.get("/schema")
    def schema(config: ConfigDep, store: MetricsStoreDep) -> dict[str, Any]:
        settings = store.settings(entity)
        fields = store.fields(entity)
        return {
            "entity": entity,
            "description": settings.description,
            "time_field": settings.time_field,
            # By number field: its unit, such as ms, where it has one.
            "units": settings.units,
            "distinct_field": settings.distinct_field,
            "detail_fields": settings.detail_fields,
            # Where its entries hold a conversation, such as an agent call's
            # system prompt and messages, if they do.
            "conversation": settings.conversation,
            "fields": fields,
            # By field: what it holds, from the metrics config. Fields
            # without a description are left out.
            "descriptions": {
                name: text
                for name in [
                    *config.metrics.summary_fields,
                    *(f["field"] for f in fields["metadata"]),
                    *fields["metrics"],
                ]
                if (
                    text := config.metrics.summary_fields.get(name)
                    or settings.describe(name)
                )
            },
            "filter_operators": ["in", "not_in", "range"],
            "sort_orders": list(SortOrder),
            "absent_metrics": list(AbsentMetrics),
            "aggregates": list(Aggregate),
            "granularities": list(Granularity),
            "logs_page": {
                "default": config.metrics.logs_page.default,
                "max": config.metrics.logs_page.max,
            },
        }

    @router.post("/slices")
    def slices(
        request: SlicesRequest, config: ConfigDep, store: MetricsStoreDep
    ) -> dict[str, Any]:
        return answer(
            lambda: views.slices(store, entity, request.filters, request.slices)
        )

    @router.post("/logs")
    def logs(
        request: LogsRequest, config: ConfigDep, store: MetricsStoreDep
    ) -> dict[str, Any]:
        page = config.metrics.logs_page
        params = LogsParams(
            filters=request.filters,
            groups=request.groups,
            offset=request.offset,
            limit=min(request.limit or page.default, page.max),
        )
        return answer(lambda: views.logs(store, config, entity, params))

    @router.post("/logs/csv")
    def logs_csv(request: LogsCsvRequest, store: MetricsStoreDep) -> Response:
        found = answer(lambda: views.logs_csv(store, entity, request.filters))
        return Response(
            content=found,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{entity}-logs.csv"'
            },
        )

    # path: an entry's name may hold "/", as Historic Data's day/metric/group.
    @router.get("/logs/{entry_id:path}")
    def log_entry(entry_id: str, store: MetricsStoreDep) -> dict[str, Any]:
        found = views.entry(store, entity, entry_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"No {entity} {entry_id}")
        return found

    @router.post("/timeseries")
    def timeseries(
        request: TimeseriesRequest, config: ConfigDep, store: MetricsStoreDep
    ) -> dict[str, Any]:
        return answer(
            lambda: views.series(
                store,
                config,
                entity,
                request.filters,
                request.granularity,
                request.days,
                request.lines,
                utc_now(),
            )
        )

    return router
