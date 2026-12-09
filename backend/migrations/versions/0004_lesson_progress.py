"""lesson progress and per-exercise results

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 20:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lesson_progress",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("lesson_id", sa.String(length=128), nullable=False),
        sa.Column("max_slide_seen", sa.Integer(), nullable=True),
        sa.Column("exercises_attempted", sa.Integer(), nullable=False),
        sa.Column("exercises_correct_first_try", sa.Integer(), nullable=False),
        sa.Column("exercises_correct", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "max_slide_seen IS NULL OR max_slide_seen >= 0",
            name=op.f("ck_lesson_progress_max_slide_seen_non_negative"),
        ),
        sa.CheckConstraint(
            "exercises_attempted >= 0",
            name=op.f("ck_lesson_progress_exercises_attempted_non_negative"),
        ),
        sa.CheckConstraint(
            "exercises_correct_first_try >= 0",
            name=op.f("ck_lesson_progress_exercises_correct_first_try_non_negative"),
        ),
        sa.CheckConstraint(
            "exercises_correct >= 0",
            name=op.f("ck_lesson_progress_exercises_correct_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_lesson_progress_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "lesson_id", name=op.f("pk_lesson_progress")),
    )
    op.create_index(
        "ix_lesson_progress_learner_id",
        "lesson_progress",
        ["learner_id"],
        unique=False,
    )
    op.create_table(
        "exercise_results",
        sa.Column("learner_id", sa.String(length=128), nullable=False),
        sa.Column("exercise_id", sa.String(length=128), nullable=False),
        sa.Column("lesson_id", sa.String(length=128), nullable=False),
        sa.Column("first_try_correct", sa.Boolean(), nullable=False),
        sa.Column("latest_correct", sa.Boolean(), nullable=False),
        sa.Column("latest_answer", sa.Text(), nullable=False),
        sa.Column("last_wrong_answer", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("attempts >= 1", name=op.f("ck_exercise_results_attempts_positive")),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["learners.learner_id"],
            name=op.f("fk_exercise_results_learner_id_learners"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("learner_id", "exercise_id", name=op.f("pk_exercise_results")),
    )
    op.create_index(
        "ix_exercise_results_learner_id_lesson_id",
        "exercise_results",
        ["learner_id", "lesson_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_exercise_results_learner_id_lesson_id", table_name="exercise_results")
    op.drop_table("exercise_results")
    op.drop_index("ix_lesson_progress_learner_id", table_name="lesson_progress")
    op.drop_table("lesson_progress")
