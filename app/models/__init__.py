"""DB models. Every model is imported here, so the migrations see every table."""

from app.models.feed_state import FeedState

__all__ = ["FeedState"]
