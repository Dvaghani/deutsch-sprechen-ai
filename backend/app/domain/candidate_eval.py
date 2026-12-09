"""Scoring of constrained candidate picks: sentence builders, per-set accuracy, margin table."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.stt_eval import ClipSpec
from app.domain.text_compare import RIGHT_QUOTE, normalize_words

SPOKEN_INDEX = 0  # candidates are always [spoken, corrected]
CORRECTED_INDEX = 1
DEFAULT_MARGINS_NATS = (0.0, 1.0, 2.0, 4.0)
TARGET_OPEN = "\u00bb"  # »
TARGET_CLOSE = "\u00ab"  # «

# A word as normalize_words sees it: letters and digits, with apostrophes dropped inside.
_APOSTROPHES = "'" + RIGHT_QUOTE
_WORD_RUN = re.compile(rf"(?:[^\W_]|[{_APOSTROPHES}])+")


def _match_case(original: str, replacement: str) -> str:
    """Give ``replacement`` the casing style of ``original`` (UPPER, Capitalised or as written)."""
    letters = [char for char in original if char.isalpha()]
    if len(letters) > 1 and all(char.isupper() for char in letters):
        return replacement.upper()
    if letters and letters[0].isupper() and replacement[:1].islower():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _target_match(spec: ClipSpec, mistake_position: int) -> re.Match[str]:
    """The regex match of one mistake's wrong word inside ``spec.text`` (original casing)."""
    mistake = spec.mistakes[mistake_position]
    words = [match for match in _WORD_RUN.finditer(spec.text) if match.group().strip(_APOSTROPHES)]
    match = words[mistake.index]
    if normalize_words(match.group()) != [mistake.wrong]:
        raise ValueError(f"word {mistake.index} of {spec.text!r} is not {mistake.wrong!r}")
    return match


def _right_form(spec: ClipSpec, match: re.Match[str], mistake_position: int) -> str:
    return _match_case(match.group(), spec.mistakes[mistake_position].right)


def corrected_sentence(spec: ClipSpec, mistake_position: int = 0) -> str:
    """``spec.text`` with one mistake's wrong word replaced by the right form.

    The surrounding punctuation and the casing style of the original token are kept.
    """
    match = _target_match(spec, mistake_position)
    replacement = _right_form(spec, match, mistake_position)
    return spec.text[: match.start()] + replacement + spec.text[match.end() :]


def target_form(spec: ClipSpec, *, correct: bool, mistake_position: int = 0) -> str:
    """The word the learner must say: the wrong form, or the right one with ``correct=True``."""
    match = _target_match(spec, mistake_position)
    return _right_form(spec, match, mistake_position) if correct else match.group()


def marked_sentence(spec: ClipSpec, *, correct: bool, mistake_position: int = 0) -> str:
    """The sentence the learner must say, with the target word between » and «.

    ``correct=False``: ``spec.text`` with the wrong word marked. ``correct=True``: the corrected
    sentence with the right form marked. Casing and punctuation are kept.
    """
    match = _target_match(spec, mistake_position)
    target = target_form(spec, correct=correct, mistake_position=mistake_position)
    before, after = spec.text[: match.start()], spec.text[match.end() :]
    return f"{before}{TARGET_OPEN}{target}{TARGET_CLOSE}{after}"


@dataclass(frozen=True)
class ScoredClip:
    """One clip scored against ``[spoken, corrected]``; ``expected`` is the right index."""

    name: str
    expected: int
    log_likelihoods: tuple[float, ...]
    inference_s: float
    encoder_s: float

    @property
    def picked(self) -> int:
        return max(range(len(self.log_likelihoods)), key=self.log_likelihoods.__getitem__)

    @property
    def margin(self) -> float:
        ordered = sorted(self.log_likelihoods, reverse=True)
        return ordered[0] - ordered[1]

    @property
    def correct(self) -> bool:
        return self.picked == self.expected


@dataclass(frozen=True)
class SetSummary:
    clips: int
    accuracy: float
    mean_margin: float
    mean_inference_s: float
    max_inference_s: float


def summarize(clips: Sequence[ScoredClip]) -> SetSummary:
    if not clips:
        raise ValueError("cannot summarise an empty set")
    count = len(clips)
    return SetSummary(
        clips=count,
        accuracy=sum(clip.correct for clip in clips) / count,
        mean_margin=sum(clip.margin for clip in clips) / count,
        mean_inference_s=sum(clip.inference_s for clip in clips) / count,
        max_inference_s=max(clip.inference_s for clip in clips),
    )


def balanced_accuracy(real: Sequence[ScoredClip], control: Sequence[ScoredClip]) -> float:
    """Mean of the real-clip accuracy (set A) and the corrected-control accuracy (set B)."""
    return (summarize(real).accuracy + summarize(control).accuracy) / 2


@dataclass(frozen=True)
class MarginRow:
    """Picks below ``threshold`` nats count as unsure; accuracy is over the confident picks."""

    threshold: float
    confident: int
    unsure: int
    confident_accuracy: float | None  # None when nothing is confident

    @property
    def unsure_rate(self) -> float:
        total = self.confident + self.unsure
        return self.unsure / total if total else 0.0


def margin_row(clips: Sequence[ScoredClip], threshold: float) -> MarginRow:
    confident = [clip for clip in clips if clip.margin >= threshold]
    accuracy = sum(clip.correct for clip in confident) / len(confident) if confident else None
    return MarginRow(threshold, len(confident), len(clips) - len(confident), accuracy)


def margin_table(
    clips: Sequence[ScoredClip], thresholds: Sequence[float] = DEFAULT_MARGINS_NATS
) -> list[MarginRow]:
    return [margin_row(clips, threshold) for threshold in thresholds]
