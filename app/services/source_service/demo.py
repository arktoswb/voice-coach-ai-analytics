"""The demo source, on the test data branch only: an in-process stand-in for
the service, so the backend never calls the real one.

It answers as a service whose feed has no new changes: the health check, an
empty page of changes after any checkpoint, acknowledgements, and an empty
snapshot. The analytics data is the test data scripts/demo_data/generate.py
writes to the DB, so pulls, the refresh button and the data's freshness work
as with a real service that is caught up.
"""

import json
from typing import Any

import httpx2

from app.core.config import AppConfig


def demo_transport(config: AppConfig) -> httpx2.MockTransport:
    source = config.change_feed.source_service
    paths = source.paths

    def handle(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        body: dict[str, Any]
        if path == source.health_path:
            body = {"status": "ok", "api_version": source.api_version}
        elif path == paths.changes:
            after = int(request.url.params.get("after", "0"))
            body = {
                "changes": [],
                "next_after": after,
                "has_more": False,
                "latest_sequence": after,
            }
        elif path == paths.acknowledge:
            through = int(json.loads(request.read())["through"])
            body = {"acknowledged_through": through, "deleted": 0}
        elif path == paths.snapshot:
            body = {"snapshot_through": 0, "deleted_through": 0, "entities": []}
        else:
            return httpx2.Response(404, json={"error": {"code": "demo_unknown_path"}})
        return httpx2.Response(200, json=body)

    return httpx2.MockTransport(handle)
