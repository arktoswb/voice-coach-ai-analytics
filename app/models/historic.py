from datetime import date, datetime

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UTCDateTime


class HistoricDay(Base):
    """A day whose Historic Data counts are frozen. Its counts are never
    recomputed, so later deletions leave them as they were."""

    __tablename__ = "historic_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    frozen_at: Mapped[datetime] = mapped_column(UTCDateTime())


class HistoricCount(Base):
    """One anonymous count of a frozen day: a metric of the historic config,
    split by group when the metric has group_by. Never names a user."""

    __tablename__ = "historic_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    metric: Mapped[str] = mapped_column(String, primary_key=True)
    # The group_by value, or empty when the metric has no group_by.
    group: Mapped[str] = mapped_column(String, primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
