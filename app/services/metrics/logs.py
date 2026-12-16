"""Logs: the entries one by one, newest first, or grouped.

The logs CSV has every entry the filters keep, newest first, with all its
fields, details included as JSON: for reading the logs elsewhere.

Without groups, the answer pages through the entries. With groups, such as
by telemetry session, it pages through the groups, newest first by their
latest entry, each with a summary and all its entries, newest first. Entries
leave out their details: one entry is opened with its details by name.
"""

import csv
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.config import AbsentMetrics
from app.services.metrics.aggregate import (
    group,
    latest,
    newest_first,
    slice_options,
    summarize,
)
from app.services.metrics.conditions import keep, parse, parse_slices
from app.services.metrics.entry import Category, Entry
from app.services.metrics.table import csv_text, safe_text


@dataclass(frozen=True)
class LogsParams:
    filters: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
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
    """ValueError when a filter or group is not a valid condition, or a
    group is repeated."""
    filters = parse(params.filters)
    groups = parse_slices(params.groups)
    kept = newest_first(keep(entries, filters), time_field)
    page = slice(params.offset, params.offset + params.limit)
    answer: dict[str, Any] = {
        "filters": [str(f) for f in filters],
        "groups": [g.label for g in groups],
        "group_options": slice_options(kept, groups),
        "total_entries": len(kept),
        "offset": params.offset,
        "limit": params.limit,
    }
    if not groups:
        answer["entries"] = [e.public(with_details=False) for e in kept[page]]
        return answer
    found = group(kept, groups)
    found.sort(key=lambda item: latest(item[1], time_field), reverse=True)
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
                e.public(with_details=False) for e in newest_first(members, time_field)
            ],
        }
        for key, members in found[page]
    ]
    return answer


def create_logs_csv(
    entries: Sequence[Entry], filters: list[str], time_field: str
) -> str:
    """Every entry the filters keep, newest first: a row per entry, a column
    per field, its name first. Metadata, then metrics, then details, each
    sorted by name; a detail that is not text is written as JSON. Text that
    a spreadsheet would run as a formula is escaped. ValueError when a
    filter is not a valid condition."""
    kept = newest_first(keep(entries, parse(filters)), time_field)
    metadata = sorted({n for e in kept for n in e.metadata})
    metrics = sorted({n for e in kept for n in e.metrics} - set(metadata))
    details = sorted(
        {n for e in kept for n in e.details} - set(metadata) - set(metrics)
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([safe_text(n) for n in ["name", *metadata, *metrics, *details]])
    for entry in kept:
        writer.writerow(
            [
                csv_text(entry.name),
                *(csv_text(entry.metadata.get(n)) for n in metadata),
                *(csv_text(entry.metrics.get(n)) for n in metrics),
                *(_detail(entry.details.get(n)) for n in details),
            ]
        )
    return out.getvalue()


def _detail(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return safe_text(value)
    return safe_text(json.dumps(value, ensure_ascii=False))
