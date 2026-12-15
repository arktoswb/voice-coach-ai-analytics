from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.core.config import AppConfig
from app.core.database import Base, make_engine, upgrade
from app.models import FeedState


def test_migrations_create_every_table(config: AppConfig) -> None:
    engine = make_engine(config.database.resolved_url)
    upgrade(engine)
    assert FeedState.__tablename__ in inspect(engine).get_table_names()
    engine.dispose()


def test_migrations_match_the_models(config: AppConfig) -> None:
    engine = make_engine(config.database.resolved_url)
    upgrade(engine)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        differences = compare_metadata(context, Base.metadata)
    engine.dispose()
    assert differences == []
