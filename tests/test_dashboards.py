from fastapi.testclient import TestClient

from app.core.config import AppConfig


def test_lists_the_configured_dashboards_and_views(
    client: TestClient, config: AppConfig
) -> None:
    body = client.get("/dashboards").json()
    assert [(d["id"], [v["id"] for v in d["views"]]) for d in body["dashboards"]] == [
        (d.id, [v.id for v in d.views]) for d in config.dashboards.dashboards
    ]
    assert body["refresh_interval_seconds"] == (
        config.change_feed.refresh_interval_seconds
    )
    assert body["feed_poll_seconds"] == config.dashboard_server.feed_poll_seconds
