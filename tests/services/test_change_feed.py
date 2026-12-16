"""The reader against a fake service feed: rebuild, apply, acknowledge,
idempotence, user deletes, falling behind, failures, and the pull endpoint."""

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import AppConfig, ConfigError, UserDeleteAction, load_config
from app.main import create_app
from app.models import (
    ENTITY_MODELS,
    AgentCall,
    Artifact,
    CoachSessionLog,
    FeedState,
    TelemetryEvent,
    User,
)
from app.services.change_feed.apply import apply_change
from app.services.change_feed.entities import table_of
from app.services.change_feed.reader import Reader
from app.services.metrics.store import MetricsStore
from app.services.source_service.client import Change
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


@pytest.fixture
def feed(config: AppConfig) -> FakeFeed:
    return FakeFeed(config)


@pytest.fixture
def app(config: AppConfig, feed: FakeFeed) -> Iterator[FastAPI]:
    app = create_app(config, source_transport=httpx2.MockTransport(feed.handle))
    with TestClient(app):
        yield app


def reader_of(app: FastAPI) -> Reader:
    reader: Reader = app.state.reader
    return reader


def db_of(app: FastAPI) -> Session:
    session: Session = app.state.session_factory()
    return session


def count(app: FastAPI, model: type) -> int:
    with db_of(app) as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def state_of(app: FastAPI) -> FeedState | None:
    with db_of(app) as db:
        return db.get(FeedState, 1)


def test_a_new_db_rebuilds_from_the_snapshot_then_reads_the_feed(
    app: FastAPI, feed: FakeFeed
) -> None:
    feed.upsert("users", 1, user(NOW))
    feed.upsert("artifacts", 1, artifact(1, NOW))
    feed.event("e1", telemetry("e1", "1", NOW))
    # Changes before the snapshot are pruned, as on a service with history.
    feed.prune(feed.sequence - 1)

    result = reader_of(app).pull()

    assert result.error is None
    assert result.rebuilt
    assert count(app, User) == 1
    assert count(app, Artifact) == 1
    # The event after deleted_through is read from the feed.
    assert count(app, TelemetryEvent) == 1
    state = state_of(app)
    assert state is not None
    assert state.last_sequence == feed.sequence
    assert state.last_pull_at is not None
    assert feed.acknowledged_through == feed.sequence


def test_changes_are_applied_saved_and_acknowledged(
    app: FastAPI, feed: FakeFeed
) -> None:
    reader_of(app).pull()
    feed.upsert("users", 1, user(NOW, name="Anna"))
    feed.upsert("users", 1, user(NOW, name="Ann"))
    feed.upsert("users", 2, user(NOW, name="Ben"))
    feed.delete("users", 2)
    feed.upsert("session_logs", 5, session_log(1, NOW))
    feed.upsert("feature_requests", 6, feature_request(1, NOW))
    feed.upsert("contact_messages", 7, contact_message(None, NOW))
    feed.upsert("agent_calls", 8, agent_call(1, NOW))

    result = reader_of(app).pull()

    assert result.error is None
    assert not result.rebuilt
    assert result.applied == 8
    with db_of(app) as db:
        users = db.scalars(select(User)).all()
        assert [(u.entity_id, u.name) for u in users] == [("1", "Ann")]
        logged = db.get(CoachSessionLog, "5")
        assert logged is not None
        assert logged.duration_seconds == 60
        assert logged.created_at.tzinfo is not None
        call = db.get(AgentCall, "8")
        assert call is not None
        assert call.output == "not json"
    assert feed.acknowledged_through == feed.sequence
    state = state_of(app)
    assert state is not None
    assert state.last_sequence == feed.sequence


def test_reads_every_page(config: AppConfig, feed: FakeFeed) -> None:
    page = config.change_feed.page.model_copy(update={"limit": 2})
    change_feed = config.change_feed.model_copy(update={"page": page})
    small = config.model_copy(update={"change_feed": change_feed})
    for id in range(1, 6):
        feed.upsert("users", id, user(NOW, name=f"u{id}"))
    app = create_app(small, source_transport=httpx2.MockTransport(feed.handle))
    with TestClient(app):
        # The rebuild reads the snapshot in pages.
        reader_of(app).pull()
        assert count(app, User) == 5
        for id in range(1, 6):
            feed.delete("users", id)
        for n in range(5):
            feed.event(f"e{n}", telemetry(f"e{n}", None, NOW))
        result = reader_of(app).pull()
        assert result.applied == 10
        assert count(app, User) == 0
        assert count(app, TelemetryEvent) == 5
    changes_calls = [
        c
        for c in feed.calls
        if c.url.path == config.change_feed.source_service.paths.changes
    ]
    assert len(changes_calls) >= 5


