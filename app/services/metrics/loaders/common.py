"""What several loaders share: times as text, spans in days and hours, and
moving fields into details."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.services.metrics.entry import Value


def iso(time: datetime) -> str:
    """A time as entries hold it: ISO 8601 in UTC, which sorts as text."""
    return time.isoformat()


def in_days_and_hours(span: timedelta, precision: int) -> tuple[float, float]:
    """A span of time in days and in hours, rounded."""
    seconds = span.total_seconds()
    return (
        round(seconds / timedelta(days=1).total_seconds(), precision),
        round(seconds / timedelta(hours=1).total_seconds(), precision),
    )


def scalars(values: dict[str, Any]) -> dict[str, Value]:
    """The values that are not None."""
    return {k: v for k, v in values.items() if v is not None}


def split_details(fields: dict[str, Any]) -> tuple[dict[str, Value], dict[str, Any]]:
    """Metadata and details from the fields: those that hold JSON go to
    details; None values are left out. The entity's detail_fields move to
    details later, in the store, for every loader alike."""
    metadata: dict[str, Value] = {}
    details: dict[str, Any] = {}
    for name, value in fields.items():
        if value is None:
            continue
        if isinstance(value, dict | list):
            details[name] = value
        else:
            metadata[name] = value
    return metadata, details


def user_names(db: Session) -> dict[str, str]:
    """Each user's name, by user id as text."""
    rows = db.execute(select(User.entity_id, User.name)).all()
    return {row.entity_id: row.name for row in rows}
