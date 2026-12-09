import pytest
from sqlalchemy import text

from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.domain.content import ContentSyncResult, LessonBundle, SkillItemSpec
from app.ports.repositories import NotFoundError
from tests.content_builders import DEFAULT_EXERCISE_COUNT, bundle, bundle_data, skill

N = DEFAULT_EXERCISE_COUNT


def sync(
    factory: SessionFactory, skills: list[SkillItemSpec], bundles: list[LessonBundle]
) -> ContentSyncResult:
    with session_scope(factory) as session:
        return SqlContentRepository(session).replace_all(skills, bundles)


def counts(factory: SessionFactory, table: str) -> int:
    with session_scope(factory) as session:
        value = session.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()  # noqa: S608  # fixed names
    assert isinstance(value, int)
    return value


def test_round_trip_returns_what_was_stored(session_factory: SessionFactory) -> None:
    spec = skill(
        "grammar.a",
        title="Käse & Größe",
        common_errors=[{"wrong": "ein Hund", "right": "einen Hund", "note_en": "masc."}],
    )
    lesson_bundle = bundle("L1")
    sync(session_factory, [spec], [lesson_bundle])
    with session_scope(session_factory) as session:
        repo = SqlContentRepository(session)
        assert repo.list_skill_items() == (spec,)
        assert repo.get_lesson("L1") == lesson_bundle.lesson
        assert set(repo.list_exercises("L1")) == set(lesson_bundle.exercises)
        assert repo.list_lessons_for_skill("grammar.a") == (lesson_bundle.lesson,)


def test_skill_items_come_back_in_curriculum_order(session_factory: SessionFactory) -> None:
    sync(
        session_factory,
        [skill("grammar.b", order=20), skill("grammar.a", order=10), skill("grammar.c", order=5)],
        [],
    )
    with session_scope(session_factory) as session:
        ids = [s.skill_id for s in SqlContentRepository(session).list_skill_items()]
    assert ids == ["grammar.c", "grammar.a", "grammar.b"]


def test_exercises_come_back_easiest_first(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill()], [bundle("L1")])
    with session_scope(session_factory) as session:
        levels = [e.difficulty for e in SqlContentRepository(session).list_exercises("L1")]
    assert levels == sorted(levels)


def test_unknown_lesson_raises_not_found(session_factory: SessionFactory) -> None:
    with session_scope(session_factory) as session, pytest.raises(NotFoundError):
        SqlContentRepository(session).get_lesson("nope")


def test_unknown_lookups_return_empty(session_factory: SessionFactory) -> None:
    with session_scope(session_factory) as session:
        repo = SqlContentRepository(session)
        assert repo.list_exercises("nope") == ()
        assert repo.list_lessons_for_skill("nope") == ()
        assert repo.list_skill_items() == ()


def test_lessons_for_skill_include_only_lessons_teaching_it(
    session_factory: SessionFactory,
) -> None:
    both = bundle("L1", skill_ids=("grammar.a", "grammar.b"))
    only_b = bundle("L2", skill_ids=("grammar.b",))
    sync(
        session_factory, [skill("grammar.a", order=1), skill("grammar.b", order=2)], [both, only_b]
    )
    with session_scope(session_factory) as session:
        repo = SqlContentRepository(session)
        assert [x.lesson_id for x in repo.list_lessons_for_skill("grammar.a")] == ["L1"]
        assert [x.lesson_id for x in repo.list_lessons_for_skill("grammar.b")] == ["L1", "L2"]


def test_first_sync_inserts_everything(session_factory: SessionFactory) -> None:
    result = sync(session_factory, [skill()], [bundle("L1")])
    assert (result.skills.inserted, result.lessons.inserted, result.exercises.inserted) == (1, 1, N)
    assert result.changed


def test_second_identical_sync_changes_nothing(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill()], [bundle("L1")])
    result = sync(session_factory, [skill()], [bundle("L1")])
    assert not result.changed
    assert (result.skills.unchanged, result.lessons.unchanged, result.exercises.unchanged) == (
        1,
        1,
        N,
    )


def test_changed_items_are_updated_in_place(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill(title="Old")], [bundle("L1")])
    result = sync(session_factory, [skill(title="New")], [bundle("L1", goal="New goal")])
    assert (result.skills.updated, result.lessons.updated) == (1, 1)
    assert result.exercises.updated == 0
    with session_scope(session_factory) as session:
        repo = SqlContentRepository(session)
        assert repo.list_skill_items()[0].title == "New"
        assert repo.get_lesson("L1").goal == "New goal"


