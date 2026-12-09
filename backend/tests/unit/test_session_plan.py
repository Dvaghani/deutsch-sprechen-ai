from datetime import date, timedelta

from app.domain.curriculum import SkillItem
from app.domain.schemas import Pattern, SessionSummary, SkillState, StoppedAt
from app.domain.session_plan import (
    PREREQ_MASTERY,
    plan_session_start,
    select_due_reviews,
    select_new_item,
    select_resume,
    select_warmup,
    warmup_score,
)

TODAY = date(2026, 12, 9)


def pat(pattern_id: str, count: int, days_ago: int = 0, status: str = "active") -> Pattern:
    seen = TODAY - timedelta(days=days_ago)
    return Pattern.model_validate(
        {
            "pattern_id": pattern_id,
            "description": "d",
            "count": count,
            "first_seen": seen - timedelta(days=30),
            "last_seen": seen,
            "status": status,
        }
    )


def skill(skill_id: str, mastery: float = 0.0, due_in: int | None = None) -> SkillState:
    return SkillState(
        skill_id=skill_id,
        mastery=mastery,
        last_seen=TODAY - timedelta(days=3),
        next_review=None if due_in is None else TODAY + timedelta(days=due_in),
    )


def item(
    skill_id: str,
    order: int,
    prerequisites: tuple[str, ...] = (),
    level: str = "A1",
) -> SkillItem:
    return SkillItem.model_validate(
        {
            "skill_id": skill_id,
            "level": level,
            "order": order,
            "prerequisites": prerequisites,
            "title": skill_id,
        }
    )


def summary(session_id: str, day: date, stopped: str | None) -> SessionSummary:
    stopped_at = (
        None
        if stopped is None
        else StoppedAt(lesson_id=stopped, phase="speaking_drill", exercise_id="ex-1")
    )
    return SessionSummary(session_id=session_id, date=day, stopped_at=stopped_at)


# --- resume ---


def test_resume_is_none_without_sessions() -> None:
    assert select_resume([]) is None


def test_resume_uses_the_most_recent_session_regardless_of_input_order() -> None:
    older = summary("s-1", date(2026, 12, 1), "old")
    newer = summary("s-2", date(2026, 12, 8), "new")
    assert select_resume([newer, older]) == newer.stopped_at
    assert select_resume([older, newer]) == newer.stopped_at


def test_resume_same_day_uses_the_higher_session_id() -> None:
    a = summary("s-1", date(2026, 12, 8), "a")
    b = summary("s-2", date(2026, 12, 8), "b")
    assert select_resume([b, a]) == b.stopped_at


def test_resume_is_none_when_last_session_finished_cleanly() -> None:
    assert select_resume([summary("s-1", date(2026, 12, 8), None)]) is None


# --- warm-up ---


def test_warmup_empty_without_patterns() -> None:
    assert select_warmup([], TODAY) == ()


def test_warmup_returns_what_exists_below_three() -> None:
    assert [p.pattern_id for p in select_warmup([pat("a", 1), pat("b", 5)], TODAY)] == ["b", "a"]


def test_warmup_takes_top_three_by_count_times_recency() -> None:
    patterns = [pat("old-big", 20, days_ago=70), pat("a", 4), pat("b", 6), pat("c", 5), pat("d", 1)]
    assert [p.pattern_id for p in select_warmup(patterns, TODAY)] == ["b", "c", "a"]


def test_warmup_score_halves_every_seven_days() -> None:
    assert warmup_score(pat("a", 8, days_ago=7), TODAY) == 4.0
    assert warmup_score(pat("a", 8, days_ago=14), TODAY) == 2.0


def test_warmup_score_treats_future_last_seen_as_today() -> None:
    assert warmup_score(pat("a", 8, days_ago=-3), TODAY) == 8.0


def test_recent_pattern_can_outrank_a_bigger_old_one() -> None:
    patterns = [pat("big-old", 10, days_ago=14), pat("small-new", 5, days_ago=0)]
    assert select_warmup(patterns, TODAY)[0].pattern_id == "small-new"


def test_warmup_excludes_resolved_but_keeps_improving() -> None:
    patterns = [pat("done", 99, status="resolved"), pat("mid", 1, status="improving")]
    assert [p.pattern_id for p in select_warmup(patterns, TODAY)] == ["mid"]


def test_warmup_ties_break_by_last_seen_then_pattern_id() -> None:
    # equal score: 2 * 0.5**0 == 1 * ... use identical count and age for the id tie-break
    same = [pat("b", 3), pat("a", 3)]
    assert [p.pattern_id for p in select_warmup(same, TODAY)] == ["a", "b"]
    # equal score (8 at 0 days vs 16 at 7 days), more recent last_seen first
    tie = [pat("older", 16, days_ago=7), pat("newer", 8, days_ago=0)]
    assert warmup_score(tie[0], TODAY) == warmup_score(tie[1], TODAY)
    assert [p.pattern_id for p in select_warmup(tie, TODAY)] == ["newer", "older"]


