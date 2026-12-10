"""SQLAlchemy implementations of the repository ports.

Each repository wraps one ``Session`` and never commits: the caller owns the transaction
(``session_scope``). Rows are mapped to domain models at this boundary, and every query is filtered
by ``learner_id``.
"""

import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.adapters.db.tables import (
    Base,
    ErrorRecordRow,
    ExerciseResultRow,
    ExerciseRow,
    LearnerFactRow,
    LearnerRow,
    LessonProgressRow,
    LessonRow,
    LiveSessionRow,
    PatternRow,
    SessionSummaryRow,
    SkillItemRow,
    SkillStateRow,
)
from app.domain.conductor import ConductorState
from app.domain.content import (
    ContentSyncResult,
    LessonBundle,
    SkillItemSpec,
    SyncCounts,
)
from app.domain.patterns import pattern_id_for
from app.domain.progress import ExerciseResult, LessonProgressRecord
from app.domain.schemas import (
    CefrLevel,
    ErrorRecord,
    Exercise,
    Learner,
    Lesson,
    Levels,
    Pattern,
    SessionSummary,
    SkillState,
    Span,
)
from app.ports.repositories import AlreadyExistsError, NotFoundError


def _utc(moment: datetime) -> datetime:
    """Store UTC. SQLite hands datetimes back naive, so naive values are read as UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


class _Base:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _require_learner(self, learner_id: str) -> None:
        if self._session.get(LearnerRow, learner_id) is None:
            raise NotFoundError(f"learner {learner_id!r} does not exist")


class SqlLearnerRepository(_Base):
    def create(self, learner: Learner, now: datetime) -> None:
        if self._session.get(LearnerRow, learner.learner_id) is not None:
            raise AlreadyExistsError(f"learner {learner.learner_id!r} already exists")
        self._session.add(
            LearnerRow(
                learner_id=learner.learner_id,
                native_language=learner.native_language,
                goals=list(learner.goals),
                interests=list(learner.interests),
                levels=learner.levels.model_dump(mode="json"),
                created_at=_utc(now),
            )
        )
        self._session.flush()

    def get(self, learner_id: str) -> Learner:
        row = self._session.get(LearnerRow, learner_id)
        if row is None:
            raise NotFoundError(f"learner {learner_id!r} does not exist")
        return Learner(
            learner_id=row.learner_id,
            native_language=row.native_language,
            goals=tuple(row.goals),
            interests=tuple(row.interests),
            levels=Levels.model_validate(row.levels),
        )


class SqlSkillStateRepository(_Base):
    @staticmethod
    def _to_domain(row: SkillStateRow) -> SkillState:
        return SkillState(
            skill_id=row.skill_id,
            mastery=row.mastery,
            last_seen=row.last_seen,
            next_review=row.next_review,
            review_step=row.review_step,
        )

    def get(self, learner_id: str, skill_id: str) -> SkillState | None:
        row = self._session.get(SkillStateRow, (learner_id, skill_id))
        return None if row is None else self._to_domain(row)

    def list_all(self, learner_id: str) -> Sequence[SkillState]:
        rows = self._session.scalars(
            select(SkillStateRow)
            .where(SkillStateRow.learner_id == learner_id)
            .order_by(SkillStateRow.skill_id)
        )
        return [self._to_domain(row) for row in rows]

    def save(self, learner_id: str, state: SkillState) -> None:
        self._require_learner(learner_id)
        row = self._session.get(SkillStateRow, (learner_id, state.skill_id))
        if row is None:
            row = SkillStateRow(learner_id=learner_id, skill_id=state.skill_id)
            self._session.add(row)
        row.mastery = state.mastery
        row.last_seen = state.last_seen
        row.next_review = state.next_review
        row.review_step = state.review_step
        self._session.flush()


class SqlErrorRepository(_Base):
    @staticmethod
    def _to_domain(row: ErrorRecordRow) -> ErrorRecord:
        span = (
            None
            if row.span_wrong is None or row.span_right is None
            else Span(wrong=row.span_wrong, right=row.span_right)
        )
        return ErrorRecord.model_validate(
            {
                "error_id": row.error_id,
                "session_id": row.session_id,
                "exercise_id": row.exercise_id,
                "source": row.source,
                "learner_said": row.learner_said,
                "correct": row.correct,
                "category": row.category,
                "subtype": row.subtype,
                "span": span,
                "rule_id": row.rule_id,
                "explanation_en": row.explanation_en,
                "severity": row.severity,
                "pattern_id": row.pattern_id,
            }
        )

    def add(self, learner_id: str, error: ErrorRecord, now: datetime) -> None:
        self._require_learner(learner_id)
        if self._session.get(ErrorRecordRow, (learner_id, error.error_id)) is not None:
            raise AlreadyExistsError(f"error {error.error_id!r} already exists")
        self._session.add(
            ErrorRecordRow(
                learner_id=learner_id,
                error_id=error.error_id,
                session_id=error.session_id,
                exercise_id=error.exercise_id,
                source=error.source,
                learner_said=error.learner_said,
                correct=error.correct,
                category=error.category,
                subtype=error.subtype,
                span_wrong=None if error.span is None else error.span.wrong,
                span_right=None if error.span is None else error.span.right,
                rule_id=error.rule_id,
                explanation_en=error.explanation_en,
                severity=error.severity,
                pattern_id=pattern_id_for(error),
                created_at=_utc(now),
            )
        )
        self._session.flush()

    def _list(self, learner_id: str, *conditions: object) -> list[ErrorRecord]:
        rows = self._session.scalars(
            select(ErrorRecordRow)
            .where(ErrorRecordRow.learner_id == learner_id, *conditions)  # type: ignore[arg-type]
            .order_by(ErrorRecordRow.created_at, ErrorRecordRow.error_id)
        )
        return [self._to_domain(row) for row in rows]

    def list_for_session(self, learner_id: str, session_id: str) -> Sequence[ErrorRecord]:
        return self._list(learner_id, ErrorRecordRow.session_id == session_id)

    def list_for_pattern(self, learner_id: str, pattern_id: str) -> Sequence[ErrorRecord]:
        return self._list(learner_id, ErrorRecordRow.pattern_id == pattern_id)


class SqlPatternRepository(_Base):
    @staticmethod
    def _to_domain(row: PatternRow) -> Pattern:
        return Pattern.model_validate(
            {
                "pattern_id": row.pattern_id,
                "description": row.description,
                "count": row.count,
                "first_seen": row.first_seen,
                "last_seen": row.last_seen,
                "correct_streak_sessions": row.correct_streak_sessions,
                "seen_in_free_talk": row.seen_in_free_talk,
                "status": row.status,
                "rule_id": row.rule_id,
                "category": row.category,
                "subtype": row.subtype,
                "last_closed_session_id": row.last_closed_session_id,
            }
        )

    def get(self, learner_id: str, pattern_id: str) -> Pattern | None:
        row = self._session.get(PatternRow, (learner_id, pattern_id))
        return None if row is None else self._to_domain(row)

    def list_all(self, learner_id: str) -> Sequence[Pattern]:
        rows = self._session.scalars(
            select(PatternRow)
            .where(PatternRow.learner_id == learner_id)
            .order_by(PatternRow.pattern_id)
        )
        return [self._to_domain(row) for row in rows]

    def save(self, learner_id: str, pattern: Pattern) -> None:
        self._require_learner(learner_id)
        row = self._session.get(PatternRow, (learner_id, pattern.pattern_id))
        if row is None:
            row = PatternRow(learner_id=learner_id, pattern_id=pattern.pattern_id)
            self._session.add(row)
        row.description = pattern.description
        row.count = pattern.count
        row.first_seen = pattern.first_seen
        row.last_seen = pattern.last_seen
        row.correct_streak_sessions = pattern.correct_streak_sessions
        row.seen_in_free_talk = pattern.seen_in_free_talk
        row.status = pattern.status
        row.rule_id = pattern.rule_id
        row.category = pattern.category
        row.subtype = pattern.subtype
        row.last_closed_session_id = pattern.last_closed_session_id
        self._session.flush()


class SqlSessionSummaryRepository(_Base):
    def add(self, learner_id: str, summary: SessionSummary) -> None:
        self._require_learner(learner_id)
        if self._session.get(SessionSummaryRow, (learner_id, summary.session_id)) is not None:
            raise AlreadyExistsError(f"session summary {summary.session_id!r} already exists")
        self._session.add(
            SessionSummaryRow(
                learner_id=learner_id,
                session_id=summary.session_id,
                date=summary.date,
                payload=summary.model_dump(mode="json"),
            )
        )
        self._session.flush()

    def get(self, learner_id: str, session_id: str) -> SessionSummary | None:
        row = self._session.get(SessionSummaryRow, (learner_id, session_id))
        return None if row is None else SessionSummary.model_validate(row.payload)

    def list_recent(self, learner_id: str, limit: int) -> Sequence[SessionSummary]:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        rows = self._session.scalars(
            select(SessionSummaryRow)
            .where(SessionSummaryRow.learner_id == learner_id)
            .order_by(SessionSummaryRow.date.desc(), SessionSummaryRow.session_id.desc())
            .limit(limit)
        )
        return [SessionSummary.model_validate(row.payload) for row in rows]


class SqlFactRepository(_Base):
    def add(self, learner_id: str, text: str, now: datetime) -> None:
        self._require_learner(learner_id)
        exists = self._session.scalar(
            select(LearnerFactRow.id).where(
                LearnerFactRow.learner_id == learner_id, LearnerFactRow.text == text
            )
        )
        if exists is not None:
            return
        self._session.add(LearnerFactRow(learner_id=learner_id, text=text, created_at=_utc(now)))
        self._session.flush()

    def list_all(self, learner_id: str) -> Sequence[str]:
        return list(
            self._session.scalars(
                select(LearnerFactRow.text)
                .where(LearnerFactRow.learner_id == learner_id)
                .order_by(LearnerFactRow.created_at, LearnerFactRow.id)
            )
        )


class SqlProgressRepository(_Base):
    """Per-learner lesson progress and per-exercise results."""

    @staticmethod
    def _progress_to_domain(row: LessonProgressRow) -> LessonProgressRecord:
        return LessonProgressRecord(
            lesson_id=row.lesson_id,
            max_slide_seen=row.max_slide_seen,
            exercises_attempted=row.exercises_attempted,
            exercises_correct_first_try=row.exercises_correct_first_try,
            exercises_correct=row.exercises_correct,
            completed_at=None if row.completed_at is None else _utc(row.completed_at),
            updated_at=_utc(row.updated_at),
        )

    @staticmethod
    def _result_to_domain(row: ExerciseResultRow) -> ExerciseResult:
        return ExerciseResult(
            exercise_id=row.exercise_id,
            lesson_id=row.lesson_id,
            first_try_correct=row.first_try_correct,
            latest_correct=row.latest_correct,
            latest_answer=row.latest_answer,
            last_wrong_answer=row.last_wrong_answer,
            attempts=row.attempts,
            updated_at=_utc(row.updated_at),
        )

    def get_lesson_progress(self, learner_id: str, lesson_id: str) -> LessonProgressRecord | None:
        row = self._session.get(LessonProgressRow, (learner_id, lesson_id))
        return None if row is None else self._progress_to_domain(row)

    def list_lesson_progress(self, learner_id: str) -> dict[str, LessonProgressRecord]:
        rows = self._session.scalars(
            select(LessonProgressRow).where(LessonProgressRow.learner_id == learner_id)
        )
        return {row.lesson_id: self._progress_to_domain(row) for row in rows}

    def save_lesson_progress(self, learner_id: str, progress: LessonProgressRecord) -> None:
        self._require_learner(learner_id)
        row = self._session.get(LessonProgressRow, (learner_id, progress.lesson_id))
        if row is None:
            row = LessonProgressRow(learner_id=learner_id, lesson_id=progress.lesson_id)
            self._session.add(row)
        row.max_slide_seen = progress.max_slide_seen
        row.exercises_attempted = progress.exercises_attempted
        row.exercises_correct_first_try = progress.exercises_correct_first_try
        row.exercises_correct = progress.exercises_correct
        row.completed_at = None if progress.completed_at is None else _utc(progress.completed_at)
        row.updated_at = _utc(progress.updated_at)
        self._session.flush()

    def get_exercise_result(self, learner_id: str, exercise_id: str) -> ExerciseResult | None:
        row = self._session.get(ExerciseResultRow, (learner_id, exercise_id))
        return None if row is None else self._result_to_domain(row)

    def list_exercise_results(self, learner_id: str, lesson_id: str) -> list[ExerciseResult]:
        rows = self._session.scalars(
            select(ExerciseResultRow)
            .where(
                ExerciseResultRow.learner_id == learner_id,
                ExerciseResultRow.lesson_id == lesson_id,
            )
            .order_by(ExerciseResultRow.exercise_id)
        )
        return [self._result_to_domain(row) for row in rows]

    def save_exercise_result(self, learner_id: str, result: ExerciseResult) -> None:
        self._require_learner(learner_id)
        row = self._session.get(ExerciseResultRow, (learner_id, result.exercise_id))
        if row is None:
            row = ExerciseResultRow(learner_id=learner_id, exercise_id=result.exercise_id)
            self._session.add(row)
        row.lesson_id = result.lesson_id
        row.first_try_correct = result.first_try_correct
        row.latest_correct = result.latest_correct
        row.latest_answer = result.latest_answer
        row.last_wrong_answer = result.last_wrong_answer
        row.attempts = result.attempts
        row.updated_at = _utc(result.updated_at)
        self._session.flush()


class SqlLiveSessionRepository(_Base):
    """Per-learner persisted live lesson conductor state."""

    def get(self, learner_id: str, session_id: str) -> ConductorState | None:
        row = self._session.get(LiveSessionRow, (learner_id, session_id))
        return None if row is None else ConductorState.model_validate(row.state_payload)

    def save(self, learner_id: str, state: ConductorState, now: datetime) -> None:
        self._require_learner(learner_id)
        ts = _utc(now)
        row = self._session.get(LiveSessionRow, (learner_id, state.session_id))
        if row is None:
            row = LiveSessionRow(
                learner_id=learner_id,
                session_id=state.session_id,
                created_at=ts,
            )
            self._session.add(row)
        row.lesson_id = state.lesson_id
        row.phase = state.phase
        row.completed = state.completed
        row.state_payload = state.model_dump(mode="json")
        row.updated_at = ts
        self._session.flush()

    def latest_for_lesson(self, learner_id: str, lesson_id: str) -> ConductorState | None:
        row = self._session.scalar(
            select(LiveSessionRow)
            .where(
                LiveSessionRow.learner_id == learner_id,
                LiveSessionRow.lesson_id == lesson_id,
            )
            .order_by(LiveSessionRow.updated_at.desc(), LiveSessionRow.session_id.desc())
            .limit(1)
        )
        return None if row is None else ConductorState.model_validate(row.state_payload)


def _skill_values(spec: SkillItemSpec) -> dict[str, Any]:
    data = spec.model_dump(mode="json")
    return {name: data[name] for name in _SKILL_COLUMNS}


def _lesson_values(lesson: Lesson) -> dict[str, Any]:
    return {
        "lesson_id": lesson.lesson_id,
        "level": lesson.level,
        "goal": lesson.goal,
        "skill_ids": list(lesson.skill_ids),
        "payload": lesson.model_dump(mode="json"),
    }


def _exercise_values(exercise: Exercise) -> dict[str, Any]:
    return {
        "exercise_id": exercise.exercise_id,
        "lesson_id": exercise.lesson_id,
        "skill_id": exercise.skill_id,
        "mode": exercise.mode,
        "type": exercise.type,
        "difficulty": exercise.difficulty,
        "payload": exercise.model_dump(mode="json"),
    }


_SKILL_COLUMNS = (
    "skill_id",
    "kind",
    "level",
    "order",
    "title",
    "rule_en",
    "examples",
    "prerequisites",
    "common_errors",
    "topic",
    "vocab",
)


class SqlContentRepository(_Base):
    """The shared curriculum. Not scoped by learner: it is the same for everyone."""

    def list_skill_items(self) -> tuple[SkillItemSpec, ...]:
        rows = self._session.scalars(select(SkillItemRow).order_by(SkillItemRow.order))
        return tuple(SkillItemSpec.model_validate(_row_values(row, _SKILL_COLUMNS)) for row in rows)

    def get_lesson(self, lesson_id: str) -> Lesson:
        row = self._session.get(LessonRow, lesson_id)
        if row is None:
            raise NotFoundError(f"lesson {lesson_id!r} does not exist")
        return Lesson.model_validate(row.payload)

    def list_lessons_for_skill(self, skill_id: str) -> tuple[Lesson, ...]:
        rows = self._session.scalars(select(LessonRow).order_by(LessonRow.lesson_id))
        return tuple(
            Lesson.model_validate(row.payload) for row in rows if skill_id in row.skill_ids
        )

    def list_exercises(self, lesson_id: str) -> tuple[Exercise, ...]:
        rows = self._session.scalars(
            select(ExerciseRow)
            .where(ExerciseRow.lesson_id == lesson_id)
            .order_by(ExerciseRow.difficulty, ExerciseRow.exercise_id)
        )
        return tuple(Exercise.model_validate(row.payload) for row in rows)

    def get_exercise(self, exercise_id: str) -> Exercise:
        row = self._session.get(ExerciseRow, exercise_id)
        if row is None:
            raise NotFoundError(f"exercise {exercise_id!r} does not exist")
        return Exercise.model_validate(row.payload)

    def list_lessons(self, level: CefrLevel) -> tuple[Lesson, ...]:
        rows = self._session.scalars(select(LessonRow).where(LessonRow.level == level))
        lessons = [Lesson.model_validate(row.payload) for row in rows]
        order = {
            skill_id: position
            for skill_id, position in self._session.execute(
                select(SkillItemRow.skill_id, SkillItemRow.order)
            )
        }

        def curriculum_position(lesson: Lesson) -> tuple[int, str]:
            # A skill id without an item cannot happen in validated content; sort it last.
            return min(order.get(s, sys.maxsize) for s in lesson.skill_ids), lesson.lesson_id

        return tuple(sorted(lessons, key=curriculum_position))

    def count_exercises(self) -> dict[str, int]:
        rows = self._session.execute(
            select(ExerciseRow.lesson_id, func.count()).group_by(ExerciseRow.lesson_id)
        )
        return {lesson_id: count for lesson_id, count in rows}

    def replace_all(
        self, skills: Sequence[SkillItemSpec], bundles: Sequence[LessonBundle]
    ) -> ContentSyncResult:
        lessons = {b.lesson.lesson_id: _lesson_values(b.lesson) for b in bundles}
        exercises = {e.exercise_id: _exercise_values(e) for b in bundles for e in b.exercises}
        skill_values = {s.skill_id: _skill_values(s) for s in skills}
        # Lessons are added before exercises (foreign key) but removed after them, so exercises
        # that moved to another lesson are updated before the old lesson goes, and every removed
        # exercise is counted (not silently cascaded).
        lesson_counts = self._sync(LessonRow, "lesson_id", lessons, delete_stale=False)
        exercise_counts = self._sync(ExerciseRow, "exercise_id", exercises)
        lesson_deleted = self._delete_missing(LessonRow, "lesson_id", lessons)
        skill_counts = self._sync(SkillItemRow, "skill_id", skill_values, swap_column="order")
        return ContentSyncResult(
            skill_counts, replace(lesson_counts, deleted=lesson_deleted), exercise_counts
        )

    def _delete_missing(self, row_type: type[Base], key: str, wanted: Mapping[str, object]) -> int:
        column = getattr(row_type, key)
        stale = [k for k in self._session.scalars(select(column)) if k not in wanted]
        if stale:
            self._session.execute(delete(row_type).where(column.in_(stale)))
            self._session.expire_all()
        return len(stale)

    def _sync(
        self,
        row_type: type[Base],
        key: str,
        wanted: Mapping[str, Mapping[str, Any]],
        swap_column: str | None = None,
        delete_stale: bool = True,
    ) -> SyncCounts:
        deleted = self._delete_missing(row_type, key, wanted) if delete_stale else 0
        existing = {
            getattr(row, key): row
            for row in self._session.scalars(select(row_type))
            if getattr(row, key) in wanted
        }
        changed = {k for k, row in existing.items() if _row_values(row, wanted[k]) != wanted[k]}
        if swap_column:
            # A unique column may be handed from one row to another in a single sync (a swap):
            # park the changed rows on negative values first so no intermediate state collides.
            for offset, k in enumerate(sorted(changed), start=1):
                setattr(existing[k], swap_column, -offset)
            self._session.flush()
        for k, values in wanted.items():
            if k in existing:
                if k in changed:
                    for name, value in values.items():
                        setattr(existing[k], name, value)
            else:
                self._session.add(row_type(**values))
        self._session.flush()
        inserted = len(wanted) - len(existing)
        return SyncCounts(
            inserted=inserted,
            updated=len(changed),
            deleted=deleted,
            unchanged=len(existing) - len(changed),
        )


def _row_values(row: object, names: Iterable[str]) -> dict[str, Any]:
    return {name: getattr(row, name) for name in names}
