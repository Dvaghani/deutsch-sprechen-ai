"""Rule for checking a typed exercise answer against the expected answers. Pure logic.

Phase 6 adds an LLM mistake engine for open answers; it plugs in after this exact-match check, so
this function stays small and only answers "is it one of the accepted answers?".
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.text import normalize_answer


@dataclass(frozen=True)
class AnswerCheck:
    correct: bool
    matched: str | None  # the expected entry the answer equals, as written in the exercise
    expected: tuple[str, ...]


def check_exact_answer(answer: str, expected: Sequence[str]) -> AnswerCheck:
    """Correct when the answer equals any expected entry after ``normalize_answer`` (case,
    punctuation, spacing and ß/ss-insensitive but umlauts are kept). The first match wins."""
    key = normalize_answer(answer)
    matched = next((entry for entry in expected if key and normalize_answer(entry) == key), None)
    return AnswerCheck(correct=matched is not None, matched=matched, expected=tuple(expected))
