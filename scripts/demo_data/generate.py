"""Test data for the dashboard, on the test data branch only.

Simulates the service's users from historic.start_date of configs/historic.json
until now, as scripts/demo_data/demo_data.json describes them: signups, visits
of the website with their telemetry, artifacts made by hand and by the agents,
coach sessions, settings, feedback, account deletions, agent calls and their
A/B experiments. Each simulated write becomes a change of the service's feed,
and the changes go through this repo's own apply code, a day at a time, with
Historic Data frozen after each day, as the reader would have done it.

Writes the DB of configs/system/database.json from scratch, and only when the
demo source is enabled in configs/system/change_feed.json, so it never
touches the analytics DB of a real service.

Run: uv run python -m scripts.demo_data.generate
"""

import heapq
import json
import math
import random
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import AppConfig, load_config
from app.core.database import make_engine, make_session_factory, upgrade
from app.models import FeedState
from app.services.change_feed.apply import apply_change
from app.services.historic.freeze import freeze
from app.services.source_service.client import Change

DATA_FILE = Path(__file__).with_name("demo_data.json")
ONE_DAY = timedelta(days=1)
# Visits start at least this long before now, so they end before it.
LAST_VISIT_BEFORE_NOW = timedelta(hours=2)
WEBSITE = "website"
SERVER = "server"
SUCCEEDED = "succeeded"


def _utc_text(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), list(weights.values()))[0]


def _poisson(rng: random.Random, mean: float) -> int:
    limit, k, p = math.exp(-mean), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _on(day: date, periods: list[dict[str, Any]], key: str) -> Any:
    """The value of the last period that started by day."""
    value = None
    for period in periods:
        if date.fromisoformat(period["from"]) <= day:
            value = period[key]
    return value


@dataclass
class Artifact:
    id: int
    created_at: datetime
    document: dict[str, Any]
    updated_at: datetime
    previous: dict[str, Any] | None = None
    last_task: str | None = None
    played: bool = False


@dataclass
class User:
    id: int
    name: str
    persona: str
    created_at: datetime
    theme: str
    voice: str
    systems: list[dict[str, Any]]
    offset_hours: float
    hour: int
    will_delete: bool
    artifacts: list[Artifact] = field(default_factory=list)
    logs: list[int] = field(default_factory=list)
    logged_in: bool = True
    deleted: bool = False
    visits: int = 0
    last_screen: dict[str, Any] | None = None


class Feed:
    """The simulated service's writes, as changes in time order."""

    def __init__(self) -> None:
        self._queue: list[tuple[datetime, int, dict[str, Any]]] = []
        self._order = 0
        self.sequence = 0

    def add(self, at: datetime, change: dict[str, Any]) -> None:
        self._order += 1
        heapq.heappush(self._queue, (at, self._order, change))

    def upsert(
        self, at: datetime, entity: str, id: int, payload: dict[str, Any]
    ) -> None:
        self.add(
            at,
            {
                "entity": entity,
                "entity_id": str(id),
                "operation": "upsert",
                "payload": payload,
            },
        )

    def delete(self, at: datetime, entity: str, id: int) -> None:
        self.add(
            at,
            {
                "entity": entity,
                "entity_id": str(id),
                "operation": "delete",
                "payload": None,
            },
        )

    def event(self, at: datetime, payload: dict[str, Any]) -> None:
        self.add(
            at,
            {
                "entity": "telemetry_events",
                "entity_id": payload["event_id"],
                "operation": "telemetry_event",
                "payload": payload,
            },
        )

    def take_until(self, end: datetime) -> Iterator[Change]:
        """The changes before end, in time order, with their sequences."""
        while self._queue and self._queue[0][0] < end:
            at, _, change = heapq.heappop(self._queue)
            self.sequence += 1
            yield Change(sequence=self.sequence, time=at, **change)


