"""The config loader: the only code that reads configs/, .env or the environment.

Every JSON file under configs/ has a typed model here and is registered in
CONFIG_FILES. load_config() reads and validates all of them, plus the secrets
described in configs/secrets.json, and fails with ConfigError on any problem.
The app calls it once at startup; code gets the result from the app (see
app.core.deps), never by reading files itself.
"""

import json
import logging
import re
from datetime import date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    SecretStr,
    ValidationError,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGS_DIR = REPO_ROOT / "configs"
ENV_FILE = REPO_ROOT / ".env"

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
DASHBOARD_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class ConfigError(Exception):
    """A config file or secret is missing or invalid."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# configs/versions.json


class VersionStatus(StrEnum):
    DEVELOPMENT = "development"
    RELEASED = "released"


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = SEMVER.fullmatch(text)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


class VersionEntry(_Model):
    version: str
    status: VersionStatus
    released_on: date | None
    changes: list[str] = Field(min_length=1)
    compatibility: str

    @model_validator(mode="after")
    def _check(self) -> Self:
        if parse_version(self.version) is None:
            raise ValueError(f"version {self.version!r} is not MAJOR.MINOR.PATCH")
        in_development = self.status is VersionStatus.DEVELOPMENT
        if in_development and self.released_on is not None:
            raise ValueError(f"{self.version}: in development, so no released_on")
        if not in_development and self.released_on is None:
            raise ValueError(f"{self.version}: {self.status} needs released_on")
        return self

    @property
    def number(self) -> tuple[int, int, int]:
        number = parse_version(self.version)
        assert number is not None  # checked by the validator
        return number


class VersionsConfig(_Model):
    rules: list[str]
    versions: list[VersionEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        numbers = [v.number for v in self.versions]
        if numbers != sorted(numbers) or len(set(numbers)) != len(numbers):
            raise ValueError("versions must be unique and listed oldest first")
        statuses = [v.status for v in self.versions]
        if VersionStatus.DEVELOPMENT in statuses[:-1]:
            raise ValueError("only the last version can be in development")
        return self

    @property
    def current(self) -> VersionEntry:
        return self.versions[-1]


# configs/secrets.json


class SecretDescription(_Model):
    name: str
    description: str
    required: bool
    how_to_get: str


class SecretsConfig(_Model):
    description: str
    secrets: list[SecretDescription]


class Secrets(BaseSettings):
    """Secret values. Fields must match configs/secrets.json one to one."""

    model_config = SettingsConfigDict(
        case_sensitive=True, extra="ignore", frozen=True, env_ignore_empty=True
    )

    ANALYTICS_API_KEY: SecretStr | None = None

    def is_set(self, name: str) -> bool:
        return isinstance(getattr(self, name), SecretStr)

    def require(self, name: str) -> str:
        """The value of a secret, or ConfigError naming it when it is not set."""
        value = getattr(self, name)
        if not isinstance(value, SecretStr):
            raise ConfigError(f"Secret {name} is not set. See configs/secrets.json.")
        return value.get_secret_value()


# configs/system/


class ServerConfig(_Model):
    service_name: str
    title: str
    host: str
    port: int = Field(ge=1, le=65535)
    reload: bool
    log_format: str
    cors_allow_origins: list[str]
    cors_allow_origin_regex: str | None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


class DashboardServerConfig(_Model):
    description: str
    host: str
    port: int = Field(ge=1, le=65535)
    # How often an open dashboard reads GET /feed.
    feed_poll_seconds: float = Field(gt=0)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


class DatabaseConfig(_Model):
    description: str
    url: str

    @property
    def resolved_url(self) -> str:
        """The url with a relative sqlite path made absolute from the repo root."""
        prefix = "sqlite:///"
        if self.url.startswith(prefix) and not self.url.startswith(prefix + "/"):
            return prefix + str(REPO_ROOT / self.url[len(prefix) :])
        return self.url


def _check_log_level(name: str) -> str:
    if not isinstance(logging.getLevelNamesMapping().get(name), int):
        raise ValueError(f"{name!r} is not a log level name, such as WARNING")
    return name


def log_level(name: str) -> int:
    """The number of a log level name the config checked."""
    return logging.getLevelNamesMapping()[name]


class SourceServicePaths(_Model):
    description: str
    changes: str
    acknowledge: str
    snapshot: str
    # Holds {entity}, replaced by the entity's name.
    snapshot_entity: str
    # Holds {media_id}, replaced by the id of a step's image or video.
    media: str
    example_prompts: str
    voices: str

    @model_validator(mode="after")
    def _check(self) -> Self:
        if "{entity}" not in self.snapshot_entity:
            raise ValueError("paths.snapshot_entity must hold {entity}")
        if "{media_id}" not in self.media:
            raise ValueError("paths.media must hold {media_id}")
        return self


class SourceServiceConfig(_Model):
    description: str
    url: str
    api_version: str
    requested_api_version_header: str
    client_version_header: str
    health_path: str
    request_timeout_seconds: float = Field(gt=0)
    paths: SourceServicePaths

    @model_validator(mode="after")
    def _check(self) -> Self:
        if parse_version(self.api_version) is None:
            raise ValueError(
                f"api_version {self.api_version!r} is not MAJOR.MINOR.PATCH"
            )
        if self.url.endswith("/"):
            raise ValueError("url must not end with /")
        return self


class ChangeFeedPage(_Model):
    description: str
    limit: int = Field(ge=1)


class RebuildErrorCodes(_Model):
    description: str
    codes: list[str] = Field(min_length=1)


class PullConfig(_Model):
    description: str
    on_timer: bool
    failed_log_level: str

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_log_level(self.failed_log_level)
        return self


class ChangeFeedConfig(_Model):
    """configs/system/change_feed.json"""

    description: str
    source_service: SourceServiceConfig
    key_header: str
    key_secret: str
    rebuild_error_codes: RebuildErrorCodes
    refresh_interval_seconds: float = Field(gt=0)
    pull: PullConfig
    page: ChangeFeedPage


# configs/entities.json


class ReplayConfig(_Model):
    """configs/system/replay.json"""

    description: str
    page_url: str
    failed_log_level: str

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.page_url.startswith(("http://", "https://")):
            raise ValueError("page_url must start with http:// or https://")
        _check_log_level(self.failed_log_level)
        return self


class UserDeleteAction(StrEnum):
    DELETE = "delete"
    SET_NULL = "set_null"


class UserDeleteRule(_Model):
    entity: str
    field: str
    action: UserDeleteAction


class EntitiesConfig(_Model):
    description: str
    # By the name of an entity here, its name in the service's feed, when the
    # two differ.
    feed_names: dict[str, str]
    # By entity, the payload fields this repo keeps. Any other is skipped.
    stored: dict[str, list[str]]
    # The entity of the service's users.
    users: str
    user_delete: list[UserDeleteRule]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_unique([r.entity for r in self.user_delete], "user_delete entity")
        for entity, fields in self.stored.items():
            _check_unique(fields, f"stored {entity} field")
        if self.users not in self.stored:
            raise ValueError(f"users names no entity of stored: {self.users}")
        if self.users in {r.entity for r in self.user_delete}:
            raise ValueError("user_delete cannot name the users entity")
        unknown = sorted(set(self.feed_names) - set(self.stored))
        if unknown:
            raise ValueError(f"feed_names: no entity {unknown} in stored")
        _check_unique([self.feed_name(e) for e in self.stored], "feed name")
        return self

    def feed_name(self, entity: str) -> str:
        """The service's name in the feed of the entity named so here."""
        return self.feed_names.get(entity, entity)

    def entity_of_feed(self, name: str) -> str:
        """The name here of the entity the service's feed names so."""
        found = [e for e, n in self.feed_names.items() if n == name]
        return found[0] if found else name


