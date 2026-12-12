from datetime import datetime

from sqlalchemy import Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class FeedState(Base):
    """Where the reader is in the service's change feed. One row, id 1, once
    the reader has applied a change or a snapshot."""

    __tablename__ = "feed_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # The sequence of the last change applied, as API_ANALYTICS.md names it.
    last_sequence: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())
