"""The answers of the metrics endpoints, kept in the store: an entity's table,
logs, one entry, time series, and the series of a timeseries view."""

from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from app.core.config import AppConfig, SeriesLine, TimeseriesView
from app.services.metrics.logs import LogsParams, create_logs
from app.services.metrics.store import MetricsStore
from app.services.metrics.table import Table, TableParams, create_table
from app.services.metrics.timeseries import Buckets, Line, SeriesParams, create_series


def table(
    store: MetricsStore, config: AppConfig, entity: str, params: TableParams
) -> Table:
    def compute() -> Table:
        data = store.dataset(entity)
        return create_table(
            data.entries,
            data.categories,
            params,
            data.settings.distinct_field,
            config.metrics.round_precision,
        )

    return store.answer("table", entity, asdict(params), compute)


def logs(
    store: MetricsStore, config: AppConfig, entity: str, params: LogsParams
) -> dict[str, Any]:
    def compute() -> dict[str, Any]:
        data = store.dataset(entity)
        return create_logs(
            data.entries,
            data.categories,
            params,
            data.settings.time_field,
            data.settings.distinct_field,
            config.metrics.round_precision,
        )

    return store.answer("logs", entity, asdict(params), compute)


def entry(store: MetricsStore, entity: str, name: str) -> dict[str, Any] | None:
    """One entry with its details, or None."""
    found = store.dataset(entity).by_name.get(name)
    return None if found is None else found.public(with_details=True)


def series(
    store: MetricsStore,
    config: AppConfig,
    entity: str,
    filters: list[str],
    granularity: str,
    days: int | None,
    lines: list[SeriesLine],
    now: datetime,
) -> dict[str, Any]:
    """ValueError when the granularity is unknown or a filter is not a valid
    condition."""
    settings = config.metrics.time_series
    seconds = settings.granularities.get(granularity)
    if seconds is None:
        raise ValueError(
            f"Unknown granularity {granularity!r}: use one of "
            f"{', '.join(settings.granularities)}"
        )
    buckets = Buckets(
        origin=settings.bucket_origin,
        seconds=seconds,
        now=now,
        days=days,
        max_buckets=settings.max_buckets,
    )
    params = SeriesParams(
        buckets=buckets,
        lines=[
            Line(
                label=line.label,
                aggregate=line.aggregate,
                field=line.field,
                filters=list(line.filters),
                slice_field=line.slice_field,
                min_previous=line.min_previous or settings.retention_min_previous,
            )
            for line in lines
        ],
        filters=filters,
        max_slices=settings.max_slices,
        other_slice=settings.other_slice,
        missing_slice=settings.missing_slice,
        precision=config.metrics.round_precision,
    )

    def compute() -> dict[str, Any]:
        data = store.dataset(entity)
        return create_series(
            data.entries,
            params,
            data.settings.time_field,
            data.settings.distinct_field,
        )

    # The answer changes with now only when the first or the last bucket
    # changes.
    first = None if days is None else buckets.index(now - timedelta(days=days))
    request = {
        "filters": filters,
        "granularity": granularity,
        "days": days,
        "lines": [line.model_dump() for line in lines],
        "range": [first, buckets.index(now)],
    }
    return store.answer("series", entity, request, compute)


def view_series(
    store: MetricsStore,
    config: AppConfig,
    view: TimeseriesView,
    filters: list[str],
    days: int | None,
    now: datetime,
) -> list[dict[str, Any]]:
    """Each graph of the view, with the view's filters and these."""
    return [
        {
            "id": graph.id,
            "title": graph.title,
            "description": graph.description,
            "granularity": graph.granularity,
            **series(
                store,
                config,
                view.entity,
                [*view.filters, *filters],
                graph.granularity,
                days,
                graph.lines,
                now,
            ),
        }
        for graph in view.graphs
    ]
