from datetime import UTC, date, datetime

import pytest

from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import (
    SqlErrorRepository,
    SqlFactRepository,
    SqlLearnerRepository,
    SqlPatternRepository,
    SqlSessionSummaryRepository,
    SqlSkillStateRepository,
)
from app.domain.patterns import pattern_id_for
from app.domain.schemas import (
    ErrorRecord,
    Learner,
    Levels,
    Pattern,
    SessionSummary,
    SkillState,
    StoppedAt,
)
from app.ports.repositories import AlreadyExistsError, NotFoundError

NOW = datetime(2026, 12, 9, 10, 30, tzinfo=UTC)
A = "u-a"
B = "u-b"


def learner(learner_id: str) -> Learner:
    return Learner(
        learner_id=learner_id,
        native_language="en",
        goals=("speak naturally at work", "Käse bestellen 🧀"),
        interests=("cars",),
        levels=Levels(speaking="A2", pronunciation=0.62),
    )


def error(error_id: str = "err-1", **overrides: object) -> ErrorRecord:
    base: dict[str, object] = {
        "error_id": error_id,
        "session_id": "s-1",
        "exercise_id": "ex-1",
        "source": "speech",
        "learner_said": "Ich habe ein Hund.",
        "correct": "Ich habe einen Hund.",
        "category": "grammar",
        "subtype": "case.accusative.article",
        "span": {"wrong": "ein", "right": "einen"},
        "rule_id": "grammar.accusative.articles",
        "explanation_en": "masculine ein becomes einen.",
        "severity": "meaning_ok",
    }
    base.update(overrides)
    return ErrorRecord.model_validate(base)


def pattern(pattern_id: str = "pat-1") -> Pattern:
    return Pattern(
        pattern_id=pattern_id,
        description="d",
        count=3,
        first_seen=date(2026, 12, 1),
        last_seen=date(2026, 12, 5),
        correct_streak_sessions=2,
        seen_in_free_talk=True,
        status="improving",
        rule_id="grammar.accusative.articles",
        category="grammar",
        subtype="case.accusative.article",
        last_closed_session_id="s-3",
    )


@pytest.fixture
def two_learners(session_factory: SessionFactory) -> SessionFactory:
    with session_scope(session_factory) as session:
        repo = SqlLearnerRepository(session)
        repo.create(learner(A), NOW)
        repo.create(learner(B), NOW)
    return session_factory


def test_learner_round_trip(session_factory: SessionFactory) -> None:
    with session_scope(session_factory) as session:
        SqlLearnerRepository(session).create(learner(A), NOW)
    with session_scope(session_factory) as session:
        assert SqlLearnerRepository(session).get(A) == learner(A)


def test_unknown_learner_raises_not_found(session_factory: SessionFactory) -> None:
    with session_scope(session_factory) as session, pytest.raises(NotFoundError):
        SqlLearnerRepository(session).get("nobody")


