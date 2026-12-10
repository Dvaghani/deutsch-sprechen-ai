"""Unit tests for the pure-domain lesson conductor state machine."""

from datetime import UTC, date, datetime

from app.adapters.llm.prompts import FilePromptLoader
from app.domain.conductor import (
    DIALOGUE_LISTEN_FIRST_NOTE,
    DRILL_STREAK_TO_PASS,
    NEXT_STEP_STAY,
    TUTOR_TURN_PROMPT_ID,
    ConductorState,
    EndSessionAction,
    LessonPhasePlan,
    RequestAdvanceAction,
    ShowBlockAction,
    advance_conductor,
    build_lesson_phase_plan,
    build_turn_briefing,
    correction_policy_for,
    format_next_step,
    initial_conductor_state,
    scripted_fallback_say,
)
from app.domain.content import LessonBundle
from app.domain.level_guard import check_tutor_speech
from app.domain.mistake_engine import AnswerEvaluation
from app.domain.schemas import ErrorRecord, Pattern, StoppedAt
from app.domain.session_plan import SessionPlan
from app.domain.speech_markup import narration_style_issues
from app.settings import Settings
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


def test_unsure_speech_check_does_not_advance_count_an_attempt_or_break_the_streak() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(
        update={"phase": "drill", "phase_correct_streak": 2, "item_attempts": 1}
    )
    unsure = AnswerEvaluation(
        kind="unsure",
        correct=None,
        checked_by="phoneme",
        heard="Ich sehe der Hund.",
        target="Ich sehe den Hund.",
    )
    res = advance_conductor(plan, state, unsure, [RequestAdvanceAction(reason="skip")], now=NOW)
    assert res.state.phase == "drill"
    assert res.state.item_index == 0
    assert res.state.item_attempts == 1
    assert res.state.phase_correct_streak == 2
    assert res.state.phase_error_count == 0
    assert res.state.session_error_count == 0
    assert res.practice_outcome is None


def test_unsure_briefing_forbids_calling_the_answer_wrong_and_asks_to_repeat() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "drill"})
    unsure = AnswerEvaluation(
        kind="unsure",
        correct=None,
        checked_by="phoneme",
        heard="Ich sehe der Hund.",
        target="Ich sehe den Hund.",
    )
    text = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="Ich sehe den Hund.",
        evaluation=unsure,
        active_patterns=(),
        skill_specs=(),
    )["evaluation"]
    assert "Result: unsure (checked by: phoneme)" in text
    assert "'Ich sehe der Hund.'" in text
    assert "'Ich sehe den Hund.'" in text
    assert "Do NOT say the answer was wrong" in text
    assert "say it once more" in text


def test_phoneme_incorrect_briefing_names_what_was_heard_and_asks_for_the_whole_sentence() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "drill"})
    wrong = AnswerEvaluation(
        kind="incorrect",
        correct=False,
        checked_by="phoneme",
        heard="Ich sehe der Hund.",
        target="Ich sehe den Hund.",
    )
    text = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="Ich sehe den Hund.",
        evaluation=wrong,
        active_patterns=(),
        skill_specs=(),
    )["evaluation"]
    assert "Heard by the pronunciation checker: 'Ich sehe der Hund.'" in text
    # The repeat request defers to the correction policy (A1 first try: self-correct first);
    # an unconditional "give the correction" contradicted it and slowed the reply by ~1 s.
    assert "Follow the correction policy" in text
    assert "ask the learner to say it once" in text


def test_unsure_fallback_asks_did_you_mean_with_the_target_as_a_whole_german_sentence() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "drill"})
    unsure = AnswerEvaluation(
        kind="unsure",
        correct=None,
        checked_by="phoneme",
        heard="Ich sehe der Hund.",
        target="Ich sehe den Hund",
    )
    say = scripted_fallback_say(plan, state, unsure)
    assert say == (
        "I'm not quite sure what I heard. Did you mean this? {de:Ich sehe den Hund.} "
        "Please say it once more."
    )
    guard = check_tutor_speech(say, frozenset({"ich", "sehe", "den", "hund"}))
    assert guard.ok
    assert not narration_style_issues(say)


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


def test_check_cards_carry_learner_facing_text_not_tutor_instructions() -> None:
    b = _sample_bundle()
    pat = Pattern(
        pattern_id="pat-greeting",
        description="Recurring grammar error: greeting.willkommen",
        count=3,
        first_seen=TODAY,
        last_seen=TODAY,
        subtype="greeting.willkommen",
    )
    session_plan = SessionPlan(resume=None, warmup=(pat,), due_reviews=(), new_item=None)
    plan = build_lesson_phase_plan(b.lesson, b.exercises, session_plan)

    warm = plan.phases["warmup"].items[0]
    assert warm.learner_title == "Greeting willkommen"
    assert warm.learner_prompt == "Say one short German sentence that uses this."
    for phase in plan.phases.values():
        for item in phase.items:
            card = f"{item.learner_title} {item.learner_prompt}"
            assert "Recurring grammar error" not in card
            assert "Ask the learner" not in card


def test_active_check_card_names_its_kind_and_uses_learner_text() -> None:
    from app.services.live_session import _resolve_active_check

    b = _sample_bundle()
    pat = Pattern(
        pattern_id="pat-question",
        description="Recurring grammar error: question.formal-w-question",
        count=2,
        first_seen=TODAY,
        last_seen=TODAY,
        subtype="question.formal-w-question",
    )
    plan = build_lesson_phase_plan(
        b.lesson,
        b.exercises,
        SessionPlan(resume=None, warmup=(pat,), due_reviews=(), new_item=None),
    )
    state = initial_conductor_state("s-1", plan)

    warm = _resolve_active_check(plan, state)
    assert warm is not None
    assert (warm.kind, warm.title) == ("warmup", "Formal W-question")

    drill = _resolve_active_check(plan, state.model_copy(update={"phase": "drill"}))
    assert drill is not None
    assert drill.kind == "drill"
    assert drill.title == plan.phases["drill"].items[0].learner_title

    assert _resolve_active_check(plan, state.model_copy(update={"phase": "present"})) is None


