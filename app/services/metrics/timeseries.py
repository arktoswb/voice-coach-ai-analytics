"""Time series: one value per time bucket, such as a day or a week, per line.

Buckets are aligned to an origin, so a week bucket always starts on the
origin's weekday at its time, in UTC. The series runs from the first bucket
of the range to its end, with every bucket in between, so a chart shows the
days without entries too. It ends at the bucket of now, or, for data that
comes later such as Historic Data, at the bucket of the entity's last entry,
whatever the filters keep, so the buckets not filled yet do not show as zero.
days counts back from the end.

partial says the last bucket is not over: the data runs only into part of
it, such as today, or the current week, so its value is not comparable with
the others yet. A series that ends now always has one. Data that ends at its
last entry comes in whole days, such as Historic Data's frozen days, so its
last bucket is partial only when the last entry's day does not end it, as a
week before its Sunday.

Each line takes the entries that match its filters and computes, for each
bucket, one aggregate of them:

- count: the number of entries.
- sum, mean, min, max: of a numeric field. mean, min and max are null in a
  bucket without values.
- share: the share of the entries that match the line's match conditions,
  such as calls slower than a threshold among all calls. Null in a bucket
  with fewer than min_denominator entries, or none.
- percentile: the given percentile of a numeric field, interpolated between
  the two nearest values, such as 50 for the median. Unlike the mean, a few
  outliers barely move it. Null in a bucket without values.
- distinct: the number of different values of a field, such as users.
- returning: how many of those values were also in the bucket before.
- retention: returning divided by the bucket before's distinct, or null when
  the bucket before had fewer than min_denominator values, or none.

A line with slice_field becomes one line per value of that field, the most
frequent first. Past max_slices, the rest are summed up as one more line.
Each sliced line has slice, its label, and slice_kind: value for a value of
the field, missing for the entries without one, labeled missing_slice, and
other for the rest summed up, labeled other_slice. A real value equal to one
of those labels stays a line of its own.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from dataclasses import field as default
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from app.core.config import DISTINCT_AGGREGATES, Aggregate
from app.services.metrics.conditions import keep, parse
from app.services.metrics.entry import Entry, text

# Aggregates that read the values of a field.
NEEDS_FIELD = {
    Aggregate.SUM,
    Aggregate.MEAN,
    Aggregate.MIN,
    Aggregate.MAX,
    Aggregate.PERCENTILE,
}


class SliceKind(StrEnum):
    VALUE = "value"
    MISSING = "missing"
    OTHER = "other"


# A sliced line's key: its kind, and the field's value for kind value.
SliceKey = tuple[SliceKind, str | None]
# Lines by key, then entries by bucket.
Sliced = dict[SliceKey | None, dict[int, list[Entry]]]


@dataclass(frozen=True)
class Line:
    label: str
    aggregate: Aggregate
    field: str | None = None
    filters: list[str] = default(default_factory=list)
    slice_field: str | None = None
    # share and retention: the least denominator a bucket needs for a value.
    min_denominator: int = 1
    # percentile only, from 0 to 100.
    percentile: float | None = None
    # share only: the conditions an entry matches to count.
    match: list[str] = default(default_factory=list)


@dataclass(frozen=True)
class Buckets:
    origin: datetime
    seconds: float
    now: datetime
    # How far back from the end, or None for all entries.
    days: int | None
    max_buckets: int
    # End at the last entry's bucket instead of now's.
    end_at_last_entry: bool = False

    def index(self, time: datetime) -> int:
        return int((time - self.origin).total_seconds() // self.seconds)

    def start(self, index: int) -> datetime:
        return self.origin + timedelta(seconds=index * self.seconds)

    def window_start(self, end: datetime) -> int | None:
        """The first bucket of the days ending at end, at most max_buckets
        back. None without days. A window past max_buckets is not computed
        as a date, which may lie before year 1."""
        if self.days is None:
            return None
        oldest = self.index(end) - self.max_buckets + 1
        if self.days * 86400 >= self.max_buckets * self.seconds:
            return oldest
        return max(self.index(end - timedelta(days=self.days)), oldest)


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
    if line.aggregate is Aggregate.SHARE:
        if not entries or len(entries) < line.min_denominator:
            return None
        return len(keep(entries, parse(line.match))) / len(entries)
    assert line.field is not None
    name = line.field
    if line.aggregate in DISTINCT_AGGREGATES:
        now = {text(e.value(name)) for e in entries} - {None}
        if line.aggregate is Aggregate.DISTINCT:
            return float(len(now))
        before = {text(e.value(name)) for e in previous} - {None}
        returning = len(now & before)
        if line.aggregate is Aggregate.RETURNING:
            return float(returning)
        if len(before) < line.min_denominator or not before:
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
    if line.aggregate is Aggregate.PERCENTILE:
        assert line.percentile is not None, "create_series checks it"
        return percentile(numbers, line.percentile)
    return min(numbers) if line.aggregate is Aggregate.MIN else max(numbers)


def percentile(numbers: list[float], which: float) -> float:
    """The percentile of the numbers, which must not be empty, interpolated
    between the two nearest ranks: 0 is the least, 100 the greatest."""
    ordered = sorted(numbers)
    rank = (len(ordered) - 1) * which / 100
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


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
    end = buckets.now
    if buckets.end_at_last_entry:
        # The last entry of all, not of those the filters keep: a filter can
        # leave out the last days, where a zero is real.
        times = [t for e in entries if (t := entry_time(e, time_field)) is not None]
        if not times:
            return {"buckets": [], "partial": False, "lines": []}
        end = max(times)
    last = buckets.index(end)
    covered = end
    if buckets.end_at_last_entry:
        covered = datetime.combine(end.date(), datetime.min.time(), end.tzinfo)
        covered += timedelta(days=1)
    first = buckets.window_start(end)
    if first is None:
        first = min((buckets.index(t) for t, _ in timed), default=last)
    first = max(first, last - buckets.max_buckets + 1)
    lines: list[dict[str, Any]] = []
    for line in params.lines:
        if line.aggregate in DISTINCT_AGGREGATES and line.field is None:
            line = replace(line, field=distinct_field)
        needs_field = line.aggregate not in (Aggregate.COUNT, Aggregate.SHARE)
        if needs_field and line.field is None:
            raise ValueError(f"Line {line.label!r}: {line.aggregate} needs a field")
        if (line.aggregate is Aggregate.SHARE) != bool(line.match):
            raise ValueError(f"Line {line.label!r}: match goes with aggregate share")
        parse(line.match)
        if (line.aggregate is Aggregate.PERCENTILE) != (line.percentile is not None):
            raise ValueError(
                f"Line {line.label!r}: percentile goes with aggregate percentile"
            )
        lines.extend(_line(timed, line, params, first, last))
    return {
        "buckets": [buckets.start(i).isoformat() for i in range(first, last + 1)],
        "partial": buckets.start(last + 1) > covered,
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
    found: Sliced = {}
    for time, entry in timed:
        index = params.buckets.index(time)
        if not first - 1 <= index <= last or not keep([entry], filters):
            continue
        key: SliceKey | None = None
        if line.slice_field is not None:
            shown = text(entry.value(line.slice_field))
            kind = SliceKind.MISSING if shown is None else SliceKind.VALUE
            key = (kind, shown)
        found.setdefault(key, {}).setdefault(index, []).append(entry)
    if line.slice_field is not None:
        found = _top(found, params.max_slices, first)
    elif not found:
        found = {None: {}}
    answer = []
    for key, by_bucket in found.items():
        values = []
        for index in range(first, last + 1):
            value = _value(by_bucket.get(index, []), by_bucket.get(index - 1, []), line)
            values.append(None if value is None else round(value, params.precision))
        answer.append(
            {
                "label": line.label,
                "slice": _slice_label(key, params),
                "slice_kind": None if key is None else key[0],
                "values": values,
            }
        )
    return answer


def _slice_label(key: SliceKey | None, params: SeriesParams) -> str | None:
    if key is None:
        return None
    kind, value = key
    if kind is SliceKind.MISSING:
        return params.missing_slice
    if kind is SliceKind.OTHER:
        return params.other_slice
    return value


def _top(found: Sliced, most: int, first: int) -> Sliced:
    """The slices most frequent in the buckets shown, from first on, and the
    rest summed up as one more. The bucket before first, kept for returning
    and retention, does not count."""

    def size(key: SliceKey | None) -> int:
        return sum(len(v) for i, v in found[key].items() if i >= first)

    def order(key: SliceKey | None) -> tuple[int, str, str]:
        kind, value = key or (SliceKind.VALUE, None)
        return -size(key), kind, value or ""

    keys = sorted(found, key=order)
    top = {k: found[k] for k in keys[:most]}
    rest = keys[most:]
    if rest:
        merged: dict[int, list[Entry]] = {}
        for key in rest:
            for index, members in found[key].items():
                merged.setdefault(index, []).extend(members)
        top[(SliceKind.OTHER, None)] = merged
    return top
