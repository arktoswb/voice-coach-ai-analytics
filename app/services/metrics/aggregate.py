"""Grouping entries and summing them up into one row.

A group's summary has, for each metadata field present in all its entries,
the value when it is the same in all, and the range (min, max, n) of a time or
a number that differs. For each metric: the mean as value, with min, max, sum
and n. Plus size/count, the number of entries, and size/distinct, the number
of distinct values of the entity's distinct field, such as its users.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.config import AbsentMetrics
from app.services.metrics.conditions import Condition
from app.services.metrics.entry import Category, Entry, Value, categorize, text

SIZE_COUNT = "size/count"
SIZE_DISTINCT = "size/distinct"


@dataclass(frozen=True)
class Summary:
    # By field: {"value": ...} when the same in all entries, and min, max and
    # n for a time or a number.
    metadata: dict[str, dict[str, Any]]
    # By field: value (the mean), min, max, sum and n.
    metrics: dict[str, dict[str, float]]

    def cell(self, name: str) -> dict[str, Any] | None:
        return self.metadata.get(name) or self.metrics.get(name)

    def public(self) -> dict[str, Any]:
        return {"metadata": self.metadata, "metrics": self.metrics}


Key = tuple[Value | None, ...]


def _typed(value: Value | None) -> tuple[bool, Value | None]:
    """A value as a group key: True and 1 are equal in Python, but conditions
    tell them apart, so groups do too."""
    return isinstance(value, bool), value


def group(
    entries: Sequence[Entry], slices: list[Condition]
) -> list[tuple[Key, list[Entry]]]:
    """The entries by their values of the slices, in the order first seen:
    each group's values, and its entries."""
    groups: dict[tuple[tuple[bool, Value | None], ...], tuple[Key, list[Entry]]] = {}
    for entry in entries:
        key = tuple(s.slice_value(entry) for s in slices)
        groups.setdefault(tuple(map(_typed, key)), (key, []))[1].append(entry)
    return list(groups.values())


def _numeric(value: Value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _metadata(
    entries: Sequence[Entry], categories: dict[str, Category]
) -> dict[str, dict[str, Any]]:
    shared = set(entries[0].metadata)
    for entry in entries[1:]:
        shared &= entry.metadata.keys()
    summary: dict[str, dict[str, Any]] = {}
    for name in sorted(shared):
        values = [e.metadata[name] for e in entries]
        cell: dict[str, Any] = {}
        if all(v == values[0] for v in values):
            cell["value"] = values[0]
        ranged = categories.get(name) is Category.TIMESTAMP or (
            categories.get(name) is Category.UNIQUE and all(map(_numeric, values))
        )
        if ranged and len(values) > 1:
            cell.update(min=min(values), max=max(values), n=len(values))
        if cell:
            summary[name] = cell
    return summary


def _metrics(
    entries: Sequence[Entry], absent: AbsentMetrics, precision: int
) -> dict[str, dict[str, float]]:
    names = sorted({name for e in entries for name in e.metrics})
    summary: dict[str, dict[str, float]] = {}
    for name in names:
        values = [e.metrics.get(name) for e in entries]
        if None in values:
            if absent is AbsentMetrics.ALL_OR_NOTHING:
                continue
            if absent is AbsentMetrics.NULLIFY:
                values = [0.0 if v is None else v for v in values]
        found = [v for v in values if v is not None]
        total = sum(found)
        summary[name] = {
            "value": round(total / len(found), precision),
            "min": min(found),
            "max": max(found),
            "sum": round(total, precision),
            "n": len(found),
        }
    return summary


def summarize(
    entries: Sequence[Entry],
    categories: dict[str, Category],
    absent: AbsentMetrics,
    distinct_field: str | None,
    precision: int,
) -> Summary:
    """One summary of the entries, which must not be empty."""
    assert entries, "summarize needs entries"
    metrics = _metrics(entries, absent, precision)
    count = float(len(entries))
    metrics[SIZE_COUNT] = {"value": count, "min": count, "max": count, "sum": count}
    if distinct_field is not None:
        found = {e.value(distinct_field) for e in entries} - {None}
        distinct = float(len(found))
        metrics[SIZE_DISTINCT] = {
            "value": distinct,
            "min": distinct,
            "max": distinct,
            "sum": distinct,
        }
    return Summary(_metadata(entries, categories), metrics)


def latest(entries: Sequence[Entry], time_field: str) -> str:
    """The latest time of the entries, or empty when none has one."""
    times = [str(t) for e in entries if (t := e.metadata.get(time_field)) is not None]
    return max(times, default="")


def newest_first(entries: Sequence[Entry], time_field: str) -> list[Entry]:
    """The entries, newest first. Entries without a time come last."""
    timed = [e for e in entries if time_field in e.metadata]
    untimed = [e for e in entries if time_field not in e.metadata]
    timed.sort(key=lambda e: str(e.metadata[time_field]), reverse=True)
    return timed + untimed


def slice_options(
    entries: Sequence[Entry], taken: list[Condition]
) -> list[dict[str, Any]]:
    """The fields the entries can be sliced or grouped by, other than those
    taken, each with its number of values, fewest first: every metadata
    field but times that has more than one value among these entries, an
    entry without the field counting as one more value. Computed from the
    entries given, filtered already, so a filter that keeps one Historic Data
    metric leaves only the field that metric is grouped by."""
    used = {c.field for c in taken}
    times = {n for n, c in categorize(entries).items() if c is Category.TIMESTAMP}
    names = {n for e in entries for n in e.metadata} - used - times
    options = []
    for name in names:
        found = {text(e.metadata.get(name)) for e in entries}
        if len(found) > 1:
            options.append({"field": name, "values": len(found)})
    return sorted(options, key=lambda o: (o["values"], o["field"]))
