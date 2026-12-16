import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import (
    CONFIG_FILES,
    DASHBOARDS_MENU,
    REPO_ROOT,
    AppConfig,
    ConfigError,
    LineParameter,
    MetricsEntity,
    Secrets,
    SeriesGraph,
    SeriesLine,
    dashboard_file,
    load_config,
)
from app.main import create_app
from app.services.metrics import store
from app.services.metrics.loaders import historic


def test_repo_configs_load(config: AppConfig) -> None:
    assert config.versions.current.version


def test_unregistered_config_file_fails(configs_copy: Path) -> None:
    (configs_copy / "system" / "extra.json").write_text("{}")
    with pytest.raises(ConfigError, match="extra.json"):
        load_config(configs_copy, env_file=None)


def test_unknown_field_fails(configs_copy: Path) -> None:
    path = configs_copy / "system" / "server.json"
    data = json.loads(path.read_text())
    data["unknown_field"] = 1
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="server.json"):
        load_config(configs_copy, env_file=None)


def test_hidden_files_are_ignored(configs_copy: Path) -> None:
    (configs_copy / ".DS_Store").write_text("")
    load_config(configs_copy, env_file=None)


def _menu(configs_copy: Path) -> tuple[Path, dict[str, Any]]:
    path = configs_copy / DASHBOARDS_MENU
    return path, json.loads(path.read_text())


def _dashboard(
    configs_copy: Path, id: str | None = None
) -> tuple[Path, dict[str, Any]]:
    """A dashboard's file and data: the first of the menu by default."""
    id = id or _menu(configs_copy)[1]["dashboards"][0]
    path = configs_copy / dashboard_file(id)
    return path, json.loads(path.read_text())


def test_dashboards_come_in_menu_order(configs_copy: Path) -> None:
    path, menu = _menu(configs_copy)
    menu["dashboards"].reverse()
    path.write_text(json.dumps(menu))
    config = load_config(configs_copy, env_file=None)
    assert [d.id for d in config.dashboards.dashboards] == menu["dashboards"]


def test_duplicate_dashboard_ids_fail(configs_copy: Path) -> None:
    path, menu = _menu(configs_copy)
    menu["dashboards"].append(menu["dashboards"][0])
    path.write_text(json.dumps(menu))
    with pytest.raises(ConfigError, match="unique"):
        load_config(configs_copy, env_file=None)


def test_a_dashboard_file_the_menu_does_not_list_fails(configs_copy: Path) -> None:
    path, data = _dashboard(configs_copy)
    (configs_copy / dashboard_file("extra")).write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="extra.json"):
        load_config(configs_copy, env_file=None)


def test_a_dashboard_the_menu_lists_without_its_file_fails(configs_copy: Path) -> None:
    path, menu = _menu(configs_copy)
    menu["dashboards"].append("missing")
    path.write_text(json.dumps(menu))
    with pytest.raises(ConfigError, match="missing.json"):
        load_config(configs_copy, env_file=None)


def test_a_dashboard_id_other_than_its_file_name_fails(configs_copy: Path) -> None:
    path, data = _dashboard(configs_copy)
    data["id"] = "renamed"
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="id must be"):
        load_config(configs_copy, env_file=None)


def test_duplicate_view_ids_fail(configs_copy: Path) -> None:
    path, data = _dashboard(configs_copy)
    data["views"].append(data["views"][0])
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="unique"):
        load_config(configs_copy, env_file=None)


def test_unknown_view_type_fails(configs_copy: Path) -> None:
    path, data = _dashboard(configs_copy)
    data["views"][0]["type"] = "pie"
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match=dashboard_file(data["id"])):
        load_config(configs_copy, env_file=None)


def test_secret_described_but_not_modeled_fails(configs_copy: Path) -> None:
    path = configs_copy / "secrets.json"
    data = json.loads(path.read_text())
    data["secrets"].append(
        {"name": "EXTRA", "description": "", "required": False, "how_to_get": ""}
    )
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="EXTRA"):
        load_config(configs_copy, env_file=None)


def test_secrets_read_from_env_file(configs_copy: Path, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("ANALYTICS_API_KEY=abc\n")
    config = load_config(configs_copy, env_file=env)
    assert config.secrets.require("ANALYTICS_API_KEY") == "abc"


def test_env_example_lists_every_secret(config: AppConfig) -> None:
    text = (REPO_ROOT / ".env.example").read_text()
    listed = set(re.findall(r"^([A-Z0-9_]+)=", text, re.MULTILINE))
    assert listed == set(Secrets.model_fields)
    assert listed == {s.name for s in config.secrets_info.secrets}


def test_registry_covers_every_section() -> None:
    sections = set(AppConfig.model_fields) - {"secrets"}
    assert sections == set(CONFIG_FILES) | {"dashboards"}


# Code that may read configs/, .env or the environment, and why.
READERS_ALLOWED = {
    "app/core/config.py": "the config loader",
    "app/dev.py": "passes the environment through to the dashboard process",
}
FORBIDDEN = re.compile(r"os\.environ|os\.getenv|dotenv|configs/|\.json\"")


def test_only_the_loader_reads_configs_and_environment() -> None:
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for folder in ("app", "migrations")
        for path in (REPO_ROOT / folder).rglob("*.py")
        if path.relative_to(REPO_ROOT).as_posix() not in READERS_ALLOWED
        and FORBIDDEN.search(path.read_text())
    ]
    assert offenders == []


