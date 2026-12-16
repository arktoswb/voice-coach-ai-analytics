"""The metrics endpoints over data pulled from a fake service feed: each
entity's table, CSV, schema, logs, entry and time series, every configured
view, and the store that keeps answers until the next ingest."""

import csv
import io
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import (
    Aggregate,
    AppConfig,
    LogsView,
    SeriesEnd,
    SeriesGraph,
    SeriesLine,
    TableView,
    TimeseriesView,
    parameters_in,
)
from app.services.metrics import views
from app.services.metrics.aggregate import SIZE_COUNT
from app.services.metrics.conditions import fill
from tests.services.fake_feed import (
    FakeFeed,
    agent_call,
    artifact,
    contact_message,
    feature_request,
    session_log,
    telemetry,
    user,
)

NOW = datetime.now(UTC)
TODAY = NOW.date()


@pytest.fixture
def analytics_config(config: AppConfig) -> AppConfig:
    """Historic Data from three days ago, so a pull freezes some days."""
    historic = config.historic.model_copy(
        update={"start_date": TODAY - timedelta(days=3)}
    )
    return config.model_copy(update={"historic": historic})


@pytest.fixture
def feed(analytics_config: AppConfig) -> FakeFeed:
    feed = FakeFeed(analytics_config)
    feed.upsert("users", 1, user(NOW - timedelta(days=5), name="Anna"))
    feed.upsert("users", 2, user(NOW - timedelta(days=1), name="Ben", theme="ocean"))
    feed.upsert("artifacts", 1, artifact(1, NOW - timedelta(days=4)))
    feed.upsert("artifacts", 2, artifact(1, NOW - timedelta(days=2)))
    feed.upsert("session_logs", 1, session_log(1, NOW - timedelta(days=2)))
    feed.upsert("feature_requests", 1, feature_request(1, NOW - timedelta(days=1)))
    feed.upsert("contact_messages", 1, contact_message(None, NOW))
    feed.upsert("agent_calls", 1, agent_call(1, NOW - timedelta(days=1)))
    control = {**agent_call(2, NOW), "experiment": "exp", "variant": "control"}
    feed.upsert("agent_calls", 2, control)
    variant = {
        **agent_call(2, NOW),
        "experiment": "exp",
        "variant": "fast",
        "control_call_id": 2,
        "status": "provider_failed",
        "tokens_input": None,
        "tokens_output": None,
    }
    feed.upsert("agent_calls", 3, variant)
    event = telemetry("e1", "1", NOW - timedelta(days=1), event="artifact_created")
    event["event_data"] = {"artifact_id": "7", "step_count": 3, "origin": "ai"}
    feed.event("e1", event)
    feed.event("e2", telemetry("e2", "1", NOW))
    feed.event("e3", telemetry("e3", "2", NOW))
    return feed


@pytest.fixture
def client(analytics_config: AppConfig, feed: FakeFeed) -> Iterator[TestClient]:
    from app.main import create_app

    app = create_app(
        analytics_config, source_transport=httpx2.MockTransport(feed.handle)
    )
    with TestClient(app) as client:
        assert client.post("/feed/pull").json()["error"] is None
        yield client


