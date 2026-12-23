"""suggested actions

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "proposals",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("task_id", sa.String(length=256)),
        sa.Column("text", sa.String(length=200)),
        sa.Column("due_date", sa.Date()),
        sa.Column("priority", sa.Integer()),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status", sa.String(length=10), server_default=sa.text("'proposed'"), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('create_task', 'change_task', 'finish_task', 'remember')",
            name="ck_proposals_kind",
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'applied', 'rejected', 'undone')", name="ck_proposals_status"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "position", name="uq_proposals_run_position"),
    )


def downgrade() -> None:
    op.drop_table("proposals")
