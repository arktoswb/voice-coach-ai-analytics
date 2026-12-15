"""The metrics core on entries made here: conditions, table, logs and time
series."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import AbsentMetrics, Aggregate, EntryOrder, SortOrder
from app.services.metrics.aggregate import SIZE_COUNT, SIZE_DISTINCT
from app.services.metrics.conditions import Operator, keep, parse, parse_one
from app.services.metrics.entry import Category, Entry, categorize
from app.services.metrics.logs import LogsParams, create_logs
from app.services.metrics.table import TableParams, create_table
from app.services.metrics.timeseries import Buckets, Line, SeriesParams, create_series

# A Monday.
ORIGIN = datetime(1970, 1, 5, tzinfo=UTC)
DAY = 86400.0
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def call(
    name: str,
    agent: str,
    at: datetime,
    latency: float | None = None,
    user: str | None = None,
    **more: str | bool,
) -> Entry:
    metadata: dict[str, str | int | float | bool] = {
        "agent": agent,
        "time": at.isoformat(),
        **more,
    }
    if user is not None:
        metadata["user_id"] = user
    metrics = {} if latency is None else {"latency": latency}
    return Entry(name, metadata, metrics, {"input": {"prompt": name}})


ENTRIES = [
    call("1", "create", NOW - timedelta(days=2), 100, "u1"),
    call("2", "create", NOW - timedelta(days=1), 300, "u2"),
    call("3", "remake", NOW - timedelta(days=1), None, "u1", ok=True),
    call("4", "remake", NOW, 50, "u1"),
]
CATEGORIES = categorize(ENTRIES)


# Conditions


def test_parse_reads_each_operator_and_parenthesized_values() -> None:
    found = parse(["agent:in:a,(b:c);ok", "time:range:(2026-12-01T00:00:00):"])
    assert [(c.field, c.operator) for c in found] == [
        ("agent", Operator.IN),
        ("ok", Operator.PRESENT),
        ("time", Operator.RANGE),
    ]
    assert found[0].values == ("a", "b:c")
    assert found[2].low == "2026-12-01T00:00:00"
    assert found[2].high is None
    assert [str(c) for c in found] == [
        "agent:in:a,(b:c)",
        "ok",
        "time:range:(2026-12-01T00:00:00):",
    ]


@pytest.mark.parametrize(
    "text", ["agent:between:a", "agent:in:", ":in:a", "agent:in:(a", "x:range:1"]
)
def test_parse_refuses_a_wrong_condition(text: str) -> None:
    with pytest.raises(ValueError):
        parse_one(text)


def test_conditions_compare_text_booleans_and_numbers() -> None:
    assert parse_one("ok:in:true").matches(True)
    assert parse_one("n:in:3").matches(3.0)
    assert parse_one("n:range:2:10").matches(9)
    assert not parse_one("n:range:2:10").matches(11)
    assert parse_one("agent:not_in:create").matches(None)
    assert not parse_one("agent:range::z").matches(None)


def test_keep_applies_every_filter() -> None:
    kept = keep(ENTRIES, parse(["agent:in:remake", "latency"]))
    assert [e.name for e in kept] == ["4"]


def test_categorize_tells_groups_times_and_unique_values() -> None:
    assert CATEGORIES["agent"] is Category.GROUP
    assert CATEGORIES["time"] is Category.GROUP  # two calls share a time
    assert categorize(ENTRIES[:2])["time"] is Category.TIMESTAMP
    assert CATEGORIES["ok"] is Category.GROUP  # present in some only


# Table


def test_table_slices_into_rows_and_sums_them_up() -> None:
    table = create_table(
        ENTRIES,
        CATEGORIES,
        TableParams(
            slices=["agent"],
            columns=[SIZE_COUNT, SIZE_DISTINCT, "latency"],
            sort_by=SIZE_DISTINCT,
            sort_order=SortOrder.DESC,
            absent_metrics=AbsentMetrics.ACCEPT_SUBSET,
        ),
        distinct_field="user_id",
        precision=2,
    )
    answer = table.public()
    rows = {r["key"]["agent"]: r["cells"] for r in answer["rows"]}
    assert rows["create"][SIZE_COUNT]["value"] == 2
    assert rows["create"][SIZE_DISTINCT]["value"] == 2
    assert rows["create"]["latency"] == {
        "value": 200,
        "min": 100,
        "max": 300,
        "sum": 400,
        "n": 2,
    }
    # One remake call has no latency: the subset that has it counts.
    assert rows["remake"]["latency"]["n"] == 1
    assert [r["key"]["agent"] for r in answer["rows"]] == ["create", "remake"]
    assert answer["total_entries"] == len(ENTRIES)
    assert "agent" not in answer["slice_candidates"]


def test_table_leaves_out_a_metric_some_entries_lack_by_default() -> None:
    table = create_table(
        ENTRIES,
        CATEGORIES,
        TableParams(slices=["agent"]),
        distinct_field=None,
        precision=2,
    )
    rows = {r.key["agent"]: r.summary for r in table.rows}
    assert "latency" in rows["create"].metrics
    assert "latency" not in rows["remake"].metrics
    assert SIZE_DISTINCT not in rows["create"].metrics


def test_table_without_slices_has_one_row_and_a_csv() -> None:
    table = create_table(
        ENTRIES,
        CATEGORIES,
        TableParams(filters=["agent:in:create"], columns=["agent", "latency"]),
        distinct_field="user_id",
        precision=2,
    )
    assert len(table.rows) == 1
    lines = table.csv().splitlines()
    assert lines == ["agent,latency", "create,200"]


def test_table_refuses_a_wrong_filter() -> None:
    with pytest.raises(ValueError):
        create_table(ENTRIES, CATEGORIES, TableParams(filters=["a:b:c"]), None, 2)


# Logs


def test_logs_page_through_entries_newest_first_without_details() -> None:
    answer = create_logs(
        ENTRIES, CATEGORIES, LogsParams(offset=1, limit=2), "time", "user_id", 2
    )
    names = [e["name"] for e in answer["entries"]]
    assert names in (["2", "3"], ["3", "2"])
    assert answer["total_entries"] == len(ENTRIES)
    assert all("details" not in e for e in answer["entries"])


def test_logs_group_entries_newest_group_first() -> None:
    answer = create_logs(
        ENTRIES,
        CATEGORIES,
        LogsParams(groups=["agent"], entry_order=EntryOrder.OLDEST_FIRST),
        "time",
        "user_id",
        2,
    )
    groups = answer["entry_groups"]
    assert [g["key"]["agent"] for g in groups] == ["remake", "create"]
    assert [e["name"] for e in groups[1]["entries"]] == ["1", "2"]
    assert groups[1]["summary"]["metrics"][SIZE_COUNT]["value"] == 2
    assert answer["total_groups"] == 2


# Time series


def series(
    lines: list[Line], days: int | None = 3, filters: list[str] | None = None
) -> dict[str, object]:
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, NOW, days, max_buckets=100),
        lines=lines,
        filters=filters or [],
        max_slices=1,
    )
    return create_series(ENTRIES, params, "time", "user_id")


def test_series_has_every_bucket_up_to_now() -> None:
    answer = series([Line("Calls", Aggregate.COUNT)])
    start = NOW.replace(hour=0)
    assert answer["buckets"] == [
        (start - timedelta(days=n)).isoformat() for n in (3, 2, 1, 0)
    ]
    assert answer["lines"] == [
        {"label": "Calls", "slice": None, "values": [0, 1, 2, 1]}
    ]


def test_series_without_days_starts_at_the_first_entry() -> None:
    answer = series([Line("Calls", Aggregate.COUNT)], days=None)
    assert len(answer["buckets"]) == 3  # type: ignore[arg-type]


def test_series_aggregates_numbers_with_gaps() -> None:
    answer = series(
        [
            Line("Mean", Aggregate.MEAN, field="latency"),
            Line("Sum", Aggregate.SUM, field="latency"),
            Line("Max", Aggregate.MAX, field="latency"),
        ]
    )
    values = [line["values"] for line in answer["lines"]]  # type: ignore[attr-defined]
    assert values == [
        [None, 100, 300, 50],
        [0, 100, 300, 50],
        [None, 100, 300, 50],
    ]


def test_series_counts_distinct_returning_and_retention() -> None:
    answer = series(
        [
            Line("Users", Aggregate.DISTINCT),
            Line("Returning", Aggregate.RETURNING),
            Line("Retention", Aggregate.RETENTION, min_previous=1),
            Line("Strict", Aggregate.RETENTION, min_previous=2),
        ]
    )
    values = [line["values"] for line in answer["lines"]]  # type: ignore[attr-defined]
    assert values == [
        [0, 1, 2, 1],
        [0, 0, 1, 1],
        [None, None, 1, 0.5],
        [None, None, None, 0.5],
    ]


def test_series_slices_the_most_frequent_values_and_sums_up_the_rest() -> None:
    answer = series(
        [Line("Calls", Aggregate.COUNT, slice_field="agent")], filters=["user_id"]
    )
    lines = answer["lines"]
    assert [(line["slice"], line["values"]) for line in lines] == [  # type: ignore[attr-defined]
        ("create", [0, 1, 1, 0]),
        ("other", [0, 0, 1, 1]),
    ]


def test_series_refuses_a_line_without_its_field() -> None:
    with pytest.raises(ValueError):
        create_series(
            ENTRIES,
            SeriesParams(
                buckets=Buckets(ORIGIN, DAY, NOW, 3, 100),
                lines=[Line("Users", Aggregate.DISTINCT)],
            ),
            "time",
            None,
        )
