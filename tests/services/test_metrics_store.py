"""The metrics store: a loader reads one state of the DB, and answers are
kept up to the cache's size."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.core.database import make_engine, make_session_factory
from app.services.metrics.entry import Entry
from app.services.metrics.loaders import LOADERS
from app.services.metrics.store import BYTES_PER_MEGABYTE, MetricsStore, answer_size
from app.services.metrics.table import TableParams, create_table


def test_a_loader_sees_no_commit_landing_between_its_queries(
    config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = make_engine(config.database.resolved_url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE scratch (x INTEGER)")
    factory = make_session_factory(engine)
    count = text("SELECT count(*) FROM scratch")
    seen: list[int] = []

    def loader(db: Session, _: AppConfig) -> list[Entry]:
        seen.append(db.execute(count).scalar_one())
        # The feed commits meanwhile, without waiting for the loader.
        with factory() as feed:
            feed.execute(text("INSERT INTO scratch VALUES (1)"))
            feed.commit()
        seen.append(db.execute(count).scalar_one())
        return []

    entity = next(iter(LOADERS))
    monkeypatch.setitem(LOADERS, entity, loader)
    MetricsStore(config, factory).dataset(entity)
    assert seen == [0, 0]
    with factory() as db:
        assert db.execute(count).scalar_one() == 1
    engine.dispose()


def _store(config: AppConfig, megabytes: float) -> MetricsStore:
    metrics = config.metrics
    cache = metrics.cache.model_copy(update={"max_megabytes": megabytes})
    metrics = metrics.model_copy(update={"cache": cache})
    engine = make_engine(config.database.resolved_url)
    return MetricsStore(
        config.model_copy(update={"metrics": metrics}), make_session_factory(engine)
    )


def _answer(text: str) -> dict[str, str]:
    """An answer of about 10 kB."""
    return {"text": text * 10_000}


def test_answers_are_kept_up_to_the_cache_size_least_recent_dropped_first(
    config: AppConfig,
) -> None:
    size = answer_size(_answer("a"))
    store = _store(config, 2.5 * size / BYTES_PER_MEGABYTE)
    computed: list[str] = []

    def ask(name: str) -> None:
        def compute() -> dict[str, str]:
            computed.append(name)
            return _answer(name)

        assert store.answer("kind", "entity", name, compute) == _answer(name)

    ask("a")
    ask("b")
    ask("a")
    assert computed == ["a", "b"]
    assert store.answers_size() == 2 * size
    # A third does not fit: b, used least recently, goes.
    ask("c")
    ask("a")
    ask("b")
    assert computed == ["a", "b", "c", "b"]
    assert store.answers_size() <= 2.5 * size
    store.invalidate()
    assert store.answers_size() == 0


@pytest.mark.parametrize("megabytes", [0, 0.001])
def test_an_answer_bigger_than_the_cache_is_not_kept(
    config: AppConfig, megabytes: float
) -> None:
    store = _store(config, megabytes)
    store.answer("kind", "entity", "a", lambda: _answer("a"))
    assert store.answers_size() == 0


def test_a_table_answer_is_measured_by_its_rows(config: AppConfig) -> None:
    def table_size(rows: int) -> int:
        entries = [Entry(str(i), {"user_id": str(i)}, {"n": 1.0}) for i in range(rows)]
        params = TableParams(slices=["user_id"])
        return answer_size(create_table(entries, {}, params, None, 2))

    # Each row adds to the size, beside what every table has.
    assert table_size(100) > 20 * table_size(1)


def test_the_store_moves_an_entitys_detail_fields_whatever_its_loader(
    config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    entity = next(iter(LOADERS))
    settings = config.metrics.entities[entity].model_copy(
        update={"detail_fields": ["user/name", "data/score"]}
    )
    entities = {**config.metrics.entities, entity: settings}
    metrics = config.metrics.model_copy(update={"entities": entities})
    config = config.model_copy(update={"metrics": metrics})

    def loader(db: Session, _: AppConfig) -> list[Entry]:
        # Fields a loader adds last, such as its user's and flattened ones.
        return [Entry("a", {"user/name": "Anna", "kind": "x"}, {"data/score": 3.0})]

    monkeypatch.setitem(LOADERS, entity, loader)
    engine = make_engine(config.database.resolved_url)
    store = MetricsStore(config, make_session_factory(engine))
    (entry,) = store.dataset(entity).entries
    assert entry.metadata == {"kind": "x"}
    assert entry.metrics == {}
    assert entry.details == {"user/name": "Anna", "data/score": 3.0}
    engine.dispose()
