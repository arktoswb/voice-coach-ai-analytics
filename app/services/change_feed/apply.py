"""Applying one change, or one snapshot row, to the analytics data.

Applying is idempotent: an upsert replaces the row with the payload, a delete
of a row that is not there does nothing, and a telemetry event already stored
is skipped, so the first one received is kept. The caller commits, together
with the new checkpoint.

When a user is deleted, the rows that name them follow the user_delete rules
of the entities config. Historic Data already frozen is not touched.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Column, delete, select, update
from sqlalchemy.orm import Session

from app.core.config import AppConfig, UserDeleteAction
from app.core.database import Base, UTCDateTime
from app.services.change_feed.entities import (
    ChangeError,
    has_snapshot,
    key_of,
    model_of,
    table_of,
)
from app.services.source_service.client import Change


class Operation(StrEnum):
    """The operations of the service's changes."""

    UPSERT = "upsert"
    DELETE = "delete"
    TELEMETRY_EVENT = "telemetry_event"


def _value(column: Column[Any], value: Any, where: str) -> Any:
    if value is not None and isinstance(column.type, UTCDateTime):
        try:
            time = datetime.fromisoformat(value)
        except (TypeError, ValueError) as error:
            raise ChangeError(f"{where}: {column.name} is not a time") from error
        if time.tzinfo is None:
            raise ChangeError(f"{where}: {column.name} has no UTC offset")
        return time
    return value


def row_values(
    config: AppConfig, entity: str, entity_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """The columns of the entity's row: its id, and the payload fields the
    entities config stores. Other fields of the payload are skipped."""
    model = model_of(entity)
    where = f"{entity} {entity_id}"
    fields = config.entities.stored[entity]
    missing = [f for f in fields if f not in payload]
    if missing:
        raise ChangeError(f"{where}: the payload has no {', '.join(missing)}")
    columns = table_of(model).columns
    values = {f: _value(columns[f], payload[f], where) for f in fields}
    values[key_of(model).name] = entity_id
    return values


def upsert(
    db: Session,
    config: AppConfig,
    entity: str,
    entity_id: str,
    payload: dict[str, Any],
) -> bool:
    """Add the row, or replace it. Whether the data changed."""
    model = model_of(entity)
    values = row_values(config, entity, entity_id, payload)
    row = db.get(model, entity_id)
    if row is None:
        db.add(model(**values))
        return True
    for name, value in values.items():
        setattr(row, name, value)
    return db.is_modified(row)


def store_event(
    db: Session,
    config: AppConfig,
    entity: str,
    entity_id: str,
    payload: dict[str, Any],
) -> bool:
    """Store an event unless one with its id is stored: the first is kept.
    Whether it was stored."""
    model = model_of(entity)
    if has_snapshot(entity):
        raise ChangeError(f"{entity} {entity_id}: {entity} is not an event entity")
    if db.get(model, entity_id) is not None:
        return False
    db.add(model(**row_values(config, entity, entity_id, payload)))
    return True


def _as_column_value(column: Column[Any], user_id: str) -> Any:
    """user_id as the column stores it, or None when it cannot be."""
    if column.type.python_type is int:
        try:
            return int(user_id)
        except ValueError:
            return None
    return user_id


def delete_user_rows(
    db: Session, config: AppConfig, user_id: str, events_only: bool = False
) -> bool:
    """Apply the user_delete rules to the rows that name the user. With
    events_only, only to the entities without a snapshot. Whether a row
    changed."""
    changed = False
    for rule in config.entities.user_delete:
        if events_only and has_snapshot(rule.entity):
            continue
        model = model_of(rule.entity)
        column = table_of(model).columns[rule.field]
        value = _as_column_value(column, user_id)
        if value is None:
            continue
        if rule.action is UserDeleteAction.DELETE:
            statement: Any = delete(model).where(column == value)
        else:
            statement = update(model).where(column == value).values({rule.field: None})
        changed |= _rows_hit(db.execute(statement)) > 0
    return changed


def _rows_hit(result: Any) -> int:
    """The rows a delete or update statement changed."""
    return int(result.rowcount)


def remove(db: Session, config: AppConfig, entity: str, entity_id: str) -> bool:
    """Delete the row, and when it is a user, apply the user_delete rules.
    Whether a row changed."""
    model: type[Base] = model_of(entity)
    changed = _rows_hit(db.execute(delete(model).where(key_of(model) == entity_id))) > 0
    if entity == config.entities.users:
        changed |= delete_user_rows(db, config, entity_id)
    return changed


def apply_change(
    db: Session, config: AppConfig, change: Change, snapshot_through: int
) -> bool:
    """Apply one change of the feed, and say whether the data changed: an
    event already stored, an upsert of the values a row has, or a delete of
    a missing row change nothing. Upserts and deletes at or below
    snapshot_through are already in the data the last rebuild wrote, and are
    skipped; a user delete among them still removes the user's events, which
    the snapshot does not hold."""
    where = f"change {change.sequence}"
    entity = config.entities.entity_of_feed(change.entity)
    try:
        operation = Operation(change.operation)
    except ValueError as error:
        raise ChangeError(f"{where}: unknown operation {change.operation}") from error
    model_of(entity)
    if operation is Operation.TELEMETRY_EVENT:
        if change.payload is None:
            raise ChangeError(f"{where}: an event without a payload")
        return store_event(db, config, entity, change.entity_id, change.payload)
    if not has_snapshot(entity):
        raise ChangeError(f"{where}: {entity} only has events")
    if change.sequence <= snapshot_through:
        if operation is Operation.DELETE and entity == config.entities.users:
            return delete_user_rows(db, config, change.entity_id, events_only=True)
        return False
    if operation is Operation.DELETE:
        return remove(db, config, entity, change.entity_id)
    if change.payload is None:
        raise ChangeError(f"{where}: an upsert without a payload")
    return upsert(db, config, entity, change.entity_id, change.payload)


def user_ids_with_times(db: Session, config: AppConfig) -> dict[str, datetime]:
    """Each user's id here, with when the user was created."""
    model = model_of(config.entities.users)
    table = table_of(model)
    key = key_of(model)
    created = table.columns["created_at"]
    return dict(db.execute(select(key, created)).all())
