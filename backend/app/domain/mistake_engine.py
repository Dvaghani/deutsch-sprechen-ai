"""Code-first answer comparison and LLM mistake-engine schemas & sanitization.

Pure domain logic, no I/O. Answers to drills and checks are compared in code first:
- exact match against ``expected`` -> correct (no LLM mistake call)
- match against ``wrong_answers`` or curated ``common_errors`` -> deterministic ErrorRecord with
  curated ``rule_id`` (no LLM mistake call)
- empty / silence or explicit help requests -> classified without an LLM mistake call
- everything else (open answers, paraphrases, free conversation) -> flagged ``needs_llm_check`` so
  the LLM mistake engine runs and its output is sanitized against curated ``rule_id``s.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from app.domain.answer_check import check_exact_answer
from app.domain.base import DomainModel, Text
from app.domain.content import CommonError, SkillItemSpec
from app.domain.drill_check import DrillVerdict
from app.domain.schemas import (
    ErrorCategory,
    ErrorRecord,
    ErrorSource,
    IdStr,
    Severity,
    Span,
)
from app.domain.text import normalize_answer, tokenize

MISTAKE_CHECK_PROMPT_ID = "mistake_check"

EvaluationKind = Literal[
    "correct",
    "incorrect",
    "help_requested",
    "off_topic",
    "answered_in_english",
    "empty",
    "open",
    "unsure",
]

_HELP_PHRASES: frozenset[str] = frozenset(
    {
        "help",
        "hint",
        "i don t understand",
        "i do not understand",
        "don t understand",
        "dont understand",
        "i dont understand",
        "i don t know",
        "i do not know",
        "dont know",
        "i dont know",
        "no idea",
        "confused",
        "i am confused",
        "im confused",
        "what does that mean",
        "can you explain",
        "explain again",
        "say again",
        "repeat",
        "keine ahnung",
        "ich verstehe nicht",
        "verstehe nicht",
        "ich weiß nicht",
        "ich weiss nicht",
        "hilfe",
        "nochmal bitte",
        "noch einmal bitte",
    }
)

_STRONG_ENGLISH_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "is",
        "are",
        "have",
        "has",
        "see",
        "buy",
        "buying",
        "need",
        "want",
        "would",
        "like",
        "dog",
        "cat",
        "brother",
        "cake",
        "coffee",
        "tea",
        "table",
        "pen",
        "book",
        "car",
        "apple",
        "cheese",
        "key",
        "chair",
        "man",
        "woman",
        "she",
        "he",
        "they",
        "we",
        "you",
        "doesn",
        "don",
        "not",
        "weather",
        "please",
    }
)


class DetectedError(DomainModel):
    """One mistake proposed by the LLM mistake engine before rule-id sanitization."""

    learner_said: Text
    correct: Text
    category: ErrorCategory
    subtype: IdStr
    span_wrong: str | None = None
    span_right: str | None = None
    rule_id: str | None = None
    severity: Severity = "meaning_ok"


class MistakeCheckReply(DomainModel):
    """Structured output of the LLM mistake engine (``mistake_check.md``)."""

    is_correct: bool
    off_topic: bool = False
    answered_in_english: bool = False
    needs_help: bool = False
    errors: tuple[DetectedError, ...] = ()


@dataclass(frozen=True)
class AnswerEvaluation:
    """Outcome of checking one learner turn (code-first, optionally refined by the LLM)."""

    kind: EvaluationKind
    correct: bool | None  # True / False for scored items, None for unscored turns
    matched_expected: str | None = None
    errors: tuple[ErrorRecord, ...] = ()
    needs_llm_check: bool = False
    checked_by: Literal["code", "llm", "phoneme", "none"] = "code"
    # Set by the phoneme drill checker: the candidate sentence it heard and the right one.
    heard: str | None = None
    target: str | None = None


def is_help_request(text: str) -> bool:
    """True when the learner explicitly asks for help or says they don't understand."""
    key = normalize_answer(text).replace("'", " ").replace("\u2019", " ")
    key = " ".join(key.split())
    if not key:
        return False
    if key in _HELP_PHRASES:
        return True
    return any(
        phrase in key
        for phrase in (
            "i don t understand",
            "i do not understand",
            "i dont understand",
            "ich verstehe nicht",
            "keine ahnung",
            "can you explain",
            "give me a hint",
            "i am lost",
        )
    )


