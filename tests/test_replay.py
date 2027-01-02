"""The replay endpoints: a session's records as stored, and the data the
replay page asks for, from this DB and a fake service."""

import base64
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.main import create_app
from tests.services.fake_feed import FakeFeed, artifact, session_log, telemetry, user

NOW = datetime(2026, 12, 9, 7, 5, tzinfo=UTC)
PROMPTS = [{"id": "yoga", "title": "Yoga", "prompt": "A flow."}]
VOICES = {"default": "Leda", "voices": [{"id": "Leda", "name": "Leda"}], "more": 1}
IMAGE = b"an image"


def with_media(row: dict[str, Any], *media_ids: str) -> dict[str, Any]:
    steps = [{"text": m, "media": {"id": m, "kind": "image"}} for m in media_ids]
    row["document"]["steps"] = [*steps, {"text": "No media"}]
    return row


class FakeService(FakeFeed):
    """The feed, with the content a replay reads."""

    down = False

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            self.calls.append(request)
            raise httpx2.ConnectError("refused", request=request)
        paths = self.config.change_feed.source_service.paths
        path = request.url.path
        answers = {
            paths.example_prompts: httpx2.Response(200, json={"prompts": PROMPTS}),
            paths.voices: httpx2.Response(200, json=VOICES),
            paths.media.replace("{media_id}", "m_gone"): self._error(404, "gone"),
            paths.media.replace("{media_id}", "m_page"): httpx2.Response(
                200, text="<html></html>", headers={"Content-Type": "text/html"}
            ),
        }
        if path not in self.failures:
            if path in answers:
                self.calls.append(request)
                return answers[path]
            if path.startswith(paths.media.replace("{media_id}", "")):
                self.calls.append(request)
                headers = {"Content-Type": "image/webp"}
                return httpx2.Response(200, content=IMAGE, headers=headers)
        return super().handle(request)


@pytest.fixture
def service(config: AppConfig) -> FakeService:
    service = FakeService(config)
    names = config.entities
    service.upsert(names.feed_name("users"), 1, user(NOW, "Anna", "ocean"))
    service.upsert(names.feed_name("users"), 2, user(NOW - timedelta(days=1), "Ben"))
    service.upsert(
        "artifacts", 1, with_media(artifact(1, NOW), "m_open", "m_gone", "m_page")
    )
    service.upsert(
        "artifacts", 2, with_media(artifact(1, NOW + timedelta(hours=1)), "m_closed")
    )
    service.upsert("artifacts", 3, artifact(1, NOW - timedelta(hours=1)))
    service.upsert("artifacts", 4, artifact(2, NOW))
    logs = names.feed_name("coach_session_logs")
    service.upsert(logs, 1, session_log(1, NOW))
    opened = telemetry("e_2", "1", NOW + timedelta(seconds=1))
    opened["state_after"] = {"screen": "artifact", "artifact_id": "1"}
    service.event("e_2", opened)
    service.event("e_1", telemetry("e_1", None, NOW))
    other = telemetry("e_3", "1", NOW)
    other["session_id"] = "s_other"
    service.event("e_3", other)
    return service


@pytest.fixture
def client(config: AppConfig, service: FakeService) -> Iterator[TestClient]:
    # Two rows a page, so a user's rows take several pages.
    page = config.change_feed.page.model_copy(update={"limit": 2})
    feed = config.change_feed.model_copy(update={"page": page})
    config = config.model_copy(update={"change_feed": feed})
    app = create_app(config, source_transport=httpx2.MockTransport(service.handle))
    with TestClient(app) as client:
        assert client.post("/feed/pull").json()["error"] is None
        service.calls.clear()
        yield client


def data(client: TestClient, **needs: Any) -> Any:
    response = client.post("/replay/sessions/s_1/data", json=needs)
    assert response.status_code == 200, response.text
    return response.json()


def test_records_are_the_sessions_events_as_stored(client: TestClient) -> None:
    records = client.get("/replay/sessions/s_1").json()["records"]
    assert [r["event_id"] for r in records] == ["e_1", "e_2"]
    sent = telemetry("e_1", None, NOW)
    assert set(records[0]) == set(sent)
    assert datetime.fromisoformat(records[0].pop("time_server")) == NOW
    del sent["time_server"]
    assert records[0] == sent


def test_a_session_without_events_answers_404(client: TestClient) -> None:
    assert client.get("/replay/sessions/none").status_code == 404
    assert client.post("/replay/sessions/none/data", json={}).status_code == 404


def test_data_answers_each_kind_asked_for(client: TestClient) -> None:
    found = data(
        client,
        users=["1", "99"],
        artifacts=["1", "99"],
        session_log=["1"],
        media=["m_played"],
        content=["login_users", "example_prompts", "voices", "unknown"],
        unknown_kind=["1"],
    )
    assert found["users"] == {"1": {"theme": "ocean", "voice_id": "Leda"}}
    # Newest first, over several pages; a user with no rows has an empty list.
    assert [a["id"] for a in found["artifacts"]["1"]] == ["2", "1", "3"]
    assert found["artifacts"]["1"][0]["document"]["title"]
    assert found["artifacts"]["99"] == []
    assert [e["text"] for e in found["session_log"]["1"]] == [
        session_log(1, NOW)["text"]
    ]
    # Those asked for and those of the artifact the session opened, without
    # the ones the service does not have or that are no image.
    url = f"data:image/webp;base64,{base64.b64encode(IMAGE).decode()}"
    assert found["media"] == {"m_played": url, "m_open": url}
    assert found["content"] == {
        "login_users": [{"id": "2", "name": "Ben"}, {"id": "1", "name": "Anna"}],
        "example_prompts": PROMPTS,
        "voices": VOICES,
    }


def test_nothing_needed_asks_the_service_nothing(
    client: TestClient, service: FakeService
) -> None:
    assert not any(data(client).values())
    assert service.calls == []


@pytest.mark.parametrize("media_id", ["../analytics/changes", "..", "a?b", ""])
def test_a_media_id_that_changes_the_path_is_never_called(
    client: TestClient, service: FakeService, media_id: str
) -> None:
    assert data(client, media=[media_id])["media"] == {}
    assert service.calls == []


def test_a_part_the_service_fails_is_left_out(
    client: TestClient, service: FakeService, config: AppConfig
) -> None:
    paths = config.change_feed.source_service.paths
    service.failures[paths.snapshot_entity.replace("{entity}", "artifacts")] = (
        httpx2.Response(500, content=json.dumps({}))
    )
    found = data(client, artifacts=["1"], session_log=["1"])
    assert found["artifacts"] == {}
    assert len(found["session_log"]["1"]) == 1


def test_a_service_that_is_down_is_asked_once(
    client: TestClient, service: FakeService
) -> None:
    service.down = True
    found = data(
        client,
        users=["1"],
        artifacts=["1", "2"],
        media=["m_played"],
        content=["login_users", "voices"],
    )
    assert found["users"]["1"]["theme"] == "ocean"
    assert list(found["content"]) == ["login_users"]
    assert found["artifacts"] == {} and found["media"] == {}
    assert len(service.calls) == 1
