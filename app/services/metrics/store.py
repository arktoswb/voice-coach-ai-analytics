"""The metrics store: entries and answers kept in memory between ingests.

The first request for an entity loads all its entries from the DB and
categorizes their fields once. Answers are kept by request, up to max_results,
the least recently used going first. A pull that changes the analytics data
calls invalidate(), which drops everything: the next request reads the DB
again. Built for small data, see app/services/metrics/__init__.py.

Several requests may run at once. One that started before an invalidation
answers with what it read, but does not keep it.
"""

import json
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import JSON
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppConfig, ConfigError, MetricsEntity, TimeseriesView
from app.core.database import read_snapshot
from app.models import TelemetryEvent
from app.services.change_feed.entities import table_of
from app.services.metrics.conditions import fill, parse, parse_slices
from app.services.metrics.entry import Category, Entry, categorize, field_names
from app.services.metrics.loaders import LOADERS, historic


class UnknownEntity(LookupError):
    pass


@dataclass(frozen=True)
class Dataset:
    """An entity's entries, newest first, and its fields' categories."""

    settings: MetricsEntity
    entries: tuple[Entry, ...]
    categories: dict[str, Category]
    by_name: dict[str, Entry]


def check_config(config: AppConfig) -> None:
    """Raise ConfigError when the metrics config does not fit the loaders, or
    a view's condition cannot be parsed."""
    metrics = config.metrics
    if set(metrics.entities) != set(LOADERS):
        raise ConfigError(
            "metrics.json: entities must be the entities with a loader: "
            f"{sorted(LOADERS)}, not {sorted(metrics.entities)}"
        )
    columns = table_of(TelemetryEvent).columns
    for column in metrics.telemetry_events.flatten:
        # Only a JSON field is an object to flatten.
        if column not in columns or not isinstance(columns[column].type, JSON):
            raise ConfigError(
                f"metrics.json, flatten: {column} is no JSON field of telemetry"
            )
    for metric in config.historic.metrics:
        if metric.group_by in historic.OWN_FIELDS:
            raise ConfigError(
                f"historic.json, metric {metric.id}: group_by {metric.group_by} "
                "is a field of every Historic Data entry"
            )
    for dashboard in config.dashboards.dashboards:
        for view in dashboard.views:
            slices: list[str] = []
            if isinstance(view, TimeseriesView):
                texts = list(view.filters)
                for graph in view.graphs:
                    for line in graph.lines:
                        defaults = line.defaults()
                        texts += [fill(t, defaults) for t in line.conditions()]
            else:
                texts = list(view.filters)
                slices = getattr(view, "slices", []) + getattr(view, "groups", [])
            try:
                parse(texts)
                parse_slices(slices)
            except ValueError as error:
                raise ConfigError(
                    f"dashboards/{dashboard.id}.json, view {view.id}: {error}"
                ) from error


class MetricsStore:
    def __init__(
        self, config: AppConfig, session_factory: sessionmaker[Session]
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._generation = 0
        self._datasets: dict[str, Dataset] = {}
        self._results: OrderedDict[str, Any] = OrderedDict()

    def invalidate(self) -> None:
        """Drop every entry and answer: the analytics data changed."""
        with self._lock:
            self._generation += 1
            self._datasets.clear()
            self._results.clear()

    def settings(self, entity: str) -> MetricsEntity:
        settings = self._config.metrics.entities.get(entity)
        if settings is None:
            raise UnknownEntity(entity)
        return settings

    def dataset(self, entity: str) -> Dataset:
        settings = self.settings(entity)
        with self._lock:
            found = self._datasets.get(entity)
            generation = self._generation
        if found is not None:
            return found
        with self._session_factory() as db:
            # A loader runs several queries: all see the same data.
            read_snapshot(db)
            entries = LOADERS[entity](db, self._config)
        entries.sort(
            key=lambda e: str(e.metadata.get(settings.time_field, "")), reverse=True
        )
        found = Dataset(
            settings=settings,
            entries=tuple(entries),
            categories=categorize(entries),
            by_name={e.name: e for e in entries},
        )
        with self._lock:
            if generation == self._generation:
                self._datasets[entity] = found
        return found

    def answer[T](
        self, kind: str, entity: str, request: Any, compute: Callable[[], T]
    ) -> T:
        """The kept answer to this request, or compute and keep it. request
        must be JSON."""
        key = json.dumps([kind, entity, request], sort_keys=True, default=str)
        with self._lock:
            if key in self._results:
                self._results.move_to_end(key)
                found: T = self._results[key]
                return found
            generation = self._generation
        result = compute()
        most = self._config.metrics.cache.max_results
        with self._lock:
            if generation == self._generation and most > 0:
                self._results[key] = result
                while len(self._results) > most:
                    self._results.popitem(last=False)
        return result

    def fields(self, entity: str) -> dict[str, Any]:
        """The entity's fields: metadata with their categories, and metrics."""
        data = self.dataset(entity)
        metadata, metrics = field_names(data.entries)
        return {
            "metadata": [
                {"field": n, "category": data.categories[n].value} for n in metadata
            ],
            "metrics": metrics,
        }