# configs/historic.json


class HistoricCount(StrEnum):
    TOTAL = "total"
    IN_PERIOD = "in_period"
    DISTINCT = "distinct"


class HistoricMetric(_Model):
    id: str
    description: str
    entity: str
    time_field: str
    count: HistoricCount
    distinct_field: str | None = None
    group_by: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        distinct = self.count is HistoricCount.DISTINCT
        if distinct != (self.distinct_field is not None):
            raise ValueError(
                f"metric {self.id}: distinct_field goes with count distinct, only"
            )
        return self


class HistoricConfig(_Model):
    description: str
    start_date: date
    missing_group: str
    # By entity, the only fields group_by may use: categorical fields that
    # never identify a person.
    groupable: dict[str, list[str]]
    metrics: list[HistoricMetric]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_unique([m.id for m in self.metrics], "historic metric")
        for m in self.metrics:
            if m.group_by is not None and m.group_by not in self.groupable.get(
                m.entity, []
            ):
                raise ValueError(
                    f"metric {m.id}: group_by {m.group_by} is not in "
                    f"groupable of {m.entity}"
                )
        return self


# configs/metrics.json


class AbsentMetrics(StrEnum):
    """What a table row does with a metric some of its entries lack."""

    # Count it as 0, for metrics not recorded when 0.
    NULLIFY = "nullify"
    # Use the entries that have it.
    ACCEPT_SUBSET = "accept_subset"
    # Leave the metric out of the row.
    ALL_OR_NOTHING = "all_or_nothing"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class Aggregate(StrEnum):
    """What a time series line computes for each bucket."""

    COUNT = "count"
    SUM = "sum"
    MEAN = "mean"
    MIN = "min"
    MAX = "max"
    PERCENTILE = "percentile"
    # The share of the line's entries that match its match conditions.
    SHARE = "share"
    DISTINCT = "distinct"
    RETURNING = "returning"
    RETENTION = "retention"


