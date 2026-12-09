"""skill item topic and vocabulary

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 14:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("skill_items") as batch:
        batch.add_column(sa.Column("topic", sa.Text(), nullable=True))
        # Existing rows get an empty list; the next `make content-load` fills in the real values.
        batch.add_column(sa.Column("vocab", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    with op.batch_alter_table("skill_items") as batch:
        batch.drop_column("vocab")
        batch.drop_column("topic")
