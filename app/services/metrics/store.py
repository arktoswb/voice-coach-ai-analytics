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
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any

from sqlalchemy import JSON
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppConfig, ConfigError, MetricsEntity, TimeseriesView
from app.core.database import read_snapshot
from app.models import TelemetryEvent
from app.services.change_feed.entities import table_of
from app.services.metrics.conditions import fill, parse, parse_slices
from app.services.metrics.entry import (
    Category,
    Entry,
    categorize,
    field_names,
    with_details,
)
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
    # The store's generation the entries were read in: answers computed from
    # them are kept only while it is current.
    generation: int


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


BYTES_PER_MEGABYTE = 1024 * 1024


def _plain(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return str(value)


def answer_size(answer: Any) -> int:
    """The size of an answer as JSON, in bytes: about what keeping it costs,
    whatever entity or request it comes from."""
    return len(json.dumps(answer, default=_plain).encode())


class MetricsStore:
    def __init__(
        self, config: AppConfig, session_factory: sessionmaker[Session]
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._generation = 0
        self._datasets: dict[str, Dataset] = {}
        # By request: the answer and its size in bytes, least recently used
        # first.
        self._results: OrderedDict[str, tuple[Any, int]] = OrderedDict()
        self._size = 0
        # Tells this store's data versions from those of a store before a
        # restart.
        self._started = uuid.uuid4().hex[:8]

    def invalidate(self) -> None:
        """Drop every entry and answer: the analytics data changed."""
        with self._lock:
            self._generation += 1
            self._datasets.clear()
            self._results.clear()
            self._size = 0

    @property
    def data_version(self) -> str:
        """Changes whenever the analytics data does: a dashboard that saw
        another version reloads its view."""
        with self._lock:
            return f"{self._started}-{self._generation}"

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
            loaded = LOADERS[entity](db, self._config)
        entries = [with_details(e, settings.detail_fields) for e in loaded]
        entries.sort(
            key=lambda e: str(e.metadata.get(settings.time_field, "")), reverse=True
        )
        found = Dataset(
            settings=settings,
            entries=tuple(entries),
            categories=categorize(entries),
            by_name={e.name: e for e in entries},
            generation=generation,
        )
        with self._lock:
            if generation == self._generation:
                self._datasets[entity] = found
        return found

    def answer[T](
        self,
        kind: str,
        entity: str,
        request: Any,
        compute: Callable[[], T],
        dataset: Dataset | None = None,
    ) -> T:
        """The kept answer to this request, or compute and keep it while the
        kept answers fit in the cache's size. request must be JSON.

        dataset: the dataset compute reads, when the caller read it earlier,
        such as a stream that reads it once for all its answers. Once a pull
        has replaced it, the cache is neither read nor written: a kept answer
        would mix newer data into the caller's, and the caller's answer, from
        older data, must not be kept for later requests."""
        key = json.dumps([kind, entity, request], sort_keys=True, default=str)
        with self._lock:
            generation = self._generation if dataset is None else dataset.generation
            if generation == self._generation and key in self._results:
                self._results.move_to_end(key)
                found: T = self._results[key][0]
                return found
        result = compute()
        most = self._config.metrics.cache.max_megabytes * BYTES_PER_MEGABYTE
        size = answer_size(result)
        with self._lock:
            if generation != self._generation or size > most:
                return result
            if key in self._results:
                # Computed meanwhile by another request.
                self._size -= self._results.pop(key)[1]
            self._results[key] = (result, size)
            self._size += size
            while self._size > most:
                self._size -= self._results.popitem(last=False)[1][1]
        return result

    def answers_size(self) -> int:
        """The size in bytes of the kept answers."""
        with self._lock:
            return self._size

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