def _first_view(configs_copy: Path) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    path, data = _dashboard(configs_copy)
    return path, data, data["views"][0]


def test_a_view_of_an_unknown_entity_fails(configs_copy: Path) -> None:
    path, data, view = _first_view(configs_copy)
    view["entity"] = "nothing"
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="no entity nothing"):
        load_config(configs_copy, env_file=None)


def test_a_view_with_a_wrong_condition_fails_at_startup(configs_copy: Path) -> None:
    path, data, view = _first_view(configs_copy)
    view["filters"] = ["field:between:a"]
    path.write_text(json.dumps(data))
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="between"):
        create_app(config)


def test_metrics_entities_must_match_the_loaders(configs_copy: Path) -> None:
    path = configs_copy / "metrics.json"
    data = json.loads(path.read_text())
    data["entities"]["extra"] = next(iter(data["entities"].values()))
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="loader"):
        create_app(load_config(configs_copy, env_file=None))


def test_a_line_without_the_field_its_aggregate_needs_fails(
    configs_copy: Path,
) -> None:
    menu = _menu(configs_copy)[1]
    path, data = next(
        (path, data)
        for path, data in (_dashboard(configs_copy, id) for id in menu["dashboards"])
        if any(v["type"] == "timeseries" for v in data["views"])
    )
    view = next(v for v in data["views"] if v["type"] == "timeseries")
    view["graphs"][0]["lines"][0] = {"label": "x", "aggregate": "mean"}
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="needs a field"):
        load_config(configs_copy, env_file=None)


@pytest.mark.parametrize("column", ["event", "nothing"])
def test_flatten_takes_only_json_fields_of_telemetry(
    configs_copy: Path, column: str
) -> None:
    path = configs_copy / "metrics.json"
    data = json.loads(path.read_text())
    data["telemetry_events"]["flatten"][column] = "x"
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match=f"{column} is no JSON field"):
        create_app(load_config(configs_copy, env_file=None))


@pytest.mark.parametrize(
    "line",
    [
        {"label": "x", "aggregate": "share"},
        {"label": "x", "aggregate": "share", "match": ["f"], "field": "f"},
        {"label": "x", "aggregate": "count", "match": ["f"]},
        {"label": "x", "aggregate": "percentile", "field": "f"},
        {"label": "x", "aggregate": "mean", "field": "f", "percentile": 50},
        {"label": "x", "aggregate": "percentile", "field": "f", "percentile": 101},
        {"label": "x", "aggregate": "distinct", "field": "f", "min_denominator": 3},
        {"label": "x", "aggregate": "mean", "field": "f", "min_denominator": 3},
        {"label": "x", "aggregate": "retention", "field": "f", "min_denominator": 0},
    ],
)
def test_lines_need_their_aggregates_settings_and_only_they_have_them(
    line: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        SeriesLine.model_validate(line)


def _timeseries_view(configs_copy: Path) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    menu = _menu(configs_copy)[1]
    path, data = next(
        (path, data)
        for path, data in (_dashboard(configs_copy, id) for id in menu["dashboards"])
        if any(v["type"] == "timeseries" for v in data["views"])
    )
    return path, data, next(v for v in data["views"] if v["type"] == "timeseries")


def test_a_line_using_a_parameter_it_does_not_have_fails(
    configs_copy: Path,
) -> None:
    path, data, view = _timeseries_view(configs_copy)
    view["graphs"][0]["lines"][0]["filters"] = ["latency_ms:range:{nothing}:"]
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="no parameter"):
        load_config(configs_copy, env_file=None)


def test_a_view_filter_using_a_parameter_fails(configs_copy: Path) -> None:
    path, data, view = _timeseries_view(configs_copy)
    view["filters"] = ["latency_ms:range:{nothing}:"]
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="belong in a graph"):
        load_config(configs_copy, env_file=None)


@pytest.mark.parametrize(
    ("condition", "error"),
    [
        ("other_field:range:{p}:", "a value of f, not of other_field"),
        ("f:in:a;other_field:range:{p}:", "a value of f, not of other_field"),
        ("f", "unused"),
        ("f:range:{q}:", "no parameter q"),
    ],
)
def test_a_parameter_is_a_value_of_its_metric_and_used(
    condition: str, error: str
) -> None:
    line = {
        "label": "x",
        "aggregate": "share",
        "match": [condition],
        "parameters": [{"id": "p", "metric": "f", "value": 1}],
    }
    with pytest.raises(ValidationError, match=error):
        SeriesLine.model_validate(line)


