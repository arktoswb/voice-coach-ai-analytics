import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import AppConfig, Secrets
from app.main import create_app


def test_reachable_service(
    client: TestClient, config: AppConfig, requests_to_source: list[httpx2.Request]
) -> None:
    body = client.get("/status").json()
    source = config.change_feed.source_service
    assert body["source"]["reachable"] is True
    assert body["source"]["url"] == source.url
    assert body["source"]["analytics_key_set"] is False
    assert body["feed"]["last_sequence"] is None
    sent = requests_to_source[-1]
    assert sent.url.path == source.health_path
    assert sent.headers[source.requested_api_version_header] == source.api_version
    assert sent.headers[source.client_version_header] == (
        config.versions.current.version
    )
    assert config.change_feed.key_header not in sent.headers


def test_unreachable_service(config: AppConfig) -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    app = create_app(config, source_transport=httpx2.MockTransport(refuse))
    with TestClient(app) as client:
        body = client.get("/status").json()
    assert body["source"]["reachable"] is False
    assert "refused" in body["source"]["error"]


def test_sends_the_analytics_key(config: AppConfig) -> None:
    feed = config.change_feed
    secrets = Secrets.model_validate({feed.key_secret: SecretStr("k")})
    keyed = config.model_copy(update={"secrets": secrets})
    sent: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={"api_version": "0.1.0"})

    app = create_app(keyed, source_transport=httpx2.MockTransport(handle))
    with TestClient(app) as client:
        assert client.get("/status").json()["source"]["analytics_key_set"] is True
    assert sent[-1].headers[feed.key_header] == "k"


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(200, content=b""),
        httpx2.Response(200, content=b"<html></html>"),
        httpx2.Response(200, json=[1, 2]),
        httpx2.Response(200, content=b"null"),
    ],
    ids=["empty", "html", "list", "null"],
)
def test_an_answer_that_is_not_the_service(
    config: AppConfig, answer: httpx2.Response
) -> None:
    app = create_app(config, source_transport=httpx2.MockTransport(lambda _: answer))
    with TestClient(app) as client:
        response = client.get("/status")
    assert response.status_code == 200
    body = response.json()
    assert body["source"]["reachable"] is False
    assert body["source"]["error"]
    assert body["feed"]["refresh_interval_seconds"] == (
        config.change_feed.refresh_interval_seconds
    )
