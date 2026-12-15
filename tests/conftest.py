import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import CONFIGS_DIR, AppConfig, load_config
from app.main import create_app

Handler = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture
def configs_copy(tmp_path: Path) -> Path:
    """A writable copy of configs/, for tests that change it."""
    target = tmp_path / "configs"
    shutil.copytree(CONFIGS_DIR, target)
    return target


@pytest.fixture
def config(tmp_path: Path, configs_copy: Path) -> AppConfig:
    """The repo's configs, without reading the developer's .env, with the DB
    in a temp folder, so tests never write to data/, and without the pull
    timer, so tests pull when they choose."""
    base = load_config(configs_copy, env_file=None)
    database = base.database.model_copy(
        update={"url": f"sqlite:///{tmp_path / 'test.db'}"}
    )
    feed = base.change_feed
    pull = feed.pull.model_copy(update={"on_timer": False})
    change_feed = feed.model_copy(update={"pull": pull})
    return base.model_copy(update={"database": database, "change_feed": change_feed})


@pytest.fixture
def source_handler() -> Handler:
    """How the fake service answers. Healthy by default; a test replaces it."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"status": "ok", "api_version": "0.1.0"})

    return handle


@pytest.fixture
def requests_to_source() -> list[httpx2.Request]:
    return []


@pytest.fixture
def client(
    config: AppConfig,
    source_handler: Handler,
    requests_to_source: list[httpx2.Request],
) -> Iterator[TestClient]:
    def handle(request: httpx2.Request) -> httpx2.Response:
        requests_to_source.append(request)
        return source_handler(request)

    app = create_app(config, source_transport=httpx2.MockTransport(handle))
    with TestClient(app) as test_client:
        yield test_client