def test_applying_a_change_twice_changes_nothing(app: FastAPI, feed: FakeFeed) -> None:
    reader_of(app).pull()
    feed.upsert("users", 1, user(NOW))
    feed.upsert("artifacts", 3, artifact(1, NOW))
    feed.event("e1", telemetry("e1", "1", NOW, event="first"))
    feed.event("e1", telemetry("e1", "1", NOW, event="resent"))
    feed.delete("artifacts", 3)
    reader_of(app).pull()
    config: AppConfig = app.state.config

    with db_of(app) as db:
        before = [(u.entity_id, u.name) for u in db.scalars(select(User))]
        for raw in feed.changes:
            apply_change(db, config, Change.model_validate(raw), 0)
            apply_change(db, config, Change.model_validate(raw), 0)
        db.commit()
        after = [(u.entity_id, u.name) for u in db.scalars(select(User))]
        events = db.scalars(select(TelemetryEvent)).all()
    assert before == after
    assert count(app, Artifact) == 0
    # The first event received is kept.
    assert [e.event for e in events] == ["first"]


def test_changes_that_change_nothing_keep_the_metrics_cache(
    app: FastAPI, feed: FakeFeed
) -> None:
    store: MetricsStore = app.state.metrics_store
    created = NOW - timedelta(days=1)
    feed.upsert("users", 1, user(created, name="Anna"))
    feed.event("e1", telemetry("e1", "1", NOW))
    reader_of(app).pull()
    kept = store.dataset("users")

    # The same user again, an event already stored, a row never stored.
    feed.upsert("users", 1, user(created, name="Anna"))
    feed.event("e1", telemetry("e1", "1", NOW, event="resent"))
    feed.delete("artifacts", 99)
    result = reader_of(app).pull()
    assert (result.applied, result.changed) == (3, 0)
    assert store.dataset("users") is kept

    feed.upsert("users", 1, user(created, name="Anne"))
    result = reader_of(app).pull()
    assert (result.applied, result.changed) == (1, 1)
    assert store.dataset("users") is not kept


def test_a_deleted_users_rows_are_removed(app: FastAPI, feed: FakeFeed) -> None:
    reader_of(app).pull()
    for id in (1, 2):
        feed.upsert("users", id, user(NOW, name=f"u{id}"))
        feed.upsert("artifacts", id, artifact(id, NOW))
        feed.upsert("session_logs", id, session_log(id, NOW))
        feed.upsert("feature_requests", id, feature_request(id, NOW))
        feed.upsert("contact_messages", id, contact_message(id, NOW))
        feed.upsert("agent_calls", id, agent_call(id, NOW))
        feed.event(f"e{id}", telemetry(f"e{id}", str(id), NOW))
    reader_of(app).pull()

    feed.delete("users", 1)
    assert reader_of(app).pull().error is None

    config: AppConfig = app.state.config
    with db_of(app) as db:
        assert db.get(User, "1") is None
        for rule in config.entities.user_delete:
            column = table_of(ENTITY_MODELS[rule.entity]).columns[rule.field]
            found = {str(v) for v in db.scalars(select(column))}
            if rule.action is UserDeleteAction.DELETE:
                assert found == {"2"}, rule.entity
            else:
                assert found == {"2", "None"}, rule.entity


def test_falling_behind_rebuilds_from_the_snapshot(
    app: FastAPI, feed: FakeFeed
) -> None:
    feed.upsert("users", 1, user(NOW))
    feed.upsert("users", 2, user(NOW))
    reader_of(app).pull()
    feed.event("old", telemetry("old", "2", NOW))
    reader_of(app).pull()

    # While the reader is away: user 2 is deleted, user 1 renamed, an event
    # sent, and the changes expire unread.
    feed.delete("users", 2)
    feed.upsert("users", 1, user(NOW, name="Renamed"))
    feed.prune(feed.sequence)
    feed.event("new", telemetry("new", "1", NOW))

    result = reader_of(app).pull()

    assert result.error is None
    assert result.rebuilt
    with db_of(app) as db:
        assert [(u.entity_id, u.name) for u in db.scalars(select(User))] == [
            ("1", "Renamed")
        ]
        # The deleted user's event is removed; the one still in the feed is read.
        assert db.scalars(select(TelemetryEvent.event_id)).all() == ["new"]


def test_after_a_rebuild_older_changes_are_skipped(
    app: FastAPI, feed: FakeFeed
) -> None:
    feed.upsert("users", 1, user(NOW, name="Old"))
    feed.upsert("users", 1, user(NOW, name="New"))
    feed.event("e1", telemetry("e1", "1", NOW))
    # The snapshot holds every change; none is deleted yet.
    result = reader_of(app).pull()

    assert result.rebuilt
    with db_of(app) as db:
        names = db.scalars(select(User.name)).all()
    # The snapshot's row stands: the upserts through snapshot_through are
    # skipped, and the event, which has no snapshot, is read.
    assert names == ["New"]
    assert count(app, TelemetryEvent) == 1


def test_a_checkpoint_ahead_of_the_service_rebuilds(
    app: FastAPI, feed: FakeFeed
) -> None:
    feed.upsert("users", 1, user(NOW))
    reader_of(app).pull()
    with db_of(app) as db:
        state = db.get(FeedState, 1)
        assert state is not None
        state.last_sequence = 999
        db.commit()

    result = reader_of(app).pull()

    assert result.error is None
    assert result.rebuilt
    state_after = state_of(app)
    assert state_after is not None
    assert state_after.last_sequence == feed.sequence


