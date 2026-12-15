from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class FeatureRequest(Base):
    """A feature request, for the Feedback logs. Kept without its user when
    the user is deleted, as the service keeps it."""

    __tablename__ = "feature_requests"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    message: Mapped[str] = mapped_column(Text)


class ContactMessage(Base):
    """A contact message, sent before or after login, for the Feedback logs.
    Kept without its user when the user is deleted, as the service keeps it."""

    __tablename__ = "contact_messages"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    name: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)
