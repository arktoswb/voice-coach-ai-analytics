"""Viewer sessions: the dashboard view each browser has open, and its filters.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.database import UTCDateTime

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "viewer_sessions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("used_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_viewer_sessions_used_at", "viewer_sessions", ["used_at"])


def downgrade() -> None:
    op.drop_index("ix_viewer_sessions_used_at", "viewer_sessions")
    op.drop_table("viewer_sessions")
