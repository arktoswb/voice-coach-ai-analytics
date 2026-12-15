"""The analytics data of the feed's entities, telemetry events, Historic Data, and
the reader's rebuild and pull times.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.database import UTCDateTime

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _index(table: str, *columns: str) -> None:
    for column in columns:
        op.create_index(f"ix_{table}_{column}", table, [column])


def upgrade() -> None:
    with op.batch_alter_table("feed_state") as batch:
        batch.add_column(
            sa.Column(
                "snapshot_through", sa.Integer(), nullable=False, server_default="0"
            )
        )
        batch.add_column(sa.Column("rebuilt_at", UTCDateTime(), nullable=True))
        batch.add_column(sa.Column("last_pull_at", UTCDateTime(), nullable=True))

    op.create_table(
        "users",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("theme", sa.String(), nullable=False),
        sa.Column("voice_id", sa.String(), nullable=False),
    )
    _index("users", "created_at")

    op.create_table(
        "artifacts",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
    )
    _index("artifacts", "user_id", "created_at")

    op.create_table(
        "coach_session_logs",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("artifact_id", sa.Integer(), nullable=False),
        sa.Column("artifact_title", sa.String(), nullable=False),
        sa.Column("started_at", UTCDateTime(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
    )
    _index("coach_session_logs", "user_id", "created_at")

    op.create_table(
        "feature_requests",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
    )
    _index("feature_requests", "created_at", "user_id")

    op.create_table(
        "contact_messages",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
    )
    _index("contact_messages", "created_at", "user_id")

    op.create_table(
        "agent_calls",
        sa.Column("entity_id", sa.String(), primary_key=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("agent", sa.String(), nullable=False),
        sa.Column("experiment", sa.String(), nullable=True),
        sa.Column("variant", sa.String(), nullable=True),
        sa.Column("control_call_id", sa.Integer(), nullable=True),
        sa.Column("prompt_variant", sa.String(), nullable=True),
        sa.Column("route", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("tokens_input", sa.Integer(), nullable=True),
        sa.Column("tokens_output", sa.Integer(), nullable=True),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("model_input", sa.JSON(), nullable=False),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
    )
    _index(
        "agent_calls",
        "created_at",
        "agent",
        "experiment",
        "control_call_id",
        "status",
        "user_id",
    )

    op.create_table(
        "telemetry_events",
        sa.Column("event_id", sa.String(), primary_key=True),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("emitter", sa.String(), nullable=False),
        sa.Column("time_server", UTCDateTime(), nullable=False),
        sa.Column("time_user", sa.String(), nullable=True),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("session_id", sa.String(), nullable=True),
        sa.Column("client_system", sa.JSON(), nullable=True),
        sa.Column("client_version", sa.String(), nullable=True),
        sa.Column("api_version", sa.String(), nullable=False),
        sa.Column("state_before", sa.JSON(), nullable=True),
        sa.Column("state_after", sa.JSON(), nullable=True),
        sa.Column("event_data", sa.JSON(), nullable=True),
    )
    _index("telemetry_events", "event", "time_server", "user_id", "session_id")

    op.create_table(
        "historic_days",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("frozen_at", UTCDateTime(), nullable=False),
    )
    op.create_table(
        "historic_counts",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("metric", sa.String(), primary_key=True),
        sa.Column("group", sa.String(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    for table in (
        "historic_counts",
        "historic_days",
        "telemetry_events",
        "agent_calls",
        "contact_messages",
        "feature_requests",
        "coach_session_logs",
        "artifacts",
        "users",
    ):
        op.drop_table(table)
    with op.batch_alter_table("feed_state") as batch:
        batch.drop_column("last_pull_at")
        batch.drop_column("rebuilt_at")
        batch.drop_column("snapshot_through")
