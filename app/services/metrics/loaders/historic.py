"""Historic Data: one entry per frozen day, metric and group, with its count.

A grouped metric's group is in the field its group_by names, such as agent
for agent calls by agent, so a line slices by that field, and a viewer is
offered it to slice by. Ungrouped metrics have an entry for every frozen
day, zeros included. Grouped ones have entries only for the groups counted
that day, so a time series line shows 0 for the others. A metric no longer
in the historic config keeps its counts, without a group field.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.models import HistoricCount
from app.services.metrics.entry import Entry, Value
from app.services.metrics.loaders.common import iso

# The fields of every entry. A group_by may not use one.
OWN_FIELDS = frozenset({"day", "metric", "metric_description", "count"})


def load(db: Session, config: AppConfig) -> list[Entry]:
    descriptions = {m.id: m.description for m in config.historic.metrics}
    group_fields = {m.id: m.group_by for m in config.historic.metrics}
    entries = []
    for row in db.scalars(select(HistoricCount)):
        day = datetime.combine(row.day, datetime.min.time(), UTC)
        metadata: dict[str, Value] = {"day": iso(day), "metric": row.metric}
        if row.metric in descriptions:
            metadata["metric_description"] = descriptions[row.metric]
        group_field = group_fields.get(row.metric)
        if row.group and group_field is not None:
            metadata[group_field] = row.group
        entries.append(
            Entry(
                name=f"{row.day.isoformat()}/{row.metric}/{row.group}",
                metadata=metadata,
                metrics={"count": float(row.count)},
            )
        )
    return entries
