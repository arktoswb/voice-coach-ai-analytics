from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class SessionLog(Base):
    """A finished coach session from a user's Session Log, for the sessions
    log and the users table."""

    __tablename__ = "session_logs"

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
