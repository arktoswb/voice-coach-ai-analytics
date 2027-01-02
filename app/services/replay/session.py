"""What a replay of one telemetry session is given, as
integration_docs/REPLAY.md in the website repo describes: the session's stored
records, and the data its events do not show, as it is now.

The records and the users come from this DB, the rest from the service, asked
for when a viewer plays a session. None of it is stored or logged. Whatever
the service does not give is left out, and the session plays without it.
"""

import base64
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig, log_level
from app.models import TelemetryEvent, User
from app.services.source_service.client import (
    SnapshotRow,
    SourceService,
    SourceServiceError,
    SourceServiceUnreachable,
)

logger = logging.getLogger(__name__)

# The kinds of data that are a user's rows, and their entity here.
USER_KINDS = {"artifacts": "artifacts", "session_log": "coach_session_logs"}


class Needs(BaseModel):
    """The replay page's needs, as it sends them: by kind, ids or names. A
    kind this repo does not know is ignored."""

    users: list[str] = []
    artifacts: list[str] = []
    session_log: list[str] = []
    media: list[str] = []
    content: list[str] = []


def session_events(db: Session, session_id: str) -> list[TelemetryEvent]:
    """Every event of the session, the website's and the server's."""
    query = (
        select(TelemetryEvent)
        .where(TelemetryEvent.session_id == session_id)
        .order_by(TelemetryEvent.time_server, TelemetryEvent.event_id)
    )
    return list(db.scalars(query))


def _opened_artifacts(events: list[TelemetryEvent]) -> set[str]:
    """The ids of the artifacts the session's screens had open."""
    states = [state for e in events for state in (e.state_before, e.state_after)]
    return {
        str(state["artifact_id"])
        for state in states
        if state and state.get("artifact_id") is not None
    }


def _step_media(artifact: dict[str, Any]) -> list[str]:
    """The ids of the images and videos on the artifact's steps."""
    steps = artifact["document"].get("steps", [])
    return [step["media"]["id"] for step in steps if step.get("media")]


def _newest_first(rows: list[SnapshotRow]) -> list[dict[str, Any]]:
    """Each row as the service's user API gives it, in that API's order."""
    ordered = sorted(
        rows,
        key=lambda r: (
            datetime.fromisoformat(r.payload["created_at"]),
            int(r.entity_id),
        ),
        reverse=True,
    )
    return [{"id": row.entity_id, **row.payload} for row in ordered]


class _Content:
    """Asks the service for content, leaving out what it does not give. Once
    it cannot be reached it is not asked again, so a service that is down
    costs one timeout."""

    def __init__(self, config: AppConfig) -> None:
        self._level = log_level(config.replay.failed_log_level)
        self._reachable = True

    def add[T](
        self, found: dict[str, T], kind: str, id: str, read: Callable[[], T]
    ) -> None:
        if not self._reachable:
            return
        try:
            found[id] = read()
        except SourceServiceError as error:
            self._reachable = not isinstance(error, SourceServiceUnreachable)
            logger.log(self._level, "Replay without some %s: %s", kind, error)


def replay_data(
    db: Session,
    config: AppConfig,
    source: SourceService,
    events: list[TelemetryEvent],
    needs: Needs,
) -> dict[str, dict[str, Any]]:
    """The data of the replay input, by kind. The media are those asked for
    and those on the steps of the artifacts the session opened."""
    users = db.scalars(select(User).where(User.entity_id.in_(needs.users)))
    data: dict[str, dict[str, Any]] = {
        "users": {
            u.entity_id: {"theme": u.theme, "voice_id": u.voice_id} for u in users
        },
        "artifacts": {},
        "session_log": {},
        "media": {},
        "content": {},
    }
    service = _Content(config)

    content = data["content"]
    if "login_users" in needs.content:
        everyone = db.scalars(select(User).order_by(User.created_at, User.entity_id))
        content["login_users"] = [{"id": u.entity_id, "name": u.name} for u in everyone]
    shared: dict[str, Callable[[], Any]] = {
        "example_prompts": lambda: source.example_prompts().prompts,
        "voices": lambda: source.voices().model_dump(),
    }
    for name, read in shared.items():
        if name in needs.content:
            service.add(content, "content", name, read)

    for kind, entity in USER_KINDS.items():
        feed_name = config.entities.feed_name(entity)
        for user_id in dict.fromkeys(getattr(needs, kind)):

            def rows(name: str = feed_name, user: str = user_id) -> Any:
                return _newest_first(list(source.user_rows(name, user)))

            service.add(data[kind], kind, user_id, rows)

    opened = _opened_artifacts(events)
    on_steps = [
        media_id
        for artifacts in data["artifacts"].values()
        for artifact in artifacts
        if artifact["id"] in opened
        for media_id in _step_media(artifact)
    ]
    for media_id in dict.fromkeys([*needs.media, *on_steps]):

        def data_url(id: str = media_id) -> str:
            media = source.media(id)
            encoded = base64.b64encode(media.content).decode("ascii")
            return f"data:{media.content_type};base64,{encoded}"

        service.add(data["media"], "media", media_id, data_url)
    return data