def post(client: TestClient, path: str, body: dict[str, Any]) -> Any:
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def view_series(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    """A view's streamed series, put back together: the view message's
    filters, days and graph ids, each graph's buckets and lines in the order
    they came, and the errors. Checks the messages come in order."""
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/x-ndjson"
    messages = [json.loads(line) for line in response.text.splitlines()]
    first, *rest, last = messages
    assert first["kind"] == "view"
    assert last == {"kind": "done"}
    graphs: dict[str, dict[str, Any]] = {
        id: {"id": id, "buckets": [], "lines": []} for id in first["graphs"]
    }
    errors = []
    done: list[str] = []
    for message in rest:
        assert message.get("graph") not in done, "a graph's messages come together"
        if message["kind"] == "graph":
            done.append(message["graph"])
        elif message["kind"] == "error":
            errors.append(message)
        else:
            assert message["kind"] == "line"
            graph = graphs[message["graph"]]
            graph["buckets"] = message["buckets"]
            graph["lines"] += message["lines"]
    assert done == first["graphs"]
    return {
        "filters": first["filters"],
        "days": first["days"],
        "graphs": list(graphs.values()),
        "errors": errors,
    }


def test_every_entity_places_its_entries_in_time(
    client: TestClient, analytics_config: AppConfig
) -> None:
    for entity, settings in analytics_config.metrics.entities.items():
        schema = client.get(f"/analytics/{entity}/schema").json()
        fields = {f["field"] for f in schema["fields"]["metadata"]}
        assert settings.time_field in fields, entity
        if settings.distinct_field is not None and entity != "contact_messages":
            assert settings.distinct_field in fields, entity


def test_users_have_their_settings_and_totals(client: TestClient) -> None:
    table = post(
        client,
        "/analytics/users/table",
        {"slices": ["user_id"], "absent_metrics": "accept_subset"},
    )
    rows = {r["key"]["user_id"]: r["cells"] for r in table["rows"]}
    assert rows["1"]["name"]["value"] == "Anna"
    assert rows["1"]["artifacts"]["value"] == 2
    assert rows["1"]["coach_sessions"]["value"] == 1
    assert rows["1"]["telemetry_events"]["value"] == 2
    assert rows["1"]["agent_calls"]["value"] == 1
    assert rows["2"]["artifacts"]["value"] == 0
    # From signup to the latest event: Anna 5 days ago until now.
    assert rows["1"]["lifespan_days"]["value"] == 5
    assert rows["1"]["lifespan_hours"]["value"] == 120
    assert rows["2"]["lifespan_days"]["value"] == 1


def test_telemetry_events_are_flattened_with_their_user(
    client: TestClient, analytics_config: AppConfig
) -> None:
    entry = client.get("/analytics/telemetry_events/logs/e1").json()
    flatten = analytics_config.metrics.telemetry_events.flatten
    data, client_system = flatten["event_data"], flatten["client_system"]
    user_prefix = analytics_config.metrics.user_prefix
    assert entry["metadata"][f"{data}/artifact_id"] == "7"
    assert entry["metrics"][f"{data}/step_count"] == 3
    assert entry["metadata"][f"{client_system}/client"] == "website"
    assert entry["metadata"][f"{user_prefix}/name"] == "Anna"
    # Anna signed up 5 days ago; the event came a day ago.
    assert entry["metrics"][f"{user_prefix}/days_since_signup"] == 4
    assert entry["metrics"][f"{user_prefix}/hours_since_signup"] == 96


def test_telemetry_table_slices_by_an_event_data_field(
    client: TestClient, analytics_config: AppConfig
) -> None:
    data = analytics_config.metrics.telemetry_events.flatten["event_data"]
    table = post(
        client,
        "/analytics/telemetry_events/table",
        {"slices": [f"{data}/origin"], "columns": [SIZE_COUNT]},
    )
    counts = {
        r["key"][f"{data}/origin"]: r["cells"][SIZE_COUNT]["value"]
        for r in table["rows"]
    }
    assert counts == {"ai": 1, None: 2}


def test_agent_call_logs_leave_details_for_the_entry(
    client: TestClient, analytics_config: AppConfig
) -> None:
    logs = post(client, "/analytics/agent_calls/logs", {})
    assert logs["total_entries"] == 3
    assert all("details" not in e for e in logs["entries"])
    entry = client.get("/analytics/agent_calls/logs/1").json()
    for name in analytics_config.metrics.entities["agent_calls"].detail_fields:
        assert name in entry["details"]
        assert name not in entry["metadata"]


def test_an_experiment_run_groups_its_control_and_variant_calls(
    client: TestClient,
) -> None:
    logs = post(
        client,
        "/analytics/agent_calls/logs",
        {"filters": ["experiment"], "groups": ["run_id"]},
    )
    assert logs["total_groups"] == 1
    names = {e["name"] for e in logs["entry_groups"][0]["entries"]}
    assert names == {"2", "3"}
    table = post(
        client,
        "/analytics/agent_calls/table",
        {"filters": ["experiment"], "slices": ["variant"]},
    )
    failed = {r["key"]["variant"]: r["cells"]["failed"]["value"] for r in table["rows"]}
    assert failed == {"control": 0, "fast": 1}


def test_only_calls_outside_an_experiment_and_controls_are_served(
    client: TestClient,
) -> None:
    logs = post(client, "/analytics/agent_calls/logs", {})
    served = {e["name"]: e["metadata"]["served"] for e in logs["entries"]}
    assert served == {"1": True, "2": True, "3": False}
    table = post(
        client, "/analytics/agent_calls/table", {"filters": ["served:in:true"]}
    )
    assert table["rows"][0]["cells"][SIZE_COUNT]["value"] == 2


def test_every_entry_the_logs_list_opens_by_its_name(
    client: TestClient, analytics_config: AppConfig
) -> None:
    for entity in analytics_config.metrics.entities:
        entries = post(client, f"/analytics/{entity}/logs", {})["entries"]
        assert entries, entity
        for entry in entries:
            response = client.get(f"/analytics/{entity}/logs/{entry['name']}")
            assert response.status_code == 200, (entity, entry["name"])
            assert response.json()["name"] == entry["name"]


def _parameter_line(
    config: AppConfig,
) -> tuple[str, str, SeriesGraph, SeriesLine, str]:
    """A share line using one of its parameters: the dashboard and view ids,
    the graph, the line and the parameter. The line has no min_denominator
    and no filters, and so in the graph: the test data has few entries a day,
    and its own values, such as agents, not the config's."""
    dashboard, view, graph, line, name = next(
        (d.id, v.id, g, line, name)
        for d in config.dashboards.dashboards
        for v in d.views
        if isinstance(v, TimeseriesView)
        for g in v.graphs
        for line in g.lines
        if line.aggregate is Aggregate.SHARE
        for text in line.match
        for name in parameters_in(text)
    )
    line = line.model_copy(update={"min_denominator": None, "filters": []})
    lines = [line if found.label == line.label else found for found in graph.lines]
    return dashboard, view, graph.model_copy(update={"lines": lines}), line, name


def _changed(graph: SeriesGraph, label: str, **update: Any) -> dict[str, Any]:
    """The graph as a viewer sends it, with one line changed."""
    found = graph.model_dump()
    for line in found["lines"]:
        if line["label"] == label:
            line.update(update)
    return found


def test_a_viewer_changes_a_lines_parameter(
    client: TestClient, analytics_config: AppConfig
) -> None:
    dashboard, view, graph, line, name = _parameter_line(analytics_config)
    path = f"/dashboards/{dashboard}/views/{view}/series"

    def shares(value: float | None) -> list[float]:
        parameters = [
            {**p.model_dump(), "value": value}
            if p.id == name and value is not None
            else p.model_dump()
            for p in line.parameters
        ]
        changed = _changed(graph, line.label, parameters=parameters)
        answer = view_series(client, path, {"graphs": [changed]})
        assert not answer["errors"]
        found = next(g for g in answer["graphs"] if g["id"] == graph.id)
        return [
            v
            for shown in found["lines"]
            if shown["label"] == line.label
            for v in shown["values"]
            if v is not None
        ]

    assert shares(None)
    # Every call reaches a threshold of 0, none one of a year.
    assert sum(shares(0)) > 0
    assert sum(shares(365 * 86_400_000)) == 0
    # JSON has no such numbers, but the parser reads them.
    for raw in ("Infinity", "-Infinity", "NaN", "1e999"):
        body = json.dumps({"graphs": [_changed(graph, line.label)]})
        body = body.replace('"value": ', f'"value": {raw}, "was": ', 1)
        response = client.post(
            path, content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422


def test_a_viewer_raises_a_ratio_lines_min_denominator(
    client: TestClient, analytics_config: AppConfig
) -> None:
    dashboard, view, graph, line, _ = _parameter_line(analytics_config)
    path = f"/dashboards/{dashboard}/views/{view}/series"

    def values(minimum: int) -> list[Any]:
        changed = _changed(graph, line.label, min_denominator=minimum)
        answer = view_series(client, path, {"graphs": [changed]})
        return [
            v
            for shown in answer["graphs"][0]["lines"]
            if shown["label"] == line.label
            for v in shown["values"]
        ]

    assert any(v is not None for v in values(1))
    # No day has a million calls.
    assert all(v is None for v in values(1_000_000))


def test_a_viewer_makes_a_graph_of_their_own(client: TestClient) -> None:
    graph = {
        "id": "mine",
        "title": "Mine",
        "description": "",
        "granularity": "week",
        "lines": [
            {"label": "Users", "aggregate": "count"},
            {"label": "Wrong", "aggregate": "count", "filters": ["name:near:Ben"]},
            {"label": "Named", "aggregate": "count", "slice_field": "name"},
        ],
    }
    answer = view_series(
        client, "/dashboards/users/views/signups-daily/series", {"graphs": [graph]}
    )
    (found,) = answer["graphs"]
    assert found["id"] == "mine"
    # The wrong line answers an error; the others are drawn.
    assert [e["line"] for e in answer["errors"]] == ["Wrong"]
    assert [shown["label"] for shown in found["lines"]] == ["Users", "Named", "Named"]
    assert sum(v for v in found["lines"][0]["values"] if v) == 2
    wrong = {**graph, "lines": [{"label": "x", "aggregate": "count", "field": "f"}]}
    response = client.post(
        "/dashboards/users/views/signups-daily/series", json={"graphs": [wrong]}
    )
    assert response.status_code == 422
    response = client.post(
        "/dashboards/users/views/signups-daily/series",
        json={"filters": ["name:near:Ben"]},
    )
    assert response.status_code == 400


def test_feed_tells_how_fresh_the_data_is(client: TestClient, feed: FakeFeed) -> None:
    before = client.get("/feed").json()
    assert before["last_pull_at"] is not None
    assert before["last_error"] is None
    client.post("/feed/pull")
    # A pull that changes nothing keeps the data version.
    assert client.get("/feed").json()["data_version"] == before["data_version"]
    feed.upsert("users", 3, user(NOW, name="Cleo"))
    client.post("/feed/pull")
    after = client.get("/feed").json()
    assert after["data_version"] != before["data_version"]
    assert after["last_pull_at"] > before["last_pull_at"]


def test_historic_data_offers_only_its_group_field_and_count_to_slice_by(
    client: TestClient, analytics_config: AppConfig
) -> None:
    entity = next(
        e
        for e, s in analytics_config.metrics.entities.items()
        if s.series_end is SeriesEnd.LAST_ENTRY
    )
    offered = {}
    for metric in analytics_config.historic.metrics:
        answer = post(
            client,
            f"/analytics/{entity}/slices",
            {"filters": [f"metric:in:{metric.id}"]},
        )
        options = answer["slice_options"]
        # Values to slice by: only the metric's group field, if any.
        fields = [o["field"] for o in options if o["kind"] == "value"]
        if metric.group_by is None:
            assert fields == [], metric.id
        else:
            assert set(fields) <= {metric.group_by}, metric.id
            offered[metric.id] = fields
        # Numbers to slice by a condition: only the count.
        numbers = {o["field"] for o in options if o["kind"] == "number"}
        assert numbers <= {"count"}, metric.id
    # The fake feed has more than one theme on a frozen day.
    assert any(offered.values())


def test_table_csv(client: TestClient) -> None:
    response = client.post(
        "/analytics/users/table/csv", json={"slices": ["user_id"], "columns": ["name"]}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert sorted(response.text.splitlines()) == ["1,Anna", "2,Ben", "user_id,name"]


def test_table_csv_escapes_formulas_users_wrote(
    client: TestClient, feed: FakeFeed
) -> None:
    name = "=HYPERLINK(1)"
    feed.upsert("contact_messages", 2, {**contact_message(None, NOW), "name": name})
    client.post("/feed/pull")
    response = client.post(
        "/analytics/contact_messages/table/csv",
        json={"slices": ["name"], "columns": ["size/count"]},
    )
    rows = response.text.splitlines()[1:]
    assert any(row.startswith("'" + name + ",") for row in rows)
    assert not any(row.startswith(name) for row in rows)


def test_timeseries_of_an_entity(client: TestClient) -> None:
    answer = post(
        client,
        "/analytics/users/timeseries",
        {
            "granularity": "day",
            "days": 7,
            "lines": [{"label": "Signups", "aggregate": "count"}],
        },
    )
    assert sum(answer["lines"][0]["values"]) == 2
    assert len(answer["buckets"]) == len(answer["lines"][0]["values"])


def test_an_entity_series_line_fills_in_its_parameters(
    client: TestClient, analytics_config: AppConfig
) -> None:
    dashboard, view, _, line, name = _parameter_line(analytics_config)
    entity = next(
        v.entity
        for d in analytics_config.dashboards.dashboards
        if d.id == dashboard
        for v in d.views
        if v.id == view
    )
    # Every call reaches a threshold of 0.
    value = 0.0
    line = line.model_copy(
        update={
            "parameters": [
                p.model_copy(update={"value": value}) if p.id == name else p
                for p in line.parameters
            ]
        }
    )

    def values(line: SeriesLine) -> list[Any]:
        answer = post(
            client,
            f"/analytics/{entity}/timeseries",
            {"granularity": "day", "lines": [line.model_dump(mode="json")]},
        )
        return [shown["values"] for shown in answer["lines"]]

    written = line.model_copy(
        update={
            "parameters": [],
            "filters": [fill(t, {name: value}) for t in line.filters],
            "match": [fill(t, {name: value}) for t in line.match],
        }
    )
    assert values(line) == values(written)
    assert any(v for shown in values(line) for v in shown)


def test_days_too_far_back_for_a_date_answer_the_most_buckets(
    client: TestClient, analytics_config: AppConfig
) -> None:
    days = 10**12
    most = analytics_config.metrics.time_series.max_buckets
    answer = post(
        client,
        "/analytics/users/timeseries",
        {
            "granularity": "day",
            "days": days,
            "lines": [{"label": "Signups", "aggregate": "count"}],
        },
    )
    assert len(answer["buckets"]) == most
    dashboard, view = next(
        (d.id, v.id)
        for d in analytics_config.dashboards.dashboards
        for v in d.views
        if isinstance(v, TimeseriesView)
    )
    answer = view_series(
        client, f"/dashboards/{dashboard}/views/{view}/series", {"days": days}
    )
    assert answer["days"] == days
    assert all(len(g["buckets"]) <= most for g in answer["graphs"])


def test_wrong_requests_answer_400_or_404(client: TestClient) -> None:
    bad_filter = client.post("/analytics/users/table", json={"filters": ["a:b:c"]})
    assert bad_filter.status_code == 400
    bad_granularity = client.post(
        "/analytics/users/timeseries",
        json={
            "granularity": "fortnight",
            "lines": [{"label": "x", "aggregate": "count"}],
        },
    )
    assert bad_granularity.status_code == 422
    assert client.get("/analytics/users/logs/404").status_code == 404
    assert client.get("/analytics/nothing/schema").status_code == 404


def test_answers_are_kept_until_the_next_pull_that_changes_data(
    client: TestClient, feed: FakeFeed
) -> None:
    def users() -> int:
        return int(post(client, "/analytics/users/logs", {})["total_entries"])

    assert users() == 2
    feed.upsert("users", 3, user(NOW, name="Cleo"))
    assert users() == 2
    client.post("/feed/pull")
    assert users() == 3


def test_every_configured_view_answers(
    client: TestClient, analytics_config: AppConfig
) -> None:
    for dashboard in analytics_config.dashboards.dashboards:
        for view in dashboard.views:
            where = f"{dashboard.id}/{view.id}"
            if isinstance(view, TimeseriesView):
                answer = view_series(
                    client, f"/dashboards/{dashboard.id}/views/{view.id}/series", {}
                )
                assert [g["id"] for g in answer["graphs"]] == [
                    g.id for g in view.graphs
                ]
                assert answer["days"] == view.days, where
            elif isinstance(view, TableView):
                post(
                    client,
                    f"/analytics/{view.entity}/table",
                    {
                        "filters": view.filters,
                        "slices": view.slices,
                        "columns": view.columns,
                        "sort_by": view.sort_by,
                        "sort_order": view.sort_order,
                        "absent_metrics": view.absent_metrics,
                    },
                )
            else:
                assert isinstance(view, LogsView)
                post(
                    client,
                    f"/analytics/{view.entity}/logs",
                    {
                        "filters": view.filters,
                        "groups": view.groups,
                    },
                )


def test_historic_series_end_at_the_last_frozen_day(
    client: TestClient, analytics_config: AppConfig
) -> None:
    entity = next(
        e
        for e, s in analytics_config.metrics.entities.items()
        if s.series_end is SeriesEnd.LAST_ENTRY
    )
    answer = post(
        client,
        f"/analytics/{entity}/timeseries",
        {"granularity": "day", "lines": [{"label": "n", "aggregate": "count"}]},
    )
    yesterday = datetime.combine(TODAY - timedelta(days=1), datetime.min.time(), UTC)
    assert answer["buckets"][-1] == yesterday.isoformat()
    assert 0 not in answer["lines"][0]["values"]


def test_a_view_reads_one_dataset_for_all_its_graphs(
    client: TestClient, analytics_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    dashboard, view = next(
        (d, v)
        for d in analytics_config.dashboards.dashboards
        for v in d.views
        if isinstance(v, TimeseriesView) and len(v.graphs) > 1
    )
    store = client.app.state.metrics_store  # type: ignore[attr-defined]
    store.invalidate()
    read = store.dataset
    calls: list[str] = []

    def dataset(entity: str) -> Any:
        calls.append(entity)
        found = read(entity)
        # A pull lands while the view is computed: later graphs would read
        # new data if they read again.
        store.invalidate()
        return found

    monkeypatch.setattr(store, "dataset", dataset)
    answer = view_series(
        client, f"/dashboards/{dashboard.id}/views/{view.id}/series", {}
    )
    assert len(answer["graphs"]) == len(view.graphs)
    assert calls == [view.entity]


def test_view_series_take_the_viewers_filters_and_days(
    client: TestClient, analytics_config: AppConfig
) -> None:
    dashboard, view = next(
        (d, v)
        for d in analytics_config.dashboards.dashboards
        for v in d.views
        if isinstance(v, TimeseriesView) and v.entity == "users"
    )
    path = f"/dashboards/{dashboard.id}/views/{view.id}/series"
    every = view_series(client, path, {"days": None})
    assert every["days"] is None
    only_ben = view_series(client, path, {"filters": ["name:in:Ben"]})
    assert only_ben["filters"][-1] == "name:in:Ben"
    totals = [
        sum(v for v in line["values"] if v) for line in only_ben["graphs"][0]["lines"]
    ]
    assert totals == [1] * len(totals)
    assert (
        client.post(
            f"/dashboards/{dashboard.id}/views/nothing/series", json={}
        ).status_code
        == 404
    )


def test_a_stream_keeps_no_answer_once_a_pull_replaced_its_data(
    client: TestClient, analytics_config: AppConfig
) -> None:
    view = next(
        v
        for d in analytics_config.dashboards.dashboards
        for v in d.views
        if isinstance(v, TimeseriesView) and sum(len(g.lines) for g in v.graphs) > 1
    )
    store = client.app.state.metrics_store  # type: ignore[attr-defined]
    store.invalidate()
    stream = views.view_series(
        store, analytics_config, view, view.graphs, [], view.days, NOW
    )
    first = next(stream)
    assert first["kind"] == "line"
    # A pull changes the data while the stream is still computing.
    store.invalidate()
    rest = list(stream)
    assert [m for m in rest if m["kind"] == "line"]
    # Its later lines, from the data before the pull, are not kept for the
    # requests after it.
    assert store.answers_size() == 0


def test_schema_describes_the_fields_the_config_describes(
    client: TestClient, analytics_config: AppConfig
) -> None:
    entity = "telemetry_events"
    settings = analytics_config.metrics.entities[entity]
    answer = client.get(f"/analytics/{entity}/schema").json()
    names = [f["field"] for f in answer["fields"]["metadata"]] + answer["fields"][
        "metrics"
    ]
    descriptions = answer["descriptions"]
    for name in names:
        assert descriptions.get(name) == settings.describe(name), name
    # A field described only by its prefix, such as one of an event's own.
    assert any(name not in settings.fields and name in descriptions for name in names)
    for name, text in analytics_config.metrics.summary_fields.items():
        assert descriptions[name] == text


def test_logs_csv_has_every_entry_with_all_its_fields(
    client: TestClient, analytics_config: AppConfig, feed: FakeFeed
) -> None:
    call = {**agent_call(1, NOW), "error": "=HYPERLINK(1)"}
    feed.upsert("agent_calls", 9, call)
    assert client.post("/feed/pull").json()["error"] is None
    response = client.post("/analytics/agent_calls/logs/csv", json={"filters": []})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    every = post(client, "/analytics/agent_calls/logs", {"limit": 500})
    # Every entry, newest first, as the logs list them.
    assert [r["name"] for r in rows] == [e["name"] for e in every["entries"]]
    nine = next(r for r in rows if r["name"] == "9")
    # Details come too, an object as JSON; a formula a user could write is
    # escaped.
    assert json.loads(nine["input"]) == call["input"]
    assert nine["error"] == "'=HYPERLINK(1)"
    only = client.post(
        "/analytics/agent_calls/logs/csv", json={"filters": ["call_id:in:9"]}
    )
    assert [r["name"] for r in csv.DictReader(io.StringIO(only.text))] == ["9"]
    wrong = client.post("/analytics/agent_calls/logs/csv", json={"filters": ["x:no"]})
    assert wrong.status_code == 400


def test_schema_says_where_an_entity_holds_a_conversation(
    client: TestClient, analytics_config: AppConfig
) -> None:
    for entity, settings in analytics_config.metrics.entities.items():
        found = client.get(f"/analytics/{entity}/schema").json()["conversation"]
        expected = settings.conversation
        assert found == (None if expected is None else expected.model_dump())