# --- Next step briefing (the tutor must lead into what the brain does next) -----------------


def _drill_state_and_plan(item_index: int = 0) -> tuple[LessonPhasePlan, ConductorState]:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(
        update={"phase": "drill", "item_index": item_index}
    )
    return plan, state


def _next_step(
    plan: LessonPhasePlan,
    state: ConductorState,
    evaluation: AnswerEvaluation | None,
    *,
    is_opening: bool = False,
) -> str:
    preview = advance_conductor(plan, state, evaluation, (), now=NOW, is_opening=is_opening)
    return format_next_step(plan, state, preview, is_opening=is_opening)


def test_next_step_names_the_upcoming_item_when_a_correct_answer_advances() -> None:
    plan, state = _drill_state_and_plan()
    correct = AnswerEvaluation(kind="correct", correct=True, checked_by="code")
    upcoming = plan.phases["drill"].items[1]

    text = _next_step(plan, state, correct)

    assert f"Item id: {upcoming.item_id}" in text
    assert "moves on to the next item" in text
    assert "Do not ask the old item again" in text
    assert "do NOT reveal" in text


def test_next_step_names_the_new_phase_goal_when_the_phase_changes() -> None:
    plan, _ = _drill_state_and_plan()
    state = _drill_state_and_plan(item_index=len(plan.phases["drill"].items) - 1)[1]
    correct = AnswerEvaluation(kind="correct", correct=True, checked_by="code")
    next_phase = advance_conductor(plan, state, correct, (), now=NOW).state.phase

    text = _next_step(plan, state, correct)

    assert "moves on now" in text
    assert plan.phase_spec(next_phase).goal in text


def test_next_step_says_stay_when_the_answer_was_wrong() -> None:
    plan, state = _drill_state_and_plan()
    wrong = AnswerEvaluation(kind="incorrect", correct=False, checked_by="code")

    text = _next_step(plan, state, wrong)

    assert text == NEXT_STEP_STAY
    assert "one clear question or request" in text


def test_next_step_says_goodbye_without_a_new_question_when_the_lesson_ends() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(update={"phase": "wrap_up"})

    text = _next_step(plan, state, None)

    assert "ends the lesson" in text
    assert "Do not ask a new question" in text


def test_next_step_on_the_opening_turn_greets_then_asks_the_current_item() -> None:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan)

    text = _next_step(plan, state, None, is_opening=True)

    assert "Greet the learner briefly" in text
    assert "ask for the current item" in text


def test_tutor_turn_prompt_renders_with_the_briefing_including_next_step() -> None:
    plan, state = _drill_state_and_plan()
    briefing = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="Ich sehe den Hund.",
        evaluation=None,
        active_patterns=(),
        skill_specs=(),
        next_step="NEXT-STEP-MARKER",
    )
    template = FilePromptLoader(Settings(_env_file=None).prompts_dir).load(TUTOR_TURN_PROMPT_ID)

    rendered = template.render(briefing)  # raises on a missing or unused variable

    assert "NEXT-STEP-MARKER" in rendered
    assert "Next step (decided by the brain):" in rendered
    assert "{{" not in rendered


def test_briefing_defaults_to_staying_on_the_item() -> None:
    plan, state = _drill_state_and_plan()
    briefing = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="",
        evaluation=None,
        active_patterns=(),
        skill_specs=(),
    )
    assert briefing["next_step"] == NEXT_STEP_STAY


# --- Dialogue steps: listen first, then say it ---------------------------------------------


def _present_state(item_index: int) -> tuple[LessonPhasePlan, ConductorState]:
    b = _sample_bundle()
    plan = build_lesson_phase_plan(b.lesson, b.exercises)
    state = initial_conductor_state("s-1", plan).model_copy(
        update={"phase": "present", "item_index": item_index}
    )
    return plan, state


def test_current_item_with_a_dialogue_block_tells_the_learner_to_listen_first() -> None:
    plan, state = _present_state(item_index=1)  # slide-1 carries the dialogue block

    briefing = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="",
        evaluation=None,
        active_patterns=(),
        skill_specs=(),
    )

    assert DIALOGUE_LISTEN_FIRST_NOTE in briefing["current_item"]
    assert "Listen to the conversation" in briefing["current_item"]
    assert "do not read the dialogue aloud yourself" in briefing["current_item"]


def test_current_item_without_a_dialogue_block_has_no_listen_first_note() -> None:
    plan, state = _present_state(item_index=0)

    briefing = build_turn_briefing(
        plan=plan,
        state=state,
        learner_text="",
        evaluation=None,
        active_patterns=(),
        skill_specs=(),
    )

    assert DIALOGUE_LISTEN_FIRST_NOTE not in briefing["current_item"]


def test_next_step_into_a_dialogue_item_carries_the_listen_first_note() -> None:
    plan, state = _present_state(item_index=0)
    correct = AnswerEvaluation(kind="correct", correct=True, checked_by="code")

    text = _next_step(plan, state, correct)

    assert "Item id: slide-1" in text
    assert DIALOGUE_LISTEN_FIRST_NOTE in text
