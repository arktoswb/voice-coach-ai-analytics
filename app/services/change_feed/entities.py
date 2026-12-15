"""The tables of the analytics data, one per entity of the service's change
feed, with only the fields the dashboard views use: how a payload maps to a
row, and the check that the entities config fits the tables."""

from typing import Any

from sqlalchemy import Column, Table

from app.core.config import AppConfig, ConfigError
from app.core.database import Base
from app.models import ENTITY_MODELS, SNAPSHOT_MODELS


class ChangeError(Exception):
    """A change or snapshot row the reader cannot apply: a bug to fix, in
    this repo or in the service."""


def table_of(model: type[Base]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


def key_of(model: type[Base]) -> Column[Any]:
    """The column of the entity id."""
    keys = list(table_of(model).primary_key.columns)
    assert len(keys) == 1, f"{model.__name__} needs one primary key"
    return keys[0]


def model_of(entity: str) -> type[Base]:
    model = ENTITY_MODELS.get(entity)
    if model is None:
        raise ChangeError(f"Unknown entity {entity!r}: this repo has no table for it")
    return model


def has_snapshot(entity: str) -> bool:
    """Whether the service's snapshot has the entity. Telemetry events have
    none: they are kept only here."""
    return entity in SNAPSHOT_MODELS


def check_config(config: AppConfig) -> None:
    """Raise ConfigError when the entities config does not fit the tables."""
    entities = config.entities
    if entities.users not in SNAPSHOT_MODELS:
        raise ConfigError(f"entities.json: users names no entity: {entities.users}")
    if "created_at" not in table_of(SNAPSHOT_MODELS[entities.users]).columns:
        raise ConfigError("entities.json: the users entity needs created_at")
    if set(entities.stored) != set(ENTITY_MODELS):
        raise ConfigError(
            "entities.json: stored must list every entity with a table: "
            f"{sorted(ENTITY_MODELS)}, not {sorted(entities.stored)}"
        )
    for entity, fields in entities.stored.items():
        table = table_of(ENTITY_MODELS[entity])
        key = key_of(ENTITY_MODELS[entity]).name
        columns = {c.name for c in table.columns} - {key}
        if set(fields) != columns:
            raise ConfigError(
                f"entities.json, stored of {entity}: only in the config "
                f"{sorted(set(fields) - columns)}, only in the table "
                f"{sorted(columns - set(fields))}"
            )
    for rule in entities.user_delete:
        where = f"entities.json, user_delete of {rule.entity}"
        if rule.entity not in ENTITY_MODELS:
            raise ConfigError(f"{where}: no such entity")
        column = table_of(ENTITY_MODELS[rule.entity]).columns.get(rule.field)
        if column is None or column.primary_key:
            raise ConfigError(f"{where}: no field {rule.field}")
        if rule.action == "set_null" and not column.nullable:
            raise ConfigError(f"{where}: {rule.field} cannot be null")


def user_fields(config: AppConfig, entity: str) -> set[str]:
    """The fields of an entity that name a user."""
    if entity == config.entities.users:
        return {key_of(model_of(entity)).name}
    return {r.field for r in config.entities.user_delete if r.entity == entity}
