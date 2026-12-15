"""Historic Data: frozen anonymous counts per day that survive deletions."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import AppConfig, ConfigError, HistoricMetric, load_config
from app.core.config import HistoricCount as CountKind
from app.main import create_app
from app.models import HistoricCount, HistoricDay
from app.services.change_feed.reader import Reader
from app.services.historic import freeze
from tests.services.fake_feed import FakeFeed, artifact, telemetry, user

TODAY = datetime.now(UTC).date()


def at(day: date, hour: int = 12) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def metric(
    id: str, entity: str, time_field: str, count: CountKind, **more: str
) -> HistoricMetric:
    return HistoricMetric(
        id=id,
        description=id,
        entity=entity,
        time_field=time_field,
        count=count,
        **more,
    )


@pytest.fixture
def historic_config(config: AppConfig) -> AppConfig:
    """Counting from three days ago, with metrics of each kind set up here."""
    historic = config.historic.model_copy(
        update={
            "start_date": TODAY - timedelta(days=3),
            "metrics": [
                metric("users", "users", "created_at", CountKind.TOTAL),
                metric("artifacts_new", "artifacts", "created_at", CountKind.IN_PERIOD),
                metric(
                    "by_theme", "users", "created_at", CountKind.TOTAL, group_by="theme"
                ),
                metric(
                    "active",
                    "telemetry_events",
                    "time_server",
                    CountKind.DISTINCT,
                    distinct_field="user_id",
                ),
            ],
        }
    )
    return config.model_copy(update={"historic": historic})


@pytest.fixture
def feed(historic_config: AppConfig) -> FakeFeed:
    return FakeFeed(historic_config)


@pytest.fixture
def app(historic_config: AppConfig, feed: FakeFeed) -> Iterator[FastAPI]:
    app = create_app(
        historic_config, source_transport=httpx2.MockTransport(feed.handle)
    )
    with TestClient(app):
        yield app


def counts(app: FastAPI) -> dict[tuple[date, str, str], int]:
    with app.state.session_factory() as db:
        rows = db.scalars(select(HistoricCount)).all()
    return {(r.day, r.metric, r.group): r.count for r in rows}


def pull(app: FastAPI) -> None:
    reader: Reader = app.state.reader
    assert reader.pull().error is None


def test_counts_are_frozen_and_survive_deletes(app: FastAPI, feed: FakeFeed) -> None:
    two_days_ago = TODAY - timedelta(days=2)
    yesterday = TODAY - timedelta(days=1)
    feed.upsert("users", 1, user(at(two_days_ago), theme="black"))
    feed.upsert("users", 2, user(at(yesterday), theme="ocean"))
    feed.upsert("artifacts", 1, artifact(1, at(yesterday)))
    feed.upsert("artifacts", 2, artifact(2, at(yesterday)))
    pull(app)
    feed.event("e1", telemetry("e1", "1", at(yesterday)))
    feed.event("e2", telemetry("e2", "1", at(yesterday, 13)))
    feed.event("e3", telemetry("e3", None, at(yesterday)))
    pull(app)

    frozen = counts(app)
    # Pulls only add days: the first pull froze them all, before the events.
    with app.state.session_factory() as db:
        days = db.scalars(select(HistoricDay.day)).all()
    assert sorted(days) == [TODAY - timedelta(days=n) for n in (3, 2, 1)]
    assert frozen[two_days_ago, "users", ""] == 1
    assert frozen[yesterday, "users", ""] == 2
    assert frozen[TODAY - timedelta(days=3), "users", ""] == 0
    assert frozen[yesterday, "artifacts_new", ""] == 2
    assert frozen[two_days_ago, "artifacts_new", ""] == 0
    assert frozen[yesterday, "by_theme", "ocean"] == 1
    assert (two_days_ago, "by_theme", "ocean") not in frozen

    feed.delete("users", 1)
    feed.delete("artifacts", 2)
    pull(app)

    assert counts(app) == frozen


def test_distinct_counts_values_within_the_day(historic_config: AppConfig) -> None:
    feed = FakeFeed(historic_config)
    yesterday = TODAY - timedelta(days=1)
    feed.event("e1", telemetry("e1", "1", at(yesterday)))
    feed.event("e2", telemetry("e2", "1", at(yesterday, 13)))
    feed.event("e3", telemetry("e3", "2", at(yesterday)))
    feed.event("e4", telemetry("e4", None, at(yesterday)))
    app = create_app(
        historic_config, source_transport=httpx2.MockTransport(feed.handle)
    )
    with TestClient(app):
        pull(app)
        assert counts(app)[yesterday, "active", ""] == 2


def test_no_days_before_start_or_today(historic_config: AppConfig) -> None:
    app = create_app(historic_config)
    with TestClient(app), app.state.session_factory() as db:
        days = freeze.days_to_freeze(db, historic_config, at(TODAY))
    assert days[0] == historic_config.historic.start_date
    assert days[-1] == TODAY - timedelta(days=1)


def _declare_groupable(configs: Path, entity: str, field: str) -> None:
    path = configs / "historic.json"
    data = json.loads(path.read_text())
    data["groupable"].setdefault(entity, []).append(field)
    path.write_text(json.dumps(data))


def _write(configs: Path, name: str, change: dict[str, object]) -> None:
    path = configs / name
    data = json.loads(path.read_text())
    data.update(change)
    path.write_text(json.dumps(data))


def test_grouping_by_an_undeclared_field_fails(configs_copy: Path) -> None:
    # Any field not declared groupable, such as a name, is refused.
    bad = metric("by_name", "users", "created_at", CountKind.TOTAL, group_by="name")
    _write(configs_copy, "historic.json", {"metrics": [bad.model_dump(mode="json")]})
    with pytest.raises(ConfigError, match="not in groupable"):
        load_config(configs_copy, env_file=None)


def test_declaring_a_user_field_groupable_fails(configs_copy: Path) -> None:
    _declare_groupable(configs_copy, "artifacts", "user_id")
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="names a user"):
        freeze.check_config(config)


def test_an_unknown_field_fails(configs_copy: Path) -> None:
    bad = metric("x", "users", "nowhere", CountKind.TOTAL)
    _write(configs_copy, "historic.json", {"metrics": [bad.model_dump(mode="json")]})
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="nowhere"):
        create_app(config)


def test_distinct_needs_its_field(configs_copy: Path) -> None:
    bad = {
        "id": "x",
        "description": "x",
        "entity": "users",
        "time_field": "created_at",
        "count": "distinct",
    }
    _write(configs_copy, "historic.json", {"metrics": [bad]})
    with pytest.raises(ConfigError, match="distinct_field"):
        load_config(configs_copy, env_file=None)


def test_a_user_delete_rule_for_an_unknown_entity_fails(configs_copy: Path) -> None:
    rule = {"entity": "nowhere", "field": "user_id", "action": "delete"}
    _write(configs_copy, "entities.json", {"user_delete": [rule]})
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="nowhere"):
        create_app(config)


def test_a_json_distinct_field_fails(configs_copy: Path) -> None:
    bad = metric(
        "x", "agent_calls", "created_at", CountKind.DISTINCT, distinct_field="input"
    )
    _write(configs_copy, "historic.json", {"metrics": [bad.model_dump(mode="json")]})
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="holds JSON"):
        create_app(config)


def test_a_json_groupable_field_fails(configs_copy: Path) -> None:
    _declare_groupable(configs_copy, "agent_calls", "input")
    config = load_config(configs_copy, env_file=None)
    with pytest.raises(ConfigError, match="holds JSON"):
        create_app(config)


def test_later_days_count_only_their_own_rows(historic_config: AppConfig) -> None:
    feed = FakeFeed(historic_config)
    first = historic_config.historic.start_date
    yesterday = TODAY - timedelta(days=1)
    feed.upsert("users", 1, user(at(first)))
    feed.upsert("users", 2, user(at(yesterday)))
    feed.upsert("artifacts", 1, artifact(1, at(first)))
    feed.upsert("artifacts", 2, artifact(2, at(yesterday)))
    app = create_app(
        historic_config, source_transport=httpx2.MockTransport(feed.handle)
    )
    with TestClient(app):
        pull(app)
        with app.state.session_factory() as db:
            db.execute(delete(HistoricCount))
            db.execute(delete(HistoricDay).where(HistoricDay.day == yesterday))
            db.commit()
            # Only yesterday is left to freeze; older rows are not counted in it.
            assert freeze.freeze(db, historic_config, at(TODAY)) == [yesterday]
        frozen = counts(app)
    assert frozen[yesterday, "artifacts_new", ""] == 1
    # A total still counts every row from before the day's end.
    assert frozen[yesterday, "users", ""] == 2
