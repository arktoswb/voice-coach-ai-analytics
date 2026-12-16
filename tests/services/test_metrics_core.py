"""The metrics core on entries made here: conditions, table, logs and time
series."""

import csv
import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import (
    AbsentMetrics,
    Aggregate,
    SortOrder,
)
from app.services.metrics.aggregate import (
    SIZE_COUNT,
    SIZE_DISTINCT,
    percentile,
    slice_options,
    summarize,
)
from app.services.metrics.conditions import Operator, fill, keep, parse, parse_one
from app.services.metrics.entry import Category, Entry, categorize, with_details
from app.services.metrics.logs import LogsParams, create_logs
from app.services.metrics.table import TableParams, create_table
from app.services.metrics.timeseries import (
    Buckets,
    Line,
    SeriesParams,
    create_series,
)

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


@pytest.mark.parametrize(
    "text",
    [
        "f:in:()",
        "f:in:( a )",
        "f:in:((x))",
        "f:in:(a:b),c",
        "f:not_in:(),x",
        "f:range:( 1):",
        "f:range::((2))",
        "f",
    ],
)
def test_a_condition_reads_back_from_its_text(text: str) -> None:
    condition = parse_one(text)
    assert parse_one(str(condition)) == condition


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
    # Two calls share a time: still a time.
    assert CATEGORIES["time"] is Category.TIMESTAMP
    assert CATEGORIES["ok"] is Category.GROUP  # present in some only
    mixed = [Entry("a", {"d": "2026-12-01"}, {}), Entry("b", {"d": True}, {})]
    assert categorize(mixed)["d"] is Category.UNIQUE


def test_table_shows_the_range_of_a_time_with_repeated_values() -> None:
    table = create_table(
        ENTRIES, CATEGORIES, TableParams(columns=["time"]), None, 2
    ).public()
    cell = table["rows"][0]["cells"]["time"]
    assert (cell["min"], cell["max"], cell["n"]) == (
        (NOW - timedelta(days=2)).isoformat(),
        NOW.isoformat(),
        len(ENTRIES),
    )
    assert "time" not in {o["field"] for o in table["slice_options"]}


def test_table_sums_up_a_field_mixing_a_time_and_a_boolean() -> None:
    mixed = [Entry("a", {"d": "2026-12-01"}, {}), Entry("b", {"d": True}, {})]
    table = create_table(mixed, categorize(mixed), TableParams(), None, 2)
    assert "d" not in table.rows[0].summary.metadata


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
        "median": 200,
        "p95": 290,
    }
    # One remake call has no latency: the subset that has it counts.
    assert rows["remake"]["latency"]["n"] == 1
    assert [r["key"]["agent"] for r in answer["rows"]] == ["create", "remake"]
    assert answer["total_entries"] == len(ENTRIES)
    # Not the time, not agent, already sliced by; ok is present or missing.
    # latency has 3 numbers and one call without it.
    assert answer["slice_options"] == [
        {"field": "ok", "kind": "value", "values": 2},
        {"field": "user_id", "kind": "value", "values": 2},
        {"field": "latency", "kind": "number", "values": 4, "min": 50, "max": 300},
    ]


def test_slice_options_come_from_the_filtered_entries_only() -> None:
    kept = keep(ENTRIES, parse(["agent:in:create"]))
    # Both create calls have no ok and the same agent: user_id and latency
    # vary.
    assert slice_options(kept, []) == [
        {"field": "user_id", "kind": "value", "values": 2},
        {"field": "latency", "kind": "number", "values": 2, "min": 100, "max": 300},
    ]
    # A field sliced by already, by value or by a condition, is not offered.
    taken = parse(["user_id", "latency:range:200:"])
    assert slice_options(kept, taken) == []
    # A metric with one number in every entry splits nothing.
    same = [call("a", "create", NOW, 5), call("b", "create", NOW, 5)]
    assert slice_options(same, []) == []


def test_a_table_row_shows_what_its_entries_have_in_common() -> None:
    entries = [
        call("1", "create", NOW, model="fast", route="a"),
        call("2", "create", NOW, model="fast", route="b"),
        call("3", "remake", NOW, model="slow", route="a"),
        call("4", "remake", NOW, model="slow", route="a"),
    ]
    table = create_table(
        entries, categorize(entries), TableParams(slices=["agent"]), None, 2
    )
    commons = {row.key["agent"]: row.common for row in table.rows}
    # The slice is the row's key, not repeated; a field that differs within
    # a row is left out; the time, the same in every entry, is the table's.
    assert commons == {
        "create": {"model": "fast"},
        "remake": {"model": "slow", "route": "a"},
    }
    assert table.common == {"time": NOW.isoformat()}
    public = table.public()
    assert public["rows"][0]["common"] == {"model": "fast"}
    assert public["common"] == {"time": NOW.isoformat()}


