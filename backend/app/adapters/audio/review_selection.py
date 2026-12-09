"""Which clips the evals and the review tool use, given the verification verdicts."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Literal

from app.adapters.audio.clips import Clip
from app.domain.candidate_eval import marked_sentence
from app.domain.clip_review import ReviewBook, Verdict

ReviewKinds = Literal["all", "mistakes", "correct"]
MISTAKE_REMINDER = "say the wrong form, the mistake, exactly as written"
CORRECT_REMINDER = "say the corrected form"


class ReviewMode(StrEnum):
    VERIFIED_ONLY = "verified-only"  # only clips marked ok
    EXCLUDE_MISMATCH = "include-unreviewed"  # everything except clips marked mismatch


def resolve_mode(*, verified_only: bool, include_unreviewed: bool, book_exists: bool) -> ReviewMode:
    """Explicit flags win; otherwise verified-only as soon as a review.json exists."""
    if verified_only and include_unreviewed:
        raise ValueError("--verified-only and --include-unreviewed exclude each other")
    if verified_only:
        return ReviewMode.VERIFIED_ONLY
    if include_unreviewed:
        return ReviewMode.EXCLUDE_MISMATCH
    return ReviewMode.VERIFIED_ONLY if book_exists else ReviewMode.EXCLUDE_MISMATCH


@dataclass(frozen=True)
class Exclusion:
    file_name: str
    verdict: Verdict | None  # None: not reviewed (only excluded in verified-only mode)

    @property
    def reason(self) -> str:
        return self.verdict.value if self.verdict else "unreviewed"


@dataclass(frozen=True)
class ClipSelection:
    clips: tuple[Clip, ...]
    excluded: tuple[Exclusion, ...]


def _usable(verdict: Verdict | None, mode: ReviewMode) -> bool:
    if verdict is Verdict.MISMATCH:
        return False
    return verdict is Verdict.OK or mode is ReviewMode.EXCLUDE_MISMATCH


def select_clips(
    clips: Sequence[Clip], book: ReviewBook, mode: ReviewMode, *, include_correct: bool = True
) -> ClipSelection:
    """Drop clips whose mistake recording is not usable; drop only the ``-correct`` recording
    (set B-real) when that one is not usable. ``include_correct=False`` ignores correct clips."""
    kept: list[Clip] = []
    excluded: list[Exclusion] = []
    for clip in clips:
        verdict = book.verdict_for(clip.wav.name)
        if not _usable(verdict, mode):
            excluded.append(Exclusion(clip.wav.name, verdict))
            continue
        if include_correct and clip.correct_wav is not None:
            correct_verdict = book.verdict_for(clip.correct_wav.name)
            if not _usable(correct_verdict, mode):
                excluded.append(Exclusion(clip.correct_wav.name, correct_verdict))
                clip = replace(clip, correct_wav=None)
        kept.append(clip)
    return ClipSelection(tuple(kept), tuple(excluded))


def describe_selection(mode: ReviewMode, total: int, selection: ClipSelection) -> list[str]:
    """Lines saying which review mode ran and what it dropped."""
    meaning = (
        "only clips marked ok"
        if mode is ReviewMode.VERIFIED_ONLY
        else "all clips except those marked mismatch; unreviewed clips included"
    )
    lines = [
        f"Review filter: {mode.value} ({meaning})",
        f"Clips used: {len(selection.clips)} of {total}",
    ]
    if selection.excluded:
        names = ", ".join(f"{e.file_name} ({e.reason})" for e in selection.excluded)
        lines.append(f"Excluded {len(selection.excluded)}: {names}")
    return lines


@dataclass(frozen=True)
class ReviewItem:
    """One recording to listen to, with the sentence it should contain."""

    clip_name: str
    wav: Path
    sentence: str  # target word between » and «
    reminder: str

    @property
    def file_name(self) -> str:
        return self.wav.name


def _items_for(clip: Clip, kinds: ReviewKinds) -> list[ReviewItem]:
    items: list[ReviewItem] = []
    if kinds in ("all", "mistakes"):
        sentence = marked_sentence(clip.spec, correct=False)
        items.append(ReviewItem(clip.name, clip.wav, sentence, MISTAKE_REMINDER))
    if kinds in ("all", "correct") and clip.correct_wav is not None:
        sentence = marked_sentence(clip.spec, correct=True)
        items.append(ReviewItem(clip.name, clip.correct_wav, sentence, CORRECT_REMINDER))
    return items


def build_review_items(
    clips: Sequence[Clip],
    book: ReviewBook,
    *,
    kinds: ReviewKinds = "all",
    unreviewed_only: bool = False,
    start: str | None = None,
) -> list[ReviewItem]:
    items: list[ReviewItem] = []
    for clip in sorted(clips, key=lambda c: c.name):
        if start is not None and clip.name < start:
            continue
        items.extend(
            item
            for item in _items_for(clip, kinds)
            if not (unreviewed_only and book.verdict_for(item.file_name) is not None)
        )
    return items
