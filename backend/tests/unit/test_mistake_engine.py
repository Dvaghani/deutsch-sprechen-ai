"""Unit tests for code-first answer evaluation and LLM mistake sanitization."""

from app.domain.content import CommonError
from app.domain.mistake_engine import (
    DetectedError,
    MistakeCheckReply,
    compute_diff_span,
    evaluate_answer_in_code,
    is_help_request,
    looks_like_english_answer,
    sanitize_llm_mistakes,
)
from tests.content_builders import skill


def _next_id() -> str:
    return "err-test-1"


def test_code_first_matches_exact_answer_without_llm() -> None:
    spec = skill("grammar.accusative.articles", order=120)
    ev = evaluate_answer_in_code(
        learner_text="ich sehe den hund",
        expected=("Ich sehe den Hund.",),
        wrong_answers=("Ich sehe der Hund.",),
        common_errors=(),
        skill_spec=spec,
        session_id="s-1",
        exercise_id="ex-1",
        source="speech",
        error_id_factory=_next_id,
    )
    assert ev.kind == "correct"
    assert ev.correct is True
    assert ev.matched_expected == "Ich sehe den Hund."
    assert not ev.needs_llm_check
    assert ev.checked_by == "code"


def test_code_first_catches_known_wrong_answer_and_builds_error_record() -> None:
    spec = skill("grammar.accusative.articles", order=120)
    common = (
        CommonError(
            wrong="Ich sehe der Hund.",
            right="Ich sehe den Hund.",
            note_en="Hund is masculine, so der becomes den.",
        ),
    )
    ev = evaluate_answer_in_code(
        learner_text="Ich sehe der Hund",
        expected=("Ich sehe den Hund.",),
        wrong_answers=("Ich sehe der Hund.",),
        common_errors=common,
        skill_spec=spec,
        session_id="s-1",
        exercise_id="ex-1",
        source="text",
        error_id_factory=_next_id,
    )
    assert ev.kind == "incorrect"
    assert ev.correct is False
    assert not ev.needs_llm_check
    assert len(ev.errors) == 1
    err = ev.errors[0]
    assert err.rule_id == "grammar.accusative.articles"
    assert err.span is not None
    assert (err.span.wrong, err.span.right) == ("der", "den")


def test_code_first_handles_empty_help_and_unknown_answers() -> None:
    spec = skill("grammar.accusative.articles", order=120)

    empty = evaluate_answer_in_code(
        learner_text="   ",
        expected=("Ich sehe den Hund.",),
        wrong_answers=(),
        common_errors=(),
        skill_spec=spec,
        session_id="s-1",
        exercise_id="ex-1",
        source="text",
        error_id_factory=_next_id,
    )
    assert empty.kind == "empty"
    assert not empty.needs_llm_check

    help_ev = evaluate_answer_in_code(
        learner_text="I don't understand",
        expected=("Ich sehe den Hund.",),
        wrong_answers=(),
        common_errors=(),
        skill_spec=spec,
        session_id="s-1",
        exercise_id="ex-1",
        source="text",
        error_id_factory=_next_id,
    )
    assert help_ev.kind == "help_requested"
    assert not help_ev.needs_llm_check

    unmatched = evaluate_answer_in_code(
        learner_text="Ich habe einen kleinen Hund.",
        expected=("Ich sehe den Hund.",),
        wrong_answers=("Ich sehe der Hund.",),
        common_errors=(),
        skill_spec=spec,
        session_id="s-1",
        exercise_id="ex-1",
        source="text",
        error_id_factory=_next_id,
    )
    assert unmatched.needs_llm_check


def test_sanitize_llm_mistakes_never_allows_invented_rule_id() -> None:
    spec = skill("grammar.accusative.articles", order=120)
    reply = MistakeCheckReply(
        is_correct=False,
        errors=(
            DetectedError(
                learner_said="Ich sehe der Hund.",
                correct="Ich sehe den Hund.",
                category="grammar",
                subtype="case.accusative.article",
                span_wrong="der",
                span_right="den",
                rule_id="grammar.accusative.articles",
                severity="meaning_ok",
            ),
            DetectedError(
                learner_said="Ich gehe Haus.",
                correct="Ich gehe nach Hause.",
                category="grammar",
                subtype="preposition.missing",
                rule_id="grammar.invented.fake_rule",
                severity="meaning_unclear",
            ),
        ),
    )
    counter = iter(("err-1", "err-2"))
    ev = sanitize_llm_mistakes(
        reply,
        session_id="s-1",
        exercise_id=None,
        source="speech",
        valid_skills={spec.skill_id: spec},
        error_id_factory=lambda: next(counter),
    )
    assert ev.kind == "incorrect"
    assert ev.correct is False
    assert len(ev.errors) == 2
    assert ev.errors[0].rule_id == "grammar.accusative.articles"
    assert ev.errors[0].explanation_en is not None
    # Invented rule_id is stripped to None with no invented explanation.
    assert ev.errors[1].rule_id is None
    assert ev.errors[1].explanation_en is None


def test_helpers_help_english_and_diff_span() -> None:
    assert is_help_request("keine Ahnung")
    assert looks_like_english_answer("I see the dog", frozenset({"ich", "sehe", "den", "hund"}))
    assert not looks_like_english_answer(
        "Ich sehe den Hund.", frozenset({"ich", "sehe", "den", "hund"})
    )
    span = compute_diff_span("Ich habe ein Hund.", "Ich habe einen Hund.")
    assert span is not None
    assert (span.wrong, span.right) == ("ein", "einen")