def test_a_parameter_binds_to_its_own_condition_in_a_joined_text() -> None:
    line = {
        "label": "x",
        "aggregate": "share",
        "match": ["other_field:in:(a;b);f:range:{p}:"],
        "parameters": [{"id": "p", "metric": "f", "value": 1}],
    }
    SeriesLine.model_validate(line)


def test_lines_of_a_graph_have_unique_labels_but_may_share_parameter_ids() -> None:
    def line(label: str) -> dict[str, Any]:
        return {
            "label": label,
            "aggregate": "share",
            "match": ["f:range:{p}:"],
            "parameters": [{"id": "p", "metric": "f", "value": 1}],
        }

    graph: dict[str, Any] = {
        "id": "g",
        "title": "",
        "description": "",
        "granularity": "day",
        "lines": [line("a"), line("b")],
    }
    SeriesGraph.model_validate(graph)
    graph["lines"] = [line("a"), line("a")]
    with pytest.raises(ValidationError, match="unique"):
        SeriesGraph.model_validate(graph)


def test_a_historic_group_by_may_not_take_a_field_of_every_entry(
    config: AppConfig,
) -> None:
    metric = next(m for m in config.historic.metrics if m.group_by is not None)
    clashing = metric.model_copy(update={"group_by": next(iter(historic.OWN_FIELDS))})
    historic_config = config.historic.model_copy(update={"metrics": [clashing]})
    with pytest.raises(ConfigError, match="a field of every Historic Data entry"):
        store.check_config(config.model_copy(update={"historic": historic_config}))


def test_a_menu_id_that_is_no_dashboard_id_fails_before_any_file_is_read(
    configs_copy: Path,
) -> None:
    menu = configs_copy / DASHBOARDS_MENU
    data = json.loads(menu.read_text())
    data["dashboards"].append("../metrics")
    menu.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="lowercase-with-dashes"):
        load_config(configs_copy, env_file=None)


def test_a_distinct_line_without_field_needs_its_entity_distinct_field(
    configs_copy: Path,
) -> None:
    path, data, view = _timeseries_view(configs_copy)
    lines = view["graphs"][0]["lines"]
    lines.append({"label": "distinct without field", "aggregate": "distinct"})
    path.write_text(json.dumps(data))
    metrics_path = configs_copy / "metrics.json"
    metrics = json.loads(metrics_path.read_text())
    metrics["entities"][view["entity"]]["distinct_field"] = None
    metrics_path.write_text(json.dumps(metrics))
    with pytest.raises(ConfigError, match="has no distinct_field"):
        load_config(configs_copy, env_file=None)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_a_line_parameter_value_is_finite(value: float) -> None:
    with pytest.raises(ValidationError, match="finite"):
        LineParameter.model_validate({"id": "p", "metric": "f", "value": value})


def test_a_view_sliced_twice_by_the_same_fails(configs_copy: Path) -> None:
    menu = _menu(configs_copy)[1]
    path, data, view = next(
        (path, data, view)
        for path, data in (_dashboard(configs_copy, id) for id in menu["dashboards"])
        for view in data["views"]
        if view.get("slices")
    )
    view["slices"] = [view["slices"][0]] * 2
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="Sliced twice"):
        store.check_config(load_config(configs_copy, env_file=None))


def test_a_logs_timeline_needs_groups(configs_copy: Path) -> None:
    menu = _menu(configs_copy)[1]
    path, data, view = next(
        (path, data, view)
        for path, data in (_dashboard(configs_copy, id) for id in menu["dashboards"])
        for view in data["views"]
        if view["type"] == "logs"
    )
    view["timeline"] = {"header": [], "path": [], "inline_prefixes": []}
    view["groups"] = []
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="timeline needs groups"):
        load_config(configs_copy, env_file=None)


def test_a_field_takes_its_own_description_or_its_longest_prefixs() -> None:
    entity = MetricsEntity.model_validate(
        {
            "description": "",
            "time_field": "t",
            "distinct_field": None,
            "series_end": "now",
            "detail_fields": [],
            "fields": {"data/": "Any.", "data/x/": "Of x.", "data/x/own": "Own."},
        }
    )
    assert entity.describe("data/y") == "Any."
    assert entity.describe("data/x/z") == "Of x."
    assert entity.describe("data/x/own") == "Own."
    assert entity.describe("other") is None


def test_a_conversation_reads_detail_fields() -> None:
    entity = {
        "description": "",
        "time_field": "t",
        "distinct_field": None,
        "series_end": "now",
        "detail_fields": ["model_input"],
    }
    found = MetricsEntity.model_validate(
        {**entity, "conversation": {"system": "model_input/system", "messages": []}}
    )
    assert found.conversation is not None
    with pytest.raises(ValidationError, match="detail field"):
        MetricsEntity.model_validate(
            {
                **entity,
                "conversation": {"messages": [{"role": "user", "path": "prompt"}]},
            }
        )
