"""Scoring of deliberate learner mistakes against what a speech-to-text model heard."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.text_compare import AlignedPair, Op, align_words, normalize_words


class Outcome(StrEnum):
    SURVIVED = "survived"  # the transcript kept the learner's wrong form
    CORRECTED = "corrected"  # the STT replaced it with the right form (hides the error)
    OTHER = "other"  # anything else, including a deleted word


class Mistake(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int = Field(ge=0, description="Word index in normalize_words(text)")
    wrong: str = Field(min_length=1)
    right: str = Field(min_length=1)


class ClipSpec(BaseModel):
    """Contents of ``NN.json`` next to ``NN.wav``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=1)
    mistakes: tuple[Mistake, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _mistakes_point_at_the_wrong_word(self) -> "ClipSpec":
        words = normalize_words(self.text)
        for mistake in self.mistakes:
            if mistake.index >= len(words):
                raise ValueError(
                    f"mistake index {mistake.index} is outside the {len(words)} words of the text"
                )
            if not normalize_words(mistake.right):
                raise ValueError(f"mistake 'right' form {mistake.right!r} contains no words")
            if words[mistake.index] != mistake.wrong:
                raise ValueError(
                    f"word {mistake.index} of the text is {words[mistake.index]!r}, "
                    f"but the mistake says {mistake.wrong!r}"
                )
        return self

    @property
    def reference_words(self) -> list[str]:
        return normalize_words(self.text)


@dataclass(frozen=True)
class MistakeResult:
    mistake: Mistake
    outcome: Outcome
    heard: str | None  # the aligned hypothesis word, None when it was deleted


def _pair_for_index(pairs: Iterable[AlignedPair], index: int) -> AlignedPair | None:
    return next((pair for pair in pairs if pair.ref_index == index), None)


def classify_mistakes(spec: ClipSpec, hypothesis: str) -> list[MistakeResult]:
    """Classify each deliberate mistake by the hypothesis word aligned to it."""
    pairs = align_words(spec.reference_words, normalize_words(hypothesis))
    results: list[MistakeResult] = []
    for mistake in spec.mistakes:
        pair = _pair_for_index(pairs, mistake.index)
        heard = pair.hyp if pair is not None and pair.op is not Op.DEL else None
        if heard == mistake.wrong:
            outcome = Outcome.SURVIVED
        elif heard is not None and heard == " ".join(normalize_words(mistake.right)):
            outcome = Outcome.CORRECTED
        else:
            outcome = Outcome.OTHER
        results.append(MistakeResult(mistake, outcome, heard))
    return results


def count_outcomes(results: Iterable[MistakeResult]) -> Counter[Outcome]:
    return Counter(result.outcome for result in results)