def test_a_row_of_one_entry_shows_all_its_fields() -> None:
    entries = [
        call("1", "create", NOW, person="Anna"),
        call("2", "create", NOW - timedelta(days=1), person="Ben"),
    ]
    table = create_table(
        entries, categorize(entries), TableParams(slices=["person"]), None, 2
    )
    # A field different for every entry, or a time, is still what a row of
    # one entry has: agent is the same everywhere, so the table's.
    assert [row.common for row in table.rows] == [
        {"time": NOW.isoformat()},
        {"time": (NOW - timedelta(days=1)).isoformat()},
    ]
    assert table.common == {"agent": "create"}
    # One time is its own earliest and latest.
    row = table.rows[0]
    assert row.summary.cell("time/min") == {"value": NOW.isoformat()}
    assert row.summary.cell("time/max") == {"value": NOW.isoformat()}


def test_a_column_may_be_a_part_of_a_field() -> None:
    table = create_table(
        ENTRIES,
        CATEGORIES,
        TableParams(
            slices=["agent"],
            columns=[
                "latency/max",
                "latency/sum",
                "latency/n",
                "latency/median",
                "time/min",
                "latency/x",
            ],
            absent_metrics=AbsentMetrics.ACCEPT_SUBSET,
        ),
        None,
        2,
    )
    remake = next(row for row in table.rows if row.key["agent"] == "remake")
    cells = {c["field"]: remake.summary.cell(c["field"]) for c in table.columns}
    # Remake calls: latencies 50 and none, at NOW - 1 day and NOW.
    assert cells["latency/max"] == {"value": 50}
    assert cells["latency/sum"] == {"value": 50}
    assert cells["latency/n"] == {"value": 1}
    assert cells["latency/median"] == {"value": 50}
    assert cells["time/min"] == {"value": (NOW - timedelta(days=1)).isoformat()}
    assert cells["latency/x"] is None
    units = {c["field"]: c["unit"] for c in table.columns}
    assert units["time/min"] == "timestamp"
    assert units["latency/n"] == "number"
    rows = list(csv.reader(io.StringIO(table.csv())))
    assert rows[0] == [
        "agent",
        "latency/max",
        "latency/sum",
        "latency/n",
        "latency/median",
        "time/min",
        "latency/x",
    ]


def test_table_keeps_true_and_1_apart_as_filters_do() -> None:
    entries = [
        Entry("a", {"x": True}, {}),
        Entry("b", {}, {"x": 1.0}),
        Entry("c", {}, {"x": 1.0}),
    ]
    table = create_table(
        entries, categorize(entries), TableParams(slices=["x"]), None, 2
    )
    counts = {
        repr(r.key["x"]): r.summary.metrics[SIZE_COUNT]["value"] for r in table.rows
    }
    assert counts == {"True": 1, "1.0": 2}
    assert len(keep(entries, parse(["x:in:true"]))) == 1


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


def test_csv_escapes_text_a_spreadsheet_would_run_and_keeps_numbers() -> None:
    entries = [
        Entry("a", {"name": "=HYPERLINK(1)", "-x": "@me"}, {"n": -3.0}),
        Entry("b", {"name": "Anna", "-x": "ok"}, {"n": -3.0}),
    ]
    table = create_table(
        entries,
        categorize(entries),
        TableParams(slices=["name"], columns=["-x", "n"]),
        None,
        2,
    )
    assert table.csv().splitlines() == [
        "name,'-x,n",
        "'=HYPERLINK(1),'@me,-3",
        "Anna,ok,-3",
    ]
    # The JSON answer keeps the text as it is.
    assert table.rows[0].key["name"] == "=HYPERLINK(1)"


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_escapes_every_formula_prefix(prefix: str) -> None:
    entries = [Entry("a", {"name": prefix + "1"}, {})]
    params = TableParams(slices=["name"], columns=["size/count"])
    table = create_table(entries, {}, params, None, 2)
    rows = list(csv.reader(io.StringIO(table.csv(), newline="")))
    assert rows[1] == ["'" + prefix + "1", "1"]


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
        LogsParams(groups=["agent"]),
        "time",
        "user_id",
        2,
    )
    groups = answer["entry_groups"]
    assert [g["key"]["agent"] for g in groups] == ["remake", "create"]
    assert [e["name"] for e in groups[1]["entries"]] == ["2", "1"]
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
        {"label": "Calls", "slice": None, "slice_kind": None, "values": [0, 1, 2, 1]}
    ]