class Simulation:
    def __init__(self, data: dict[str, Any], start: date, now: datetime) -> None:
        self.data = data
        self.rng = random.Random(data["seed"])
        self.start = start
        self.now = now
        self.feed = Feed()
        self.users: list[User] = []
        self.names: set[str] = set()
        self.ids: dict[str, int] = {}

    # Helpers.

    def next_id(self, entity: str) -> int:
        self.ids[entity] = self.ids.get(entity, 0) + 1
        return self.ids[entity]

    def chance(self, p: float) -> bool:
        return self.rng.random() < p

    def new_name(self) -> str:
        names = self.data["users"]["names"]
        initials = self.data["users"]["last_initials"]
        for _ in range(1000):
            name: str = self.rng.choice(names)
            if name in self.names or self.chance(0.4):
                name = f"{name} {self.rng.choice(initials)}."
            if name not in self.names:
                self.names.add(name)
                return name
        raise RuntimeError("Out of names")

    def new_system(self) -> dict[str, Any]:
        devices = self.data["devices"]
        systems = devices["systems"]
        system = self.rng.choices(systems, [s["weight"] for s in systems])[0]
        width, height = self.rng.choice(system["screen"])
        return {
            "client": WEBSITE,
            "device_type": system["device_type"],
            "os": system["os"],
            "os_version": self.rng.choice(system["os_version"]),
            "browser": system["browser"],
            "browser_version": self.rng.choice(system["browser_version"]),
            "language": _pick(self.rng, devices["languages"]),
            "screen_width": width,
            "screen_height": height,
        }

    def local_time(self, day: date, user_offset: float, hour: int) -> datetime:
        """A time on the UTC day near the user's local hour."""
        minutes = (hour - user_offset) * 60 + self.rng.uniform(-50, 50)
        minutes %= 24 * 60
        return datetime.combine(day, time(), UTC) + timedelta(minutes=minutes)

    # The simulation, day by day.

    def days(self) -> Iterator[date]:
        day = self.start
        while day <= self.now.date():
            yield day
            day += ONE_DAY

    def signups(self, day: date) -> list[str]:
        """The personas of the day's new users."""
        signups = self.data["signups"]
        total = max((self.now.date() - self.start).days, 1)
        share = (day - self.start).days / total
        mean = signups["start_per_day"] + share * (
            signups["end_per_day"] - signups["start_per_day"]
        )
        if day.weekday() >= 5:
            mean *= signups["weekend_factor"]
        personas = {
            k: v["share"]
            for k, v in self.data["personas"].items()
            if k != "description"
        }
        found = [_pick(self.rng, personas) for _ in range(_poisson(self.rng, mean))]
        for spike in signups["spikes"]:
            if date.fromisoformat(spike["date"]) == day:
                found += [
                    _pick(self.rng, spike["personas"]) for _ in range(spike["users"])
                ]
        return found

    def plan_day(self, day: date) -> list[tuple[datetime, User | None, bool]]:
        """The day's visits: when, by whom (None for an anonymous visitor),
        and whether it is the user's signup visit."""
        visits: list[tuple[datetime, User | None, bool]] = []
        rates = self.data["visit"]
        for persona in self.signups(day):
            user = self.new_user(day, persona)
            visits.append((user.created_at, user, True))
            if self.chance(self.data["personas"][persona]["same_day_return"]):
                later = user.created_at + timedelta(hours=self.rng.uniform(1.5, 9))
                visits.append((later, user, False))
        for user in self.users:
            if user.deleted or user.created_at.date() >= day:
                continue
            persona = self.data["personas"][user.persona]
            age = (day - user.created_at.date()).days
            rate = persona["return_rate"] * 0.5 ** (age / persona["half_life_days"])
            if day.weekday() >= 5:
                rate *= 1.15
            if not self.chance(rate):
                continue
            at = self.local_time(day, user.offset_hours, user.hour)
            visits.append((at, user, False))
            if self.chance(rates["second_visit_in_day"]):
                visits.append(
                    (at + timedelta(hours=self.rng.uniform(2, 8)), user, False)
                )
        for _ in range(_poisson(self.rng, rates["anonymous_contact_per_day"])):
            visits.append(
                (self.local_time(day, 0, self.rng.randint(8, 22)), None, False)
            )
        cutoff = self.now - LAST_VISIT_BEFORE_NOW
        return sorted(
            (v for v in visits if v[0] < cutoff and v[0].date() == day),
            key=lambda v: v[0],
        )

    def new_user(self, day: date, persona: str) -> User:
        devices = self.data["devices"]
        users = self.data["users"]
        offset = float(_pick(self.rng, devices["timezone_offsets"]))
        hour = int(_pick(self.rng, devices["hours"]))
        systems = [self.new_system()]
        if self.chance(devices["second_device"]):
            systems.append(self.new_system())
        user = User(
            id=self.next_id("users"),
            name=self.new_name(),
            persona=persona,
            created_at=self.local_time(day, offset, hour),
            theme=users["default_theme"],
            voice=users["default_voice"],
            systems=systems,
            offset_hours=offset,
            hour=hour,
            will_delete=self.chance(self.data["personas"][persona]["delete_account"]),
        )
        self.users.append(user)
        return user

    def provider_checks(self, day: date) -> None:
        checks = self.data["agents"]["provider_check"]
        for _ in range(_poisson(self.rng, checks["per_week"] / 7)):
            at = self.local_time(day, 0, self.rng.randint(9, 18))
            if at < self.now:
                question = self.rng.choice(checks["questions"])
                AgentCalls(self, at).call(
                    "provider_check",
                    {"question": question},
                    None,
                    "openai_low",
                    "script",
                )

    def run_day(self, day: date) -> None:
        self.provider_checks(day)
        for at, user, first in self.plan_day(day):
            if user is None:
                Visit(self, None, at).anonymous_contact()
            elif not user.deleted:
                Visit(self, user, at).run(first)


