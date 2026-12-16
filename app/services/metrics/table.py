"""The table: entries filtered, sliced into rows, and summed up per row.

Each row is one value of the slices, such as one agent, with a cell per
column: a metric's mean, min, max and sum, a metadata value, or its range.
Without slices, the table has one row for all the entries.
"""

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.core.config import AbsentMetrics, SortOrder
from app.services.metrics.aggregate import (
    SIZE_COUNT,
    SIZE_DISTINCT,
    Summary,
    group,
    slice_options,
    summarize,
)
from app.services.metrics.conditions import keep, parse, parse_slices
from app.services.metrics.entry import Category, Entry, Value, text


class Unit(StrEnum):
    TIMESTAMP = "timestamp"
    NUMBER = "number"
    STRING = "string"


# CSV injection: a spreadsheet runs a cell starting with one of these as a
# formula, and exports hold text users wrote, such as names and messages. A
# text cell starting with one gets a quote in front, which spreadsheets show
# as text. Numbers are written as they are.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
FORMULA_ESCAPE = "'"


@dataclass(frozen=True)
class TableParams:
    filters: list[str] = field(default_factory=list)
    slices: list[str] = field(default_factory=list)
    # The fields to show, in order. Empty: every field.
    columns: list[str] = field(default_factory=list)
    sort_by: str | None = None
    sort_order: SortOrder = SortOrder.DESC
    absent_metrics: AbsentMetrics = AbsentMetrics.ALL_OR_NOTHING


@dataclass(frozen=True)
class Row:
    key: dict[str, Value | None]
    summary: Summary
    # The fields with one value in all the row's entries: what they have in
    # common, such as the theme of a row of users who all chose it, or all
    # of one user's fields in a row of one user. Left out: the row's slices,
    # its key, and the table's common fields, the same in every row.
    common: dict[str, Value]


@dataclass(frozen=True)
class Table:
    columns: list[dict[str, str]]
    rows: list[Row]
    filters: list[str]
    slices: list[str]
    # The fields with one value in all the kept entries, shown once for the
    # table instead of in each row.
    common: dict[str, Value]
    # The fields the kept entries can be sliced by, with their numbers of
    # values.
    slice_options: list[dict[str, Any]]
    sort_by: str | None
    sort_order: SortOrder
    total_entries: int

    def public(self) -> dict[str, Any]:
        names = [c["field"] for c in self.columns]
        return {
            "columns": self.columns,
            "rows": [
                {
                    "key": r.key,
                    "common": r.common,
                    "cells": {n: r.summary.cell(n) for n in names},
                }
                for r in self.rows
            ],
            "common": self.common,
            "filters": self.filters,
            "slices": self.slices,
            "slice_options": self.slice_options,
            "sort_by": self.sort_by,
            "sort_order": self.sort_order,
            "total_entries": self.total_entries,
        }

    def csv(self) -> str:
        """The table as CSV: a column per slice, then the value of each cell.
        Text that a spreadsheet would run as a formula is escaped."""
        out = io.StringIO()
        writer = csv.writer(out)
        names = [c["field"] for c in self.columns]
        writer.writerow([safe_text(n) for n in [*self.slices, *names]])
        for row in self.rows:
            cells = [row.summary.cell(n) or {} for n in names]
            writer.writerow(
                [
                    *(csv_text(v) for v in row.key.values()),
                    *(_csv_value(c) for c in cells),
                ]
            )
        return out.getvalue()


def safe_text(value: str) -> str:
    """Text as a CSV cell: escaped when a spreadsheet would run it as a
    formula."""
    if value.startswith(FORMULA_PREFIXES):
        return FORMULA_ESCAPE + value
    return value


def csv_text(value: Value | None) -> str:
    """A value as a cell: numbers as they are, text made safe."""
    found = text(value) or ""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return found
    return safe_text(found)


def _csv_value(cell: dict[str, Any]) -> str:
    if "value" in cell:
        return csv_text(cell["value"])
    if "min" in cell:
        low, high = text(cell["min"]), text(cell["max"])
        return safe_text(f"{low} to {high}")
    return ""


def _unit(name: str, categories: dict[str, Category], rows: list[Row]) -> Unit:
    if categories.get(name) is Category.TIMESTAMP:
        return Unit.TIMESTAMP
    # A time's earliest or latest is a time too.
    field, _, part = name.rpartition("/")
    if part in ("min", "max") and categories.get(field) is Category.TIMESTAMP:
        return Unit.TIMESTAMP
    for row in rows:
        cell = row.summary.cell(name)
        if cell is None:
            continue
        value = cell.get("value", cell.get("min"))
        if isinstance(value, int | float) and not isinstance(value, bool):
            return Unit.NUMBER
        return Unit.STRING
    return Unit.STRING


def _sort_key(row: Row, column: str) -> tuple[int, float, str]:
    cell = row.summary.cell(column) or {}
    value = cell.get("value", cell.get("max"))
    if value is None:
        return (1, 0.0, "")
    if isinstance(value, int | float) and not isinstance(value, bool):
        return (0, float(value), "")
    return (0, 0.0, str(value))


def create_table(
    entries: Sequence[Entry],
    categories: dict[str, Category],
    params: TableParams,
    distinct_field: str | None,
    precision: int,
) -> Table:
    """ValueError when a filter or slice is not a valid condition, or a
    slice is repeated."""
    filters = parse(params.filters)
    slices = parse_slices(params.slices)
    kept = keep(entries, filters)
    sliced = {s.field for s in slices}
    shared: dict[str, Value] = {}
    if kept:
        everything = summarize(
            kept, categories, params.absent_metrics, distinct_field, precision
        )
        shared = {
            name: cell["value"]
            for name, cell in everything.metadata.items()
            if "value" in cell
        }
    rows = []
    for key, found in group(kept, slices):
        summary = summarize(
            found, categories, params.absent_metrics, distinct_field, precision
        )
        rows.append(
            Row(
                key={s.label: value for s, value in zip(slices, key, strict=True)},
                summary=summary,
                common={
                    name: cell["value"]
                    for name, cell in summary.metadata.items()
                    if "value" in cell and name not in sliced and name not in shared
                },
            )
        )
    names = params.columns or _all_columns(rows, distinct_field)
    if params.sort_by is not None:
        sort_by = params.sort_by
        missing = [r for r in rows if r.summary.cell(sort_by) is None]
        present = [r for r in rows if r.summary.cell(sort_by) is not None]
        present.sort(
            key=lambda r: _sort_key(r, sort_by),
            reverse=params.sort_order is SortOrder.DESC,
        )
        rows = present + missing
    return Table(
        columns=[{"field": n, "unit": _unit(n, categories, rows).value} for n in names],
        rows=rows,
        common=shared,
        filters=[str(f) for f in filters],
        slices=[s.label for s in slices],
        slice_options=slice_options(kept, slices),
        sort_by=params.sort_by,
        sort_order=params.sort_order,
        total_entries=len(kept),
    )


def _all_columns(rows: list[Row], distinct_field: str | None) -> list[str]:
    size = [SIZE_COUNT] + ([SIZE_DISTINCT] if distinct_field else [])
    metadata = sorted({n for r in rows for n in r.summary.metadata})
    metrics = sorted({n for r in rows for n in r.summary.metrics} - set(size))
    return size + metadata + metrics
