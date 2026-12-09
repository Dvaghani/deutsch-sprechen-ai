"""Repository ports: how the domain core reads and writes learner data.

Every method takes ``learner_id`` explicitly and returns domain models, never ORM objects. A
learner can only ever see their own rows. Implementations are synchronous; an async caller must
run them in a thread (FastAPI does this for plain ``def`` endpoints).
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from app.domain.schemas import ErrorRecord, Learner, Pattern, SessionSummary, SkillState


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
