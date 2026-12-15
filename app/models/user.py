from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class User(Base):
    """A user, for signups and the users table."""

    __tablename__ = "users"

    entity_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    name: Mapped[str] = mapped_column(String)
    theme: Mapped[str] = mapped_column(String)
    voice_id: Mapped[str] = mapped_column(String)
