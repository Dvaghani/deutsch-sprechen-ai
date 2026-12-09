from typing import Any

from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.content_validation import (
    MIN_DIALOGUES_PER_LESSON,
    MIN_EXERCISE_TYPES_PER_LESSON,
    MIN_EXERCISES_PER_LESSON,
    MIN_LISTEN_EXERCISES_PER_LESSON,
    MIN_SLIDES_PER_LESSON,
    MIN_VOCAB_PER_LESSON,
    ContentIssue,
    ContentReport,
    Sourced,
    format_report,
    validate_content,
)
from tests.content_builders import (
    PICTURE_IDS,
    bundle,
    bundle_data,
    dialogue_block_data,
    exercise_data,
    skill,
    slide_data,
)


def sk(skill_id: str, **overrides: Any) -> Sourced[SkillItemSpec]:
    return Sourced(f"skills/{skill_id}.yaml", skill(skill_id, **overrides))


def lb(lesson_id: str = "L1", **kwargs: Any) -> Sourced[LessonBundle]:
    return Sourced(f"lessons/{lesson_id}.json", bundle(lesson_id, **kwargs))


def run(
    skills: list[Sourced[SkillItemSpec]], bundles: list[Sourced[LessonBundle]]
) -> tuple[ContentIssue, ...]:
    return validate_content(skills, bundles, PICTURE_IDS)


def errors(issues: tuple[ContentIssue, ...]) -> list[str]:
    return [str(i) for i in issues if i.severity == "error"]


def has(issues: tuple[ContentIssue, ...], *parts: str) -> bool:
    return any(all(p in text for p in parts) for text in errors(issues))


def test_valid_content_has_no_issues() -> None:
    assert run([sk("grammar.a")], [lb()]) == ()


def test_the_size_rule_constants() -> None:
    assert (
        MIN_SLIDES_PER_LESSON,
        MIN_EXERCISES_PER_LESSON,
        MIN_VOCAB_PER_LESSON,
        MIN_DIALOGUES_PER_LESSON,
        MIN_LISTEN_EXERCISES_PER_LESSON,
        MIN_EXERCISE_TYPES_PER_LESSON,
    ) == (6, 20, 20, 1, 2, 3)


def test_duplicate_skill_ids_name_both_files() -> None:
    first = Sourced("skills/one.yaml", skill("grammar.a", order=1))
    second = Sourced("skills/two.yaml", skill("grammar.a", order=2))
    issues = run([first, second], [])
    assert has(issues, "skills/one.yaml", "skill_id", "duplicate")
    assert has(issues, "skills/two.yaml", "skill_id", "duplicate")


def test_duplicate_order_is_an_error_for_each_item() -> None:
    issues = run([sk("grammar.a", order=5), sk("grammar.b", order=5)], [])
    assert has(issues, "skills/grammar.a.yaml", "order 5", "grammar.b.yaml")
    assert has(issues, "skills/grammar.b.yaml", "order 5", "grammar.a.yaml")


def test_distinct_orders_are_fine() -> None:
    assert not errors(run([sk("grammar.a", order=1), sk("grammar.b", order=2)], [lb()]))


def test_unknown_prerequisite_is_reported() -> None:
    issues = run([sk("grammar.a", prerequisites=["grammar.missing"])], [])
    assert has(issues, "skills/grammar.a.yaml", "prerequisites", "'grammar.missing'")


def test_prerequisite_of_a_higher_level_is_reported() -> None:
    skills = [
        sk("grammar.a", level="B1", order=1),
        sk("grammar.b", order=2, prerequisites=["grammar.a"]),
    ]
    assert has(run(skills, []), "grammar.b.yaml", "level B1", "above")


def test_prerequisite_of_the_same_or_lower_level_is_fine() -> None:
    skills = [
        sk("grammar.a", order=1),
        sk("grammar.b", level="A2", order=2, prerequisites=["grammar.a"]),
    ]
    assert not errors(run(skills, []))


