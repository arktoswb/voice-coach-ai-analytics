"""The client of the service this repo reads, set up from the change feed
config: its URL, the version headers and the analytics key. Every call to the
service goes through here. It only reads the service's feed, snapshot and the
content a replay shows, and acknowledges changes: it never writes the
service's data."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import AppConfig


@dataclass(frozen=True)
class Reachability:
    reachable: bool
    # The service's own API version, from its health answer.
    api_version: str | None
    error: str | None


class SourceServiceError(Exception):
    """A call to the service failed: it did not answer, answered with an
    error, or with something that is not its API's answer. code is the error
    code of the service's error answer, when it gave one."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details or {}


class SourceServiceUnreachable(SourceServiceError):
    """The service did not answer at all."""


class Change(BaseModel):
    sequence: int
    entity: str
    entity_id: str
    operation: str
    payload: dict[str, Any] | None
    time: datetime


class ChangePage(BaseModel):
    changes: list[Change]
    next_after: int
    has_more: bool
    latest_sequence: int


class Acknowledged(BaseModel):
    acknowledged_through: int
    deleted: int


class SnapshotStart(BaseModel):
    snapshot_through: int
    deleted_through: int
    entities: list[str]


class SnapshotRow(BaseModel):
    entity_id: str
    payload: dict[str, Any]


class SnapshotPage(BaseModel):
    entity: str
    rows: list[SnapshotRow]
    next_after_id: int
    has_more: bool


class ExamplePrompts(BaseModel):
    prompts: list[dict[str, Any]]


class Voices(BaseModel):
    """The whole answer, whatever else it holds."""

    model_config = ConfigDict(extra="allow")

    default: str
    voices: list[dict[str, Any]]


@dataclass(frozen=True)
class Media:
    content_type: str
    content: bytes


# Media ids come from telemetry, which any client can send: one that could
# change the path called is refused.
MEDIA_ID = re.compile(r"[A-Za-z0-9_-]+")


def _error_of(response: httpx2.Response) -> SourceServiceError:
    """The service's error answer: {"error": {"code", "message", ...}}."""
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return SourceServiceError(
            f"The service answered {response.status_code}", response.status_code
        )
    code = error.get("code")
    details = {k: v for k, v in error.items() if k not in ("code", "message")}
    return SourceServiceError(
        f"The service answered {response.status_code}: {error.get('message')}",
        response.status_code,
        code if isinstance(code, str) else None,
        details,
    )


class SourceService:
    def __init__(
        self, config: AppConfig, transport: httpx2.BaseTransport | None = None
    ) -> None:
        feed = config.change_feed
        source = feed.source_service
        headers = {
            source.requested_api_version_header: source.api_version,
            source.client_version_header: config.versions.current.version,
        }
        if config.secrets.is_set(feed.key_secret):
            headers[feed.key_header] = config.secrets.require(feed.key_secret)
        self._health_path = source.health_path
        self._paths = source.paths
        self._limit = feed.page.limit
        self._client = httpx2.Client(
            base_url=source.url,
            headers=headers,
            timeout=source.request_timeout_seconds,
            transport=transport,
        )

    def check(self) -> Reachability:
        """Whether the service answers its health check."""
        try:
            response = self._client.get(self._health_path)
            response.raise_for_status()
        except httpx2.HTTPError as error:
            return Reachability(False, None, f"{type(error).__name__}: {error}")
        # Something else may answer at the URL, such as another server or a
        # proxy's HTML error page: report it rather than fail the request.
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return Reachability(
                False, None, "Answered, but not with the service's health JSON object."
            )
        version = body.get("api_version")
        return Reachability(True, version if isinstance(version, str) else None, None)

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx2.Response:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx2.HTTPError as error:
            raise SourceServiceUnreachable(
                f"{type(error).__name__}: {error}"
            ) from error
        if not response.is_success:
            raise _error_of(response)
        return response

    def _call[T: BaseModel](
        self, answer: type[T], method: str, path: str, **kwargs: Any
    ) -> T:
        response = self._request(method, path, **kwargs)
        try:
            return answer.model_validate_json(response.content)
        except ValidationError as error:
            raise SourceServiceError(
                f"{method} {path} answered, but not as the service's API: {error}",
                response.status_code,
            ) from error

    def changes(self, after: int) -> ChangePage:
        """A page of the changes after the sequence number after."""
        params = {"after": after, "limit": self._limit}
        return self._call(ChangePage, "GET", self._paths.changes, params=params)

    def acknowledge(self, through: int) -> Acknowledged:
        """Tell the service the changes through this sequence are applied."""
        body = {"through": through}
        return self._call(Acknowledged, "POST", self._paths.acknowledge, json=body)

    def snapshot(self) -> SnapshotStart:
        """Where the snapshot stands in the feed, and its entities."""
        return self._call(SnapshotStart, "GET", self._paths.snapshot)

    def snapshot_page(
        self, entity: str, after_id: int, user_id: str | None = None
    ) -> SnapshotPage:
        """A page of the entity's rows with ids after after_id, of one user
        when user_id is given."""
        path = self._paths.snapshot_entity.replace("{entity}", entity)
        params: dict[str, Any] = {"after_id": after_id, "limit": self._limit}
        if user_id is not None:
            params["user_id"] = user_id
        return self._call(SnapshotPage, "GET", path, params=params)

    def user_rows(self, entity: str, user_id: str) -> Iterator[SnapshotRow]:
        """Every row of the entity the user has now, by id, page by page."""
        after_id = 0
        while True:
            page = self.snapshot_page(entity, after_id, user_id)
            yield from page.rows
            if not page.has_more:
                return
            if page.next_after_id <= after_id:
                raise SourceServiceError(
                    f"The snapshot of {entity} does not move past {after_id}"
                )
            after_id = page.next_after_id

    def media(self, media_id: str) -> Media:
        """The image or video of a step."""
        if not MEDIA_ID.fullmatch(media_id):
            raise SourceServiceError("Not a media id")
        response = self._request(
            "GET", self._paths.media.replace("{media_id}", media_id)
        )
        content_type = response.headers.get("Content-Type", "")
        if not content_type.startswith(("image/", "video/")):
            raise SourceServiceError("The media answer is not an image or a video")
        return Media(content_type, response.content)

    def example_prompts(self) -> ExamplePrompts:
        return self._call(ExamplePrompts, "GET", self._paths.example_prompts)

    def voices(self) -> Voices:
        """The coach voices, and the default one."""
        return self._call(Voices, "GET", self._paths.voices)

    def close(self) -> None:
        self._client.close()
