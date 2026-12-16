import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import AppConfig, load_config
from app.core.database import make_engine, make_session_factory, upgrade
from app.routers import dashboards, feed, health, status
from app.routers.analytics.factory import make_router
from app.services.change_feed import entities
from app.services.change_feed.reader import Reader
from app.services.historic import freeze
from app.services.metrics import store
from app.services.metrics.store import MetricsStore
from app.services.source_service.client import SourceService
from app.services.source_service.demo import demo_transport


def create_app(
    config: AppConfig | None = None,
    source_transport: httpx2.BaseTransport | None = None,
) -> FastAPI:
    """Build the app. Loads and validates every config unless one is given, and
    calls the service over the network unless a transport is given.
    The DB is migrated to the latest schema when the app starts, not here."""
    config = config or load_config()
    entities.check_config(config)
    freeze.check_config(config)
    store.check_config(config)
    # Does nothing when logging is already set up, as under pytest.
    logging.basicConfig(level=logging.INFO, format=config.server.log_format)

    engine = make_engine(config.database.resolved_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        upgrade(engine)
        reader: Reader = app.state.reader
        timer = None
        if config.change_feed.pull.on_timer:
            timer = asyncio.create_task(reader.run_timer())
        yield
        if timer is not None:
            timer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await timer
        await asyncio.to_thread(reader.stop)
        app.state.source_service.close()
        engine.dispose()

    app = FastAPI(
        title=config.server.title,
        version=config.versions.current.version,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.session_factory = make_session_factory(engine)
    if source_transport is None and config.change_feed.demo_source.enabled:
        source_transport = demo_transport(config)
    app.state.source_service = SourceService(config, source_transport)
    app.state.metrics_store = MetricsStore(config, app.state.session_factory)
    app.state.reader = Reader(
        config,
        app.state.session_factory,
        app.state.source_service,
        on_change=app.state.metrics_store.invalidate,
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        # Where and why, without the input: it may be a number JSON cannot
        # hold, such as Infinity.
        detail = [
            {key: e[key] for key in ("type", "loc", "msg") if key in e}
            for e in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.server.cors_allow_origins,
        allow_origin_regex=config.server.cors_allow_origin_regex,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, tags=["health"])
    app.include_router(status.router, tags=["status"])
    app.include_router(feed.router, tags=["feed"])
    app.include_router(dashboards.router, tags=["dashboards"])
    for entity in config.metrics.entities:
        app.include_router(make_router(entity))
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