def test_a_service_that_is_down_fails_the_pull(app: FastAPI, feed: FakeFeed) -> None:
    reader_of(app).pull()
    before = state_of(app)
    assert before is not None
    paths = feed.config.change_feed.source_service.paths
    feed.failures[paths.changes] = httpx2.Response(503, content=b"down")

    result = reader_of(app).pull()

    assert result.error is not None
    after = state_of(app)
    assert after is not None
    assert after.last_pull_at == before.last_pull_at


def test_a_change_that_cannot_be_applied_saves_nothing(
    app: FastAPI, feed: FakeFeed
) -> None:
    reader_of(app).pull()
    sequence = feed.sequence
    feed.upsert("users", 1, user(NOW))
    feed.upsert("unknown_entity", 1, {})

    result = reader_of(app).pull()

    assert result.error is not None
    assert "unknown_entity" in result.error
    assert count(app, User) == 0
    state = state_of(app)
    assert state is not None
    assert state.last_sequence == sequence
    assert feed.acknowledged_through == 0


def test_pull_endpoint_and_status(app: FastAPI, feed: FakeFeed) -> None:
    feed.upsert("users", 1, user(NOW))
    with TestClient(app) as client:
        body = client.post("/feed/pull").json()
        assert body["error"] is None
        assert body["rebuilt"] is True
        assert body["last_sequence"] == feed.sequence
        status = client.get("/status").json()["feed"]
    assert status["last_sequence"] == feed.sequence
    assert status["last_pull_at"] is not None
    assert status["rebuilt_at"] is not None
    assert status["last_error"] is None


def test_the_timer_pulls_on_start(config: AppConfig, feed: FakeFeed) -> None:
    pull = config.change_feed.pull.model_copy(update={"on_timer": True})
    change_feed = config.change_feed.model_copy(update={"pull": pull})
    timed = config.model_copy(update={"change_feed": change_feed})
    feed.upsert("users", 1, user(NOW))
    app = create_app(timed, source_transport=httpx2.MockTransport(feed.handle))
    with TestClient(app):
        deadline = datetime.now(UTC) + timedelta(seconds=5)
        while reader_of(app).last_result is None and datetime.now(UTC) < deadline:
            time.sleep(0.01)
    result = reader_of(app).last_result
    assert result is not None
    assert result.error is None


def test_only_stored_fields_are_kept(app: FastAPI, feed: FakeFeed) -> None:
    config: AppConfig = app.state.config
    reader_of(app).pull()
    payload = {**artifact(1, NOW), "field_no_view_uses": 1}
    feed.upsert("artifacts", 1, payload)
    assert reader_of(app).pull().error is None
    with db_of(app) as db:
        row = db.get(Artifact, "1")
        assert row is not None
        assert not hasattr(row, "field_no_view_uses")
        for field in config.entities.stored["artifacts"]:
            assert getattr(row, field) is not None


def test_a_payload_without_a_stored_field_fails(app: FastAPI, feed: FakeFeed) -> None:
    config: AppConfig = app.state.config
    reader_of(app).pull()
    field = config.entities.stored["artifacts"][0]
    payload = {k: v for k, v in artifact(1, NOW).items() if k != field}
    feed.upsert("artifacts", 1, payload)
    result = reader_of(app).pull()
    assert result.error is not None
    assert field in result.error
    assert count(app, Artifact) == 0


@pytest.mark.parametrize("change", ["add", "remove"])
def test_stored_fields_must_match_the_table(configs_copy: Path, change: str) -> None:
    path = configs_copy / "entities.json"
    data = json.loads(path.read_text())
    fields = data["stored"]["artifacts"]
    if change == "add":
        fields.append("not_a_column")
    else:
        fields.pop()
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError, match="stored of artifacts"):
        create_app(load_config(configs_copy, env_file=None))


def test_a_failed_acknowledgement_is_retried_without_new_changes(
    app: FastAPI, feed: FakeFeed
) -> None:
    reader_of(app).pull()
    feed.upsert("users", 1, user(NOW))
    paths = feed.config.change_feed.source_service.paths
    feed.failures[paths.acknowledge] = httpx2.Response(503, content=b"down")

    failed = reader_of(app).pull()

    # Applied and saved, but not acknowledged.
    assert failed.error is not None
    assert count(app, User) == 1
    assert feed.acknowledged_through < feed.sequence

    # No new change: the next pull still acknowledges the saved checkpoint.
    assert reader_of(app).pull().error is None
    assert feed.acknowledged_through == feed.sequence


def test_a_confirmed_checkpoint_is_not_acknowledged_again(
    app: FastAPI, feed: FakeFeed
) -> None:
    feed.upsert("users", 1, user(NOW))
    reader_of(app).pull()
    paths = feed.config.change_feed.source_service.paths
    before = sum(1 for c in feed.calls if c.url.path == paths.acknowledge)
    reader_of(app).pull()
    after = sum(1 for c in feed.calls if c.url.path == paths.acknowledge)
    assert after == before
