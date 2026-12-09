"""Fast end-to-end check: record practice through the domain rules and repositories, then build
the session-start plan from what is stored."""

from datetime import UTC, date, datetime

from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import (
    SqlErrorRepository,
    SqlLearnerRepository,
    SqlPatternRepository,
    SqlSessionSummaryRepository,
    SqlSkillStateRepository,
)
from app.domain.curriculum import SkillItem
from app.domain.mastery import PracticeOutcome, apply_outcome, new_skill_state
from app.domain.patterns import apply_session_result, pattern_id_for, record_error
from app.domain.schemas import ErrorRecord, Learner, SessionSummary, StoppedAt
from app.domain.session_plan import plan_session_start

LEARNER = "u-1"
SKILL = "grammar.accusative.articles"
NEXT_SKILL = "grammar.dative.articles"
PATTERN_ID = "pat-grammar-case-accusative-article-grammar-accusative-articles"
D1 = date(2026, 12, 7)
D2 = date(2026, 12, 8)
TODAY = date(2026, 12, 9)


def at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)


def outcome(correct: bool, day: date, session_id: str) -> PracticeOutcome:
    return PracticeOutcome(
        skill_id=SKILL, correct=correct, context="drill", at=at(day), session_id=session_id
    )


def mistake(error_id: str, session_id: str) -> ErrorRecord:
    return ErrorRecord(
        error_id=error_id,
        session_id=session_id,
        source="speech",
        learner_said="Ich habe ein Hund.",
        correct="Ich habe einen Hund.",
        category="grammar",
        subtype="case.accusative.article",
        rule_id=SKILL,
        severity="meaning_ok",
    )


def test_plan_is_built_from_stored_errors_outcomes_and_summaries(
    session_factory: SessionFactory,
) -> None:
    with session_scope(session_factory) as session:
        SqlLearnerRepository(session).create(
            Learner(learner_id=LEARNER, native_language="en"), at(D1)
        )

    # Session 1: one error, one correct answer.
    with session_scope(session_factory) as session:
        errors, patterns = SqlErrorRepository(session), SqlPatternRepository(session)
        skills, summaries = SqlSkillStateRepository(session), SqlSessionSummaryRepository(session)
        err = mistake("err-1", "s-1")
        errors.add(LEARNER, err, at(D1))
        patterns.save(LEARNER, record_error(patterns.get(LEARNER, pattern_id_for(err)), err, D1))
        state = apply_outcome(new_skill_state(SKILL), outcome(False, D1, "s-1"), D1)
        state = apply_outcome(state, outcome(True, D1, "s-1"), D1)
        skills.save(LEARNER, state)
        summaries.add(
            LEARNER,
            SessionSummary(
                session_id="s-1",
                date=D1,
                stopped_at=StoppedAt(lesson_id="A1-akk-01", phase="speaking_drill"),
            ),
        )

    # Session 2: two more errors across a closed session, then a correct session close-out.
    with session_scope(session_factory) as session:
        patterns = SqlPatternRepository(session)
        err = mistake("err-2", "s-2")
        SqlErrorRepository(session).add(LEARNER, err, at(D2))
        patterns.save(LEARNER, record_error(patterns.get(LEARNER, pattern_id_for(err)), err, D2))
        SqlSessionSummaryRepository(session).add(
            LEARNER,
            SessionSummary(
                session_id="s-2",
                date=D2,
                stopped_at=StoppedAt(
                    lesson_id="A1-akk-01", phase="guided_practice", exercise_id="ex-9"
                ),
            ),
        )
    with session_scope(session_factory) as session:
        patterns = SqlPatternRepository(session)
        stored = patterns.get(LEARNER, PATTERN_ID)
        assert stored is not None
        assert stored.count == 2
        patterns.save(LEARNER, apply_session_result(stored, "s-3", {"drill": 1}, had_error=False))

    curriculum = [
        SkillItem(skill_id=SKILL, level="A1", order=1, title="Accusative"),
        SkillItem(
            skill_id=NEXT_SKILL,
            level="A1",
            order=2,
            prerequisites=(SKILL,),
            title="Dative",
        ),
    ]
    with session_scope(session_factory) as session:
        plan = plan_session_start(
            today=TODAY,
            sessions=SqlSessionSummaryRepository(session).list_recent(LEARNER, 10),
            patterns=SqlPatternRepository(session).list_all(LEARNER),
            skill_states=SqlSkillStateRepository(session).list_all(LEARNER),
            curriculum=curriculum,
        )

    assert plan.resume == StoppedAt(
        lesson_id="A1-akk-01", phase="guided_practice", exercise_id="ex-9"
    )
    assert [p.count for p in plan.warmup] == [2]
    assert plan.warmup[0].status == "improving"
    assert [s.skill_id for s in plan.due_reviews] == [SKILL]  # error reset it to "due next day"
    assert plan.new_item is None  # accusative mastery is far below 0.7