def test_prerequisite_cycle_is_reported_once_with_its_path() -> None:
    skills = [
        sk("grammar.a", order=1, prerequisites=["grammar.b"]),
        sk("grammar.b", order=2, prerequisites=["grammar.c"]),
        sk("grammar.c", order=3, prerequisites=["grammar.a"]),
    ]
    cycles = [e for e in errors(run(skills, [])) if "cycle" in e]
    assert len(cycles) == 1
    assert "grammar.a -> grammar.b -> grammar.c -> grammar.a" in cycles[0]


def test_self_prerequisite_is_a_cycle() -> None:
    issues = run([sk("grammar.a", prerequisites=["grammar.a"])], [])
    assert has(issues, "cycle", "grammar.a -> grammar.a")


def test_diamond_prerequisites_are_not_a_cycle() -> None:
    skills = [
        sk("grammar.a", order=1),
        sk("grammar.b", order=2, prerequisites=["grammar.a"]),
        sk("grammar.c", order=3, prerequisites=["grammar.a"]),
        sk("grammar.d", order=4, prerequisites=["grammar.b", "grammar.c"]),
    ]
    assert not [e for e in errors(run(skills, [])) if "cycle" in e]


def test_lesson_with_unknown_skill_is_reported() -> None:
    issues = run([sk("grammar.a")], [lb(skill_ids=("grammar.a", "grammar.zzz"))])
    assert has(issues, "lessons/L1.json", "lesson.skill_ids", "'grammar.zzz'")


def test_lesson_below_the_level_of_its_skill_is_reported() -> None:
    issues = run([sk("grammar.a", level="A2")], [lb(level="A1")])
    assert has(issues, "lessons/L1.json", "lesson.level", "A1", "A2")


def test_lesson_above_the_level_of_its_skill_is_allowed() -> None:
    assert not errors(run([sk("grammar.a")], [lb(level="A2")]))


def test_duplicate_lesson_ids_are_reported_for_both_files() -> None:
    first = Sourced("lessons/x.json", bundle("L1"))
    second = Sourced("lessons/y.json", bundle("L1"))
    issues = run([sk("grammar.a")], [first, second])
    assert has(issues, "lessons/x.json", "duplicate lesson_id")
    assert has(issues, "lessons/y.json", "duplicate lesson_id")


def test_exercise_ids_must_be_unique_across_lessons() -> None:
    other = bundle("L2")
    clash = LessonBundle.model_validate(
        {
            "lesson": other.lesson.model_dump(),
            "exercises": [
                {**e.model_dump(), "exercise_id": f"L1-ex-{i}"}
                for i, e in enumerate(other.exercises)
            ],
        }
    )
    issues = run([sk("grammar.a")], [lb(), Sourced("lessons/L2.json", clash)])
    assert has(issues, "lessons/L2.json", "duplicate exercise_id", "'L1-ex-0'")
    assert has(issues, "lessons/L1.json", "duplicate exercise_id", "'L1-ex-0'")


def test_duplicate_exercise_id_inside_one_lesson_is_reported() -> None:
    data = bundle_data()
    data["exercises"][1]["exercise_id"] = data["exercises"][0]["exercise_id"]
    issues = run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])
    assert has(issues, "duplicate exercise_id")


def test_exercise_with_a_foreign_lesson_id_is_reported() -> None:
    data = bundle_data()
    data["exercises"][2]["lesson_id"] = "L9"
    issues = run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])
    assert has(issues, "exercises.2.lesson_id", "'L9'")


def test_exercise_skill_outside_the_lesson_is_reported() -> None:
    data = bundle_data()
    data["exercises"][3]["skill_id"] = "grammar.other"
    issues = run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])
    assert has(issues, "exercises.3.skill_id", "'grammar.other'")


def with_exercise(**overrides: Any) -> list[Sourced[LessonBundle]]:
    data = bundle_data()
    data["exercises"][0] = exercise_data(0, **overrides)
    return [Sourced("lessons/L1.json", LessonBundle.model_validate(data))]


def test_wrong_answer_equal_to_an_expected_answer_is_reported() -> None:
    bundles = with_exercise(
        expected=["Ich habe einen Hund."], wrong_answers=["ich habe einen hund"]
    )
    assert has(run([sk("grammar.a")], bundles), "exercises.0.wrong_answers", "also an expected")


