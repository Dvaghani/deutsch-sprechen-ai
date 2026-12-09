from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.mastery import (
    GAIN_DRILL_GUIDED,
    GAIN_FREE_TALK,
    LAST_LADDER_STEP,
    REVIEW_LADDER_DAYS,
    PracticeContext,
    PracticeOutcome,
    apply_outcome,
    apply_outcomes,
    interval_days,
    new_skill_state,
)
from app.domain.schemas import SkillState

TODAY = date(2026, 12, 9)
SKILL = "grammar.accusative.articles"


def outcome(
    *,
    correct: bool = True,
    context: PracticeContext = "drill",
    hint_used: bool = False,
    skill_id: str = SKILL,
) -> PracticeOutcome:
    return PracticeOutcome(
        skill_id=skill_id,
        correct=correct,
        context=context,
        hint_used=hint_used,
        at=datetime(2026, 12, 9, 10, 0, tzinfo=UTC),
        session_id="s-1",
    )


def state(mastery: float = 0.0, step: int = 0) -> SkillState:
    return SkillState(skill_id=SKILL, mastery=mastery, review_step=step)


def test_new_skill_starts_at_zero_and_is_unscheduled() -> None:
    fresh = new_skill_state(SKILL)
    assert fresh.mastery == 0.0
    assert fresh.review_step == 0
    assert fresh.last_seen is None
    assert fresh.next_review is None


@pytest.mark.parametrize("context", ["drill", "guided"])
def test_correct_in_drill_or_guided_gains_015_of_remaining(context: PracticeContext) -> None:
    updated = apply_outcome(state(0.4), outcome(context=context), TODAY)
    assert updated.mastery == pytest.approx(0.4 + GAIN_DRILL_GUIDED * 0.6)


def test_correct_in_free_talk_gains_025_of_remaining() -> None:
    updated = apply_outcome(state(0.4), outcome(context="free_talk"), TODAY)
    assert updated.mastery == pytest.approx(0.4 + GAIN_FREE_TALK * 0.6)


def test_hint_halves_the_gain() -> None:
    drill = apply_outcome(state(0.0), outcome(hint_used=True), TODAY)
    talk = apply_outcome(state(0.0), outcome(context="free_talk", hint_used=True), TODAY)
    assert drill.mastery == pytest.approx(GAIN_DRILL_GUIDED / 2)
    assert talk.mastery == pytest.approx(GAIN_FREE_TALK / 2)


@pytest.mark.parametrize("context", ["drill", "guided", "free_talk"])
def test_error_removes_30_percent_in_any_context(context: PracticeContext) -> None:
    updated = apply_outcome(state(0.5), outcome(correct=False, context=context), TODAY)
    assert updated.mastery == pytest.approx(0.35)


def test_hint_does_not_soften_an_error() -> None:
    updated = apply_outcome(state(0.5), outcome(correct=False, hint_used=True), TODAY)
    assert updated.mastery == pytest.approx(0.35)


def test_error_at_zero_stays_at_zero() -> None:
    assert apply_outcome(state(0.0), outcome(correct=False), TODAY).mastery == 0.0


def test_mastery_never_exceeds_one() -> None:
    updated = apply_outcome(state(1.0), outcome(context="free_talk"), TODAY)
    assert updated.mastery == 1.0
    mastery = 0.0
    for _ in range(200):
        mastery = apply_outcome(state(mastery), outcome(context="free_talk"), TODAY).mastery
    assert 0.0 <= mastery <= 1.0


def test_unprompted_correct_advances_one_step_and_schedules_by_ladder() -> None:
    updated = apply_outcome(state(step=0), outcome(), TODAY)
    assert updated.review_step == 1
    assert interval_days(updated) == 2
    assert updated.next_review == TODAY + timedelta(days=2)
    assert updated.last_seen == TODAY


def test_ladder_is_capped_at_the_last_step() -> None:
    updated = apply_outcome(state(step=LAST_LADDER_STEP), outcome(), TODAY)
    assert updated.review_step == LAST_LADDER_STEP
    assert updated.next_review == TODAY + timedelta(days=REVIEW_LADDER_DAYS[-1])


def test_ladder_values_are_the_agreed_ones() -> None:
    assert REVIEW_LADDER_DAYS == (1, 2, 4, 7, 14, 30, 60)


def test_prompted_correct_keeps_the_step_but_reschedules() -> None:
    updated = apply_outcome(state(step=3), outcome(hint_used=True), TODAY)
    assert updated.review_step == 3
    assert updated.next_review == TODAY + timedelta(days=7)


def test_error_resets_step_and_reviews_tomorrow() -> None:
    updated = apply_outcome(state(0.8, step=5), outcome(correct=False), TODAY)
    assert updated.review_step == 0
    assert updated.next_review == TODAY + timedelta(days=1)


def test_outcomes_on_the_same_day_apply_in_order() -> None:
    result = apply_outcomes(
        state(step=2),
        [outcome(), outcome(correct=False), outcome()],
        TODAY,
    )
    # step 2 -> 3 -> 0 -> 1; the last outcome decides the schedule
    assert result.review_step == 1
    assert result.next_review == TODAY + timedelta(days=2)


def test_outcome_for_another_skill_is_rejected() -> None:
    with pytest.raises(ValueError, match=r"other\.skill"):
        apply_outcome(state(), outcome(skill_id="other.skill"), TODAY)


def test_outcome_requires_timezone_aware_time() -> None:
    with pytest.raises(ValueError, match="timezone"):
        PracticeOutcome(
            skill_id=SKILL,
            correct=True,
            context="drill",
            at=datetime(2026, 12, 9, 10, 0),
            session_id="s-1",
        )


def test_apply_outcome_does_not_mutate_the_input() -> None:
    original = state(0.4, step=1)
    apply_outcome(original, outcome(), TODAY)
    assert original.mastery == 0.4
    assert original.review_step == 1
