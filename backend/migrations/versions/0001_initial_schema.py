"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-09 12:12:27.719005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "learners",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("native_language", sa.String(length=16), nullable=False),
        sa.Column("goals", sa.JSON(), nullable=False),
        sa.Column("interests", sa.JSON(), nullable=False),
        sa.Column("levels", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("learner_id", name=op.f("pk_learners")),
    )
    op.create_table(
        "error_records",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("error_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("exercise_id", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("learner_said", sa.Text(), nullable=False),
        sa.Column("correct", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("subtype", sa.String(length=128), nullable=False),
        sa.Column("span_wrong", sa.Text(), nullable=True),
        sa.Column("span_right", sa.Text(), nullable=True),
        sa.Column("rule_id", sa.String(length=128), nullable=True),
        sa.Column("explanation_en", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("pattern_id", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_error_records_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "error_id", name=op.f("pk_error_records")),
    )
    op.create_index(
        "ix_error_records_learner_id_pattern_id",
        "error_records",
        ["learner_id", "pattern_id"],
        unique=False,
    )
    op.create_index(
        "ix_error_records_learner_id_session_id",
        "error_records",
        ["learner_id", "session_id"],
        unique=False,
    )
    op.create_table(
        "learner_facts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("text", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_learner_facts_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learner_facts")),
        sa.UniqueConstraint("learner_id", "text", name=op.f("uq_learner_facts_learner_id_text")),
    )
    op.create_index("ix_learner_facts_learner_id", "learner_facts", ["learner_id"], unique=False)
    op.create_table(
        "patterns",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("pattern_id", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("first_seen", sa.Date(), nullable=False),
        sa.Column("last_seen", sa.Date(), nullable=False),
        sa.Column("correct_streak_sessions", sa.Integer(), nullable=False),
        sa.Column("seen_in_free_talk", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("rule_id", sa.String(length=128), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=True),
        sa.Column("subtype", sa.String(length=128), nullable=True),
        sa.Column("last_closed_session_id", sa.String(length=128), nullable=True),
        sa.CheckConstraint(
            "correct_streak_sessions >= 0", name=op.f("ck_patterns_streak_non_negative")
        ),
        sa.CheckConstraint("count >= 0", name=op.f("ck_patterns_count_non_negative")),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_patterns_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "pattern_id", name=op.f("pk_patterns")),
    )
    op.create_index(
        "ix_patterns_learner_id_status", "patterns", ["learner_id", "status"], unique=False
    )
    op.create_table(
        "session_summaries",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_session_summaries_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "session_id", name=op.f("pk_session_summaries")),
    )
    op.create_index(
        "ix_session_summaries_learner_id_date",
        "session_summaries",
        ["learner_id", "date"],
        unique=False,
    )
    op.create_table(
        "skill_states",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("skill_id", sa.String(length=128), nullable=False),
        sa.Column("mastery", sa.Float(), nullable=False),
        sa.Column("last_seen", sa.Date(), nullable=True),
        sa.Column("next_review", sa.Date(), nullable=True),
        sa.Column("review_step", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "mastery >= 0 AND mastery <= 1", name=op.f("ck_skill_states_mastery_range")
        ),
        sa.CheckConstraint(
            "review_step >= 0", name=op.f("ck_skill_states_review_step_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_skill_states_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "skill_id", name=op.f("pk_skill_states")),
    )
    op.create_index(
        "ix_skill_states_learner_id_next_review",
        "skill_states",
        ["learner_id", "next_review"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_skill_states_learner_id_next_review", table_name="skill_states")
    op.drop_table("skill_states")
    op.drop_index("ix_session_summaries_learner_id_date", table_name="session_summaries")
    op.drop_table("session_summaries")
    op.drop_index("ix_patterns_learner_id_status", table_name="patterns")
    op.drop_table("patterns")
    op.drop_index("ix_learner_facts_learner_id", table_name="learner_facts")
    op.drop_table("learner_facts")
    op.drop_index("ix_error_records_learner_id_session_id", table_name="error_records")
    op.drop_index("ix_error_records_learner_id_pattern_id", table_name="error_records")
    op.drop_table("error_records")
    op.drop_table("learners")