# The aggregates that are a share of a denominator. A line of one may set
# min_denominator: below it, a bucket is null, not a share of too few to mean
# anything.
RATIO_AGGREGATES = frozenset({Aggregate.SHARE, Aggregate.RETENTION})

# The aggregates that count distinct values of their field. Without a field
# they take their entity's distinct_field.
DISTINCT_AGGREGATES = frozenset(
    {Aggregate.DISTINCT, Aggregate.RETURNING, Aggregate.RETENTION}
)


class SeriesEnd(StrEnum):
    """Where an entity's time series end."""

    # At the bucket of now: a bucket without entries is a true zero.
    NOW = "now"
    # At the bucket of the last entry: later buckets have no data yet, such
    # as Historic Data's days not frozen yet.
    LAST_ENTRY = "last_entry"


class ConversationMessage(_Model):
    # Who said it, such as user or assistant.
    role: str
    # Where it is: a field, then the keys into its value, such as
    # model_input/user for the user key of the model_input field.
    path: str


class Conversation(_Model):
    """Where an entry, such as an agent call, holds what was said: its system
    prompt and its messages in order. The dashboard shows them as a message
    history and a system prompt."""

    # The path of the system prompt, as a message's path.
    system: str | None = None
    messages: list[ConversationMessage] = []


class FieldUnit(StrEnum):
    """The unit of a number field."""

    # Milliseconds: graphs show seconds.
    MILLISECONDS = "ms"


class MetricsEntity(_Model):
    description: str
    # The metadata field that places an entry in time.
    time_field: str
    # The field whose distinct values tables and lines count, such as users.
    distinct_field: str | None
    series_end: SeriesEnd
    # Fields the loader puts in an entry's details, shown only when the entry
    # is opened, never aggregated.
    detail_fields: list[str]
    # The description of each field. A key ending in / describes every field
    # that starts with it, unless the field has its own.
    fields: dict[str, str] = {}
    # The unit of each number field that has one, such as ms for a latency in
    # milliseconds, which graphs show in seconds.
    units: dict[str, FieldUnit] = {}
    # Where its entries hold a conversation, if they do. Each path starts at
    # a detail field: an entry's details come when it is opened.
    conversation: Conversation | None = None

    @model_validator(mode="after")
    def _check_conversation(self) -> Self:
        if self.conversation is None:
            return self
        paths = [m.path for m in self.conversation.messages]
        if self.conversation.system is not None:
            paths.append(self.conversation.system)
        for path in paths:
            if path.split("/")[0] not in self.detail_fields:
                raise ValueError(
                    f"conversation: {path} does not start at a detail field"
                )
        return self

    def describe(self, field: str) -> str | None:
        """The field's description: its own, or that of its longest prefix."""
        if field in self.fields:
            return self.fields[field]
        prefixes = [k for k in self.fields if k.endswith("/") and field.startswith(k)]
        return self.fields[max(prefixes, key=len)] if prefixes else None


