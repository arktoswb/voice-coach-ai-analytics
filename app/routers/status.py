from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.deps import ConfigDep, DbDep, ReaderDep, SourceServiceDep
from app.models import FeedState

router = APIRouter()


class SourceStatus(BaseModel):
    url: str
    api_version: str
    reachable: bool
    service_api_version: str | None
    error: str | None
    analytics_key_set: bool


class FeedStatus(BaseModel):
    refresh_interval_seconds: float
    last_sequence: int | None
    updated_at: datetime | None
    # When a pull last read the feed to its end.
    last_pull_at: datetime | None
    rebuilt_at: datetime | None
    # Why the last pull since the backend started failed, if it did.
    last_error: str | None


class StatusResponse(BaseModel):
    source: SourceStatus
    feed: FeedStatus


@router.get("/status")
def status(
    config: ConfigDep, db: DbDep, source: SourceServiceDep, reader: ReaderDep
) -> StatusResponse:
    """The service this repo reads, and how far the feed has been read."""
    feed = config.change_feed
    reach = source.check()
    state = db.get(FeedState, 1)
    return StatusResponse(
        source=SourceStatus(
            url=feed.source_service.url,
            api_version=feed.source_service.api_version,
            reachable=reach.reachable,
            service_api_version=reach.api_version,
            error=reach.error,
            analytics_key_set=config.secrets.is_set(feed.key_secret),
        ),
        feed=FeedStatus(
            refresh_interval_seconds=feed.refresh_interval_seconds,
            last_sequence=state.last_sequence if state else None,
            updated_at=state.updated_at if state else None,
            last_pull_at=state.last_pull_at if state else None,
            rebuilt_at=state.rebuilt_at if state else None,
            last_error=reader.last_result.error if reader.last_result else None,
        ),
    )
