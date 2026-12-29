"""Session Log entries are free text in the service: they have no duration.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("coach_session_logs") as batch:
        batch.drop_column("duration_seconds")


def downgrade() -> None:
    # The durations are gone, so every row gets 0.
    with op.batch_alter_table("coach_session_logs") as batch:
        batch.add_column(
            sa.Column(
                "duration_seconds", sa.Integer(), nullable=False, server_default="0"
            )
        )
