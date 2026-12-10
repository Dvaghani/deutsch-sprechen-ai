"""Pure rules for grading a spoken drill answer from phoneme scores (no model, no I/O).

The speech model scores the expected answer(s) and the known-wrong answers against the audio.
This module builds that candidate list, decides what the scores mean, and keeps the feedback
soft (ADR 0003, ADR 0006): a confident pick is reported right or wrong, but a narrow margin or a
contrast that is hard to hear (-e/-er, umlauts, final -e/-n) becomes "did you mean ...?".
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.content import CommonError
from app.domain.text import normalize_answer, tokenize

MAX_DRILL_CANDIDATES = 8
ATTEMPT_MIN_COVERAGE = 0.5
HARD_TO_HEAR_SUFFIXES = frozenset("ern")
_UMLAUT_FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u"})

DrillVerdictKind = Literal["correct", "incorrect", "unsure"]


@dataclass(frozen=True)
class DrillCandidates:
    """The sentences scored against one spoken answer: accepted ones first, then known-wrong."""

    expected: tuple[str, ...]
    wrong: tuple[str, ...]

    @property
    def all(self) -> tuple[str, ...]:
        return (*self.expected, *self.wrong)


@dataclass(frozen=True)
class DrillVerdict:
    """What the phoneme scores say: ``heard`` is a candidate sentence, ``target`` the right one."""

    kind: DrillVerdictKind
    heard: str
    target: str
    margin: float  # best expected minus best wrong log-likelihood, in nats
    hard_pair: bool  # the best wrong and best expected answers are hard to tell apart by ear


def _dedupe(sentences: Sequence[str], seen: set[str]) -> list[str]:
    kept: list[str] = []
    for sentence in sentences:
        key = normalize_answer(sentence)
        if key and key not in seen:
            seen.add(key)
            kept.append(sentence)
    return kept


def drill_candidates(
    expected: Sequence[str],
    wrong_answers: Sequence[str],
    common_errors: Sequence[CommonError],
) -> DrillCandidates | None:
    """Candidates to score for a drill item, or ``None`` when there is nothing to tell apart.

    Wrong candidates are the item's own wrong answers plus the curated common errors whose
    right answer is one of the expected ones.
    """
    expected_keys = {normalize_answer(e) for e in expected}
    curated_wrong = [
        ce.wrong for ce in common_errors if normalize_answer(ce.right) in expected_keys
    ]
    seen: set[str] = set()
    kept_expected = _dedupe(expected, seen)
    kept_wrong = _dedupe([*wrong_answers, *curated_wrong], seen)
    if not kept_expected or not kept_wrong:
        return None
    kept_expected = kept_expected[:MAX_DRILL_CANDIDATES]
    kept_wrong = kept_wrong[: MAX_DRILL_CANDIDATES - len(kept_expected)]
    if not kept_wrong:
        return None
    return DrillCandidates(expected=tuple(kept_expected), wrong=tuple(kept_wrong))


def _fold_umlauts(word: str) -> str:
    return word.translate(_UMLAUT_FOLD)


def _is_hard_word_pair(a: str, b: str) -> bool:
    folded_a, folded_b = _fold_umlauts(a), _fold_umlauts(b)
    if folded_a == folded_b:
        return True
    short, long = sorted((folded_a, folded_b), key=len)
    return (
        len(long) == len(short) + 1 and long.startswith(short) and long[-1] in HARD_TO_HEAR_SUFFIXES
    )


def is_hard_to_hear_pair(a: str, b: str) -> bool:
    """True when every word that differs between ``a`` and ``b`` is hard to hear.

    Hard: the same word apart from umlauts (Brüder/Bruder), or one word is the other plus one
    final e, n or r (gute/guter, Kinder/Kindern). Easy: der/den, ein/einen, spielen/spielt.
    """
    words_a, words_b = tokenize(a), tokenize(b)
    if len(words_a) != len(words_b):
        return False
    differing = [(x, y) for x, y in zip(words_a, words_b, strict=True) if x != y]
    return bool(differing) and all(_is_hard_word_pair(x, y) for x, y in differing)


def _best(scores: Sequence[float], offset: int) -> tuple[int, float]:
    """Index (into the full candidate list) and score of the best entry; unusable is -inf."""
    usable = [(s if math.isfinite(s) else -math.inf) for s in scores]
    best = max(range(len(usable)), key=usable.__getitem__)
    return offset + best, usable[best]


def decide_drill_answer(
    candidates: DrillCandidates,
    log_likelihoods: Sequence[float],
    unsure_margin: float,
) -> DrillVerdict | None:
    """Turn candidate log-likelihoods (aligned with ``candidates.all``) into a verdict.

    ``None`` when no candidate has a usable score.
    """
    if len(log_likelihoods) != len(candidates.all):
        raise ValueError(f"Expected {len(candidates.all)} likelihoods, got {len(log_likelihoods)}")
    n_expected = len(candidates.expected)
    exp_index, exp_score = _best(log_likelihoods[:n_expected], 0)
    wrong_index, wrong_score = _best(log_likelihoods[n_expected:], n_expected)
    if exp_score == -math.inf and wrong_score == -math.inf:
        return None

    all_candidates = candidates.all
    target = all_candidates[exp_index]
    wrong = all_candidates[wrong_index]
    margin = exp_score - wrong_score
    hard_pair = is_hard_to_hear_pair(wrong, target)

    if margin >= unsure_margin:
        return DrillVerdict("correct", target, target, margin, hard_pair)
    if margin <= -unsure_margin and not hard_pair:
        return DrillVerdict("incorrect", wrong, target, margin, hard_pair)
    heard = target if margin >= 0 else wrong
    return DrillVerdict("unsure", heard, target, margin, hard_pair)


def is_drill_attempt(transcript: str, candidates: DrillCandidates) -> bool:
    """True when the transcript shares at least half the words of some candidate.

    Guards against scoring a side remark ("Can you repeat that?") as an answer.
    """
    spoken = set(tokenize(transcript))
    if not spoken:
        return False
    for candidate in candidates.all:
        words = set(tokenize(candidate))
        if words and len(words & spoken) >= ATTEMPT_MIN_COVERAGE * len(words):
            return True
    return False
