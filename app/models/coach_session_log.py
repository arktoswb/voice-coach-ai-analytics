from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class CoachSessionLog(Base):
    """A finished coach session from a user's coach Session Log, for the coach
    sessions log and the users table. Not a telemetry session, which is one
    visit of a client: see TelemetryEvent.session_id. The service names this
    entity session_logs in its feed."""

    __tablename__ = "coach_session_logs"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    # The artifact played. It may be deleted since.
    artifact_id: Mapped[int] = mapped_column(Integer)
    artifact_title: Mapped[str] = mapped_column(String)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    duration_seconds: Mapped[int] = mapped_column(Integer)
    # The steps finished, in the order done.
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