def test_items_missing_from_the_files_are_deleted(session_factory: SessionFactory) -> None:
    sync(
        session_factory, [skill("grammar.a", order=1), skill("grammar.b", order=2)], [bundle("L1")]
    )
    result = sync(session_factory, [skill("grammar.a", order=1)], [bundle("L1", exercise_count=N)])
    assert result.skills.deleted == 1
    assert counts(session_factory, "skill_items") == 1


def test_deleting_a_lesson_removes_its_exercises(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill()], [bundle("L1"), bundle("L2")])
    assert counts(session_factory, "exercises") == 2 * N
    result = sync(session_factory, [skill()], [bundle("L1")])
    assert result.lessons.deleted == 1
    assert counts(session_factory, "exercises") == N
    with session_scope(session_factory) as session, pytest.raises(NotFoundError):
        SqlContentRepository(session).get_lesson("L2")


def test_removed_exercises_of_a_kept_lesson_are_deleted(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill()], [bundle("L1", exercise_count=N + 1)])
    result = sync(session_factory, [skill()], [bundle("L1", exercise_count=N)])
    assert result.exercises.deleted == 1
    assert counts(session_factory, "exercises") == N


def test_syncing_nothing_empties_the_content(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill()], [bundle("L1")])
    result = sync(session_factory, [], [])
    assert (result.skills.deleted, result.lessons.deleted, result.exercises.deleted) == (1, 1, N)
    assert counts(session_factory, "lessons") == 0


def test_two_items_can_swap_their_order(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill("grammar.a", order=10), skill("grammar.b", order=20)], [])
    result = sync(session_factory, [skill("grammar.a", order=20), skill("grammar.b", order=10)], [])
    assert result.skills.updated == 2
    with session_scope(session_factory) as session:
        ids = [s.skill_id for s in SqlContentRepository(session).list_skill_items()]
    assert ids == ["grammar.b", "grammar.a"]


def test_a_failed_sync_rolls_back_completely(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill("grammar.a", order=1)], [])
    clash = [skill("grammar.b", order=5), skill("grammar.c", order=5)]
    with pytest.raises(Exception, match="UNIQUE"):
        sync(session_factory, clash, [bundle("L1")])
    assert counts(session_factory, "skill_items") == 1
    assert counts(session_factory, "lessons") == 0


def test_an_exercise_moved_to_another_lesson_survives_the_old_lesson_being_deleted(
    session_factory: SessionFactory,
) -> None:
    sync(
        session_factory, [skill()], [bundle("L1", exercise_count=N), bundle("L2", exercise_count=N)]
    )
    moved = bundle("L2", exercise_count=N)
    first = moved.exercises[0].model_copy(update={"exercise_id": "L1-ex-0", "lesson_id": "L2"})
    merged = moved.model_copy(update={"exercises": (first, *moved.exercises)})
    result = sync(session_factory, [skill()], [merged])
    assert result.lessons.deleted == 1
    with session_scope(session_factory) as session:
        ids = {e.exercise_id for e in SqlContentRepository(session).list_exercises("L2")}
    assert "L1-ex-0" in ids


def test_topic_vocab_and_blocks_survive_the_database(session_factory: SessionFactory) -> None:
    spec = skill(
        "grammar.a",
        topic="Essen und Trinken",
        vocab=[{"de": "der Käse", "en": "cheese", "picture": "cheese_wedge"}],
    )
    data = bundle_data("L1")
    data["lesson"]["slides"][0]["blocks"] = [
        {"type": "callout", "tone": "tip", "text_en": "Hört auf Käse."}
    ]
    data["exercises"][0]["blocks"] = [
        {"type": "picture_scene", "pictures": [{"picture": "dog", "label_de": "der Hund"}]}
    ]
    stored = LessonBundle.model_validate(data)
    sync(session_factory, [spec], [stored])
    with session_scope(session_factory) as session:
        repo = SqlContentRepository(session)
        assert repo.list_skill_items() == (spec,)
        assert repo.get_lesson("L1") == stored.lesson
        assert set(repo.list_exercises("L1")) == set(stored.exercises)


def test_changing_a_skill_topic_is_an_update(session_factory: SessionFactory) -> None:
    sync(session_factory, [skill(topic="Familie")], [])
    result = sync(session_factory, [skill(topic="Wohnen")], [])
    assert result.skills.updated == 1
