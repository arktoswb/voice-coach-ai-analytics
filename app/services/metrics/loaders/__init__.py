"""One loader per metrics entity: reads the analytics DB and turns its rows
into entries. Each loader is self-contained: it reads every table it needs
itself. The keys of LOADERS are the entities of the metrics config."""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.services.metrics.entry import Entry
from app.services.metrics.loaders import (
    agent_calls,
    feedback,
    historic,
    telemetry_events,
    users,
)

Loader = Callable[[Session, AppConfig], list[Entry]]

LOADERS: dict[str, Loader] = {
    "users": users.load,
    "telemetry_events": telemetry_events.load,
    "agent_calls": agent_calls.load,
    "feature_requests": feedback.load_feature_requests,
    "contact_messages": feedback.load_contact_messages,
    "historic": historic.load,
}
