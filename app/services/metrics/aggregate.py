"""Grouping entries and summing them up into one row.

A group's summary has, for each metadata field present in all its entries,
the value when it is the same in all, and the range (min, max, n) of a time or
a number that differs. For each metric: the mean as value, with min, max, sum,
n, and the median and p95, which a few outliers such as timeouts do not move
as they move the mean. Plus size/count, the number of entries, and
size/distinct, the number of distinct values of the entity's distinct field,
such as its users.
"""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.config import AbsentMetrics
from app.services.metrics.conditions import Condition
from app.services.metrics.entry import Category, Entry, Value, categorize, text

# A field's parts a table may show as columns of their own, by the name a
# column gives after the field, such as latency_ms/max: a metric's mean, min,
# max, sum, number of values and percentiles; a time's earliest, latest and
# number.
SUBMETRICS = {
    "mean": "value",
    "min": "min",
    "max": "max",
    "sum": "sum",
    "n": "n",
    "median": "median",
    "p95": "p95",
}
# The percentiles every metric's summary has, by name.
PERCENTILES = {"median": 50, "p95": 95}

SIZE_COUNT = "size/count"
SIZE_DISTINCT = "size/distinct"


@dataclass(frozen=True)
class Summary:
    # By field: {"value": ...} when the same in all entries, and min, max and
    # n for a time or a number.
    metadata: dict[str, dict[str, Any]]
    # By field: value (the mean), min, max, sum, n and PERCENTILES.
    metrics: dict[str, dict[str, float]]

    def cell(self, name: str) -> dict[str, Any] | None:
        """A field's cell, or one part of it as a cell of its own: the field
        then a sub-metric of SUBMETRICS, such as latency_ms/max, so a table
        and its CSV can show it as a column. A field with that very name
        comes first."""
        found = self.metadata.get(name) or self.metrics.get(name)
        if found is not None:
            return found
        field, _, part = name.rpartition("/")
        key = SUBMETRICS.get(part)
        whole = self.metadata.get(field) or self.metrics.get(field)
        if key is None or whole is None:
            return None
        if key not in whole and key in ("min", "max") and "value" in whole:
            # One value, as a time the same in all entries: no range is kept,
            # but it is its own earliest and latest.
            return {"value": whole["value"]}
        if key not in whole:
            return None
        return {"value": whole[key]}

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


def percentile(numbers: list[float], which: float, zeros: int = 0) -> float:
    """The percentile of the numbers and as many more zeros, which together
    must not be empty, interpolated between the two nearest ranks: 0 is the
    least, 100 the greatest. The zeros are counted, not listed, so a sparse
    metric of many entries costs only its values."""
    ordered = sorted(numbers)
    below = bisect_left(ordered, 0.0)

    def at(index: int) -> float:
        # In order: the negative numbers, the zeros, then the rest.
        if index < below:
            return ordered[index]
        if index < below + zeros:
            return 0.0
        return ordered[index - zeros]

    size = len(ordered) + zeros
    rank = (size - 1) * which / 100
    low = int(rank)
    high = min(low + 1, size - 1)
    return at(low) + (at(high) - at(low)) * (rank - low)


def _metrics(
    entries: Sequence[Entry], absent: AbsentMetrics, precision: int
) -> dict[str, dict[str, float]]:
    # One pass over the values there are: telemetry may have many sparse
    # metrics, each in few entries.
    found: dict[str, list[float]] = {}
    for entry in entries:
        for name, value in entry.metrics.items():
            found.setdefault(name, []).append(value)
    summary: dict[str, dict[str, float]] = {}
    for name in sorted(found):
        values = found[name]
        low, high = min(values), max(values)
        zeros = 0
        if len(values) < len(entries):
            if absent is AbsentMetrics.ALL_OR_NOTHING:
                continue
            if absent is AbsentMetrics.NULLIFY:
                # The entries without it count as 0.
                zeros = len(entries) - len(values)
                low, high = min(low, 0.0), max(high, 0.0)
        n = len(values) + zeros
        total = sum(values)
        summary[name] = {
            "value": round(total / n, precision),
            "min": low,
            "max": high,
            "sum": round(total, precision),
            "n": n,
        }
        for part, which in PERCENTILES.items():
            found_at = percentile(values, which, zeros)
            summary[name][part] = round(found_at, precision)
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
    taken, each with its number of values, an entry without the field
    counting as one more value. Only fields with more than one value among
    these entries, which are filtered already: a filter that keeps one
    Historic Data metric leaves its group field and its count.

    kind value: a metadata field but a time, sliced by each value or by a
    condition. kind number: a metric, sliced by a condition such as a range,
    with its min and max to choose bounds from. Value fields come first, each
    kind by fewest values."""
    used = {c.field for c in taken}
    times = {n for n, c in categorize(entries).items() if c is Category.TIMESTAMP}
    fields: list[dict[str, Any]] = []
    for name in {n for e in entries for n in e.metadata} - used - times:
        found = {text(e.metadata.get(name)) for e in entries}
        if len(found) > 1:
            fields.append({"field": name, "kind": "value", "values": len(found)})
    by_metric: dict[str, list[float]] = {}
    for entry in entries:
        for name, number in entry.metrics.items():
            by_metric.setdefault(name, []).append(number)
    numbers: list[dict[str, Any]] = []
    for name, found_numbers in by_metric.items():
        missing = len(found_numbers) < len(entries)
        values = len(set(found_numbers)) + missing
        if name not in used and values > 1:
            numbers.append(
                {
                    "field": name,
                    "kind": "number",
                    "values": values,
                    "min": min(found_numbers),
                    "max": max(found_numbers),
                }
            )

    def order(option: dict[str, Any]) -> tuple[int, str]:
        return option["values"], option["field"]

    return sorted(fields, key=order) + sorted(numbers, key=order)