class LogsPage(_Model):
    description: str
    default: int = Field(ge=1)
    max: int = Field(ge=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.default > self.max:
            raise ValueError("logs_page: default is more than max")
        return self


class Granularity(StrEnum):
    """The size of a time series bucket, as graphs name it."""

    DAY = "day"
    WEEK = "week"

    @property
    def seconds(self) -> float:
        return timedelta(**{f"{self.value}s": 1}).total_seconds()


class TimeSeriesConfig(_Model):
    description: str
    # Buckets start at the origin plus a whole number of buckets, so a week
    # starts on the origin's weekday.
    bucket_origin: datetime
    max_buckets: int = Field(ge=1)
    max_slices: int = Field(ge=1)
    other_slice: str
    missing_slice: str

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.bucket_origin.tzinfo is None:
            raise ValueError("bucket_origin needs a UTC offset")
        return self


class TelemetryEntries(_Model):
    description: str
    # By a JSON field of the event, the prefix of the entry fields it becomes.
    flatten: dict[str, str]


class AgentCallEntries(_Model):
    description: str
    # The status of a call that succeeded. Any other counts as failed.
    succeeded_status: str


class ResultCache(_Model):
    description: str
    # The most the kept answers may take together, measured as JSON.
    max_megabytes: float = Field(ge=0)


class MetricsConfig(_Model):
    """configs/metrics.json"""

    description: str
    round_precision: int = Field(ge=0)
    # The prefix of the fields that describe an entry's user, such as
    # user/name.
    user_prefix: str
    cache: ResultCache
    # The fields every summary of entries has, such as size/count, and their
    # descriptions.
    summary_fields: dict[str, str]
    logs_page: LogsPage
    time_series: TimeSeriesConfig
    entities: dict[str, MetricsEntity]
    telemetry_events: TelemetryEntries
    agent_calls: AgentCallEntries


# configs/dashboards/: menu.json, and one file per dashboard


class ViewType(StrEnum):
    TIMESERIES = "timeseries"
    TABLE = "table"
    LOGS = "logs"


def _check_id(id: str) -> None:
    if DASHBOARD_ID.fullmatch(id) is None:
        raise ValueError(f"id {id!r} must be lowercase-with-dashes")


def _check_unique(ids: list[str], what: str) -> None:
    if len(set(ids)) != len(ids):
        raise ValueError(f"{what} ids must be unique")


class _ViewBase(_Model):
    id: str
    title: str
    description: str
    # The metrics entity the view reads, a key of entities in metrics.json.
    entity: str
    # Filters always applied, as conditions. A viewer adds their own.
    filters: list[str] = []

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_id(self.id)
        return self


class TableView(_ViewBase):
    type: Literal[ViewType.TABLE]
    # One row per value of these, as conditions. Empty: one row of all.
    slices: list[str]
    # The fields shown, in order. Empty: every field.
    columns: list[str]
    sort_by: str | None
    sort_order: SortOrder
    absent_metrics: AbsentMetrics


class LogsTimeline(_Model):
    """How a logs view shows each group as a timeline, such as one visit:
    its entries oldest first, each at its time since the group's first."""

    # Fields of the group's summary shown in its header, such as its user
    # and client system.
    header: list[str]
    # Fields whose values, in time order, make the group's path, such as the
    # screens of a visit. A value repeated in a row is shown once.
    path: list[str]
    # Each entry shows its fields that start with one of these, next to its
    # columns, such as data/ for an event's own fields.
    inline_prefixes: list[str]
    # The group whose value is a telemetry session's id, which a play button
    # replays. A group without it has no button.
    replay_session_field: str | None = None


class LogsView(_ViewBase):
    type: Literal[ViewType.LOGS]
    # Group the entries by these, as conditions. Empty: one by one.
    groups: list[str]
    # The fields shown for each entry, in order.
    columns: list[str]
    # Show each group as a timeline. Needs groups.
    timeline: LogsTimeline | None = None

    @model_validator(mode="after")
    def _check_timeline(self) -> Self:
        if self.timeline is not None and not self.groups:
            raise ValueError(f"view {self.id}: a timeline needs groups")
        return self


# A parameter's name, and the parameter in a condition: {name}.
PARAMETER_NAME = r"[a-z][a-z0-9_]*"
PARAMETER = re.compile(r"\{(" + PARAMETER_NAME + r")\}")


def parameters_in(text: str) -> set[str]:
    """The names of the parameters a condition uses."""
    return set(PARAMETER.findall(text))


def split_outside_parentheses(text: str, separator: str) -> list[str]:
    """Split on separator outside parentheses."""
    parts: list[str] = []
    current = ""
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Unbalanced ) in {text!r}")
        if char == separator and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    if depth != 0:
        raise ValueError(f"Unbalanced ( in {text!r}")
    parts.append(current)
    return parts


