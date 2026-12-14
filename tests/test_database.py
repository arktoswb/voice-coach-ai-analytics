from sqlalchemy import inspect

from app.core.config import AppConfig
from app.core.database import make_engine, upgrade
from app.models import FeedState


def test_migrations_create_every_table(config: AppConfig) -> None:
    engine = make_engine(config.database.resolved_url)
    upgrade(engine)
    assert FeedState.__tablename__ in inspect(engine).get_table_names()
    engine.dispose()
