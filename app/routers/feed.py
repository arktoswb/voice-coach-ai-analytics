from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.deps import ReaderDep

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
