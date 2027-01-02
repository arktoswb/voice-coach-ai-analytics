"""A fake of the service's change feed and snapshot, as API_ANALYTICS.md in
the service repo describes them, for the reader's tests."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx2

from app.core.config import AppConfig
from app.models import SNAPSHOT_MODELS


def iso(time: datetime) -> str:
    return time.isoformat()


@dataclass
class FakeFeed:
    config: AppConfig
    # The service's rows now, by entity, then by id.
    rows: dict[str, dict[int, dict[str, Any]]] = field(default_factory=dict)
    changes: list[dict[str, Any]] = field(default_factory=list)
    deleted_through: int = 0
    acknowledged_through: int = 0
    sequence: int = 0
    # Answers given in place of the real one, by path, once each.
    failures: dict[str, httpx2.Response] = field(default_factory=dict)
    calls: list[httpx2.Request] = field(default_factory=list)

    # Writes, as the service's services record them.

    def _change(
        self,
        entity: str,
        entity_id: str,
        operation: str,
        payload: dict[str, Any] | None,
        time: datetime | None = None,
    ) -> int:
        self.sequence += 1
        self.changes.append(
            {
                "sequence": self.sequence,
                "entity": entity,
                "entity_id": entity_id,
                "operation": operation,
                "payload": payload,
                "time": iso(time or datetime.now(UTC)),
            }
        )
        return self.sequence

    def upsert(self, entity: str, id: int, payload: dict[str, Any]) -> int:
        self.rows.setdefault(entity, {})[id] = payload
        return self._change(entity, str(id), "upsert", payload)

    def delete(self, entity: str, id: int) -> int:
        self.rows.get(entity, {}).pop(id, None)
        return self._change(entity, str(id), "delete", None)

    def event(self, event_id: str, payload: dict[str, Any]) -> int:
        return self._change("telemetry_events", event_id, "telemetry_event", payload)

    def prune(self, through: int) -> None:
        """Delete the changes through this sequence, as retention does."""
        self.changes = [c for c in self.changes if c["sequence"] > through]
        self.deleted_through = max(self.deleted_through, through)

    # The API.

    def _error(self, status: int, code: str, **details: Any) -> httpx2.Response:
        body = {"error": {"code": code, "message": code, **details}}
        return httpx2.Response(status, json=body)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        paths = self.config.change_feed.source_service.paths
        path = request.url.path
        if path in self.failures:
            return self.failures.pop(path)
        params = request.url.params
        if path == paths.changes:
            return self._changes(int(params["after"]), int(params["limit"]))
        if path == paths.acknowledge:
            through = json.loads(request.content)["through"]
            self.acknowledged_through = max(self.acknowledged_through, through)
            return httpx2.Response(
                200,
                json={"acknowledged_through": self.acknowledged_through, "deleted": 0},
            )
        if path == paths.snapshot:
            return httpx2.Response(
                200,
                json={
                    "snapshot_through": self.sequence,
                    "deleted_through": self.deleted_through,
                    "entities": [
                        self.config.entities.feed_name(e) for e in SNAPSHOT_MODELS
                    ],
                },
            )
        prefix = paths.snapshot_entity.replace("{entity}", "")
        if path.startswith(prefix):
            entity = path[len(prefix) :]
            after_id = int(params["after_id"])
            limit = int(params["limit"])
            ids = sorted(i for i in self.rows.get(entity, {}) if i > after_id)
            if "user_id" in params:
                user_id = int(params["user_id"])
                ids = [i for i in ids if self.rows[entity][i]["user_id"] == user_id]
            page = ids[:limit]
            return httpx2.Response(
                200,
                json={
                    "entity": entity,
                    "rows": [
                        {"entity_id": str(i), "payload": self.rows[entity][i]}
                        for i in page
                    ],
                    "next_after_id": page[-1] if page else after_id,
                    "has_more": len(ids) > limit,
                },
            )
        return httpx2.Response(200, json={"status": "ok", "api_version": "0.1.0"})

    def _changes(self, after: int, limit: int) -> httpx2.Response:
        if after > self.sequence:
            return self._error(
                409, "change_feed_sequence_ahead", latest_sequence=self.sequence
            )
        if after < self.deleted_through:
            return self._error(
                410, "change_feed_fell_behind", deleted_through=self.deleted_through
            )
        found = [c for c in self.changes if c["sequence"] > after]
        page = found[:limit]
        return httpx2.Response(
            200,
            json={
                "changes": page,
                "next_after": page[-1]["sequence"] if page else after,
                "has_more": len(found) > limit,
                "latest_sequence": self.sequence,
            },
        )


# Payloads as the service gives them.


def user(
    created_at: datetime, name: str = "Anna", theme: str = "black"
) -> dict[str, Any]:
    return {
        "created_at": iso(created_at),
        "name": name,
        "theme": theme,
        "voice_id": "Leda",
    }


def artifact(user_id: int, created_at: datetime) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "created_at": iso(created_at),
        "updated_at": iso(created_at),
        "document": {"schema_version": 1, "title": "Evening yoga"},
    }


def session_log(user_id: int, created_at: datetime) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "created_at": iso(created_at),
        "updated_at": iso(created_at),
        "text": "Evening yoga, 10 minutes.",
    }


def feature_request(user_id: int | None, created_at: datetime) -> dict[str, Any]:
    return {"created_at": iso(created_at), "user_id": user_id, "message": "More voices"}


def contact_message(user_id: int | None, created_at: datetime) -> dict[str, Any]:
    return {
        "created_at": iso(created_at),
        "user_id": user_id,
        "name": "Anna",
        "email": "anna@example.com",
        "message": "Hello",
    }


def agent_call(user_id: int | None, created_at: datetime) -> dict[str, Any]:
    return {
        "created_at": iso(created_at),
        "agent": "create",
        "experiment": None,
        "variant": None,
        "control_call_id": None,
        "prompt_variant": None,
        "route": "fast",
        "provider": "fake",
        "model": "fake-1",
        "status": "succeeded",
        "latency_ms": 120,
        "tokens_input": 10,
        "tokens_output": 20,
        "input": {"prompt": "yoga"},
        "model_input": {"system": "s", "user": "u", "settings": {}},
        "output": "not json",
        "error": None,
        "source": "service",
        "user_id": user_id,
    }


def telemetry(
    event_id: str, user_id: str | None, time: datetime, event: str = "screen_viewed"
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "event": event,
        "emitter": "website",
        "time_server": iso(time),
        "time_user": "2026-12-09T08:05:00+01:00",
        "user_id": user_id,
        "session_id": "s_1",
        "client_system": {"client": "website"},
        "client_version": "0.1.0",
        "api_version": "0.1.0",
        "state_before": None,
        "state_after": {"screen": "home"},
        "event_data": {},
    }