def test_series_without_days_starts_at_the_first_entry() -> None:
    answer = series([Line("Calls", Aggregate.COUNT)], days=None)
    assert len(answer["buckets"]) == 3  # type: ignore[arg-type]


def test_series_can_end_at_the_last_entry_instead_of_now() -> None:
    later = NOW + timedelta(days=5)
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, later, 3, 100, end_at_last_entry=True),
        lines=[Line("Calls", Aggregate.COUNT)],
    )
    answer = create_series(ENTRIES, params, "time", None)
    assert answer["buckets"][-1] == NOW.replace(hour=0).isoformat()
    assert answer["lines"][0]["values"] == [0, 1, 2, 1]
    empty = create_series([], params, "time", None)
    assert empty == {"buckets": [], "partial": False, "lines": []}


def test_the_last_bucket_is_partial_until_it_is_over() -> None:
    # A series that ends now is in the middle of its last bucket.
    assert series([Line("Calls", Aggregate.COUNT)])["partial"] is True
    # Data that ends at its last entry comes in whole days: a day is over,
    # a week is not before the day that ends it.
    week = 7 * DAY
    sunday = NOW + timedelta(days=(6 - NOW.weekday()))
    for seconds, last, partial in (
        (DAY, NOW, False),
        (week, NOW, True),
        (week, sunday, False),
    ):
        params = SeriesParams(
            buckets=Buckets(ORIGIN, seconds, last + timedelta(days=7), 14, 100, True),
            lines=[Line("Calls", Aggregate.COUNT)],
        )
        entries = [*ENTRIES, call("5", "create", last)]
        assert create_series(entries, params, "time", None)["partial"] is partial


def test_a_filter_does_not_move_the_end_at_the_last_entry() -> None:
    later = NOW + timedelta(days=5)
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, later, 3, 100, end_at_last_entry=True),
        lines=[Line("Calls", Aggregate.COUNT)],
        # The create calls end the day before the last entry, a remake call.
        filters=["agent:in:create"],
    )
    answer = create_series(ENTRIES, params, "time", None)
    assert answer["buckets"][-1] == NOW.replace(hour=0).isoformat()
    assert answer["lines"][0]["values"] == [0, 1, 1, 0]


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


def test_share_is_the_part_of_the_entries_that_match() -> None:
    answer = series([Line("Fast", Aggregate.SHARE, match=["latency:range::100"])])
    # Buckets of 0, 1, 2 and 1 calls; latency 100, then 300 and none, then 50.
    assert answer["lines"][0]["values"] == [None, 1, 0, 1]  # type: ignore[index]


def test_a_share_needs_its_min_denominator_of_entries() -> None:
    line = Line("Fast", Aggregate.SHARE, match=["latency:range::100"])
    answer = series([replace(line, min_denominator=2)])
    # Only the bucket of 2 calls has enough of them.
    assert answer["lines"][0]["values"] == [None, None, 0, None]  # type: ignore[index]


def test_fill_puts_in_parameter_values() -> None:
    assert fill("latency:range:{limit}:", {"limit": 15000.0}) == "latency:range:15000:"
    assert fill("x:in:{a},{b}", {"a": 1.5, "b": -2.0}) == "x:in:1.5,-2"
    with pytest.raises(KeyError):
        fill("x:in:{a}", {})


def test_percentile_interpolates_between_the_nearest_values() -> None:
    assert percentile([5.0], 95) == 5
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentile([4.0, 1.0, 3.0, 2.0], 0) == 1
    assert percentile([4.0, 1.0, 3.0, 2.0], 100) == 4
    # Zeros counted, not listed, take their place among the numbers.
    for numbers, zeros in (([-2.0, 5.0, 3.0], 2), ([4.0], 3), ([], 2)):
        for which in (0, 25, 50, 95, 100):
            listed = percentile([*numbers, *[0.0] * zeros], which)
            assert percentile(numbers, which, zeros) == listed


def test_a_median_line_ignores_an_outlier_the_mean_follows() -> None:
    hour = 3_600_000.0
    entries = [call(str(n), "create", NOW, 10_000.0) for n in range(99)]
    entries.append(call("slow", "create", NOW, hour))
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, NOW, 0, 100),
        lines=[
            Line("Mean", Aggregate.MEAN, field="latency"),
            Line("Median", Aggregate.PERCENTILE, field="latency", percentile=50),
        ],
    )
    mean, median = (
        line["values"][0]
        for line in create_series(entries, params, "time", None)["lines"]
    )
    assert mean > 4 * 10_000
    assert median == 10_000


