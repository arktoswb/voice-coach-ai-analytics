from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class ViewerSession(Base):
    """A browser's viewer session: the dashboard view it has open and its
    filters, so a refresh returns to them. Not a login. Kept by a random id
    in a cookie; deleted when not used for max_age_days of the viewer session
    config."""

    __tablename__ = "viewer_sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    # The state the dashboard last saved, as app/services/viewer_session
    # checks it.
    state: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
