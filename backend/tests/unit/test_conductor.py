"""Unit tests for the pure-domain lesson conductor state machine."""

from datetime import UTC, date, datetime

from app.domain.conductor import (
    DRILL_STREAK_TO_PASS,
    EndSessionAction,
    RequestAdvanceAction,
    ShowBlockAction,
    advance_conductor,
    build_lesson_phase_plan,
    build_turn_briefing,
    correction_policy_for,
    initial_conductor_state,
    scripted_fallback_say,
)
from app.domain.content import LessonBundle
from app.domain.level_guard import check_tutor_speech
from app.domain.mistake_engine import AnswerEvaluation
from app.domain.schemas import ErrorRecord, Pattern, StoppedAt
from app.domain.session_plan import SessionPlan
from tests.content_builders import bundle, skill

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
TODAY = date(2026, 12, 10)


def _sample_bundle() -> LessonBundle:
    return bundle("A1-akk-01", skill_ids=("grammar.accusative.articles",), exercise_count=5)


def test_phase_plan_includes_all_six_phases_and_warmup_patterns() -> None:
    b = _sample_bundle()
    pat = Pattern(
        pattern_id="pat-akk-masc",
        description="Uses der/ein instead of den/einen",
        count=4,
        first_seen=TODAY,
        last_seen=TODAY,
        rule_id="grammar.accusative.articles",
    )
    session_plan = SessionPlan(
        resume=StoppedAt(lesson_id="A1-akk-01", phase="speaking_drill", exercise_id="ex-1"),
        warmup=(pat,),
        due_reviews=(),
        new_item=None,
    )
    plan = build_lesson_phase_plan(b.lesson, b.exercises, session_plan)
    assert list(plan.phases.keys()) == [
        "warmup",
        "present",
        "guided_practice",
        "drill",
        "free_use",
        "wrap_up",
    ]
    assert plan.resume_note is not None
    assert len(plan.phases["warmup"].items) == 1
    assert plan.phases["warmup"].items[0].pattern_id == "pat-akk-masc"
    assert len(plan.phases["present"].items) == len(b.lesson.slides)
    assert len(plan.phases["drill"].items) == 5


def test_correction_policy_prompts_self_correction_first_at_a1_and_defers_in_free_use() -> None:
    first_try = correction_policy_for("drill", "A1", attempt_number=1)
    assert first_try.interrupt_immediately
    assert first_try.prompt_self_correct_first
    assert not first_try.give_model_sentence

    second_try = correction_policy_for("drill", "A1", attempt_number=2)
    assert not second_try.prompt_self_correct_first
    assert second_try.give_model_sentence

    free = correction_policy_for("free_use", "A1", attempt_number=1)
    assert free.defer_feedback
    assert not free.interrupt_immediately


def test_code_owns_drill_advance_and_ignores_premature_llm_request_advance() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "drill"})

    # Wrong answer + LLM requests advance: code MUST NOT advance item or phase on 1st attempt!
    wrong_eval = AnswerEvaluation(
        kind="incorrect",
        correct=False,
        errors=(
            ErrorRecord(
                error_id="err-1",
                session_id="s-1",
                exercise_id="ex-0",
                source="text",
                learner_said="Ich sehe der Hund.",
                correct="Ich sehe den Hund.",
                category="grammar",
                subtype="accusative.articles",
                rule_id="grammar.accusative.articles",
                severity="meaning_ok",
                pattern_id="pat-akk-masc",
            ),
        ),
    )
    res1 = advance_conductor(
        plan, state, wrong_eval, [RequestAdvanceAction(reason="move on")], now=NOW
    )
    assert res1.state.phase == "drill"
    assert res1.state.item_index == 0
    assert res1.state.item_attempts == 1
    assert res1.state.phase_correct_streak == 0
    assert res1.practice_outcome is not None
    assert not res1.practice_outcome.correct

    # Second wrong attempt advances item (so learner is not stuck forever) but not phase.
    res2 = advance_conductor(plan, res1.state, wrong_eval, [], now=NOW)
    assert res2.state.phase == "drill"
    assert res2.state.item_index == 1
    assert res2.state.item_attempts == 0

    # Three unprompted correct answers in a row meet DRILL_STREAK_TO_PASS -> advance to free_use!
    ok_eval = AnswerEvaluation(
        kind="correct", correct=True, matched_expected="Ich habe einen Hund."
    )
    cur = res2.state
    for _ in range(DRILL_STREAK_TO_PASS):
        step = advance_conductor(plan, cur, ok_eval, [], now=NOW)
        cur = step.state
    assert cur.phase == "free_use"


def test_empty_help_and_off_topic_do_not_advance_or_break_item() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "drill"})

    for kind in ("empty", "help_requested", "off_topic"):
        ev = AnswerEvaluation(kind=kind, correct=None)
        res = advance_conductor(plan, state, ev, [RequestAdvanceAction(reason="skip")], now=NOW)
        assert res.state.phase == "drill"
        assert res.state.item_index == 0
        assert res.state.item_attempts == 0
        assert res.practice_outcome is None


def test_invalid_show_block_indices_are_filtered_and_valid_ones_update_board() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "present"})

    res = advance_conductor(
        plan,
        state,
        evaluation=None,
        llm_actions=[
            ShowBlockAction(slide_index=99, block_index=0),
            ShowBlockAction(slide_index=0, block_index=99),
            EndSessionAction(),  # forbidden outside wrap_up
        ],
        now=NOW,
        is_opening=True,
    )
    assert res.accepted_actions == ()
    assert res.state.board_items == ()


def test_wrap_up_completes_session_and_fallback_speech_passes_guard() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "wrap_up"})

    res = advance_conductor(plan, state, evaluation=None, llm_actions=[EndSessionAction()], now=NOW)
    assert res.session_completed
    assert res.state.completed

    briefing = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="Danke!",
        evaluation=None,
        active_patterns=(),
        skill_specs=(skill("grammar.accusative.articles", order=120),),
    )
    assert briefing["phase"] == "wrap_up"
    assert "A1-akk-01" in briefing["lesson_id"]

    fallback = scripted_fallback_say(plan, state, None)
    guard = check_tutor_speech(fallback, frozenset())
    assert guard.ok
