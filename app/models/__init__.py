"""DB models. Every model is imported here, so the migrations see every table.

ENTITY_MODELS maps each entity, by its name here, to the table of its
analytics data. An entity's name here is its table's name. It is the
service's name in the feed unless feed_names of the entities config gives
another, as for coach_session_logs. The table's primary key is the entity id; its other
columns are the payload fields the entities config stores, which the
dashboard views use. Startup checks that the two agree.
"""

from app.core.database import Base
from app.models.agent_call import AgentCall
from app.models.artifact import Artifact
from app.models.coach_session_log import CoachSessionLog
from app.models.feed_state import FeedState
from app.models.feedback import ContactMessage, FeatureRequest
from app.models.historic import HistoricCount, HistoricDay
from app.models.telemetry_event import TelemetryEvent
from app.models.user import User
from app.models.viewer_session import ViewerSession

# The entities the snapshot has, by their name here.
SNAPSHOT_MODELS: dict[str, type[Base]] = {
    model.__tablename__: model
    for model in (
        User,
        Artifact,
        CoachSessionLog,
        FeatureRequest,
        ContactMessage,
        AgentCall,
    )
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
    "CoachSessionLog",
    "ContactMessage",
    "FeatureRequest",
    "FeedState",
    "HistoricCount",
    "HistoricDay",
    "TelemetryEvent",
    "User",
    "ViewerSession",
]
