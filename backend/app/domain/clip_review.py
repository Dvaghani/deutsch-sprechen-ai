"""Human verification of recorded clips: verdicts, the review book and answer parsing.

The learner listens to each recording and says whether it contains the intended sentence. Wrong
recordings (for example the correct form on a mistake clip) would silently corrupt every eval
number, so the evals only use clips that were not marked ``mismatch``.
"""

import re
from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, RootModel, field_validator

REVIEW_FILE_NAME = "review.json"
CORRECT_SUFFIX = "-correct"
_CLIP_FILE_NAME = re.compile(rf"\d{{2,3}}(?:{CORRECT_SUFFIX})?\.wav")


class Verdict(StrEnum):
    OK = "ok"  # the recording contains the intended sentence
    MISMATCH = "mismatch"  # it does not (wrong form, wrong words, cut off ...)


class ReviewEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Verdict
    reviewed_at: AwareDatetime


class ReviewBook(RootModel[dict[str, ReviewEntry]]):
    """``review.json``: clip file name (``07.wav``, ``07-correct.wav``) to its verdict."""

    root: dict[str, ReviewEntry] = {}

    @field_validator("root")
    @classmethod
    def _keys_are_clip_file_names(cls, entries: dict[str, ReviewEntry]) -> dict[str, ReviewEntry]:
        for name in entries:
            if not _CLIP_FILE_NAME.fullmatch(name):
                raise ValueError(
                    f"{name!r} is not a clip file name such as 07.wav or 07-correct.wav"
                )
        return entries

    def verdict_for(self, file_name: str) -> Verdict | None:
        entry = self.root.get(file_name)
        return entry.verdict if entry else None

    def with_verdict(self, file_name: str, verdict: Verdict, reviewed_at: datetime) -> Self:
        entries = {**self.root, file_name: ReviewEntry(verdict=verdict, reviewed_at=reviewed_at)}
        return self.model_validate(entries)

    def without(self, file_name: str) -> Self:
        return self.model_validate({k: v for k, v in self.root.items() if k != file_name})

    def mismatches(self) -> list[str]:
        return sorted(
            name for name, entry in self.root.items() if entry.verdict is Verdict.MISMATCH
        )


class ConfirmAction(StrEnum):
    """What to do with a take that was just recorded."""

    KEEP = "keep"
    REDO = "redo"
    PLAY = "play"
    QUIT = "quit"


class ReviewAction(StrEnum):
    """What the learner decided about one existing clip."""

    MATCH = "match"
    MISMATCH = "mismatch"
    PLAY = "play"
    SKIP = "skip"
    QUIT = "quit"


def _parse_choice[T: StrEnum](answer: str, keys: dict[str, T]) -> T | None:
    """Match a one-letter key or the full word, ignoring case and spaces; None if unknown."""
    cleaned = answer.strip().lower()
    for letter, action in keys.items():
        if cleaned in (letter, action.value):
            return action
    return None


def parse_confirm(answer: str) -> ConfirmAction | None:
    keys = {"k": ConfirmAction.KEEP, "r": ConfirmAction.REDO, "p": ConfirmAction.PLAY}
    return _parse_choice(answer, {**keys, "q": ConfirmAction.QUIT})


def parse_review(answer: str) -> ReviewAction | None:
    keys = {
        "y": ReviewAction.MATCH,
        "n": ReviewAction.MISMATCH,
        "p": ReviewAction.PLAY,
        "s": ReviewAction.SKIP,
        "q": ReviewAction.QUIT,
    }
    return _parse_choice(answer, keys)


def record_command(file_name: str) -> str:
    """The ``make`` command that re-records one clip file (``07.wav`` or ``07-correct.wav``)."""
    stem = file_name.removesuffix(".wav")
    if stem.endswith(CORRECT_SUFFIX):
        return f'make record-clip N={stem.removesuffix(CORRECT_SUFFIX)} ARGS="--correct --force"'
    return f"make record-clip N={stem} ARGS=--force"


def rerecord_commands(file_names: Iterable[str]) -> list[str]:
    return [record_command(name) for name in file_names]
