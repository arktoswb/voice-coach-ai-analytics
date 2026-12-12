from fastapi.testclient import TestClient

from app.core.config import AppConfig


def test_health(client: TestClient, config: AppConfig) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == config.server.service_name
    assert body["version"] == config.versions.current.version
