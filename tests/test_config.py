import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.core.config import (
    CONFIG_FILES,
    REPO_ROOT,
    AppConfig,
    ConfigError,
    Secrets,
    load_config,
)
from app.main import create_app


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


def test_duplicate_dashboard_ids_fail(configs_copy: Path) -> None:
    path = configs_copy / "dashboards.json"
    data = json.loads(path.read_text())
    data["dashboards"].append(data["dashboards"][0])
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="unique"):
        load_config(configs_copy, env_file=None)


def test_duplicate_view_ids_fail(configs_copy: Path) -> None:
    path = configs_copy / "dashboards.json"
    data = json.loads(path.read_text())
    views = data["dashboards"][0]["views"]
    views.append(views[0])
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="unique"):
        load_config(configs_copy, env_file=None)


def test_unknown_view_type_fails(configs_copy: Path) -> None:
    path = configs_copy / "dashboards.json"
    data = json.loads(path.read_text())
    data["dashboards"][0]["views"][0]["type"] = "pie"
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="dashboards.json"):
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
    assert sections == set(CONFIG_FILES)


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
    path = configs_copy / "dashboards.json"
    data = json.loads(path.read_text())
    return path, data, data["dashboards"][0]["views"][0]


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
    path = configs_copy / "dashboards.json"
    data = json.loads(path.read_text())
    view = next(
        v for d in data["dashboards"] for v in d["views"] if v["type"] == "timeseries"
    )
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
