"""The answers of the metrics endpoints, kept in the store: an entity's table,
logs, one entry, time series, and the series of a timeseries view, line by
line."""

from collections.abc import Iterator
from dataclasses import asdict
from datetime import datetime
from functools import partial
from typing import Any

from app.core.config import (
    AppConfig,
    Granularity,
    SeriesEnd,
    SeriesGraph,
    SeriesLine,
    TimeseriesView,
)
from app.services.metrics.aggregate import slice_options
from app.services.metrics.conditions import fill, keep, parse
from app.services.metrics.logs import LogsParams, create_logs, create_logs_csv
from app.services.metrics.store import Dataset, MetricsStore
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


def logs_csv(store: MetricsStore, entity: str, filters: list[str]) -> str:
    """Every entry the filters keep, as CSV. Not kept: a download is rare,
    and its answer as big as the entity. ValueError when a filter is not a
    valid condition."""
    data = store.dataset(entity)
    return create_logs_csv(data.entries, filters, data.settings.time_field)


def slices(
    store: MetricsStore, entity: str, filters: list[str], taken: list[str]
) -> dict[str, Any]:
    """The fields the entries that match the filters can be sliced by, other
    than those taken. ValueError when a condition is not valid."""

    def compute() -> dict[str, Any]:
        kept = keep(store.dataset(entity).entries, parse(filters))
        return {
            "filters": filters,
            "slices": taken,
            "slice_options": slice_options(kept, parse(taken)),
        }

    return store.answer("slices", entity, [filters, taken], compute)


def entry(store: MetricsStore, entity: str, name: str) -> dict[str, Any] | None:
    """One entry with its details, or None."""
    found = store.dataset(entity).by_name.get(name)
    return None if found is None else found.public(with_details=True)


def _series_plan(
    store: MetricsStore,
    config: AppConfig,
    entity: str,
    filters: list[str],
    granularity: Granularity,
    days: int | None,
    lines: list[SeriesLine],
    now: datetime,
) -> tuple[SeriesParams, dict[str, Any]]:
    """The parameters of one series, and its key in the store."""
    settings = config.metrics.time_series
    buckets = Buckets(
        origin=settings.bucket_origin,
        seconds=granularity.seconds,
        now=now,
        days=days,
        max_buckets=settings.max_buckets,
        end_at_last_entry=store.settings(entity).series_end is SeriesEnd.LAST_ENTRY,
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
                min_denominator=line.min_denominator or 1,
                percentile=line.percentile,
                match=list(line.match),
            )
            for line in lines
        ],
        filters=filters,
        max_slices=settings.max_slices,
        other_slice=settings.other_slice,
        missing_slice=settings.missing_slice,
        precision=config.metrics.round_precision,
    )
    # The answer changes with now only when the first or the last bucket
    # changes.
    first = buckets.window_start(now)
    key = {
        "filters": filters,
        "granularity": granularity,
        "days": days,
        "lines": [line.model_dump() for line in lines],
        "range": [first, buckets.index(now)],
    }
    return params, key


def _create(data: Dataset, params: SeriesParams) -> dict[str, Any]:
    return create_series(
        data.entries, params, data.settings.time_field, data.settings.distinct_field
    )


def series(
    store: MetricsStore,
    config: AppConfig,
    entity: str,
    filters: list[str],
    granularity: Granularity,
    days: int | None,
    lines: list[SeriesLine],
    now: datetime,
) -> dict[str, Any]:
    """ValueError when a filter is not a valid condition. A line's
    parameters take the values it gives them."""
    lines = [_filled(line, line.defaults()) for line in lines]
    params, key = _series_plan(
        store, config, entity, filters, granularity, days, lines, now
    )
    return store.answer(
        "series", entity, key, lambda: _create(store.dataset(entity), params)
    )


def _filled(line: SeriesLine, values: dict[str, float]) -> SeriesLine:
    return line.model_copy(
        update={
            "filters": [fill(t, values) for t in line.filters],
            "match": [fill(t, values) for t in line.match],
        }
    )


def view_series(
    store: MetricsStore,
    config: AppConfig,
    view: TimeseriesView,
    graphs: list[SeriesGraph],
    filters: list[str],
    days: int | None,
    now: datetime,
) -> Iterator[dict[str, Any]]:
    """The graphs' lines, one message as each is computed, graph by graph, so
    a dashboard draws each line as soon as it comes: a line message with the
    graph's buckets and its lines (one per slice when sliced), or an error
    message when its conditions are wrong, then a graph message when the
    graph is done. Each line takes the view's filters and these, and the
    values of its parameters. All lines are computed from one dataset, read
    once, so a pull in between cannot make them show different data. Each
    line's answer is kept on its own, so changing one line of a graph
    computes only that line again; once a pull replaces the dataset, the
    rest of the stream neither reads nor keeps answers."""
    data = store.dataset(view.entity)
    for graph in graphs:
        for line in graph.lines:
            filled = _filled(line, line.defaults())
            where = {"graph": graph.id, "line": line.label}
            try:
                params, key = _series_plan(
                    store,
                    config,
                    view.entity,
                    [*view.filters, *filters],
                    graph.granularity,
                    days,
                    [filled],
                    now,
                )
                found = store.answer(
                    "series", view.entity, key, partial(_create, data, params), data
                )
            except ValueError as error:
                yield {"kind": "error", **where, "detail": str(error)}
                continue
            yield {"kind": "line", **where, **found}
        yield {"kind": "graph", "graph": graph.id}
