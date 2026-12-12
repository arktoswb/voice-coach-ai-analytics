import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import AppConfig, load_config
from app.core.database import make_engine, make_session_factory, upgrade
from app.routers import dashboards, health, status
from app.services.source_service.client import SourceService


def create_app(
    config: AppConfig | None = None,
    source_transport: httpx2.BaseTransport | None = None,
) -> FastAPI:
    """Build the app. Loads and validates every config unless one is given, and
    calls the service over the network unless a transport is given.
    The DB is migrated to the latest schema when the app starts, not here."""
    config = config or load_config()
    # Does nothing when logging is already set up, as under pytest.
    logging.basicConfig(level=logging.INFO, format=config.server.log_format)

    engine = make_engine(config.database.resolved_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        upgrade(engine)
        yield
        app.state.source_service.close()
        engine.dispose()

    app = FastAPI(
        title=config.server.title,
        version=config.versions.current.version,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.session_factory = make_session_factory(engine)
    app.state.source_service = SourceService(config, source_transport)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.server.cors_allow_origins,
        allow_origin_regex=config.server.cors_allow_origin_regex,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, tags=["health"])
    app.include_router(status.router, tags=["status"])
    app.include_router(dashboards.router, tags=["dashboards"])
    return app


def run() -> None:
    """Entry point of `uv run serve`: the backend alone."""
    import uvicorn

    server = load_config().server
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=server.host,
        port=server.port,
        reload=server.reload,
    )