def test_series_counts_distinct_returning_and_retention() -> None:
    answer = series(
        [
            Line("Users", Aggregate.DISTINCT),
            Line("Returning", Aggregate.RETURNING),
            Line("Retention", Aggregate.RETENTION, min_denominator=1),
            Line("Strict", Aggregate.RETENTION, min_denominator=2),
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


def test_slices_rank_by_the_buckets_shown_only() -> None:
    before = NOW - timedelta(days=4)  # the bucket before a 3 day chart
    entries = [
        *(call(f"b{n}", "busy_before", before) for n in range(5)),
        call("s", "shown", NOW),
    ]
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, NOW, 3, 100),
        lines=[Line("Calls", Aggregate.COUNT, slice_field="agent")],
        max_slices=1,
    )
    lines = create_series(entries, params, "time", None)["lines"]
    assert [line["slice"] for line in lines] == ["shown", "other"]


def test_slices_named_like_other_or_missing_stay_their_own_lines() -> None:
    entries = [
        *(call(f"o{n}", "other", NOW) for n in range(3)),
        *(call(f"n{n}", "none", NOW) for n in range(2)),
        call("e", "", NOW),
        Entry("m", {"time": NOW.isoformat()}, {}),
        call("x", "rare", NOW),
    ]
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, NOW, 0, 100),
        lines=[Line("Calls", Aggregate.COUNT, slice_field="agent")],
        max_slices=4,
        other_slice="other",
        missing_slice="none",
    )
    lines = create_series(entries, params, "time", None)["lines"]
    found = [(line["slice_kind"], line["slice"], line["values"]) for line in lines]
    assert found == [
        ("value", "other", [3]),
        ("value", "none", [2]),
        ("missing", "none", [1]),
        ("value", "", [1]),
        ("other", "other", [1]),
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


@pytest.mark.parametrize(
    ("absent", "expected"),
    [
        (
            AbsentMetrics.NULLIFY,
            {"value": 1.5, "min": 0.0, "max": 4.0, "n": 4, "median": 1.0, "p95": 3.7},
        ),
        (
            AbsentMetrics.ACCEPT_SUBSET,
            {"value": 3.0, "min": 2.0, "max": 4.0, "n": 2, "median": 3.0, "p95": 3.9},
        ),
        (AbsentMetrics.ALL_OR_NOTHING, None),
    ],
)
def test_a_metric_some_entries_lack(
    absent: AbsentMetrics, expected: dict[str, float] | None
) -> None:
    entries = [
        Entry("a", {}, {"x": 2.0, "all": 1.0}),
        Entry("b", {}, {"x": 4.0, "all": 1.0}),
        Entry("c", {}, {"all": 1.0}),
        Entry("d", {}, {"all": 1.0}),
    ]
    metrics = summarize(entries, {}, absent, None, 6).metrics
    # A metric every entry has is the same under each policy.
    assert metrics["all"] == {
        "value": 1.0,
        "min": 1.0,
        "max": 1.0,
        "sum": 4.0,
        "n": 4,
        "median": 1.0,
        "p95": 1.0,
    }
    if expected is None:
        assert "x" not in metrics
    else:
        assert metrics["x"] == {**expected, "sum": 6.0}


@pytest.mark.parametrize(
    "slices", [["agent", "agent"], ["agent;  agent "], ["ok:in:1", "ok:in:(1)"]]
)
def test_a_table_or_logs_sliced_twice_by_the_same_is_refused(
    slices: list[str],
) -> None:
    with pytest.raises(ValueError, match="Sliced twice"):
        create_table(ENTRIES, CATEGORIES, TableParams(slices=slices), None, 2)
    with pytest.raises(ValueError, match="Sliced twice"):
        create_logs(ENTRIES, CATEGORIES, LogsParams(groups=slices), "time", None, 2)


@pytest.mark.parametrize("days", [4, 5, 10**6, 10**12])
def test_days_past_max_buckets_start_at_the_oldest_bucket(days: int) -> None:
    params = SeriesParams(
        buckets=Buckets(ORIGIN, DAY, NOW, days, max_buckets=4),
        lines=[Line("Calls", Aggregate.COUNT)],
    )
    answer = create_series(ENTRIES, params, "time", None)
    assert len(answer["buckets"]) == 4
    assert answer["buckets"][-1] == NOW.replace(hour=0).isoformat()


def test_detail_fields_move_from_metadata_and_metrics_to_details() -> None:
    entry = Entry("a", {"agent": "x", "prompt": "hi"}, {"n": 1.0, "cost": 2.0})
    moved = with_details(entry, ["prompt", "cost", "absent"])
    assert moved.metadata == {"agent": "x"}
    assert moved.metrics == {"n": 1.0}
    assert moved.details == {"prompt": "hi", "cost": 2.0}
    # The entry given is left as it is; one without them is the same entry.
    assert entry.details == {}
    assert with_details(entry, ["absent"]) is entry
