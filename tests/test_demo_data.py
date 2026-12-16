"""The test data generator of the test data branch: a few days of it go
through the apply code and the Historic Data freeze, and every view's entity
gets entries."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.config import AppConfig
from app.core.database import make_engine, make_session_factory
from app.models import ENTITY_MODELS, FeedState, HistoricDay
from app.services.metrics.loaders import agent_calls
from scripts.demo_data.generate import generate

NOW = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)


def test_generate_fills_every_entity(config: AppConfig) -> None:
    start = (NOW - timedelta(days=45)).date()
    generate(config, NOW, start)
    engine = make_engine(config.database.resolved_url)
    with make_session_factory(engine)() as db:
        for name, model in ENTITY_MODELS.items():
            assert db.scalar(select(func.count()).select_from(model)), name
        days = db.scalars(select(HistoricDay.day)).all()
        assert max(days) == NOW.date() - timedelta(days=1)
        state = db.get(FeedState, 1)
        assert state is not None and state.last_pull_at == NOW
        served = {e.metadata["served"] for e in agent_calls.load(db, config)}
        assert served <= {True, False}
    engine.dispose()
