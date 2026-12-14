"""FastAPI dependencies shared by routers."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppConfig
from app.services.source_service.client import SourceService


def get_config(request: Request) -> AppConfig:
    """The config the app loaded at startup."""
    config: AppConfig = request.app.state.config
    return config


ConfigDep = Annotated[AppConfig, Depends(get_config)]


def get_db(request: Request) -> Iterator[Session]:
    """A DB session for one request."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


DbDep = Annotated[Session, Depends(get_db)]


def get_source_service(request: Request) -> SourceService:
    """The client of the service this repo reads."""
    source: SourceService = request.app.state.source_service
    return source


SourceServiceDep = Annotated[SourceService, Depends(get_source_service)]
