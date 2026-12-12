"""The client of the service this repo reads, set up from the change feed
config: its URL, the version headers and the analytics key."""

from dataclasses import dataclass

import httpx2

from app.core.config import AppConfig


@dataclass(frozen=True)
class Reachability:
    reachable: bool
    # The service's own API version, from its health answer.
    api_version: str | None
    error: str | None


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

    def close(self) -> None:
        self._client.close()
