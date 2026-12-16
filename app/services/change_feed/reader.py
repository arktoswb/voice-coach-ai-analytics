"""The reader: pulls the service's change feed into this DB.

A pull reads the changes after the checkpoint, applies them and saves the new
checkpoint in one transaction, acknowledges them to the service, and repeats
while has_more. A new DB, or an answer with one of the config's
rebuild_error_codes, rebuilds the analytics data from the snapshot first. A pull that
reads the feed to its end stores its time and freezes the Historic Data days
that ended before it started.

One pull runs at a time: the timer and POST /feed/pull share the reader. The
reader only reads the service and acknowledges changes; the service does not
depend on it running.
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppConfig, log_level
from app.core.database import utc_now
from app.models import FeedState
from app.services.change_feed.apply import apply_change
from app.services.change_feed.rebuild import rebuild
from app.services.historic.freeze import freeze
from app.services.source_service.client import SourceService, SourceServiceError

logger = logging.getLogger(__name__)


class PullStopped(Exception):
    """The backend is stopping: the pull stopped between pages."""


@dataclass
class PullResult:
    started_at: datetime
    finished_at: datetime | None = None
    # Changes applied, telemetry events included: how far the checkpoint
    # moved.
    applied: int = 0
    # Of those, the changes that changed the analytics data: not an event
    # already stored, an upsert of the same values or a delete of a missing
    # row.
    changed: int = 0
    rebuilt: bool = False
    frozen_days: list[date] = field(default_factory=list)
    last_sequence: int | None = None
    # Why the pull failed. None when it read the feed to its end.
    error: str | None = None


class Reader:
    def __init__(
        self,
        config: AppConfig,
        session_factory: sessionmaker[Session],
        source: SourceService,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self._config = config
        # Called after a pull that changed the analytics data, even one that
        # failed after applying some changes.
        self._on_change = on_change
        self._session_factory = session_factory
        self._source = source
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        # The last pull's result, since the backend started.
        self.last_result: PullResult | None = None
        # The checkpoint the service last confirmed as acknowledged. None
        # until the first acknowledgement since the backend started.
        self._acknowledged: int | None = None

    def _check_stop(self) -> None:
        if self._stopping.is_set():
            raise PullStopped("The backend is stopping")

    def pull(self) -> PullResult:
        """Pull the feed to its end. Waits for a pull already running."""
        with self._lock:
            result = PullResult(started_at=utc_now())
            try:
                with self._session_factory() as db:
                    self._pull(db, result)
            except (SourceServiceError, PullStopped) as error:
                result.error = str(error)
                logger.log(
                    log_level(self._config.change_feed.pull.failed_log_level),
                    "Pulling the change feed failed: %s",
                    error,
                )
            except Exception as error:
                # A change this repo cannot apply, or another bug.
                result.error = f"{type(error).__name__}: {error}"
                logger.exception("Pulling the change feed failed")
            result.finished_at = utc_now()
            self.last_result = result
            changed = result.changed or result.rebuilt or result.frozen_days
            if changed and self._on_change is not None:
                self._on_change()
            return result

    def _pull(self, db: Session, result: PullResult) -> None:
        config = self._config
        state = db.get(FeedState, 1)
        if state is None:
            state = self._rebuild(db, result)
        while True:
            self._check_stop()
            try:
                page = self._source.changes(state.last_sequence)
            except SourceServiceError as error:
                codes = config.change_feed.rebuild_error_codes.codes
                if error.code not in codes or result.rebuilt:
                    raise
                logger.info("The feed answered %s: rebuilding", error.code)
                state = self._rebuild(db, result)
                continue
            new = [c for c in page.changes if c.sequence > state.last_sequence]
            changed = 0
            for change in sorted(new, key=lambda c: c.sequence):
                changed += apply_change(db, config, change, state.snapshot_through)
            if new:
                state.last_sequence = max(c.sequence for c in new)
                state.updated_at = utc_now()
            db.commit()
            result.applied += len(new)
            result.changed += changed
            result.last_sequence = state.last_sequence
            self._acknowledge(state.last_sequence)
            if not page.has_more:
                break
            if not new:
                raise SourceServiceError(
                    f"The feed has more after {state.last_sequence} but gave none"
                )
        state.last_pull_at = utc_now()
        db.commit()
        result.frozen_days = freeze(db, config, result.started_at)

    def _acknowledge(self, through: int) -> None:
        """Acknowledge the saved checkpoint unless the service already
        confirmed it. Also on a page without changes: a pull that saved its
        checkpoint and then failed to acknowledge it is caught up by the next
        one, even when no new change comes."""
        if self._acknowledged is not None and through <= self._acknowledged:
            return
        self._acknowledged = self._source.acknowledge(through).acknowledged_through

    def _rebuild(self, db: Session, result: PullResult) -> FeedState:
        try:
            state = rebuild(db, self._config, self._source, self._check_stop)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        result.rebuilt = True
        result.last_sequence = state.last_sequence
        return state

    async def run_timer(self) -> None:
        """Pull every refresh interval, starting now, until cancelled."""
        while True:
            await asyncio.to_thread(self.pull)
            await asyncio.sleep(self._config.change_feed.refresh_interval_seconds)

    def stop(self) -> None:
        """Make a running pull stop at its next page, and wait for it."""
        self._stopping.set()
        with self._lock:
            pass
