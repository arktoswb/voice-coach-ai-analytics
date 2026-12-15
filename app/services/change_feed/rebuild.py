"""Rebuilding the analytics data from the service's snapshot, after the feed
answered that the reader fell behind or is ahead, and on a new DB.

The whole rebuild is one transaction: the dashboard sees the old data until
it commits, and a rebuild that fails leaves the old data and checkpoint, so
the next pull starts it again. Telemetry events have no snapshot and are
kept, except those of users deleted while the reader was behind. Historic Data
already frozen is not touched.
"""

import logging
from collections.abc import Callable

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.core.database import utc_now
from app.models import SNAPSHOT_MODELS, FeedState
from app.services.change_feed.apply import (
    delete_user_rows,
    upsert,
    user_ids_with_times,
)
from app.services.change_feed.entities import ChangeError
from app.services.source_service.client import SourceService

logger = logging.getLogger(__name__)


def rebuild(
    db: Session,
    config: AppConfig,
    source: SourceService,
    check_stop: Callable[[], None],
) -> FeedState:
    """Empty the analytics data and fill it from the snapshot, and set the checkpoint to
    read the feed after the snapshot's deleted_through. Does not commit.
    check_stop is called between pages and raises to stop."""
    start = source.snapshot()
    names = config.entities
    entities = [names.entity_of_feed(name) for name in start.entities]
    unknown = sorted(set(entities) - set(SNAPSHOT_MODELS))
    if unknown:
        raise ChangeError(
            f"The snapshot has entities this repo has no table for: {unknown}"
        )
    users_before = user_ids_with_times(db, config)
    for model in SNAPSHOT_MODELS.values():
        db.execute(delete(model))
    rows = 0
    for entity in entities:
        after_id = 0
        while True:
            check_stop()
            page = source.snapshot_page(names.feed_name(entity), after_id)
            for row in page.rows:
                upsert(db, config, entity, row.entity_id, row.payload)
            rows += len(page.rows)
            if not page.has_more:
                break
            if page.next_after_id <= after_id:
                raise ChangeError(
                    f"The snapshot of {entity} does not move past {after_id}"
                )
            after_id = page.next_after_id
    db.flush()
    # Users deleted while the reader was behind: their deletes are gone from
    # the feed, so remove their events here. A user id the service gave to a
    # new user has another created_at.
    users_now = user_ids_with_times(db, config)
    for user_id, created_at in users_before.items():
        if users_now.get(user_id) != created_at:
            delete_user_rows(db, config, user_id, events_only=True)
    now = utc_now()
    state = db.get(FeedState, 1)
    if state is None:
        state = FeedState(id=1)
        db.add(state)
    state.last_sequence = start.deleted_through
    state.snapshot_through = start.snapshot_through
    state.updated_at = now
    state.rebuilt_at = now
    logger.info(
        "Rebuilt from the snapshot through change %d: %d rows; reading the feed "
        "after %d",
        start.snapshot_through,
        rows,
        start.deleted_through,
    )
    return state