def looks_like_english_answer(text: str, german_vocab: frozenset[str] = frozenset()) -> bool:
    """Heuristic check for an answer written primarily in English instead of German."""
    tokens = tokenize(text)
    if not tokens:
        return False
    english_hits = sum(1 for tok in tokens if tok in _STRONG_ENGLISH_WORDS)
    german_hits = sum(
        1 for tok in tokens if tok in german_vocab and tok not in _STRONG_ENGLISH_WORDS
    )
    return english_hits >= 2 and english_hits > german_hits


def compute_diff_span(wrong_text: str, right_text: str) -> Span | None:
    """Extract the first differing token span between ``wrong_text`` and ``right_text``."""
    wrong_words = wrong_text.strip().rstrip(".!?").split()
    right_words = right_text.strip().rstrip(".!?").split()
    if not wrong_words or not right_words:
        return None
    prefix = 0
    while (
        prefix < len(wrong_words)
        and prefix < len(right_words)
        and wrong_words[prefix].casefold() == right_words[prefix].casefold()
    ):
        prefix += 1
    suffix = 0
    while (
        suffix < len(wrong_words) - prefix
        and suffix < len(right_words) - prefix
        and wrong_words[-(suffix + 1)].casefold() == right_words[-(suffix + 1)].casefold()
    ):
        suffix += 1
    w_end = len(wrong_words) - suffix
    r_end = len(right_words) - suffix
    wrong_span = " ".join(wrong_words[prefix:w_end])
    right_span = " ".join(right_words[prefix:r_end])
    if not wrong_span and not right_span:
        return None
    return Span(wrong=wrong_span, right=right_span)


def _subtype_for_skill(skill_id: str | None) -> str:
    if skill_id and skill_id.startswith("grammar."):
        return skill_id.removeprefix("grammar.")
    return skill_id or "general.mismatch"


def _concise_rule_explanation(spec: SkillItemSpec) -> str:
    first_sentence, sep, _ = spec.rule_en.strip().partition(".")
    return f"{first_sentence}." if sep else spec.rule_en.strip()


def evaluate_answer_in_code(
    *,
    learner_text: str,
    expected: Sequence[str],
    wrong_answers: Sequence[str],
    common_errors: Sequence[CommonError],
    skill_spec: SkillItemSpec | None,
    session_id: str,
    exercise_id: str | None,
    source: ErrorSource,
    error_id_factory: Callable[[], str],
    allow_open_check: bool = False,
) -> AnswerEvaluation:
    """Compare ``learner_text`` deterministically in code before calling any LLM mistake engine."""
    stripped = learner_text.strip()
    if not stripped:
        return AnswerEvaluation(
            kind="empty", correct=None, needs_llm_check=False, checked_by="code"
        )

    if is_help_request(stripped):
        return AnswerEvaluation(
            kind="help_requested", correct=None, needs_llm_check=False, checked_by="code"
        )

    if not expected:
        return AnswerEvaluation(
            kind="open",
            correct=None,
            needs_llm_check=allow_open_check,
            checked_by="none",
        )

    exact = check_exact_answer(stripped, expected)
    if exact.correct:
        return AnswerEvaluation(
            kind="correct",
            correct=True,
            matched_expected=exact.matched,
            needs_llm_check=False,
            checked_by="code",
        )

    # Check against known wrong answers and curated skill common_errors.
    key = normalize_answer(stripped)
    known_wrong = next((w for w in wrong_answers if key and normalize_answer(w) == key), None)
    matched_common = next(
        (ce for ce in common_errors if key and normalize_answer(ce.wrong) == key), None
    )
    if known_wrong is not None or matched_common is not None:
        target = matched_common.right if matched_common is not None else expected[0]
        note = (
            matched_common.note_en
            if matched_common is not None
            else (_concise_rule_explanation(skill_spec) if skill_spec is not None else None)
        )
        rule_id = skill_spec.skill_id if skill_spec is not None else None
        span = compute_diff_span(stripped, target)
        error = ErrorRecord(
            error_id=error_id_factory(),
            session_id=session_id,
            exercise_id=exercise_id,
            source=source,
            learner_said=stripped,
            correct=target,
            category="grammar",
            subtype=_subtype_for_skill(rule_id),
            span=span,
            rule_id=rule_id,
            explanation_en=note,
            severity="meaning_ok",
        )
        return AnswerEvaluation(
            kind="incorrect",
            correct=False,
            errors=(error,),
            needs_llm_check=False,
            checked_by="code",
        )

    # Not an exact match and not a known wrong answer: let the LLM mistake engine inspect it.
    return AnswerEvaluation(
        kind="open",
        correct=None,
        needs_llm_check=True,
        checked_by="code",
    )