class AgentCalls:
    """The agent call log of one task: the control call, and the variant
    calls of an enabled experiment, made after it."""

    def __init__(self, sim: Simulation, at: datetime) -> None:
        self.sim = sim
        self.at = at
        self.agents = sim.data["agents"]

    def _experiment(self, agent: str) -> dict[str, Any] | None:
        day = self.at.date()
        experiment: dict[str, Any]
        for experiment in self.agents["experiments"]:
            starts = date.fromisoformat(experiment["from"])
            ends = experiment["to"] and date.fromisoformat(experiment["to"])
            if (
                experiment["agent"] == agent
                and starts <= day
                and (not ends or day <= ends)
            ):
                return experiment
        return None

    def _incident(self) -> dict[str, Any] | None:
        day = self.at.date()
        incident: dict[str, Any]
        for incident in self.agents["incidents"]:
            if (
                date.fromisoformat(incident["from"])
                <= day
                <= date.fromisoformat(incident["to"])
            ):
                return incident
        return None

    def call(
        self,
        agent: str,
        input: dict[str, Any],
        user: User | None,
        route_name: str,
        source: str,
        output: dict[str, Any] | None = None,
    ) -> tuple[int, str, int]:
        """Log the call and its experiment's variant calls. The control's id,
        status and latency in ms."""
        experiment = self._experiment(agent)
        control = self._one(
            agent, input, user, route_name, {}, source, output, experiment, None, None
        )
        if experiment is not None:
            end = self.at + timedelta(milliseconds=control[2])
            for variant in experiment["variants"]:
                variant_at = AgentCalls(self.sim, end)
                _, _, latency = variant_at._one(
                    agent,
                    input,
                    user,
                    variant["route"] or route_name,
                    variant["settings"],
                    source,
                    output,
                    experiment,
                    variant["id"],
                    control[0],
                )
                end += timedelta(milliseconds=latency)
        return control

    def _one(
        self,
        agent: str,
        input: dict[str, Any],
        user: User | None,
        route_name: str,
        overrides: dict[str, Any],
        source: str,
        output: dict[str, Any] | None,
        experiment: dict[str, Any] | None,
        variant: str | None,
        control_id: int | None,
    ) -> tuple[int, str, int]:
        sim, agents, rng = self.sim, self.agents, self.sim.rng
        route = {**agents["routes"][route_name], **overrides}
        model = route["model"]
        low_reasoning = route.get("reasoning_effort") == "low"
        incident = self._incident()
        failed_rate = (
            incident["provider_failed"] if incident else agents["provider_failed"]
        )
        invalid_rate = (
            agents["low_reasoning_invalid_output"]
            if low_reasoning
            else agents["invalid_output"]
        )
        median = agents["latency"][agent][model]
        if low_reasoning:
            median *= agents["low_reasoning_latency_factor"]
        if incident:
            median *= incident["latency_factor"]
        latency = median * math.exp(rng.gauss(0, agents["latency_sigma"]))
        roll = rng.random()
        status = SUCCEEDED
        error = None
        if roll < failed_rate:
            status = "provider_failed"
            error = rng.choice(agents["provider_errors"])
            if "timed out" in error:
                latency = 3 * 120 + 3 + rng.uniform(0, 2)
        elif roll < failed_rate + invalid_rate:
            status = "invalid_output"
            error = rng.choice(agents["invalid_output_errors"])
        system = agents["system_prompt"][agent]
        if agent == "provider_check":
            user_message = input["question"]
            answer = json.dumps({"answer": "Here is a short answer to the question."})
            steps = 1
        else:
            user_message = self._user_message(agent, input)
            answer = json.dumps(output)
            steps = len(output["steps"]) if output else 1
        context = len(input.get("context_artifacts", []))
        tokens_input = (
            agents["system_prompt_tokens"]
            + context * agents["tokens_per_context_artifact"]
            + len(user_message) // 4
        )
        reasoning = (
            agents["low_reasoning_tokens"]
            if low_reasoning
            else agents["reasoning_tokens"][model]
        )
        tokens_output = steps * agents["output_tokens_per_step"][model] + rng.randint(
            *reasoning
        )
        if status == "provider_failed":
            text, tokens_input_value, tokens_output_value = None, None, None
        else:
            text = answer if status == SUCCEEDED else answer[: len(answer) // 2]
            tokens_input_value, tokens_output_value = tokens_input, tokens_output
        latency_ms = int(latency * 1000)
        id = sim.next_id("agent_calls")
        at = self.at + timedelta(milliseconds=latency_ms)
        sim.feed.upsert(
            at,
            "agent_calls",
            id,
            {
                "created_at": _iso(at),
                "agent": agent,
                "experiment": experiment["id"] if experiment else None,
                "variant": (variant or "control") if experiment else None,
                "control_call_id": control_id,
                "prompt_variant": None,
                "route": route_name,
                "provider": route["provider"],
                "model": model,
                "status": status,
                "latency_ms": latency_ms,
                "tokens_input": tokens_input_value,
                "tokens_output": tokens_output_value,
                "input": input,
                "model_input": {
                    "system": system,
                    "user": user_message,
                    "settings": {
                        k: v for k, v in route.items() if k not in ("provider", "model")
                    },
                },
                "output": text,
                "error": error,
                "source": source,
                "user_id": user.id if user else None,
            },
        )
        return id, status, latency_ms

    def _user_message(self, agent: str, input: dict[str, Any]) -> str:
        context = ""
        if input["context_artifacts"]:
            titles = [a["title"] for a in input["context_artifacts"]]
            context = "\n\nThe user's other artifacts:\n" + json.dumps(titles)
        if agent == "remake_artifact":
            return (
                "The current artifact:\n"
                + json.dumps(input["artifact"])
                + "\n\nWhat the user wants changed:\n"
                + str(input["prompt"])
                + context
            )
        return "What the user asks for:\n" + str(input["prompt"]) + context


def _draft(document: dict[str, Any]) -> dict[str, Any]:
    """The document as an agent writes it."""
    kind = document["step_kind"]
    return {
        "title": document["title"],
        "description": document["description"],
        "step_kind": kind,
        "steps": [
            {
                "text": s["text"],
                "seconds": s.get("seconds"),
                "reps": s.get("reps"),
                "answer": s.get("answer"),
            }
            for s in document["steps"]
        ],
        "playlist": document["playlist"],
        "remake_placeholders": document["remake_placeholders"],
    }


class Visit:
    """One visit of the website: a telemetry session."""

    def __init__(self, sim: Simulation, user: User | None, at: datetime) -> None:
        self.sim = sim
        self.rng = sim.rng
        self.user = user
        self.at = at
        self.session_id = f"s_{uuid.UUID(int=self.rng.getrandbits(128)).hex[:12]}"
        if user is not None:
            self.system = self.rng.choice(user.systems)
            self.offset = user.offset_hours
        else:
            self.system = sim.new_system()
            self.offset = float(
                _pick(self.rng, sim.data["devices"]["timezone_offsets"])
            )
        self.screen: dict[str, Any] = {"screen": "login"}
        self.version = _on(
            at.date(), sim.data["client_versions"]["releases"], "version"
        )
        self.visit = sim.data["visit"]

    # Telemetry.

    def wait(self, low: float, high: float) -> None:
        self.at += timedelta(seconds=self.rng.uniform(low, high))

    def _event(
        self,
        name: str,
        emitter: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
        data: dict[str, Any] | None,
        user: bool = True,
    ) -> None:
        self.at += timedelta(milliseconds=self.rng.randint(80, 900))
        local = self.at.astimezone(timezone(timedelta(hours=self.offset)))
        user_id = str(self.user.id) if self.user is not None and user else None
        self.sim.feed.event(
            self.at,
            {
                "event_id": str(uuid.UUID(int=self.rng.getrandbits(128), version=4)),
                "event": name,
                "emitter": emitter,
                "time_server": _utc_text(self.at),
                "time_user": local.isoformat(timespec="milliseconds"),
                "user_id": user_id,
                "session_id": self.session_id,
                "client_system": self.system,
                "client_version": self.version,
                "api_version": self.sim.data["client_versions"]["api_version"],
                "state_before": before,
                "state_after": after,
                "event_data": data,
            },
        )

    def client(
        self,
        name: str,
        data: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        before: bool = True,
        user: bool = True,
    ) -> None:
        self._event(name, WEBSITE, self.screen if before else None, after, data, user)
        if after is not None:
            self.screen = after

    def server(self, name: str, data: dict[str, Any], user: bool = True) -> None:
        self._event(name, SERVER, None, None, data, user)

    def go(self, screen: dict[str, Any]) -> None:
        self.client("screen_viewed", after=screen)

    # Screens.

    def list_screen(self) -> dict[str, Any]:
        assert self.user is not None
        return {"screen": "artifact_list", "artifact_count": len(self.user.artifacts)}

    def artifact_screen(self, artifact: Artifact) -> dict[str, Any]:
        document = artifact.document
        return {
            "screen": "artifact",
            "artifact_id": str(artifact.id),
            "step_count": len(document["steps"]),
            "ai_can_read": document["ai_can_read"],
            **document["playlist"],
        }

    # Writes.

    def save_user(self) -> None:
        user = self.user
        assert user is not None
        self.sim.feed.upsert(
            self.at,
            "users",
            user.id,
            {
                "created_at": _iso(user.created_at),
                "name": user.name,
                "theme": user.theme,
                "voice_id": user.voice,
            },
        )

    def save_artifact(self, artifact: Artifact) -> None:
        assert self.user is not None
        artifact.updated_at = self.at
        self.sim.feed.upsert(
            self.at,
            "artifacts",
            artifact.id,
            {
                "user_id": self.user.id,
                "created_at": _iso(artifact.created_at),
                "updated_at": _iso(artifact.updated_at),
                "document": artifact.document,
            },
        )

    # The visit.

    def run(self, first: bool) -> None:
        user = self.user
        assert user is not None
        user.visits += 1
        if first:
            self.signup()
        else:
            self.open()
        if self.chance("client_error"):
            error = self.rng.choice(self.sim.data["client_errors"])
            self.client(
                "client_error",
                {"error_code": error["code"], "error_message": error["message"]},
            )
        plays = self.rng.choice(self.sim.data["personas"][user.persona]["plays"])
        if not first:
            self.return_actions()
        for _ in range(plays):
            if not user.artifacts:
                break
            self.play(self.rng.choice(user.artifacts[-4:]))
        if not first and self.chance("feature_request"):
            self.feature_request()
        if not first and self.chance("contact_message"):
            self.contact_message()
        if user.will_delete and not first and self.rng.random() < 0.35:
            self.wait(5, 60)
            user.deleted = True
            self.sim.feed.delete(self.at, "users", user.id)
            return
        if self.chance("log_out"):
            self.server("user_logged_out", {})
            self.go({"screen": "login"})
            user.logged_in = False
        user.last_screen = self.screen

    def chance(self, name: str) -> bool:
        return self.sim.chance(self.visit[name])

    def signup(self) -> None:
        self.client(
            "app_opened",
            {"restored": False},
            after={"screen": "login"},
            before=False,
            user=False,
        )
        self.wait(5, 40)
        self.save_user()
        self.server("user_registered", {})
        self.go(self.list_screen())
        self.wait(3, 30)
        self.create(example=self.chance("example_prompt"))
        if self.chance("first_visit_settings"):
            self.settings()

    def open(self) -> None:
        user = self.user
        assert user is not None
        if user.logged_in and self.chance("logged_out_before"):
            user.logged_in = False
        restored = (
            user.logged_in and user.last_screen is not None and self.chance("restored")
        )
        if restored:
            assert user.last_screen is not None
            screen = user.last_screen
            if screen.get("screen") in ("player", "artifact_edit", "create"):
                screen = self.list_screen()
        else:
            screen = self.list_screen() if user.logged_in else {"screen": "login"}
        self.client(
            "app_opened",
            {"restored": restored},
            after=screen,
            before=False,
            user=user.logged_in,
        )
        if not user.logged_in:
            self.wait(3, 20)
            self.server("user_logged_in", {})
            user.logged_in = True
            self.go(self.list_screen())
        elif screen.get("screen") != "artifact_list":
            self.go(self.list_screen())

    def return_actions(self) -> None:
        user = self.user
        assert user is not None
        if self.chance("create") or not user.artifacts:
            self.create(example=not user.artifacts and self.chance("example_prompt"))
        if user.artifacts and self.chance("remake"):
            self.remake(self.rng.choice(user.artifacts))
        if user.artifacts and self.chance("manual_edit"):
            self.manual_edit(self.rng.choice(user.artifacts))
        if self.chance("settings"):
            self.settings()
        if self.chance("session_log"):
            self.session_log()
        if user.artifacts and self.chance("toggle_ai_access"):
            artifact = self.rng.choice(user.artifacts)
            self.go(self.artifact_screen(artifact))
            artifact.document = {
                **artifact.document,
                "ai_can_read": not artifact.document["ai_can_read"],
            }
            self.save_artifact(artifact)
            self.server(
                "artifact_ai_access_changed",
                {
                    "artifact_id": str(artifact.id),
                    "ai_can_read": artifact.document["ai_can_read"],
                },
            )
            self.go(self.list_screen())
        if len(user.artifacts) > 1 and self.chance("delete_artifact"):
            artifact = self.rng.choice(user.artifacts)
            self.go(self.artifact_screen(artifact))
            self.wait(2, 10)
            user.artifacts.remove(artifact)
            self.sim.feed.delete(self.at, "artifacts", artifact.id)
            self.server("artifact_deleted", {"artifact_id": str(artifact.id)})
            self.go(self.list_screen())

    def _template(self) -> dict[str, Any]:
        templates = self.sim.data["artifacts"]
        template: dict[str, Any] = self.rng.choices(
            templates, [t["weight"] for t in templates]
        )[0]
        return template

    def _context(self, but: Artifact | None = None) -> list[dict[str, Any]]:
        assert self.user is not None
        found = [
            a
            for a in reversed(self.user.artifacts)
            if a.document["ai_can_read"] and a is not but
        ]
        return [_draft(a.document) for a in found]

    def create(self, example: bool) -> None:
        user = self.user
        assert user is not None
        examples = [t for t in self.sim.data["artifacts"] if t["example_prompt"]]
        template = self.rng.choice(examples) if example else self._template()
        if example:
            self.client(
                "example_prompt_picked",
                {"example_prompt_id": template["example_prompt"]},
                after={"screen": "create"},
            )
            prompt = template["prompts"][0]
        else:
            self.go({"screen": "create"})
            prompt = self.rng.choice(template["prompts"])
        self.wait(8, 70)
        for attempt in range(2):
            if (
                self._create_task(prompt, template)
                or attempt
                or not self.chance("retry_failed_task")
            ):
                return
            self.wait(3, 15)

    def _create_task(self, prompt: str, template: dict[str, Any]) -> bool:
        user = self.user
        assert user is not None
        task = f"task_{uuid.UUID(int=self.rng.getrandbits(128)).hex[:10]}"
        context = self._context()
        self.server(
            "create_requested",
            {"task_id": task, "prompt": prompt, "context_artifact_count": len(context)},
        )
        document = {"schema_version": 1, **template["document"], "ai_can_read": True}
        route = _on(self.at.date(), self.sim.data["agents"]["route_periods"], "route")
        call, status, latency = AgentCalls(self.sim, self.at).call(
            "create_artifact",
            {
                "prompt": prompt,
                "context_artifacts": context,
                "rules": self.sim.data["agents"]["rules"],
            },
            user,
            route,
            "service",
            _draft(document),
        )
        self.at += timedelta(milliseconds=latency + self.rng.randint(50, 400))
        result: dict[str, Any] = {
            "task_id": task,
            "duration_ms": latency + self.rng.randint(80, 600),
            "agent_call_id": str(call),
        }
        if status != SUCCEEDED:
            self.server(
                "create_finished",
                {
                    **result,
                    "task_status": "failed",
                    "error_code": f"agent_{status}",
                    "error_message": "The agent did not write an artifact. Try again.",
                },
            )
            self.client(
                "client_error",
                {
                    "error_code": "create_failed",
                    "error_message": "Could not create the artifact. Try again.",
                },
            )
            return False
        artifact = Artifact(
            self.sim.next_id("artifacts"), self.at, document, self.at, last_task=task
        )
        user.artifacts.append(artifact)
        self.save_artifact(artifact)
        self.server(
            "artifact_created",
            {
                "artifact_id": str(artifact.id),
                "origin": "ai",
                "step_count": len(document["steps"]),
                "task_id": task,
            },
        )
        repairs = self.rng.choice([0, 0, 0, 0, 0, 0, 1, 2])
        self.server(
            "create_finished",
            {
                **result,
                "task_status": SUCCEEDED,
                "artifact_id": str(artifact.id),
                "repair_count": repairs,
            },
        )
        self.go(self.artifact_screen(artifact))
        return True

    def _remade(self, document: dict[str, Any], prompt: str) -> dict[str, Any]:
        steps = [dict(s) for s in document["steps"]]
        playlist = dict(document["playlist"])
        title = document["title"]
        lowered = prompt.lower()
        if "longer" in lowered:
            for step in steps:
                if "seconds" in step:
                    step["seconds"] += 30
        elif "shorter" in lowered and len(steps) > 3:
            steps = steps[: max(3, len(steps) * 2 // 3)]
        elif "five more" in lowered or "warm up" in lowered or "cool down" in lowered:
            steps = steps + [dict(s) for s in steps[: 5 if "five" in lowered else 1]]
        elif "repeat" in lowered:
            playlist["repeat"] = True
        elif "shuffle" in lowered:
            playlist.update(shuffle=True, random=False)
        elif "german" in lowered:
            title = f"{title} (Deutsch)"
        elif "harder" in lowered:
            title = f"{title}, harder"
        else:
            title = f"{title}, easy"
        return {**document, "title": title, "steps": steps, "playlist": playlist}

    def remake(self, artifact: Artifact) -> None:
        user = self.user
        assert user is not None
        self.go(self.artifact_screen(artifact))
        self.wait(5, 40)
        data = self.sim.data
        prompt = self.rng.choice(
            data["remake_prompts"] + artifact.document["remake_placeholders"]
        )
        task = f"task_{uuid.UUID(int=self.rng.getrandbits(128)).hex[:10]}"
        context = self._context(but=artifact)
        self.server(
            "remake_requested",
            {
                "task_id": task,
                "artifact_id": str(artifact.id),
                "prompt": prompt,
                "context_artifact_count": len(context),
            },
        )
        new_artifact = self.sim.chance(data["new_artifact_remakes"])
        if new_artifact:
            template = self._template()
            remade = {"schema_version": 1, **template["document"], "ai_can_read": True}
        else:
            remade = self._remade(artifact.document, prompt)
        route = _on(self.at.date(), data["agents"]["route_periods"], "route")
        call, status, latency = AgentCalls(self.sim, self.at).call(
            "remake_artifact",
            {
                "prompt": prompt,
                "artifact": _draft(artifact.document),
                "context_artifacts": context,
                "rules": data["agents"]["rules"],
            },
            user,
            route,
            "service",
            {**_draft(remade), "new_artifact": new_artifact},
        )
        self.at += timedelta(milliseconds=latency + self.rng.randint(50, 400))
        result: dict[str, Any] = {
            "task_id": task,
            "artifact_id": str(artifact.id),
            "duration_ms": latency + self.rng.randint(80, 600),
            "agent_call_id": str(call),
        }
        if status != SUCCEEDED:
            self.server(
                "remake_finished",
                {
                    **result,
                    "task_status": "failed",
                    "error_code": f"agent_{status}",
                    "error_message": (
                        "The agent did not remake the artifact. Try again."
                    ),
                },
            )
            return
        if new_artifact:
            created = Artifact(
                self.sim.next_id("artifacts"), self.at, remade, self.at, last_task=task
            )
            user.artifacts.append(created)
            self.save_artifact(created)
            self.server(
                "artifact_created",
                {
                    "artifact_id": str(created.id),
                    "origin": "ai",
                    "step_count": len(remade["steps"]),
                    "task_id": task,
                },
            )
            self.server(
                "remake_finished",
                {
                    **result,
                    "task_status": SUCCEEDED,
                    "repair_count": 0,
                    "new_artifact_id": str(created.id),
                },
            )
            self.go(self.artifact_screen(created))
            return
        before = len(artifact.document["steps"])
        artifact.previous = artifact.document
        artifact.document = remade
        artifact.last_task = task
        self.save_artifact(artifact)
        self.server(
            "artifact_updated",
            {
                "artifact_id": str(artifact.id),
                "origin": "ai",
                "step_count_before": before,
                "step_count_after": len(remade["steps"]),
                "task_id": task,
            },
        )
        self.server(
            "remake_finished", {**result, "task_status": SUCCEEDED, "repair_count": 0}
        )
        self.go(self.artifact_screen(artifact))
        if self.chance("undo_remake"):
            self.wait(5, 40)
            self.server(
                "change_undone",
                {
                    "artifact_id": str(artifact.id),
                    "undone_origin": "ai",
                    "task_id": task,
                },
            )
            assert artifact.previous is not None
            artifact.document, artifact.previous = artifact.previous, None
            self.save_artifact(artifact)
            self.server(
                "artifact_updated",
                {
                    "artifact_id": str(artifact.id),
                    "origin": "undo",
                    "step_count_before": len(remade["steps"]),
                    "step_count_after": before,
                },
            )

    def manual_edit(self, artifact: Artifact) -> None:
        self.go(self.artifact_screen(artifact))
        self.go({"screen": "artifact_edit", "artifact_id": str(artifact.id)})
        self.wait(20, 180)
        template = self.rng.choice(self.sim.data["manual_edit_titles"])
        before = len(artifact.document["steps"])
        steps = artifact.document["steps"]
        if len(steps) > 3 and self.rng.random() < 0.5:
            steps = steps[:-1]
        artifact.previous = artifact.document
        artifact.document = {
            **artifact.document,
            "title": template.format(title=artifact.document["title"]),
            "steps": steps,
        }
        self.save_artifact(artifact)
        self.server(
            "artifact_updated",
            {
                "artifact_id": str(artifact.id),
                "origin": "manual",
                "step_count_before": before,
                "step_count_after": len(steps),
            },
        )
        self.go(self.artifact_screen(artifact))

    def settings(self) -> None:
        user = self.user
        assert user is not None
        users = self.sim.data["users"]
        self.go({"screen": "settings", "theme": user.theme, "voice_id": user.voice})
        for _ in range(self.rng.choice(self.visit["voice_previews"])):
            self.wait(2, 8)
            self.client(
                "voice_previewed", {"voice_id": _pick(self.rng, users["voice_weights"])}
            )
        self.wait(2, 15)
        theme = _pick(self.rng, users["theme_weights"])
        voice = _pick(self.rng, users["voice_weights"])
        if (theme, voice) != (user.theme, user.voice):
            data = {
                "theme_before": user.theme,
                "theme_after": theme,
                "voice_id_before": user.voice,
                "voice_id_after": voice,
            }
            user.theme, user.voice = theme, voice
            self.save_user()
            self.server("settings_changed", data)
        self.go(self.list_screen())

    def session_log(self) -> None:
        user = self.user
        assert user is not None
        self.go({"screen": "session_log", "session_count": len(user.logs)})
        self.wait(4, 30)
        if user.logs and self.chance("delete_session_log"):
            log = self.rng.choice(user.logs)
            user.logs.remove(log)
            self.sim.feed.delete(self.at, "session_logs", log)
            self.server("session_log_deleted", {"session_log_id": str(log)})
        self.go(self.list_screen())

    def feature_request(self) -> None:
        user = self.user
        assert user is not None
        self.go({"screen": "feature_request"})
        self.wait(30, 150)
        message = self.rng.choice(self.sim.data["feature_requests"])
        id = self.sim.next_id("feature_requests")
        self.sim.feed.upsert(
            self.at,
            "feature_requests",
            id,
            {"created_at": _iso(self.at), "user_id": user.id, "message": message},
        )
        self.server(
            "feature_request_submitted",
            {"feature_request_id": str(id), "message": message},
        )
        self.go(self.list_screen())

    def contact_message(self) -> None:
        user = self.user
        assert user is not None
        self.go({"screen": "contact_message"})
        self.wait(30, 150)
        sender = self.rng.choice(self.sim.data["contact_senders"])
        self._contact(user.name, sender["email"] if self.rng.random() < 0.6 else None)
        self.go(self.list_screen())

    def anonymous_contact(self) -> None:
        self.client(
            "app_opened", {"restored": False}, after={"screen": "login"}, before=False
        )
        self.go({"screen": "contact_message"})
        self.wait(30, 200)
        sender = self.rng.choice(self.sim.data["contact_senders"])
        self._contact(sender["name"], sender["email"])

    def _contact(self, name: str | None, email: str | None) -> None:
        message = self.rng.choice(self.sim.data["contact_messages"])
        id = self.sim.next_id("contact_messages")
        user_id = self.user.id if self.user is not None else None
        self.sim.feed.upsert(
            self.at,
            "contact_messages",
            id,
            {
                "created_at": _iso(self.at),
                "user_id": user_id,
                "name": name,
                "email": email,
                "message": message,
            },
        )
        self.server(
            "contact_message_submitted",
            {"contact_message_id": str(id), "message": message},
        )

    def play(self, artifact: Artifact) -> None:
        user = self.user
        assert user is not None
        player = self.sim.data["player"]
        rng = self.rng
        document = artifact.document
        steps = document["steps"]
        self.go(self.artifact_screen(artifact))
        self.wait(2, 20)
        state: dict[str, Any] = {
            "screen": "player",
            "artifact_id": str(artifact.id),
            "step_count": len(steps),
            "step_index": 0,
            "player_state": "playing",
            **document["playlist"],
        }
        started = self.at
        self.client(
            "player_started",
            {"artifact_id": str(artifact.id), "step_count": len(steps)},
            after=dict(state),
        )
        browser = self.system["browser"]
        voice = player["voice_input"]
        if rng.random() < player["issue"].get(browser, 0.02):
            issues = player["issue_by_browser"].get(
                browser, player["issue_by_browser"]["default"]
            )
            self.client(
                "player_issue",
                {"artifact_id": str(artifact.id), "issue": rng.choice(issues)},
            )
            voice = 0.0
        playlist = document["playlist"]
        count = len(steps)
        if playlist["random"] or playlist["repeat"]:
            count = rng.randint(min(6, len(steps)), max(len(steps), 12))
        count = min(count, player["max_steps_played"])
        completed = rng.random() < player["completed"]
        stop = count if completed else rng.randint(1, max(1, count - 1))

        def command(name: str, after_state: dict[str, Any]) -> None:
            spoken = rng.random() < voice
            data: dict[str, Any] = {
                "artifact_id": str(artifact.id),
                "command": name,
                "input": "voice" if spoken else "button",
            }
            if spoken:
                data["heard_text"] = rng.choice(player["heard"][name])
            self.client("player_command", data, after=dict(after_state))

        done = 0
        for index in range(stop):
            step = (
                steps[rng.randrange(len(steps))]
                if playlist["random"]
                else steps[index % len(steps)]
            )
            state["step_index"] = index
            characters = len(step["text"]) + len(step.get("answer") or "")
            self.server(
                "speech_served",
                {
                    "voice_id": user.voice,
                    "character_count": characters,
                    "cached": artifact.played
                    and rng.random() < player["speech_cached"],
                },
            )
            if rng.random() < player["pause"]:
                self.wait(3, 20)
                command("pause", {**state, "player_state": "paused"})
                self.wait(10, 120)
                command("resume", {**state, "player_state": "playing"})
            if rng.random() < player["unmatched"] and voice:
                self.client(
                    "voice_command_unmatched",
                    {
                        "artifact_id": str(artifact.id),
                        "heard_text": rng.choice(player["unmatched_heard"]),
                    },
                )
            if rng.random() < player["repeat"]:
                command("repeat", state)
            if document["step_kind"] == "timed":
                self.wait(step["seconds"] * 0.98, step["seconds"] * 1.02)
            elif document["step_kind"] == "counted":
                self.wait(step["reps"] * 2, step["reps"] * 3.5)
                command("done", {**state, "step_index": index + 1})
            else:
                self.wait(6, 25)
                command("next", {**state, "step_index": index + 1})
            done += 1
        artifact.played = True
        if not completed:
            command("exit", {**state, "player_state": "paused"})
        duration = int((self.at - started).total_seconds() * 1000)
        self.client(
            "player_finished",
            {
                "artifact_id": str(artifact.id),
                "finish_reason": "completed" if completed else "exited",
                "duration_ms": duration,
                "steps_done": done,
                "step_count": len(steps),
            },
            after=self.artifact_screen(artifact),
        )
        if done:
            id = self.sim.next_id("session_logs")
            user.logs.append(id)
            self.sim.feed.upsert(
                self.at,
                "session_logs",
                id,
                {
                    "user_id": user.id,
                    "created_at": _iso(self.at),
                    "artifact_id": artifact.id,
                    "artifact_title": document["title"],
                    "started_at": _iso(started),
                    "duration_seconds": duration // 1000,
                    "steps": steps[:done],
                },
            )
            self.server(
                "session_logged",
                {
                    "session_log_id": str(id),
                    "artifact_id": str(artifact.id),
                    "duration_seconds": duration // 1000,
                    "steps_done": done,
                },
            )
        self.go(self.list_screen())


def apply_day(db: Session, config: AppConfig, sim: Simulation, end: datetime) -> int:
    """Apply the changes before end, and commit. How many."""
    applied = 0
    for change in sim.feed.take_until(end):
        apply_change(db, config, change, snapshot_through=0)
        applied += 1
    db.commit()
    return applied


def generate(
    config: AppConfig, now: datetime, start: date | None = None
) -> dict[str, int]:
    """Write the test data to the configured DB, which must be new or the
    demo DB. Returns how many changes were applied, by entity."""
    if not config.change_feed.demo_source.enabled:
        raise SystemExit(
            "The demo source is not enabled in configs/system/change_feed.json"
        )
    data = json.loads(DATA_FILE.read_text())
    url = make_url(config.database.resolved_url)
    if url.database:
        for suffix in ("", "-wal", "-shm"):
            Path(url.database + suffix).unlink(missing_ok=True)
    engine = make_engine(config.database.resolved_url)
    upgrade(engine)
    sim = Simulation(data, start or config.historic.start_date, now)
    with make_session_factory(engine)() as db:
        for day in sim.days():
            sim.run_day(day)
            end = min(datetime.combine(day + ONE_DAY, time(), UTC), now)
            apply_day(db, config, sim, end)
            if end <= now and day < now.date():
                freeze(db, config, end)
        db.add(
            FeedState(
                id=1,
                last_sequence=sim.feed.sequence,
                updated_at=now,
                snapshot_through=0,
                rebuilt_at=datetime.combine(sim.start, time(), UTC),
                last_pull_at=now,
            )
        )
        db.commit()
    engine.dispose()
    return dict(sim.ids)


def main() -> None:
    config = load_config()
    counts = generate(config, datetime.now(UTC))
    print(f"Wrote {config.database.url}: {json.dumps(counts)}", file=sys.stderr)


if __name__ == "__main__":
    main()
