"""The client of the service this repo reads, set up from the change feed
config: its URL, the version headers and the analytics key. Every call to the
service goes through here. It only reads the service's feed and snapshot and
acknowledges changes: it never writes the service's data."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx2
from pydantic import BaseModel, ValidationError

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

    def _call[T: BaseModel](
        self, answer: type[T], method: str, path: str, **kwargs: Any
    ) -> T:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx2.HTTPError as error:
            raise SourceServiceError(f"{type(error).__name__}: {error}") from error
        if not response.is_success:
            raise _error_of(response)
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

    def snapshot_page(self, entity: str, after_id: int) -> SnapshotPage:
        """A page of the entity's rows with ids after after_id."""
        path = self._paths.snapshot_entity.replace("{entity}", entity)
        params = {"after_id": after_id, "limit": self._limit}
        return self._call(SnapshotPage, "GET", path, params=params)

    def close(self) -> None:
        self._client.close()
