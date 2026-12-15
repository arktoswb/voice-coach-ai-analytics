from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class AgentCall(Base):
    """One agent call from the service's agent call log, for the performance,
    logs and A/B logs views, which show every field. What each field means is
    in the service's AgentCall model. Kept without its user when the user is
    deleted, as the service keeps it."""

    __tablename__ = "agent_calls"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    agent: Mapped[str] = mapped_column(String, index=True)
    experiment: Mapped[str | None] = mapped_column(String, index=True)
    variant: Mapped[str | None] = mapped_column(String)
    control_call_id: Mapped[int | None] = mapped_column(Integer, index=True)
    prompt_variant: Mapped[str | None] = mapped_column(String)
    route: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    latency_ms: Mapped[int] = mapped_column(Integer)
    tokens_input: Mapped[int | None] = mapped_column(Integer)
    tokens_output: Mapped[int | None] = mapped_column(Integer)
    input: Mapped[Any] = mapped_column(JSON)
    model_input: Mapped[Any] = mapped_column(JSON)
    # The provider's raw text, which may not be JSON.
    output: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
