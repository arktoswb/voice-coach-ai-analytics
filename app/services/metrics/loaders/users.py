"""Users: one entry per user, with their settings and their totals."""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.models import AgentCall, Artifact, CoachSessionLog, TelemetryEvent, User
from app.services.metrics.entry import Entry
from app.services.metrics.loaders.common import iso, scalars

SECONDS_PER_MINUTE = 60


def _by_user(rows: Iterable[Any]) -> dict[str, Any]:
    """The rows' second column by their first, the user id, as text."""
    return {str(user_id): value for user_id, value in rows if user_id is not None}


def load(db: Session, config: AppConfig) -> list[Entry]:
    artifacts = _by_user(
        db.execute(select(Artifact.user_id, func.count()).group_by(Artifact.user_id))
    )
    sessions = {
        str(user_id): (count, seconds)
        for user_id, count, seconds in db.execute(
            select(
                CoachSessionLog.user_id,
                func.count(),
                func.sum(CoachSessionLog.duration_seconds),
            ).group_by(CoachSessionLog.user_id)
        )
    }
    calls = _by_user(
        db.execute(select(AgentCall.user_id, func.count()).group_by(AgentCall.user_id))
    )
    events: dict[str, int] = defaultdict(int)
    days: dict[str, set[str]] = defaultdict(set)
    last: dict[str, str] = {}
    for user_id, time in db.execute(
        select(TelemetryEvent.user_id, TelemetryEvent.time_server)
    ):
        if user_id is None:
            continue
        events[user_id] += 1
        days[user_id].add(time.date().isoformat())
        last[user_id] = max(last.get(user_id, ""), iso(time))
    entries = []
    for user in db.scalars(select(User)):
        id = user.entity_id
        count, seconds = sessions.get(id, (0, 0))
        entries.append(
            Entry(
                name=id,
                metadata=scalars(
                    {
                        "user_id": id,
                        "name": user.name,
                        "created_at": iso(user.created_at),
                        "theme": user.theme,
                        "voice_id": user.voice_id,
                        "last_active_at": last.get(id),
                    }
                ),
                metrics={
                    "artifacts": float(artifacts.get(id, 0)),
                    "coach_sessions": float(count),
                    "coach_minutes": round(
                        (seconds or 0) / SECONDS_PER_MINUTE,
                        config.metrics.round_precision,
                    ),
                    "telemetry_events": float(events[id]),
                    "active_days": float(len(days[id])),
                    "agent_calls": float(calls.get(id, 0)),
                },
            )
        )
    return entries
