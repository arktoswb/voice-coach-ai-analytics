from fastapi import APIRouter, HTTPException, Request, Response

from app.core.deps import ConfigDep, DbDep
from app.services.viewer_session import sessions
from app.services.viewer_session.sessions import StateTooLarge, ViewerState

router = APIRouter()

SECONDS_PER_DAY = 86400


def _session(
    request: Request, response: Response, config: ConfigDep, db: DbDep
) -> tuple[str, ViewerState]:
    """The viewer's session, or a new one with its cookie set."""
    settings = config.viewer_session
    id = request.cookies.get(settings.cookie_name)
    state = sessions.read(db, config, id)
    if id is not None and state is not None:
        return id, state
    id, state = sessions.start(db, config)
    response.set_cookie(
        settings.cookie_name,
        id,
        max_age=settings.max_age_days * SECONDS_PER_DAY,
        httponly=True,
        samesite="lax",
    )
    return id, state


@router.get("/session")
def get_session(
    request: Request, response: Response, config: ConfigDep, db: DbDep
) -> ViewerState:
    """The dashboard view this browser has open and its filters. Starts a
    session, with its cookie, when the browser has none."""
    return _session(request, response, config, db)[1]


@router.put("/session")
def put_session(
    state: ViewerState,
    request: Request,
    response: Response,
    config: ConfigDep,
    db: DbDep,
) -> ViewerState:
    """Store the view this browser has open and its filters."""
    id, _ = _session(request, response, config, db)
    try:
        return sessions.save(db, config, id, state)
    except StateTooLarge as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
