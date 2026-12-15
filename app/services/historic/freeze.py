"""Historic Data: anonymous counts per UTC day, by the historic config.

After each successful pull, every day from start_date whose end the pull has
read past, and that is not frozen yet, is counted from the current data and
frozen in one transaction. A frozen day is never counted again, so deleting a
user or a row later leaves its counts as they were.
"""

import bisect
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import JSON, Column, select
from sqlalchemy.orm import Session

from app.core.config import AppConfig, ConfigError, HistoricMetric
from app.core.config import HistoricCount as CountKind
from app.core.database import UTCDateTime, utc_now
from app.models import ENTITY_MODELS, HistoricCount, HistoricDay
from app.services.change_feed.entities import table_of, user_fields

# The group of a metric without group_by.
NO_GROUP = ""
ONE_DAY = timedelta(days=1)


def _check_field(where: str, columns: Any, field: str) -> None:
    if field not in columns:
        raise ConfigError(f"{where}: no field {field}")
    if isinstance(columns[field].type, JSON):
        # Read back as a dict or list: no single value to count.
        raise ConfigError(f"{where}: {field} holds JSON, not one value")


def check_config(config: AppConfig) -> None:
    """Raise ConfigError when a metric names an entity or field this repo does
    not have, or counts by a field that holds JSON, or when a groupable field
    is missing, holds JSON or names a user. That group_by uses only groupable
    fields is checked when the config loads."""
    historic = config.historic
    for entity, fields in historic.groupable.items():
        where = f"historic.json, groupable of {entity}"
        model = ENTITY_MODELS.get(entity)
        if model is None:
            raise ConfigError(f"{where}: no such entity")
        for field in fields:
            _check_field(where, table_of(model).columns, field)
            if field in user_fields(config, entity):
                raise ConfigError(f"{where}: {field} names a user")
    for metric in historic.metrics:
        where = f"historic.json, metric {metric.id}"
        model = ENTITY_MODELS.get(metric.entity)
        if model is None:
            raise ConfigError(f"{where}: no entity {metric.entity}")
        columns = table_of(model).columns
        time = columns.get(metric.time_field)
        if time is None or not isinstance(time.type, UTCDateTime):
            raise ConfigError(f"{where}: {metric.time_field} is not a time field")
        if metric.distinct_field is not None:
            _check_field(where, columns, metric.distinct_field)


def days_to_freeze(
    db: Session, config: AppConfig, read_through: datetime
) -> list[date]:
    """The days from start_date that ended by read_through and are not frozen."""
    last = read_through.date() - ONE_DAY
    first = config.historic.start_date
    if last < first:
        return []
    frozen = set(db.scalars(select(HistoricDay.day).where(HistoricDay.day >= first)))
    days = (first + ONE_DAY * n for n in range((last - first).days + 1))
    return [d for d in days if d not in frozen]


def _group(config: AppConfig, metric: HistoricMetric, value: Any) -> str:
    if metric.group_by is None:
        return NO_GROUP
    return config.historic.missing_group if value is None else str(value)


def _count(
    db: Session, config: AppConfig, metric: HistoricMetric, days: list[date]
) -> dict[tuple[date, str], int]:
    """The metric's counts for each day and group."""
    columns = table_of(ENTITY_MODELS[metric.entity]).columns
    time: Column[Any] = columns[metric.time_field]
    group = columns[metric.group_by] if metric.group_by else None
    distinct = columns[metric.distinct_field] if metric.distinct_field else None
    end = datetime.combine(days[-1] + ONE_DAY, datetime.min.time(), UTC)
    query = select(
        time,
        group if group is not None else time,
        distinct if distinct is not None else time,
    ).where(time < end)
    if metric.count is not CountKind.TOTAL:
        # Only a total needs the rows from before the days it counts. The
        # others read the days being frozen, not all the history.
        start = datetime.combine(days[0], datetime.min.time(), UTC)
        query = query.where(time >= start)
    rows: list[tuple[datetime, Any, Any]] = [tuple(r) for r in db.execute(query)]
    wanted = set(days)
    counts: dict[tuple[date, str], int] = defaultdict(int)
    if metric.count is CountKind.TOTAL:
        dates: dict[str, list[date]] = defaultdict(list)
        for at, value, _ in rows:
            dates[_group(config, metric, value)].append(at.date())
        for name, found in dates.items():
            found.sort()
            for day in days:
                counts[day, name] = bisect.bisect_right(found, day)
    elif metric.count is CountKind.IN_PERIOD:
        for at, value, _ in rows:
            if at.date() in wanted:
                counts[at.date(), _group(config, metric, value)] += 1
    else:
        seen: dict[tuple[date, str], set[Any]] = defaultdict(set)
        for at, value, key in rows:
            if at.date() in wanted and key is not None:
                seen[at.date(), _group(config, metric, value)].add(key)
        counts.update({k: len(v) for k, v in seen.items()})
    if metric.group_by is None:
        for day in days:
            counts.setdefault((day, NO_GROUP), 0)
    return counts


def freeze(db: Session, config: AppConfig, read_through: datetime) -> list[date]:
    """Count and freeze the days that ended by read_through, and commit.
    Returns the days frozen."""
    days = days_to_freeze(db, config, read_through)
    if not days:
        return []
    for metric in config.historic.metrics:
        for (day, group), count in _count(db, config, metric, days).items():
            # Ungrouped metrics keep their zero days, so charts show them.
            if count or group == NO_GROUP:
                db.add(
                    HistoricCount(day=day, metric=metric.id, group=group, count=count)
                )
    now = utc_now()
    db.add_all(HistoricDay(day=day, frozen_at=now) for day in days)
    db.commit()
    return days