def test_duplicate_expected_answers_are_reported() -> None:
    bundles = with_exercise(
        expected=["Ich habe einen Hund.", "Ich habe einen Hund"], wrong_answers=[]
    )
    assert has(run([sk("grammar.a")], bundles), "exercises.0.expected", "duplicate")


def test_duplicate_wrong_answers_are_reported() -> None:
    bundles = with_exercise(wrong_answers=["Ich habe ein Hund.", "Ich habe ein Hund."])
    assert has(run([sk("grammar.a")], bundles), "exercises.0.wrong_answers", "duplicate")


def test_disjoint_answers_with_umlauts_are_fine() -> None:
    bundles = with_exercise(expected=["Ich möchte Käse."], wrong_answers=["Ich mochte Kase."])
    assert not errors(run([sk("grammar.a")], bundles))


def test_highlight_missing_in_a_slide_example_is_reported_with_its_path() -> None:
    data = bundle_data()
    data["lesson"]["slides"][0]["examples"][0]["highlight"] = ["Katze"]
    issues = run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])
    assert has(issues, "lesson.slides.0.examples.0.highlight", "'Katze'")


def test_slide_highlight_ignores_case_and_punctuation() -> None:
    data = bundle_data()
    data["lesson"]["slides"][0]["examples"][0]["highlight"] = ["HUND"]
    assert not errors(
        run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])
    )


def test_nineteen_exercises_are_too_few_and_twenty_are_enough() -> None:
    few = run([sk("grammar.a")], [lb(exercise_count=19)])
    assert has(few, "lessons/L1.json", "exercises", "19 exercises", "at least 20")
    assert not errors(run([sk("grammar.a")], [lb(exercise_count=20)]))


def test_skill_without_a_lesson_is_only_a_warning() -> None:
    issues = run([sk("grammar.a", order=1), sk("grammar.b", order=2)], [lb()])
    assert errors(issues) == []
    assert [(i.severity, i.source) for i in issues] == [("warning", "skills/grammar.b.yaml")]


def test_all_problems_are_collected_not_just_the_first() -> None:
    data = bundle_data(exercise_count=3)
    data["exercises"][0]["lesson_id"] = "L9"
    issues = run(
        [sk("grammar.a", order=1, prerequisites=["nope"]), sk("grammar.b", order=1)],
        [Sourced("lessons/L1.json", LessonBundle.model_validate(data))],
    )
    assert len(errors(issues)) >= 4


def test_format_report_lists_errors_then_counts() -> None:
    spec = sk("grammar.a", prerequisites=["nope"])
    issues = run([spec], [lb()])
    text = format_report(ContentReport((spec,), (lb(),), issues))
    assert text.splitlines()[0].startswith("ERROR skills/grammar.a.yaml: prerequisites")
    assert text.splitlines()[-1] == "1 skill items, 1 lessons, 20 exercises; 1 errors, 0 warnings"


# --- lesson size rules and picture ids ------------------------------------------------------


def lesson_issues(data: dict[str, Any]) -> tuple[ContentIssue, ...]:
    return run([sk("grammar.a")], [Sourced("lessons/L1.json", LessonBundle.model_validate(data))])


def test_five_slides_are_too_few() -> None:
    data = bundle_data()
    data["lesson"]["slides"] = data["lesson"]["slides"][:5]
    data["lesson"]["slides"][1]["blocks"] = [dialogue_block_data()]
    assert has(lesson_issues(data), "lesson.slides", "5 slides", "at least 6")


def test_nineteen_vocab_items_are_too_few() -> None:
    data = bundle_data()
    data["lesson"]["vocab"] = data["lesson"]["vocab"][:19]
    assert has(lesson_issues(data), "lesson.vocab", "19 vocab items", "at least 20")


def test_a_lesson_without_a_dialogue_block_is_rejected() -> None:
    data = bundle_data()
    data["lesson"]["slides"][1]["blocks"] = []
    assert has(lesson_issues(data), "dialogue")


