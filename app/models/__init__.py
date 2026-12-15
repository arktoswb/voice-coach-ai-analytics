"""DB models. Every model is imported here, so the migrations see every table.

ENTITY_MODELS maps each entity of the service's change feed to the table of
its analytics data here. The table's primary key is the entity id; its other
columns are the payload fields the entities config stores, which the
dashboard views use. Startup checks that the two agree.
"""

from app.core.database import Base
from app.models.agent_call import AgentCall
from app.models.artifact import Artifact
from app.models.feed_state import FeedState
from app.models.feedback import ContactMessage, FeatureRequest
from app.models.historic import HistoricCount, HistoricDay
from app.models.session_log import SessionLog
from app.models.telemetry_event import TelemetryEvent
from app.models.user import User

# The entities the snapshot has, by the service's entity name.
SNAPSHOT_MODELS: dict[str, type[Base]] = {
    model.__tablename__: model
    for model in (User, Artifact, SessionLog, FeatureRequest, ContactMessage, AgentCall)
}
# Every entity of the feed, telemetry events included.
ENTITY_MODELS: dict[str, type[Base]] = {
    **SNAPSHOT_MODELS,
    TelemetryEvent.__tablename__: TelemetryEvent,
}

__all__ = [
    "ENTITY_MODELS",
    "SNAPSHOT_MODELS",
    "AgentCall",
    "Artifact",
    "ContactMessage",
    "FeatureRequest",
    "FeedState",
    "HistoricCount",
    "HistoricDay",
    "SessionLog",
    "TelemetryEvent",
    "User",
]
