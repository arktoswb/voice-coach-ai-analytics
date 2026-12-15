from datetime import datetime

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class CoachSessionLog(Base):
    """A finished coach session from a user's coach Session Log, for the
    users table's totals and Historic Data. Not a telemetry session, which is
    one visit of a client: see TelemetryEvent.session_id. The service names
    this entity session_logs in its feed."""

    __tablename__ = "coach_session_logs"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    duration_seconds: Mapped[int] = mapped_column(Integer)
