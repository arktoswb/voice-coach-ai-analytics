"""The answers of the metrics endpoints, kept in the store: an entity's table,
logs, one entry, time series, and the series of a timeseries view."""

from dataclasses import asdict
from datetime import datetime
from typing import Any

from app.core.config import AppConfig, SeriesEnd, SeriesLine, TimeseriesView
from app.services.metrics.aggregate import slice_options
from app.services.metrics.conditions import fill, keep, parse
from app.services.metrics.logs import LogsParams, create_logs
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
    granularity: str,
    days: int | None,
    lines: list[SeriesLine],
    now: datetime,
) -> tuple[SeriesParams, dict[str, Any]]:
    """The parameters of one series, and its key in the store. ValueError
    when the granularity is unknown."""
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
                min_previous=line.min_previous or settings.retention_min_previous,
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
    granularity: str,
    days: int | None,
    lines: list[SeriesLine],
    now: datetime,
) -> dict[str, Any]:
    """ValueError when the granularity is unknown or a filter is not a valid
    condition. A line's parameters take the values it gives them."""
    lines = [_filled(line, line.defaults()) for line in lines]
    params, key = _series_plan(
        store, config, entity, filters, granularity, days, lines, now
    )
    return store.answer(
        "series", entity, key, lambda: _create(store.dataset(entity), params)
    )


# By graph id, then line label, then parameter id: a value.
Parameters = dict[str, dict[str, dict[str, float]]]


def view_parameters(view: TimeseriesView, chosen: Parameters) -> Parameters:
    """The values of the parameters of the view's lines, by graph id, then
    line label: the viewer's, or the defaults. ValueError on a graph, line or
    parameter the view does not have."""
    values: Parameters = {
        graph.id: {
            line.label: line.defaults() for line in graph.lines if line.parameters
        }
        for graph in view.graphs
    }
    for graph_id, lines in chosen.items():
        if graph_id not in values:
            raise ValueError(f"The view has no graph {graph_id}")
        for label, found in lines.items():
            line_values = values[graph_id].get(label)
            if line_values is None:
                raise ValueError(
                    f"Graph {graph_id} has no line {label} with parameters"
                )
            unknown = set(found) - set(line_values)
            if unknown:
                raise ValueError(
                    f"Line {label} of graph {graph_id} has no parameter "
                    f"{', '.join(sorted(unknown))}"
                )
            line_values.update(found)
    return {graph: lines for graph, lines in values.items() if lines}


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
    filters: list[str],
    days: int | None,
    values: Parameters,
    now: datetime,
) -> list[dict[str, Any]]:
    """Each graph of the view, with the view's filters and these, and the
    values of its lines' parameters. All graphs are computed together
    from one dataset, so a pull in between cannot make them show different
    data."""
    plans = [
        (
            graph,
            *_series_plan(
                store,
                config,
                view.entity,
                [*view.filters, *filters],
                graph.granularity,
                days,
                [
                    _filled(line, values.get(graph.id, {}).get(line.label, {}))
                    for line in graph.lines
                ],
                now,
            ),
        )
        for graph in view.graphs
    ]

    def compute() -> list[dict[str, Any]]:
        data = store.dataset(view.entity)
        return [
            {
                "id": graph.id,
                "title": graph.title,
                "description": graph.description,
                "granularity": graph.granularity,
                "parameters": values.get(graph.id, {}),
                **_create(data, params),
            }
            for graph, params, _ in plans
        ]

    key = [{"graph": graph.model_dump(), **key} for graph, _, key in plans]
    return store.answer("view_series", view.entity, key, compute)
