"""Logs: the entries one by one, newest first, or grouped.

Without groups, the answer pages through the entries. With groups, such as
by telemetry session, it pages through the groups, newest first by their
latest entry, each with a summary and all its entries. Entries leave out
their details: one entry is opened with its details by name.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.config import AbsentMetrics, EntryOrder
from app.services.metrics.aggregate import (
    by_time,
    group,
    group_candidates,
    latest,
    summarize,
)
from app.services.metrics.conditions import keep, parse
from app.services.metrics.entry import Category, Entry


@dataclass(frozen=True)
class LogsParams:
    filters: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    # The order of entries within a group. Groups, and entries without
    # groups, always come newest first.
    entry_order: EntryOrder = EntryOrder.NEWEST_FIRST
    offset: int = 0
    limit: int = 50


def create_logs(
    entries: Sequence[Entry],
    categories: dict[str, Category],
    params: LogsParams,
    time_field: str,
    distinct_field: str | None,
    precision: int,
) -> dict[str, Any]:
    """ValueError when a filter or group is not a valid condition."""
    filters = parse(params.filters)
    groups = parse(params.groups)
    kept = by_time(keep(entries, filters), time_field, newest_first=True)
    page = slice(params.offset, params.offset + params.limit)
    answer: dict[str, Any] = {
        "filters": [str(f) for f in filters],
        "groups": [g.label for g in groups],
        "group_candidates": group_candidates(categories, groups),
        "total_entries": len(kept),
        "offset": params.offset,
        "limit": params.limit,
    }
    if not groups:
        answer["entries"] = [e.public(with_details=False) for e in kept[page]]
        return answer
    found = list(group(kept, groups).items())
    found.sort(key=lambda item: latest(item[1], time_field), reverse=True)
    newest_first = params.entry_order is EntryOrder.NEWEST_FIRST
    answer["total_groups"] = len(found)
    answer["entry_groups"] = [
        {
            "key": {g.label: v for g, v in zip(groups, key, strict=True)},
            "summary": summarize(
                members,
                categories,
                AbsentMetrics.ACCEPT_SUBSET,
                distinct_field,
                precision,
            ).public(),
            "entries": [
                e.public(with_details=False)
                for e in by_time(members, time_field, newest_first)
            ],
        }
        for key, members in found[page]
    ]
    return answer
