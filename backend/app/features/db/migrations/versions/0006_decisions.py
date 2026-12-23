"""what became of a suggested action, and how to undo it

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("proposals", sa.Column("decided_at", sa.DateTime(timezone=True)))
    op.add_column("proposals", sa.Column("target_id", sa.String(length=36)))
    for name in ("before", "after"):
        op.add_column("proposals", sa.Column(name, postgresql.JSONB(astext_type=sa.Text())))


def downgrade() -> None:
    for name in ("after", "before", "target_id", "decided_at"):
        op.drop_column("proposals", name)
