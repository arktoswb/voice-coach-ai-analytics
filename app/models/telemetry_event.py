from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class TelemetryEvent(Base):
    """A telemetry event, the stored record of the service's TELEMETRY.md.
    This repo is the only place events are kept. Stored once per event_id: the
    first one received is kept, and events are never changed."""

    __tablename__ = "telemetry_events"

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    event: Mapped[str] = mapped_column(String, index=True)
    emitter: Mapped[str] = mapped_column(String)
    time_server: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    # The user's local time with its UTC offset, as the client sent it. Text,
    # since a datetime column would drop the offset.
    time_user: Mapped[str | None] = mapped_column(String)
    user_id: Mapped[str | None] = mapped_column(String, index=True)
    # The telemetry session: one visit of a client, as TELEMETRY.md defines
    # it. Not a coach session, which is a CoachSessionLog.
    session_id: Mapped[str | None] = mapped_column(String, index=True)
    client_system: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    client_version: Mapped[str | None] = mapped_column(String)
    api_version: Mapped[str] = mapped_column(String)
    state_before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    state_after: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    event_data: Mapped[dict[str, Any] | None] = mapped_column(JSON)