class LineParameter(_Model):
    """A value of a metric a viewer may change on the dashboard, such as a
    threshold of latency_ms. The line's conditions on that metric use it as
    {id}."""

    id: str = Field(pattern=f"^{PARAMETER_NAME}$")
    # The field the conditions that use the parameter are on.
    metric: str
    # The value until a viewer changes it.
    value: FiniteFloat


class SeriesLine(_Model):
    label: str
    aggregate: Aggregate
    # The field aggregated. count takes none; distinct, returning and
    # retention take the entity's distinct_field when none is given.
    field: str | None = None
    filters: list[str] = []
    # One line per value of this field.
    slice_field: str | None = None
    # Ratio aggregates only (share, retention): the least denominator a
    # bucket needs to show a value, else it is null: the entries in the
    # bucket for share, the distinct values in the bucket before for
    # retention. None: 1.
    min_denominator: int | None = Field(default=None, ge=1)
    # percentile only: which one, from 0 to 100, such as 50 for the median.
    percentile: float | None = Field(default=None, ge=0, le=100)
    # share only: the conditions an entry matches to count, of the line's
    # entries.
    match: list[str] = []
    # Values of metrics a viewer may change, used in the line's conditions.
    parameters: list[LineParameter] = []

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.aggregate is Aggregate.COUNT and self.field is not None:
            raise ValueError(f"line {self.label}: count takes no field")
        self._check_parameters()
        share = self.aggregate is Aggregate.SHARE
        if share != bool(self.match):
            raise ValueError(f"line {self.label}: match goes with aggregate share")
        if share and self.field is not None:
            raise ValueError(f"line {self.label}: share takes no field")
        percentile = self.aggregate is Aggregate.PERCENTILE
        if percentile != (self.percentile is not None):
            raise ValueError(
                f"line {self.label}: percentile goes with aggregate percentile"
            )
        needs = {
            Aggregate.SUM,
            Aggregate.MEAN,
            Aggregate.MIN,
            Aggregate.MAX,
            Aggregate.PERCENTILE,
        }
        if self.aggregate in needs and self.field is None:
            raise ValueError(f"line {self.label}: {self.aggregate} needs a field")
        ratio = self.aggregate in RATIO_AGGREGATES
        if self.min_denominator is not None and not ratio:
            raise ValueError(
                f"line {self.label}: min_denominator goes with a ratio aggregate: "
                f"{', '.join(sorted(RATIO_AGGREGATES))}"
            )
        return self

    def _check_parameters(self) -> None:
        where = f"line {self.label}"
        _check_unique([p.id for p in self.parameters], f"{where}: parameter")
        metrics = {p.id: p.metric for p in self.parameters}
        used: set[str] = set()
        # A text may hold several conditions joined by ";", each with its own
        # field before its first ":".
        conditions = [
            part
            for text in self.conditions()
            for part in split_outside_parentheses(text, ";")
        ]
        for condition in conditions:
            field = split_outside_parentheses(condition, ":")[0].strip()
            for name in parameters_in(condition):
                if name not in metrics:
                    raise ValueError(f"{where}: no parameter {name}")
                if metrics[name] != field:
                    raise ValueError(
                        f"{where}: parameter {name} is a value of "
                        f"{metrics[name]}, not of {field}"
                    )
                used.add(name)
        unused = set(metrics) - used
        if unused:
            raise ValueError(f"{where}: parameters {sorted(unused)} unused")

    def defaults(self) -> dict[str, float]:
        """The values of its parameters, until a viewer changes them."""
        return {p.id: p.value for p in self.parameters}

    def conditions(self) -> list[str]:
        return [*self.filters, *self.match]