# --- due reviews ---


def test_due_includes_today_and_overdue_but_not_future_or_unscheduled() -> None:
    states = [
        skill("today", due_in=0),
        skill("overdue", due_in=-2),
        skill("future", due_in=1),
        SkillState(skill_id="never"),
    ]
    assert [s.skill_id for s in select_due_reviews(states, TODAY)] == ["overdue", "today"]


def test_due_ties_break_by_lowest_mastery_then_id() -> None:
    states = [
        skill("b", mastery=0.5, due_in=-1),
        skill("a", mastery=0.5, due_in=-1),
        skill("c", mastery=0.1, due_in=-1),
    ]
    assert [s.skill_id for s in select_due_reviews(states, TODAY)] == ["c", "a", "b"]


def test_due_is_empty_without_states() -> None:
    assert select_due_reviews([], TODAY) == ()


# --- new item ---


def test_new_item_is_none_for_empty_curriculum() -> None:
    assert select_new_item([], {}) is None


def test_first_item_without_prerequisites_is_new_for_a_fresh_learner() -> None:
    curriculum = [item("b", 2), item("a", 1)]
    chosen = select_new_item(curriculum, {})
    assert chosen is not None
    assert chosen.skill_id == "a"


def test_prerequisite_without_state_counts_as_zero_mastery() -> None:
    assert select_new_item([item("b", 2, prerequisites=("a",))], {}) is None


def test_prerequisite_boundary_is_inclusive_at_point_seven() -> None:
    curriculum = [item("b", 2, prerequisites=("a",))]
    assert PREREQ_MASTERY == 0.7
    just_below = {"a": skill("a", mastery=0.69)}
    exact = {"a": skill("a", mastery=0.7)}
    assert select_new_item(curriculum, just_below) is None
    chosen = select_new_item(curriculum, exact)
    assert chosen is not None
    assert chosen.skill_id == "b"


def test_all_prerequisites_must_be_met() -> None:
    curriculum = [item("c", 3, prerequisites=("a", "b"))]
    states = {"a": skill("a", 0.9), "b": skill("b", 0.5)}
    assert select_new_item(curriculum, states) is None


def test_started_items_are_skipped_and_the_next_qualifying_one_is_chosen() -> None:
    curriculum = [item("a", 1), item("b", 2, prerequisites=("a",)), item("c", 3, ("zzz",))]
    states = {"a": skill("a", 0.8)}
    chosen = select_new_item(curriculum, states)
    assert chosen is not None
    assert chosen.skill_id == "b"


def test_item_practised_but_still_at_zero_mastery_counts_as_started() -> None:
    state = SkillState(skill_id="a", mastery=0.0, last_seen=TODAY)
    assert select_new_item([item("a", 1)], {"a": state}) is None


def test_untouched_state_at_zero_is_not_started() -> None:
    chosen = select_new_item([item("a", 1)], {"a": SkillState(skill_id="a")})
    assert chosen is not None


def test_new_item_is_none_when_everything_is_started() -> None:
    assert select_new_item([item("a", 1)], {"a": skill("a", 0.2)}) is None


def test_max_level_filters_out_harder_items() -> None:
    curriculum = [item("hard", 1, level="B1"), item("easy", 2, level="A2")]
    chosen = select_new_item(curriculum, {}, max_level="A2")
    assert chosen is not None
    assert chosen.skill_id == "easy"
    assert select_new_item([item("hard", 1, level="B1")], {}, max_level="A2") is None


def test_curriculum_order_ties_break_by_skill_id() -> None:
    chosen = select_new_item([item("b", 1), item("a", 1)], {})
    assert chosen is not None
    assert chosen.skill_id == "a"


# --- whole plan ---


def test_plan_for_a_brand_new_learner() -> None:
    plan = plan_session_start(
        today=TODAY,
        sessions=[],
        patterns=[],
        skill_states=[],
        curriculum=[item("a", 1)],
    )
    assert plan.resume is None
    assert plan.warmup == ()
    assert plan.due_reviews == ()
    assert plan.new_item is not None
    assert plan.new_item.skill_id == "a"


def test_plan_combines_all_four_parts() -> None:
    plan = plan_session_start(
        today=TODAY,
        sessions=[summary("s-1", date(2026, 12, 8), "A1-akk-01")],
        patterns=[pat("p1", 4), pat("p2", 2), pat("p3", 9), pat("p4", 1)],
        skill_states=[skill("a", 0.8, due_in=-1), skill("b", 0.9, due_in=5)],
        curriculum=[item("a", 1), item("c", 2, prerequisites=("a",))],
    )
    assert plan.resume is not None
    assert plan.resume.lesson_id == "A1-akk-01"
    assert [p.pattern_id for p in plan.warmup] == ["p3", "p1", "p2"]
    assert [s.skill_id for s in plan.due_reviews] == ["a"]
    assert plan.new_item is not None
    assert plan.new_item.skill_id == "c"
