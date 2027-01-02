"""What the dashboard passes to the website's replay page, as
integration_docs/REPLAY.md in the website repo describes."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.core.deps import ConfigDep, DbDep, SourceServiceDep
from app.models import TelemetryEvent
from app.services.replay import session
from app.services.replay.session import Needs

router = APIRouter()


class ReplayRecord(BaseModel):
    """A telemetry event in the stored record shape of the service's
    TELEMETRY.md. time_user is the text stored, with the user's offset."""

    model_config = ConfigDict(from_attributes=True)

    event_id: str
    event: str
    emitter: str
    time_server: datetime
    time_user: str | None
    user_id: str | None
    session_id: str | None
    client_system: dict[str, Any] | None
    client_version: str | None
    api_version: str
    state_before: dict[str, Any] | None
    state_after: dict[str, Any] | None
    event_data: dict[str, Any] | None


class ReplayRecords(BaseModel):
    records: list[ReplayRecord]


def _events(db: DbDep, session_id: str) -> list[TelemetryEvent]:
    events = session.session_events(db, session_id)
    if not events:
        raise HTTPException(
            status_code=404, detail=f"No events of session {session_id}"
        )
    return events


@router.get("/replay/sessions/{session_id}")
def replay_records(session_id: str, db: DbDep) -> ReplayRecords:
    """Every event of the session, whatever a view's filters are."""
    events = _events(db, session_id)
    return ReplayRecords(records=[ReplayRecord.model_validate(e) for e in events])


@router.post("/replay/sessions/{session_id}/data")
def replay_data(
    session_id: str,
    needs: Needs,
    config: ConfigDep,
    db: DbDep,
    source: SourceServiceDep,
) -> dict[str, dict[str, Any]]:
    """The data of the replay input, for the needs the replay page sent. What
    the service does not give is left out."""
    return session.replay_data(db, config, source, _events(db, session_id), needs)