class SeriesGraph(_Model):
    id: str
    title: str
    description: str
    granularity: Granularity
    lines: list[SeriesLine] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        # A viewer's values of parameters come by graph id, then line label.
        _check_unique([line.label for line in self.lines], f"graph {self.id}: line")
        return self

    def conditions(self) -> list[str]:
        """Every condition of the graph's lines."""
        return [text for line in self.lines for text in line.conditions()]


class TimeseriesView(_ViewBase):
    type: Literal[ViewType.TIMESERIES]
    # How many days back from now the graphs start. None: from the first
    # entry.
    days: int | None = Field(ge=1)
    graphs: list[SeriesGraph] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_graphs(self) -> Self:
        _check_unique([g.id for g in self.graphs], f"view {self.id}: graph")
        used = {name for text in self.filters for name in parameters_in(text)}
        if used:
            raise ValueError(
                f"view {self.id}: parameters {sorted(used)} belong in a graph's lines"
            )
        return self


DashboardView = Annotated[
    TableView | LogsView | TimeseriesView, Field(discriminator="type")
]


class DashboardEntry(_Model):
    id: str
    title: str
    description: str
    views: list[DashboardView] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_id(self.id)
        _check_unique([v.id for v in self.views], f"dashboard {self.id}: view")
        return self

    def view(self, id: str) -> TableView | LogsView | TimeseriesView | None:
        return next((v for v in self.views if v.id == id), None)


class DashboardsMenu(_Model):
    """configs/dashboards/menu.json"""

    description: str
    # The dashboards in menu order, by id. Each is the file <id>.json next
    # to the menu.
    dashboards: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        # An id names a file, so it is checked before any file is read.
        for id in self.dashboards:
            _check_id(id)
        _check_unique(self.dashboards, "dashboard")
        return self


class DashboardsConfig(_Model):
    """The menu and its dashboards, from configs/dashboards/."""

    description: str
    dashboards: list[DashboardEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_unique([d.id for d in self.dashboards], "dashboard")
        return self

    def dashboard(self, id: str) -> DashboardEntry | None:
        return next((d for d in self.dashboards if d.id == id), None)


class AppConfig(_Model):
    versions: VersionsConfig
    secrets_info: SecretsConfig
    server: ServerConfig
    dashboard_server: DashboardServerConfig
    database: DatabaseConfig
    change_feed: ChangeFeedConfig
    replay: ReplayConfig
    entities: EntitiesConfig
    historic: HistoricConfig
    metrics: MetricsConfig
    dashboards: DashboardsConfig
    secrets: Secrets

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.change_feed.key_secret not in Secrets.model_fields:
            raise ValueError(
                f"change_feed: unknown secret {self.change_feed.key_secret}"
            )
        if (self.server.host, self.server.port) == (
            self.dashboard_server.host,
            self.dashboard_server.port,
        ):
            raise ValueError("server and dashboard_server need different ports")
        metrics = self.metrics
        for dashboard in self.dashboards.dashboards:
            for view in dashboard.views:
                where = f"dashboards/{dashboard.id}.json, view {view.id}"
                if view.entity not in metrics.entities:
                    raise ValueError(f"{where}: no entity {view.entity} in metrics")
                if isinstance(view, TimeseriesView):
                    distinct_field = metrics.entities[view.entity].distinct_field
                    for graph in view.graphs:
                        for line in graph.lines:
                            if (
                                line.aggregate in DISTINCT_AGGREGATES
                                and line.field is None
                                and distinct_field is None
                            ):
                                raise ValueError(
                                    f"{where}, graph {graph.id}, line {line.label}: "
                                    f"{line.aggregate} needs a field, as "
                                    f"{view.entity} has no distinct_field"
                                )
        return self


# AppConfig field -> (file under configs/, its model). Every JSON file under
# configs/ must be here.
CONFIG_FILES: dict[str, tuple[str, type[BaseModel]]] = {
    "versions": ("versions.json", VersionsConfig),
    "secrets_info": ("secrets.json", SecretsConfig),
    "server": ("system/server.json", ServerConfig),
    "dashboard_server": ("system/dashboard_server.json", DashboardServerConfig),
    "database": ("system/database.json", DatabaseConfig),
    "change_feed": ("system/change_feed.json", ChangeFeedConfig),
    "replay": ("system/replay.json", ReplayConfig),
    "entities": ("entities.json", EntitiesConfig),
    "historic": ("historic.json", HistoricConfig),
    "metrics": ("metrics.json", MetricsConfig),
}
# The dashboards folder: the menu, and the dashboard files it lists.
DASHBOARDS_DIR = "dashboards"
DASHBOARDS_MENU = f"{DASHBOARDS_DIR}/menu.json"


def dashboard_file(id: str) -> str:
    """The file of a dashboard, under configs/."""
    return f"{DASHBOARDS_DIR}/{id}.json"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ConfigError(f"Missing config file {path}") from error
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path} is not valid JSON: {error}") from error


