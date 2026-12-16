"""Telemetry events: one entry per event.

Each JSON field of the event is flattened by the flatten config, such as
event_data into data/artifact_id: numbers become metrics, other values
metadata, so a table can slice by any of them. The event's user adds their
settings and their days since signup at the time of the event, while the
user exists.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.models import TelemetryEvent, User
from app.services.metrics.entry import Entry, Value
from app.services.metrics.loaders.common import (
    in_days_and_hours,
    iso,
    scalars,
    split_details,
)


def _flatten(
    prefix: str, values: dict[str, Any] | None
) -> tuple[dict[str, Value], dict[str, float]]:
    metadata: dict[str, Value] = {}
    metrics: dict[str, float] = {}
    for key, value in (values or {}).items():
        name = f"{prefix}/{key}"
        if isinstance(value, int | float) and not isinstance(value, bool):
            metrics[name] = float(value)
        elif isinstance(value, str | bool):
            metadata[name] = value
    return metadata, metrics


def load(db: Session, config: AppConfig) -> list[Entry]:
    settings = config.metrics.telemetry_events
    user = config.metrics.user_prefix
    users = {u.entity_id: u for u in db.scalars(select(User))}
    detail_fields = config.metrics.entities["telemetry_events"].detail_fields
    entries = []
    for event in db.scalars(select(TelemetryEvent)):
        metadata, details = split_details(
            {
                "event_id": event.event_id,
                "event": event.event,
                "emitter": event.emitter,
                "time_server": iso(event.time_server),
                "time_user": event.time_user,
                "user_id": event.user_id,
                "session_id": event.session_id,
                "client_version": event.client_version,
                "api_version": event.api_version,
            },
            detail_fields,
        )
        metrics: dict[str, float] = {}
        for column, prefix in settings.flatten.items():
            found_metadata, found_metrics = _flatten(prefix, getattr(event, column))
            metadata.update(found_metadata)
            metrics.update(found_metrics)
        owner = users.get(event.user_id or "")
        if owner is not None:
            metadata.update(
                scalars(
                    {
                        f"{user}/name": owner.name,
                        f"{user}/theme": owner.theme,
                        f"{user}/voice_id": owner.voice_id,
                    }
                )
            )
            # How long after the user signed up the event came.
            days, hours = in_days_and_hours(
                event.time_server - owner.created_at, config.metrics.round_precision
            )
            metrics[f"{user}/days_since_signup"] = days
            metrics[f"{user}/hours_since_signup"] = hours
        entries.append(
            Entry(
                name=event.event_id, metadata=metadata, metrics=metrics, details=details
            )
        )
    return entries
