"""live conversational tutor sessions

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10 02:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "live_sessions",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("lesson_id", sa.String(length=128), nullable=False),
        sa.Column("phase", sa.String(length=32), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.Column("state_payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_live_sessions_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "session_id", name=op.f("pk_live_sessions")),
    )
    op.create_index(
        "ix_live_sessions_learner_id_lesson_id",
        "live_sessions",
        ["learner_id", "lesson_id"],
        unique=False,
    )
    op.create_index(
        "ix_live_sessions_learner_id_updated_at",
        "live_sessions",
        ["learner_id", "updated_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_live_sessions_learner_id_updated_at", table_name="live_sessions")
    op.drop_index("ix_live_sessions_learner_id_lesson_id", table_name="live_sessions")
    op.drop_table("live_sessions")
