from fastapi.testclient import TestClient

from app.core.config import AppConfig


def test_lists_the_configured_dashboards(client: TestClient, config: AppConfig) -> None:
    body = client.get("/dashboards").json()
    assert [d["id"] for d in body["dashboards"]] == [
        d.id for d in config.dashboards.dashboards
    ]
    assert body["refresh_interval_seconds"] == (
        config.change_feed.refresh_interval_seconds
    )


def test_one_dashboard(client: TestClient, config: AppConfig) -> None:
    first = config.dashboards.dashboards[0]
    assert client.get(f"/dashboards/{first.id}").json()["title"] == first.title
    assert client.get("/dashboards/no-such-dashboard").status_code == 404
