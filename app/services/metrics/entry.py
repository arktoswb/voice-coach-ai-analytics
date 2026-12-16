"""Entries: the one shape the table, logs and time series work on.

An entry is one record of an entity, such as one user or one agent call:

- metadata: values to filter, slice and group by, such as an agent's name or
  a time. Strings, numbers or booleans. A field without a value is left out.
- metrics: numbers to aggregate, such as a latency.
- details: large or nested values, such as an agent call's input, shown only
  when one entry is opened, never aggregated.

Field names may hold "/" to group related fields, such as data/step_count.
The core never changes an entry it is given, so the store can hand the same
entries to every request.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

Value = str | int | float | bool


@dataclass(frozen=True)
class Entry:
    name: str
    metadata: dict[str, Value]
    metrics: dict[str, float]
    details: dict[str, Any] = field(default_factory=dict)

    def value(self, name: str) -> Value | None:
        """The value of a metadata or metric field, or None."""
        found = self.metadata.get(name)
        if found is None:
            found = self.metrics.get(name)
        return found

    def public(self, with_details: bool) -> dict[str, Any]:
        """The entry as an answer gives it."""
        answer: dict[str, Any] = {
            "name": self.name,
            "metadata": self.metadata,
            "metrics": self.metrics,
        }
        if with_details:
            answer["details"] = self.details
        return answer


def with_details(entry: Entry, names: Iterable[str]) -> Entry:
    """The entry with the named fields, metadata or metrics, moved to its
    details: shown only when the entry is opened."""
    moving = [n for n in names if n in entry.metadata or n in entry.metrics]
    if not moving:
        return entry
    details = dict(entry.details)
    for name in moving:
        details[name] = entry.metadata.get(name, entry.metrics.get(name))
    return Entry(
        entry.name,
        {k: v for k, v in entry.metadata.items() if k not in moving},
        {k: v for k, v in entry.metrics.items() if k not in moving},
        details,
    )


class Category(StrEnum):
    """What kind of values a metadata field holds, across all entries."""

    # A time, such as created_at: shown as a range when aggregated.
    TIMESTAMP = "timestamp"
    # A few values shared by many entries, such as a status: worth slicing by.
    GROUP = "group"
    # A different value for each entry, such as an id.
    UNIQUE = "unique"
    # The same value in every entry.
    SAME = "same"


# ISO 8601 dates and times, as the loaders write them.
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?")


def is_timestamp(value: Value) -> bool:
    if not isinstance(value, str) or _TIMESTAMP.match(value) is None:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _categorize(values: list[Value], count: int) -> Category:
    """count is the number of entries, with or without a value."""
    if not values:
        return Category.SAME
    distinct = {str(v) for v in values}
    if len(distinct) == 1:
        # Present in some entries only: present or not is a group.
        return Category.SAME if len(values) == count else Category.GROUP
    # A time when every value is one, repeated or not: a summary compares
    # them all to find the range.
    if all(map(is_timestamp, values)):
        return Category.TIMESTAMP
    if len(distinct) == len(values):
        return Category.UNIQUE
    return Category.GROUP


def categorize(entries: Sequence[Entry]) -> dict[str, Category]:
    """The category of each metadata field, from its values in all entries."""
    values: dict[str, list[Value]] = {}
    for entry in entries:
        for name, value in entry.metadata.items():
            values.setdefault(name, []).append(value)
    return {name: _categorize(found, len(entries)) for name, found in values.items()}


def field_names(entries: Iterable[Entry]) -> tuple[list[str], list[str]]:
    """The metadata and the metric fields of the entries, each sorted."""
    metadata: set[str] = set()
    metrics: set[str] = set()
    for entry in entries:
        metadata.update(entry.metadata)
        metrics.update(entry.metrics)
    return sorted(metadata), sorted(metrics)


def text(value: Value | None) -> str | None:
    """A value as conditions compare it: booleans as true or false."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