def evaluation_from_drill_verdict(
    verdict: DrillVerdict,
    *,
    expected: Sequence[str],
    wrong_answers: Sequence[str],
    common_errors: Sequence[CommonError],
    skill_spec: SkillItemSpec | None,
    session_id: str,
    exercise_id: str | None,
    source: ErrorSource,
    error_id_factory: Callable[[], str],
) -> AnswerEvaluation:
    """Turn a phoneme verdict into an evaluation.

    The heard sentence is one of the candidates, so the code-first comparison gives the right
    correct or known-wrong record (with its curated rule) without a second implementation.
    An unsure verdict is neither right nor wrong: it scores nothing and records no error.
    """
    if verdict.kind == "unsure":
        return AnswerEvaluation(
            kind="unsure",
            correct=None,
            checked_by="phoneme",
            heard=verdict.heard,
            target=verdict.target,
        )
    code_eval = evaluate_answer_in_code(
        learner_text=verdict.heard,
        expected=expected,
        wrong_answers=wrong_answers,
        common_errors=common_errors,
        skill_spec=skill_spec,
        session_id=session_id,
        exercise_id=exercise_id,
        source=source,
        error_id_factory=error_id_factory,
    )
    return replace(code_eval, checked_by="phoneme", heard=verdict.heard, target=verdict.target)


def sanitize_llm_mistakes(
    reply: MistakeCheckReply,
    *,
    session_id: str,
    exercise_id: str | None,
    source: ErrorSource,
    valid_skills: Mapping[str, SkillItemSpec],
    error_id_factory: Callable[[], str],
) -> AnswerEvaluation:
    """Convert an LLM ``MistakeCheckReply`` into a validated ``AnswerEvaluation``.

    Every ``rule_id`` is checked against ``valid_skills``; unknown ids become ``None`` with no
    explanation (never invent a rule). Valid ``rule_id``s get their explanation from the curated
    skill item's ``rule_en``.
    """
    if reply.needs_help:
        return AnswerEvaluation(
            kind="help_requested", correct=None, needs_llm_check=False, checked_by="llm"
        )
    if reply.off_topic:
        return AnswerEvaluation(
            kind="off_topic", correct=None, needs_llm_check=False, checked_by="llm"
        )
    if reply.answered_in_english:
        return AnswerEvaluation(
            kind="answered_in_english", correct=False, needs_llm_check=False, checked_by="llm"
        )

    records: list[ErrorRecord] = []
    for item in reply.errors:
        spec = valid_skills.get(item.rule_id) if item.rule_id is not None else None
        curated_rule_id = spec.skill_id if spec is not None else None
        explanation = _concise_rule_explanation(spec) if spec is not None else None
        span = (
            Span(wrong=item.span_wrong, right=item.span_right)
            if item.span_wrong is not None and item.span_right is not None
            else compute_diff_span(item.learner_said, item.correct)
        )
        records.append(
            ErrorRecord(
                error_id=error_id_factory(),
                session_id=session_id,
                exercise_id=exercise_id,
                source=source,
                learner_said=item.learner_said,
                correct=item.correct,
                category=item.category,
                subtype=item.subtype,
                span=span,
                rule_id=curated_rule_id,
                explanation_en=explanation,
                severity=item.severity,
            )
        )

    is_correct = reply.is_correct and not records
    return AnswerEvaluation(
        kind="correct" if is_correct else "incorrect",
        correct=is_correct,
        errors=tuple(records),
        needs_llm_check=False,
        checked_by="llm",
    )
