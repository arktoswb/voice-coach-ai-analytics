from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.deps import ConfigDep, DbDep, MetricsStoreDep, ReaderDep
from app.models import FeedState

router = APIRouter()


class PullResponse(BaseModel):
    started_at: datetime
    finished_at: datetime | None
    # Changes read from the feed, and of those, the ones that changed the
    # data; the metrics are recomputed only after a change.
    applied: int
    changed: int
    rebuilt: bool
    frozen_days: list[date]
    last_sequence: int | None
    # Why the pull failed. None when it read the feed to its end.
    error: str | None


@router.post("/feed/pull")
def pull(reader: ReaderDep) -> PullResponse:
    """Pull the service's change feed now, and answer how it went. Waits for
    a pull already running, then pulls again."""
    result = reader.pull()
    return PullResponse(
        started_at=result.started_at,
        finished_at=result.finished_at,
        applied=result.applied,
        changed=result.changed,
        rebuilt=result.rebuilt,
        frozen_days=result.frozen_days,
        last_sequence=result.last_sequence,
        error=result.error,
    )


class FeedResponse(BaseModel):
    # When a pull last read the feed to its end: how fresh the data is.
    last_pull_at: datetime | None
    # Why the last pull since the backend started failed, if it did.
    last_error: str | None
    refresh_interval_seconds: float
    # Changes whenever the analytics data does, so a dashboard knows when to
    # reload what it shows.
    data_version: str


@router.get("/feed")
def feed(
    config: ConfigDep, db: DbDep, reader: ReaderDep, store: MetricsStoreDep
) -> FeedResponse:
    """How fresh the analytics data is. Cheap, unlike GET /status, which
    calls the service: a dashboard reads it often."""
    state = db.get(FeedState, 1)
    return FeedResponse(
        last_pull_at=state.last_pull_at if state else None,
        last_error=reader.last_result.error if reader.last_result else None,
        refresh_interval_seconds=config.change_feed.refresh_interval_seconds,
        data_version=store.data_version,
    )
