"""SQLAlchemy tables. Portable types only, so the move to Postgres is a URL change.

Every learner table carries ``learner_id`` (indexed through the leading column of its key or an
explicit index) and, except ``learners`` itself, a foreign key to ``learners``. Composite keys
start with ``learner_id`` so that adding users never needs a key change.

The content tables (``skill_items``, ``lessons``, ``exercises``) are the shared curriculum, the
same for every learner, so they carry no ``learner_id``. They mirror the committed files in
``content/`` and are rewritten by ``make content-load``.
"""

import datetime as dt
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names keep Alembic autogenerate quiet and make later ALTERs possible.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ID_LENGTH = 128
LANGUAGE_LENGTH = 16
STATUS_LENGTH = 16
CATEGORY_LENGTH = 32


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def learner_fk() -> ForeignKey:
    """A new foreign key to the learner (a ForeignKey object belongs to one column)."""
    return ForeignKey("learners.learner_id", ondelete="CASCADE")


class LearnerRow(Base):
    __tablename__ = "learners"

    learner_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    native_language: Mapped[str] = mapped_column(String(LANGUAGE_LENGTH))
    goals: Mapped[list[str]] = mapped_column(JSON)
    interests: Mapped[list[str]] = mapped_column(JSON)
    levels: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class SkillStateRow(Base):
    __tablename__ = "skill_states"
    __table_args__ = (
        CheckConstraint("mastery >= 0 AND mastery <= 1", name="mastery_range"),
        CheckConstraint("review_step >= 0", name="review_step_non_negative"),
        Index("ix_skill_states_learner_id_next_review", "learner_id", "next_review"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    skill_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    mastery: Mapped[float] = mapped_column(Float)
    last_seen: Mapped[dt.date | None] = mapped_column(Date)
    next_review: Mapped[dt.date | None] = mapped_column(Date)
    review_step: Mapped[int] = mapped_column(Integer)


class ErrorRecordRow(Base):
    __tablename__ = "error_records"
    __table_args__ = (
        Index("ix_error_records_learner_id_session_id", "learner_id", "session_id"),
        Index("ix_error_records_learner_id_pattern_id", "learner_id", "pattern_id"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    error_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    exercise_id: Mapped[str | None] = mapped_column(String(ID_LENGTH))
    source: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    learner_said: Mapped[str] = mapped_column(Text)
    correct: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(CATEGORY_LENGTH))
    subtype: Mapped[str] = mapped_column(String(ID_LENGTH))
    span_wrong: Mapped[str | None] = mapped_column(Text)
    span_right: Mapped[str | None] = mapped_column(Text)
    rule_id: Mapped[str | None] = mapped_column(String(ID_LENGTH))
    explanation_en: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(CATEGORY_LENGTH))
    # The pattern the error was grouped into (explicit or derived), so lookups need no recompute.
    pattern_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class PatternRow(Base):
    __tablename__ = "patterns"
    __table_args__ = (
        CheckConstraint("count >= 0", name="count_non_negative"),
        CheckConstraint("correct_streak_sessions >= 0", name="streak_non_negative"),
        Index("ix_patterns_learner_id_status", "learner_id", "status"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    pattern_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    description: Mapped[str] = mapped_column(Text)
    count: Mapped[int] = mapped_column(Integer)
    first_seen: Mapped[dt.date] = mapped_column(Date)
    last_seen: Mapped[dt.date] = mapped_column(Date)
    correct_streak_sessions: Mapped[int] = mapped_column(Integer)
    seen_in_free_talk: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    rule_id: Mapped[str | None] = mapped_column(String(ID_LENGTH))
    category: Mapped[str | None] = mapped_column(String(CATEGORY_LENGTH))
    subtype: Mapped[str | None] = mapped_column(String(ID_LENGTH))
    last_closed_session_id: Mapped[str | None] = mapped_column(String(ID_LENGTH))


class SessionSummaryRow(Base):
    __tablename__ = "session_summaries"
    __table_args__ = (Index("ix_session_summaries_learner_id_date", "learner_id", "date"),)

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date)
    # Full summary as JSON; `date` is also a column so "latest session" is a plain query.
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class LearnerFactRow(Base):
    __tablename__ = "learner_facts"
    __table_args__ = (
        UniqueConstraint("learner_id", "text"),
        Index("ix_learner_facts_learner_id", "learner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    learner_id: Mapped[str] = mapped_column(learner_fk())
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class LessonProgressRow(Base):
    __tablename__ = "lesson_progress"
    __table_args__ = (
        CheckConstraint(
            "max_slide_seen IS NULL OR max_slide_seen >= 0", name="max_slide_seen_non_negative"
        ),
        CheckConstraint("exercises_attempted >= 0", name="exercises_attempted_non_negative"),
        CheckConstraint(
            "exercises_correct_first_try >= 0", name="exercises_correct_first_try_non_negative"
        ),
        CheckConstraint("exercises_correct >= 0", name="exercises_correct_non_negative"),
        Index("ix_lesson_progress_learner_id", "learner_id"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    max_slide_seen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exercises_attempted: Mapped[int] = mapped_column(Integer)
    exercises_correct_first_try: Mapped[int] = mapped_column(Integer)
    exercises_correct: Mapped[int] = mapped_column(Integer)
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class ExerciseResultRow(Base):
    __tablename__ = "exercise_results"
    __table_args__ = (
        CheckConstraint("attempts >= 1", name="attempts_positive"),
        Index("ix_exercise_results_learner_id_lesson_id", "learner_id", "lesson_id"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    exercise_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    first_try_correct: Mapped[bool] = mapped_column(Boolean)
    latest_correct: Mapped[bool] = mapped_column(Boolean)
    latest_answer: Mapped[str] = mapped_column(Text)
    last_wrong_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class LiveSessionRow(Base):
    __tablename__ = "live_sessions"
    __table_args__ = (
        Index("ix_live_sessions_learner_id_lesson_id", "learner_id", "lesson_id"),
        Index("ix_live_sessions_learner_id_updated_at", "learner_id", "updated_at"),
    )

    learner_id: Mapped[str] = mapped_column(learner_fk(), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    phase: Mapped[str] = mapped_column(String(CATEGORY_LENGTH))
    completed: Mapped[bool] = mapped_column(Boolean)
    # Full ConductorState JSON payload so sessions survive restarts cleanly.
    state_payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class SkillItemRow(Base):
    __tablename__ = "skill_items"
    __table_args__ = (UniqueConstraint("order"),)

    skill_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    kind: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    level: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    order: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    rule_en: Mapped[str] = mapped_column(Text)
    examples: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    prerequisites: Mapped[list[str]] = mapped_column(JSON)
    common_errors: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    vocab: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class LessonRow(Base):
    __tablename__ = "lessons"

    lesson_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    level: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    goal: Mapped[str] = mapped_column(Text)
    skill_ids: Mapped[list[str]] = mapped_column(JSON)
    # The full lesson (slides, key points, vocab) as JSON.
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class ExerciseRow(Base):
    __tablename__ = "exercises"
    __table_args__ = (
        Index("ix_exercises_lesson_id", "lesson_id"),
        Index("ix_exercises_skill_id", "skill_id"),
    )

    exercise_id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.lesson_id", ondelete="CASCADE"))
    skill_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    mode: Mapped[str] = mapped_column(String(STATUS_LENGTH))
    type: Mapped[str] = mapped_column(String(CATEGORY_LENGTH))
    difficulty: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