def test_a_dialogue_in_an_exercise_does_not_count_for_the_slides() -> None:
    data = bundle_data()
    data["lesson"]["slides"][1]["blocks"] = []
    data["exercises"][0]["blocks"] = [dialogue_block_data()]
    assert has(lesson_issues(data), "dialogue")


def test_one_listen_exercise_is_too_few_and_two_are_enough() -> None:
    data = bundle_data()
    for number in (6, 10, 14, 18):
        data["exercises"][number] = exercise_data(number, mode="write", type="fill_blank")
    assert has(lesson_issues(data), "1 exercises with mode listen", "at least 2")
    data["exercises"][6] = exercise_data(6)
    assert not has(lesson_issues(data), "mode listen")


def test_two_exercise_types_are_too_few() -> None:
    data = bundle_data()
    for exercise in data["exercises"]:
        if exercise["mode"] != "listen":
            exercise["type"] = "fill_blank"
    assert has(lesson_issues(data), "2 distinct exercise types", "at least 3")


def test_a_lesson_without_speaking_exercises_is_rejected() -> None:
    data = bundle_data()
    for exercise in data["exercises"]:
        if exercise["mode"] == "speak":
            exercise["mode"] = "write"
    assert has(lesson_issues(data), "no exercise with mode 'speak'")


def test_a_lesson_without_writing_exercises_is_rejected() -> None:
    data = bundle_data()
    for exercise in data["exercises"]:
        if exercise["mode"] == "write":
            exercise["mode"] = "speak"
    assert has(lesson_issues(data), "no exercise with mode 'write'")


def test_unknown_picture_in_lesson_vocab_is_reported_with_its_path() -> None:
    data = bundle_data()
    data["lesson"]["vocab"][3]["picture"] = "unicorn"
    assert has(lesson_issues(data), "lesson.vocab.3.picture", "'unicorn'", "manifest")


def test_unknown_picture_in_a_slide_block_is_reported_with_its_path() -> None:
    data = bundle_data()
    data["lesson"]["slides"][2]["blocks"] = [
        {
            "type": "noun_card",
            "noun": "Einhorn",
            "article": "das",
            "plural": None,
            "en": "unicorn",
            "picture": "unicorn",
        }
    ]
    assert has(lesson_issues(data), "lesson.slides.2.blocks.0", "'unicorn'")


def test_unknown_dialogue_avatar_is_reported() -> None:
    data = bundle_data()
    data["lesson"]["slides"][1]["blocks"][0]["lines"][0]["avatar"] = "robot"
    assert has(lesson_issues(data), "lesson.slides.1.blocks.0", "'robot'")


def test_unknown_picture_in_an_exercise_block_is_reported() -> None:
    data = bundle_data()
    data["exercises"][0]["blocks"] = [
        {"type": "picture_scene", "pictures": [{"picture": "dog"}, {"picture": "unicorn"}]}
    ]
    assert has(lesson_issues(data), "exercises.0.blocks.0", "'unicorn'")


def test_known_pictures_pass() -> None:
    data = bundle_data()
    data["lesson"]["vocab"][0]["picture"] = "dog"
    data["exercises"][0]["blocks"] = [{"type": "picture_scene", "pictures": [{"picture": "cat"}]}]
    assert not errors(lesson_issues(data))


def test_unknown_picture_in_a_skill_item_is_reported() -> None:
    issues = run([sk("grammar.a", vocab=[{"de": "der Hund", "en": "dog", "picture": "nope"}])], [])
    assert has(issues, "skills/grammar.a.yaml", "vocab.0.picture", "'nope'")


def test_picture_ids_are_not_checked_when_the_manifest_is_unavailable() -> None:
    data = bundle_data()
    data["lesson"]["vocab"][0]["picture"] = "unicorn"
    bundle_item = Sourced("lessons/L1.json", LessonBundle.model_validate(data))
    assert not errors(validate_content([sk("grammar.a")], [bundle_item], None))


def test_slide_blocks_do_not_replace_the_other_checks() -> None:
    data = bundle_data()
    data["lesson"]["slides"][0] = slide_data(
        0, blocks=[{"type": "callout", "tone": "tip", "text_en": "x"}]
    )
    assert not errors(lesson_issues(data))