def _validate[M: BaseModel](model: type[M], configs_dir: Path, name: str) -> M:
    try:
        return model.model_validate(_read_json(configs_dir / name))
    except ValidationError as error:
        raise ConfigError(f"configs/{name} is invalid:\n{error}") from error


def _load_dashboards(configs_dir: Path) -> DashboardsConfig:
    """The menu, with each dashboard read from its own file."""
    menu = _validate(DashboardsMenu, configs_dir, DASHBOARDS_MENU)
    dashboards = []
    for id in menu.dashboards:
        name = dashboard_file(id)
        dashboard = _validate(DashboardEntry, configs_dir, name)
        if dashboard.id != id:
            raise ConfigError(f"configs/{name}: id must be {id}, as the file")
        dashboards.append(dashboard)
    return DashboardsConfig(description=menu.description, dashboards=dashboards)


def _load_secrets(info: SecretsConfig, env_file: Path | None) -> Secrets:
    described = {s.name for s in info.secrets}
    modeled = set(Secrets.model_fields)
    if described != modeled:
        raise ConfigError(
            "configs/secrets.json and the Secrets model disagree: "
            f"only in secrets.json {sorted(described - modeled)}, "
            f"only in the model {sorted(modeled - described)}"
        )
    secrets = Secrets(_env_file=env_file)
    missing = [
        s.name for s in info.secrets if s.required and not secrets.is_set(s.name)
    ]
    if missing:
        raise ConfigError(f"Required secrets are not set: {', '.join(missing)}")
    return secrets


def load_config(
    configs_dir: Path = CONFIGS_DIR, env_file: Path | None = ENV_FILE
) -> AppConfig:
    """Read and validate every config. Raises ConfigError on any problem."""
    on_disk = {p.relative_to(configs_dir).as_posix() for p in configs_dir.rglob("*")}
    on_disk = {p for p in on_disk if (configs_dir / p).is_file()}
    # Hidden files, such as .DS_Store, are the system's.
    on_disk = {p for p in on_disk if not Path(p).name.startswith(".")}
    menu = _validate(DashboardsMenu, configs_dir, DASHBOARDS_MENU)
    registered = {name for name, _ in CONFIG_FILES.values()}
    registered |= {DASHBOARDS_MENU, *map(dashboard_file, menu.dashboards)}
    unregistered = on_disk - registered
    if unregistered:
        raise ConfigError(
            "Files in configs/ without a model in app/core/config.py, "
            "or dashboards the menu does not list: "
            f"{sorted(unregistered)}"
        )
    sections: dict[str, Any] = {
        field: _validate(model, configs_dir, name)
        for field, (name, model) in CONFIG_FILES.items()
    }
    sections["dashboards"] = _load_dashboards(configs_dir)
    secrets = _load_secrets(sections["secrets_info"], env_file)
    try:
        return AppConfig(**sections, secrets=secrets)
    except ValidationError as error:
        raise ConfigError(f"configs/ disagree with each other:\n{error}") from error
