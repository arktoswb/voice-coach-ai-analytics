"""Viewer sessions: a refresh gets back the open view and its filters."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.config import AppConfig
from app.core.database import utc_now
from app.models import ViewerSession


def a_view(config: AppConfig) -> tuple[str, str]:
    dashboard = config.dashboards.dashboards[0]
    return dashboard.id, dashboard.views[0].id


def test_a_new_browser_gets_an_empty_session_and_its_cookie(
    client: TestClient, config: AppConfig
) -> None:
    response = client.get("/session")
    assert response.status_code == 200
    assert response.json() == {"dashboard": None, "view": None, "views": {}}
    assert config.viewer_session.cookie_name in response.cookies


def test_a_refresh_returns_the_saved_view_and_filters(
    client: TestClient, config: AppConfig
) -> None:
    dashboard, view = a_view(config)
    state = {
        "dashboard": dashboard,
        "view": view,
        "views": {f"{dashboard}/{view}": {"filters": ["agent:in:create"], "days": 7}},
    }
    saved = client.put("/session", json=state)
    assert saved.status_code == 200
    again = client.get("/session").json()
    assert again["dashboard"] == dashboard
    assert again["views"][f"{dashboard}/{view}"]["filters"] == ["agent:in:create"]


def test_sessions_are_per_browser(client: TestClient, config: AppConfig) -> None:
    dashboard, view = a_view(config)
    client.put("/session", json={"dashboard": dashboard, "view": view})
    client.cookies.clear()
    assert client.get("/session").json()["dashboard"] is None


def test_views_the_config_no_longer_has_are_dropped(client: TestClient) -> None:
    state = {"dashboard": "gone", "view": "gone", "views": {"gone/gone": {}}}
    assert client.put("/session", json=state).json() == {
        "dashboard": None,
        "view": None,
        "views": {},
    }


def test_a_state_too_large_is_refused(client: TestClient, config: AppConfig) -> None:
    filters = ["x" * config.viewer_session.max_state_bytes]
    state = {"views": {"a/b": {"filters": filters}}}
    assert client.put("/session", json=state).status_code == 413


def test_an_expired_session_starts_over(client: TestClient, config: AppConfig) -> None:
    dashboard, view = a_view(config)
    client.put("/session", json={"dashboard": dashboard, "view": view})
    old = utc_now() - timedelta(days=config.viewer_session.max_age_days + 1)
    factory = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as db:
        db.execute(update(ViewerSession).values(used_at=old))
        db.commit()
    assert client.get("/session").json()["dashboard"] is None
