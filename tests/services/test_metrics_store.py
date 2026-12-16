"""The metrics store over a DB file: a loader reads one state of the DB."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.core.database import make_engine, make_session_factory
from app.services.metrics.entry import Entry
from app.services.metrics.loaders import LOADERS
from app.services.metrics.store import MetricsStore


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
