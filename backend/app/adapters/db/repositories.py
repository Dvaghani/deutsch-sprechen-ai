"""SQLAlchemy implementations of the repository ports.

Each repository wraps one ``Session`` and never commits: the caller owns the transaction
(``session_scope``). Rows are mapped to domain models at this boundary, and every query is filtered
by ``learner_id``.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.db.tables import (
    ErrorRecordRow,
    LearnerFactRow,
    LearnerRow,
    PatternRow,
    SessionSummaryRow,
    SkillStateRow,
)
from app.domain.patterns import pattern_id_for
from app.domain.schemas import (
    ErrorRecord,
    Learner,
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
