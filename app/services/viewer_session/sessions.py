"""Viewer sessions: what a browser has open on the dashboard, kept on the
server, so a refresh returns to the same view with the same filters.

The browser holds only a random id, in a cookie. The state is the open
dashboard and view, and per view the choices the viewer made over the view's
defaults. Sessions not used for max_age_days are deleted when a new one
starts. Not a login: anyone who can reach the dashboard gets a session.
"""

import json
import secrets
from datetime import timedelta

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import (
    AbsentMetrics,
    AppConfig,
    EntryOrder,
    SortOrder,
)
from app.core.database import utc_now
from app.models import ViewerSession


class ViewState(BaseModel):
    """A viewer's choices in one view. A field left out, or null, keeps the
    view's default from the dashboards config."""

    model_config = ConfigDict(extra="forbid")

    # Added to the view's own filters.
    filters: list[str] = []
    slices: list[str] | None = None
    groups: list[str] | None = None
    columns: list[str] | None = None
    sort_by: str | None = None
    sort_order: SortOrder | None = None
    absent_metrics: AbsentMetrics | None = None
    entry_order: EntryOrder | None = None
    days: int | None = Field(default=None, ge=1)


class ViewerState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dashboard: str | None = None
    view: str | None = None
    # By "<dashboard id>/<view id>".
    views: dict[str, ViewState] = {}


class StateTooLarge(ValueError):
    pass


def _known(config: AppConfig, state: ViewerState) -> ViewerState:
    """The state without views the dashboards config no longer has."""
    known = {f"{d.id}/{v.id}" for d in config.dashboards.dashboards for v in d.views}
    views = {k: v for k, v in state.views.items() if k in known}
    open_view = f"{state.dashboard}/{state.view}"
    if open_view not in known:
        return ViewerState(views=views)
    return state.model_copy(update={"views": views})


def start(db: Session, config: AppConfig) -> tuple[str, ViewerState]:
    """A new session, and delete the ones not used for max_age_days."""
    now = utc_now()
    expired = now - timedelta(days=config.viewer_session.max_age_days)
    db.execute(delete(ViewerSession).where(ViewerSession.used_at < expired))
    id = secrets.token_urlsafe(config.viewer_session.id_bytes)
    state = ViewerState()
    db.add(ViewerSession(id=id, state=state.model_dump(), created_at=now, used_at=now))
    db.commit()
    return id, state


def read(db: Session, config: AppConfig, id: str | None) -> ViewerState | None:
    """The session's state, or None when there is no such session or it
    expired."""
    found = db.get(ViewerSession, id) if id else None
    if found is None:
        return None
    now = utc_now()
    if found.used_at < now - timedelta(days=config.viewer_session.max_age_days):
        return None
    found.used_at = now
    db.commit()
    return _known(config, ViewerState.model_validate(found.state))


def save(db: Session, config: AppConfig, id: str, state: ViewerState) -> ViewerState:
    """Store the state, or StateTooLarge. The session must exist."""
    data = state.model_dump(mode="json")
    if len(json.dumps(data)) > config.viewer_session.max_state_bytes:
        raise StateTooLarge(
            f"The state is over {config.viewer_session.max_state_bytes} bytes"
        )
    found = db.get(ViewerSession, id)
    assert found is not None
    found.state = data
    found.used_at = utc_now()
    db.commit()
    return _known(config, state)
