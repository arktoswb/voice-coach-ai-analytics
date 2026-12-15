"""Feature requests and contact messages: one entry per message, with the
name of its user while the user exists."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.models import ContactMessage, FeatureRequest
from app.services.metrics.entry import Entry
from app.services.metrics.loaders.common import iso, split_details, user_names


def _user_id(value: int | None) -> str | None:
    return None if value is None else str(value)


def load_feature_requests(db: Session, config: AppConfig) -> list[Entry]:
    detail_fields = config.metrics.entities["feature_requests"].detail_fields
    names = user_names(db)
    entries = []
    for row in db.scalars(select(FeatureRequest)):
        user_id = _user_id(row.user_id)
        metadata, details = split_details(
            {
                "request_id": row.entity_id,
                "created_at": iso(row.created_at),
                "user_id": user_id,
                f"{config.metrics.user_prefix}/name": names.get(user_id or ""),
                "message": row.message,
            },
            detail_fields,
        )
        entries.append(Entry(row.entity_id, metadata, {}, details))
    return entries


def load_contact_messages(db: Session, config: AppConfig) -> list[Entry]:
    detail_fields = config.metrics.entities["contact_messages"].detail_fields
    names = user_names(db)
    entries = []
    for row in db.scalars(select(ContactMessage)):
        user_id = _user_id(row.user_id)
        metadata, details = split_details(
            {
                "message_id": row.entity_id,
                "created_at": iso(row.created_at),
                "user_id": user_id,
                f"{config.metrics.user_prefix}/name": names.get(user_id or ""),
                "name": row.name,
                "email": row.email,
                "message": row.message,
            },
            detail_fields,
        )
        entries.append(Entry(row.entity_id, metadata, {}, details))
    return entries
