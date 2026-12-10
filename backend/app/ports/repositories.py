"""Repository ports: how the domain core reads and writes learner data.

Every method takes ``learner_id`` explicitly and returns domain models, never ORM objects. A
learner can only ever see their own rows. Implementations are synchronous; an async caller must
run them in a thread (FastAPI does this for plain ``def`` endpoints).
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol

from app.domain.conductor import ConductorState
from app.domain.content import ContentSyncResult, LessonBundle, SkillItemSpec
from app.domain.progress import ExerciseResult, LessonProgressRecord
from app.domain.schemas import (
    CefrLevel,
    ErrorRecord,
    Exercise,
    Learner,
    Lesson,
    Pattern,
    SessionSummary,
    SkillState,
)


class RepositoryError(Exception):
    """Base class for repository errors."""


class NotFoundError(RepositoryError):
    """The requested learner or record does not exist."""


class AlreadyExistsError(RepositoryError):
    """A record with the same key already exists."""


class LearnerRepository(Protocol):
    def create(self, learner: Learner, now: datetime) -> None:
        """Raise ``AlreadyExistsError`` if the learner id is taken."""
        ...

    def get(self, learner_id: str) -> Learner:
        """Raise ``NotFoundError`` for an unknown learner."""
        ...


class SkillStateRepository(Protocol):
    def get(self, learner_id: str, skill_id: str) -> SkillState | None: ...

    def list_all(self, learner_id: str) -> Sequence[SkillState]: ...

    def save(self, learner_id: str, state: SkillState) -> None:
        """Insert or replace. Raise ``NotFoundError`` for an unknown learner."""
        ...


class ErrorRepository(Protocol):
    def add(self, learner_id: str, error: ErrorRecord, now: datetime) -> None:
        """Raise ``NotFoundError`` for an unknown learner, ``AlreadyExistsError`` for a
        duplicate ``error_id``."""
        ...

    def list_for_session(self, learner_id: str, session_id: str) -> Sequence[ErrorRecord]: ...

    def list_for_pattern(self, learner_id: str, pattern_id: str) -> Sequence[ErrorRecord]:
        """Errors whose stored ``pattern_id`` (explicit or derived) is ``pattern_id``."""
        ...


class PatternRepository(Protocol):
    def get(self, learner_id: str, pattern_id: str) -> Pattern | None: ...

    def list_all(self, learner_id: str) -> Sequence[Pattern]: ...

    def save(self, learner_id: str, pattern: Pattern) -> None:
        """Insert or replace. Raise ``NotFoundError`` for an unknown learner."""
        ...


class SessionSummaryRepository(Protocol):
    def add(self, learner_id: str, summary: SessionSummary) -> None:
        """Raise ``NotFoundError`` for an unknown learner, ``AlreadyExistsError`` for a
        duplicate ``session_id``."""
        ...

    def get(self, learner_id: str, session_id: str) -> SessionSummary | None: ...

    def list_recent(self, learner_id: str, limit: int) -> Sequence[SessionSummary]:
        """Newest first (by date, then session id), at most ``limit``."""
        ...


class FactRepository(Protocol):
    def add(self, learner_id: str, text: str, now: datetime) -> None:
        """Store a personal fact; adding the same text twice is a no-op."""
        ...

    def list_all(self, learner_id: str) -> Sequence[str]:
        """Oldest first."""
        ...


class ProgressRepository(Protocol):
    """Per-learner lesson progress and per-exercise attempt outcomes."""

    def get_lesson_progress(
        self, learner_id: str, lesson_id: str
    ) -> LessonProgressRecord | None: ...

    def list_lesson_progress(self, learner_id: str) -> Mapping[str, LessonProgressRecord]:
        """Map ``lesson_id`` to its stored progress record for ``learner_id``."""
        ...

    def save_lesson_progress(self, learner_id: str, progress: LessonProgressRecord) -> None:
        """Insert or update. Raise ``NotFoundError`` for an unknown learner."""
        ...

    def get_exercise_result(self, learner_id: str, exercise_id: str) -> ExerciseResult | None: ...

    def list_exercise_results(
        self, learner_id: str, lesson_id: str
    ) -> Sequence[ExerciseResult]: ...

    def save_exercise_result(self, learner_id: str, result: ExerciseResult) -> None:
        """Insert or update. Raise ``NotFoundError`` for an unknown learner."""
        ...


class LiveSessionRepository(Protocol):
    """Per-learner live conversational tutor session state."""

    def get(self, learner_id: str, session_id: str) -> ConductorState | None: ...

    def save(self, learner_id: str, state: ConductorState, now: datetime) -> None:
        """Insert or update. Raise ``NotFoundError`` for an unknown learner."""
        ...

    def latest_for_lesson(self, learner_id: str, lesson_id: str) -> ConductorState | None: ...


class ContentRepository(Protocol):
    """The shared curriculum (no ``learner_id``): skill items, lessons and exercises."""

    def list_skill_items(self) -> tuple[SkillItemSpec, ...]:
        """All skill items in curriculum order."""
        ...

    def get_lesson(self, lesson_id: str) -> Lesson:
        """Raise ``NotFoundError`` for an unknown lesson."""
        ...

    def list_lessons_for_skill(self, skill_id: str) -> tuple[Lesson, ...]:
        """Lessons that teach ``skill_id``, by lesson id."""
        ...

    def list_exercises(self, lesson_id: str) -> tuple[Exercise, ...]:
        """Exercises of a lesson, easiest first (ties by exercise id); empty if none."""
        ...

    def get_exercise(self, exercise_id: str) -> Exercise:
        """Raise ``NotFoundError`` for an unknown exercise."""
        ...

    def list_lessons(self, level: CefrLevel) -> tuple[Lesson, ...]:
        """Lessons of a level in curriculum order: by the lowest ``order`` among the lesson's
        skill items, ties by lesson id. Empty if the level has no lessons."""
        ...

    def count_exercises(self) -> Mapping[str, int]:
        """Number of exercises per lesson id (lessons without exercises are absent)."""
        ...

    def replace_all(
        self, skills: Sequence[SkillItemSpec], bundles: Sequence[LessonBundle]
    ) -> ContentSyncResult:
        """Make the stored content equal to the given content: insert new, update changed,
        delete what is no longer given. Must run inside one transaction."""
        ...