def test_duplicate_learner_raises_already_exists(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session, pytest.raises(AlreadyExistsError):
        SqlLearnerRepository(session).create(learner(A), NOW)


def test_skill_state_upsert_and_round_trip(two_learners: SessionFactory) -> None:
    first = SkillState(skill_id="s1", mastery=0.4, review_step=2)
    second = SkillState(
        skill_id="s1",
        mastery=0.6,
        last_seen=date(2026, 12, 9),
        next_review=date(2026, 12, 16),
        review_step=3,
    )
    with session_scope(two_learners) as session:
        repo = SqlSkillStateRepository(session)
        repo.save(A, first)
        assert repo.get(A, "s1") == first
        repo.save(A, second)
    with session_scope(two_learners) as session:
        repo = SqlSkillStateRepository(session)
        assert repo.get(A, "s1") == second
        assert repo.list_all(A) == [second]
        assert repo.get(A, "missing") is None


def test_save_for_unknown_learner_raises_not_found(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session, pytest.raises(NotFoundError):
        SqlSkillStateRepository(session).save("nobody", SkillState(skill_id="s1"))
    with session_scope(two_learners) as session, pytest.raises(NotFoundError):
        SqlPatternRepository(session).save("nobody", pattern())


def test_error_round_trip_keeps_span_and_derives_pattern_id(two_learners: SessionFactory) -> None:
    record = error()
    with session_scope(two_learners) as session:
        SqlErrorRepository(session).add(A, record, NOW)
    with session_scope(two_learners) as session:
        (stored,) = SqlErrorRepository(session).list_for_session(A, "s-1")
    assert stored == record.model_copy(update={"pattern_id": pattern_id_for(record)})
    assert stored.learner_said == "Ich habe ein Hund."


def test_error_without_span_or_rule_round_trips(two_learners: SessionFactory) -> None:
    record = error(span=None, rule_id=None, explanation_en=None, exercise_id=None, pattern_id="p-x")
    with session_scope(two_learners) as session:
        SqlErrorRepository(session).add(A, record, NOW)
    with session_scope(two_learners) as session:
        assert list(SqlErrorRepository(session).list_for_pattern(A, "p-x")) == [record]


def test_duplicate_error_id_raises_already_exists(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session:
        SqlErrorRepository(session).add(A, error(), NOW)
    with session_scope(two_learners) as session, pytest.raises(AlreadyExistsError):
        SqlErrorRepository(session).add(A, error(), NOW)


def test_same_error_id_may_exist_for_two_learners(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session:
        repo = SqlErrorRepository(session)
        repo.add(A, error(), NOW)
        repo.add(B, error(), NOW)


def test_error_lookup_by_session_and_pattern(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session:
        repo = SqlErrorRepository(session)
        repo.add(A, error("e1", session_id="s-1"), NOW)
        repo.add(A, error("e2", session_id="s-2"), NOW)
        repo.add(A, error("e3", session_id="s-2", subtype="word.order"), NOW)
        assert [e.error_id for e in repo.list_for_session(A, "s-2")] == ["e2", "e3"]
        derived = pattern_id_for(error())
        assert [e.error_id for e in repo.list_for_pattern(A, derived)] == ["e1", "e2"]


def test_pattern_round_trip_and_update(two_learners: SessionFactory) -> None:
    original = pattern()
    changed = original.model_copy(update={"count": 4, "status": "active"})
    with session_scope(two_learners) as session:
        repo = SqlPatternRepository(session)
        repo.save(A, original)
        assert repo.get(A, "pat-1") == original
        repo.save(A, changed)
    with session_scope(two_learners) as session:
        repo = SqlPatternRepository(session)
        assert repo.list_all(A) == [changed]
        assert repo.get(A, "nope") is None


def test_session_summary_round_trip_and_recent_order(two_learners: SessionFactory) -> None:
    older = SessionSummary(session_id="s-1", date=date(2026, 12, 1), wins=("ö klingt gut",))
    newer = SessionSummary(
        session_id="s-2",
        date=date(2026, 12, 8),
        taught=("A1-akk-01",),
        stopped_at=StoppedAt(lesson_id="A1-akk-01", phase="speaking_drill", exercise_id="ex-3"),
        mood="motivated",
    )
    with session_scope(two_learners) as session:
        repo = SqlSessionSummaryRepository(session)
        repo.add(A, older)
        repo.add(A, newer)
    with session_scope(two_learners) as session:
        repo = SqlSessionSummaryRepository(session)
        assert repo.list_recent(A, 5) == [newer, older]
        assert repo.list_recent(A, 1) == [newer]
        assert repo.get(A, "s-1") == older
        assert repo.get(A, "zzz") is None
        with pytest.raises(AlreadyExistsError):
            repo.add(A, older)
        with pytest.raises(ValueError, match="limit"):
            repo.list_recent(A, 0)


def test_facts_are_listed_oldest_first_and_deduplicated(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session:
        repo = SqlFactRepository(session)
        repo.add(A, "works as an engineer", NOW)
        repo.add(A, "has a sister in München", NOW)
        repo.add(A, "works as an engineer", NOW)
        assert repo.list_all(A) == ["works as an engineer", "has a sister in München"]
    with session_scope(two_learners) as session, pytest.raises(NotFoundError):
        SqlFactRepository(session).add("nobody", "x", NOW)


def test_learners_never_see_each_others_rows(two_learners: SessionFactory) -> None:
    with session_scope(two_learners) as session:
        SqlSkillStateRepository(session).save(A, SkillState(skill_id="s1", mastery=0.9))
        SqlPatternRepository(session).save(A, pattern())
        SqlErrorRepository(session).add(A, error(), NOW)
        SqlSessionSummaryRepository(session).add(
            A, SessionSummary(session_id="s-1", date=date(2026, 12, 1))
        )
        SqlFactRepository(session).add(A, "fact", NOW)
    with session_scope(two_learners) as session:
        assert SqlSkillStateRepository(session).list_all(B) == []
        assert SqlSkillStateRepository(session).get(B, "s1") is None
        assert SqlPatternRepository(session).list_all(B) == []
        assert SqlPatternRepository(session).get(B, "pat-1") is None
        assert SqlErrorRepository(session).list_for_session(B, "s-1") == []
        assert SqlSessionSummaryRepository(session).list_recent(B, 10) == []
        assert SqlSessionSummaryRepository(session).get(B, "s-1") is None
        assert SqlFactRepository(session).list_all(B) == []


def test_session_scope_rolls_back_on_error(two_learners: SessionFactory) -> None:
    with pytest.raises(RuntimeError), session_scope(two_learners) as session:
        SqlSkillStateRepository(session).save(A, SkillState(skill_id="s1"))
        raise RuntimeError("boom")
    with session_scope(two_learners) as session:
        assert SqlSkillStateRepository(session).list_all(A) == []
