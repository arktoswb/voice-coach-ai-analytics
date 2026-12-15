"""Time series: one value per time bucket, such as a day or a week, per line.

Buckets are aligned to an origin, so a week bucket always starts on the
origin's weekday at its time, in UTC. The series runs from the first bucket
of the range to the bucket of now, with every bucket in between, so a chart
shows the days without entries too.

Each line takes the entries that match its filters and computes, for each
bucket, one aggregate of them:

- count: the number of entries.
- sum, mean, min, max: of a numeric field. mean, min and max are null in a
  bucket without values.
- distinct: the number of different values of a field, such as users.
- returning: how many of those values were also in the bucket before.
- retention: returning divided by the bucket before's distinct, or null when
  the bucket before had fewer than min_previous values.

A line with slice_field becomes one line per value of that field, the most
frequent first. Past max_slices, the rest are summed up as one more line.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from dataclasses import field as default
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Aggregate
from app.services.metrics.conditions import keep, parse
from app.services.metrics.entry import Entry, text

# Aggregates that read the values of a field.
NEEDS_FIELD = {Aggregate.SUM, Aggregate.MEAN, Aggregate.MIN, Aggregate.MAX}
# Aggregates of distinct values, by default of the entity's distinct field.
DISTINCT = {Aggregate.DISTINCT, Aggregate.RETURNING, Aggregate.RETENTION}


@dataclass(frozen=True)
class Line:
    label: str
    aggregate: Aggregate
    field: str | None = None
    filters: list[str] = default(default_factory=list)
    slice_field: str | None = None
    min_previous: int = 1


@dataclass(frozen=True)
class Buckets:
    origin: datetime
    seconds: float
    now: datetime
    # How far back from now, or None for all entries.
    days: int | None
    max_buckets: int

    def index(self, time: datetime) -> int:
        return int((time - self.origin).total_seconds() // self.seconds)

    def start(self, index: int) -> datetime:
        return self.origin + timedelta(seconds=index * self.seconds)


@dataclass(frozen=True)
class SeriesParams:
    buckets: Buckets
    lines: list[Line]
    filters: list[str] = default(default_factory=list)
    max_slices: int = 8
    other_slice: str = "other"
    missing_slice: str = "none"
    precision: int = 2


def entry_time(entry: Entry, time_field: str) -> datetime | None:
    value = entry.metadata.get(time_field)
    if not isinstance(value, str):
        return None
    try:
        time = datetime.fromisoformat(value)
    except ValueError:
        return None
    return time if time.tzinfo else time.replace(tzinfo=UTC)


def _value(entries: list[Entry], previous: list[Entry], line: Line) -> float | None:
    if line.aggregate is Aggregate.COUNT:
        return float(len(entries))
    assert line.field is not None
    name = line.field
    if line.aggregate in DISTINCT:
        now = {text(e.value(name)) for e in entries} - {None}
        if line.aggregate is Aggregate.DISTINCT:
            return float(len(now))
        before = {text(e.value(name)) for e in previous} - {None}
        returning = len(now & before)
        if line.aggregate is Aggregate.RETURNING:
            return float(returning)
        if len(before) < line.min_previous or not before:
            return None
        return returning / len(before)
    numbers = [
        float(v)
        for e in entries
        if isinstance(v := e.value(name), int | float) and not isinstance(v, bool)
    ]
    if line.aggregate is Aggregate.SUM:
        return sum(numbers)
    if not numbers:
        return None
    if line.aggregate is Aggregate.MEAN:
        return sum(numbers) / len(numbers)
    return min(numbers) if line.aggregate is Aggregate.MIN else max(numbers)


def create_series(
    entries: Sequence[Entry],
    params: SeriesParams,
    time_field: str,
    distinct_field: str | None,
) -> dict[str, Any]:
    """ValueError when a filter is not a valid condition, or a line lacks the
    field its aggregate needs."""
    buckets = params.buckets
    timed = [
        (time, e)
        for e in keep(entries, parse(params.filters))
        if (time := entry_time(e, time_field)) is not None
    ]
    last = buckets.index(buckets.now)
    if buckets.days is not None:
        first = buckets.index(buckets.now - timedelta(days=buckets.days))
    else:
        first = min((buckets.index(t) for t, _ in timed), default=last)
    first = max(first, last - buckets.max_buckets + 1)
    lines: list[dict[str, Any]] = []
    for line in params.lines:
        if line.aggregate in DISTINCT and line.field is None:
            line = replace(line, field=distinct_field)
        if line.aggregate is not Aggregate.COUNT and line.field is None:
            raise ValueError(f"Line {line.label!r}: {line.aggregate} needs a field")
        lines.extend(_line(timed, line, params, first, last))
    return {
        "buckets": [buckets.start(i).isoformat() for i in range(first, last + 1)],
        "lines": lines,
    }


def _line(
    timed: list[tuple[datetime, Entry]],
    line: Line,
    params: SeriesParams,
    first: int,
    last: int,
) -> list[dict[str, Any]]:
    filters = parse(line.filters)
    # By slice, then by bucket. The bucket before first is kept for returning
    # and retention.
    found: dict[str | None, dict[int, list[Entry]]] = {}
    for time, entry in timed:
        index = params.buckets.index(time)
        if not first - 1 <= index <= last or not keep([entry], filters):
            continue
        name = None
        if line.slice_field is not None:
            name = text(entry.value(line.slice_field)) or params.missing_slice
        found.setdefault(name, {}).setdefault(index, []).append(entry)
    if line.slice_field is not None:
        found = _top(found, params.max_slices, params.other_slice)
    elif not found:
        found = {None: {}}
    answer = []
    for name, by_bucket in found.items():
        values = []
        for index in range(first, last + 1):
            value = _value(by_bucket.get(index, []), by_bucket.get(index - 1, []), line)
            values.append(None if value is None else round(value, params.precision))
        answer.append({"label": line.label, "slice": name, "values": values})
    return answer


def _top(
    found: dict[str | None, dict[int, list[Entry]]], most: int, other: str
) -> dict[str | None, dict[int, list[Entry]]]:
    """The most frequent slices, and the rest summed up as other."""

    def size(name: str | None) -> int:
        return sum(len(v) for v in found[name].values())

    names = sorted(found, key=lambda n: (-size(n), n or ""))
    top = {n: found[n] for n in names[:most]}
    rest = names[most:]
    if rest:
        merged: dict[int, list[Entry]] = {}
        for name in rest:
            for index, members in found[name].items():
                merged.setdefault(index, []).extend(members)
        top[other] = merged
    return top
