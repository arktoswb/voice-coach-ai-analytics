from datetime import datetime

from sqlalchemy import Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class FeedState(Base):
    """Where the reader is in the service's change feed. One row, id 1, once
    the reader has rebuilt from the snapshot."""

    __tablename__ = "feed_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # The sequence of the last change applied, as API_ANALYTICS.md names it.
    last_sequence: Mapped[int] = mapped_column(Integer)
    # When last_sequence last changed.
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # The snapshot_through of the last rebuild: upserts and deletes at or
    # below it are already in the data and are skipped.
    snapshot_through: Mapped[int] = mapped_column(Integer, default=0)
    # When the last rebuild from the snapshot finished.
    rebuilt_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # When the last pull read the feed to its end.
    last_pull_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
