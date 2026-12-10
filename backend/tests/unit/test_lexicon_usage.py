from typing import Any

from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.content_validation import Sourced
from app.domain.lexicon_usage import (
    GermanText,
    form_usage,
    german_texts,
    is_skipped_token,
    looks_english,
)
from tests.content_builders import bundle_data, exercise_data, skill, slide_data


def lesson_with(
    *, slides: list[dict[str, Any]] | None = None, exercises: list[dict[str, Any]] | None = None
) -> Sourced[LessonBundle]:
    data = bundle_data()
    if slides is not None:
        data["lesson"]["slides"] = slides
    if exercises is not None:
        data["exercises"] = exercises
    return Sourced("lessons/L1.json", LessonBundle.model_validate(data))


def texts_of(
    entry: Sourced[LessonBundle], skills: list[Sourced[SkillItemSpec]] | None = None
) -> dict[str, GermanText]:
    return {f"{t.field}": t for t in german_texts(skills or [], [entry])}


def only_slide(**overrides: Any) -> Sourced[LessonBundle]:
    return lesson_with(slides=[slide_data(0, narration=None, **overrides)])


def test_slide_examples_say_it_and_vocab_are_listed() -> None:
    entry = only_slide(say_it="Guten Tag!")
    found = texts_of(entry)
    assert found["lesson.slides.0.examples.0.de"].text == "Ich sehe den Hund."
    assert found["lesson.slides.0.say_it"].text == "Guten Tag!"
    assert found["lesson.vocab.0.de"].text == "das Wort 0"
    assert found["lesson.slides.0.say_it"].units == ("L1",)


def test_only_german_segments_of_narration_are_listed() -> None:
    entry = lesson_with(slides=[slide_data(0)])
    found = texts_of(entry)
    assert found["lesson.slides.0.narration.steps.1.say"].text == "Ich sehe den Hund."
    assert "lesson.slides.0.narration.steps.0.say" not in found  # English only
    assert found["lesson.slides.0.narration.checks.0.expected.0"].text == "Ich sehe den Hund."
    assert "lesson.slides.0.narration.checks.0.question" not in found


def test_all_block_types_contribute_their_german_fields() -> None:
    blocks: list[dict[str, Any]] = [
        {"type": "noun_card", "noun": "Hund", "article": "der", "plural": "Hunde", "en": "dog"},
        {
            "type": "vocab_grid",
            "items": [{"de": "der Tisch", "en": "table"}, {"de": "die Lampe", "en": "lamp"}],
        },
        {
            "type": "picture_scene",
            "pictures": [{"picture": "dog", "label_de": "Hündchen"}, {"picture": "house"}],
        },
        {"type": "transform", "before": "Ich sehe der Hund.", "after": "Ich sehe den Hund."},
        {
            "type": "word_order",
            "tokens": [{"text": "Ich", "role": "subject"}, {"text": "gehe", "role": "verb"}],
        },
        {
            "type": "separable_verb",
            "infinitive": "aufstehen",
            "prefix": "auf",
            "sentence": "Ich stehe auf.",
        },
        {
            "type": "conjugation_table",
            "verb": "sprechen",
            "en": "to speak",
            "tense": "present",
            "forms": {
                "ich": "spreche",
                "du": "sprichst",
                "er_sie_es": "spricht",
                "wir": "sprechen",
                "ihr": "sprecht",
                "sie_Sie": "sprechen",
            },
        },
        {
            "type": "contrast_pair",
            "wrong": {"de": "Ich habe ein Hund."},
            "right": {"de": "Ich habe einen Hund.", "en": "I have a dog."},
            "note_en": "x",
        },
        {
            "type": "clock",
            "time": "14:30",
            "formal_de": "vierzehn Uhr dreißig",
            "informal_de": "halb drei",
        },
        {"type": "callout", "tone": "tip", "text_en": "English only"},
    ]
    found = {
        "blocks." + t.field.split("blocks.", 1)[1]: t
        for t in german_texts([], [only_slide(blocks=blocks)])
        if "blocks." in t.field
    }
    assert found["blocks.0.noun"].text == "Hund" and found["blocks.0.plural"].text == "Hunde"
    assert found["blocks.1.items.1.de"].text == "die Lampe"
    assert found["blocks.2.pictures.0.label_de"].text == "Hündchen"
    assert "blocks.2.pictures.1.label_de" not in found
    assert found["blocks.4.tokens"].text == "Ich gehe"
    assert found["blocks.5.sentence"].text == "Ich stehe auf."
    assert found["blocks.6.forms.sie_Sie"].text == "sprechen"
    assert found["blocks.7.right.de"].text == "Ich habe einen Hund."
    assert found["blocks.8.informal_de"].text == "halb drei"
    assert not any(key.startswith("blocks.9") for key in found)  # callout is English


def test_a_dialogue_block_is_read_in_slides_and_exercises() -> None:
    dialogue = {
        "type": "dialogue",
        "lines": [
            {"speaker": "A", "voice": "female", "de": "Guten Tag!", "en": "Hello"},
            {"speaker": "B", "voice": "male", "de": "Hallo!", "en": "Hi"},
        ],
    }
    exercises = [
        exercise_data(
            0,
            blocks=[dialogue],
            mode="listen",
            type="dictation",
            audio_de="Hallo!",
            expected=["Hallo!"],
        )
    ]
    found = texts_of(lesson_with(exercises=exercises))
    assert found["exercises.0.blocks.0.lines.0.de"].text == "Guten Tag!"


def test_deliberate_mistakes_are_marked_wrong() -> None:
    blocks: list[dict[str, Any]] = [
        {
            "type": "contrast_pair",
            "wrong": {"de": "Ich habe ein Hund."},
            "right": {"de": "Ich habe einen Hund.", "en": "x"},
            "note_en": "x",
        },
        {"type": "transform", "before": "sechszehn", "after": "sechzehn"},
    ]
    exercises = [exercise_data(0, wrong_answers=["Ich lernt."], expected=["Ich lerne."])]
    found = texts_of(
        lesson_with(slides=[slide_data(0, narration=None, blocks=blocks)], exercises=exercises)
    )
    wrong = {field for field, t in found.items() if t.wrong}
    assert wrong == {
        "lesson.slides.0.blocks.0.wrong.de",
        "lesson.slides.0.blocks.1.before",
        "exercises.0.wrong_answers.0",
    }


def test_choices_that_are_not_expected_answers_are_distractors() -> None:
    exercise = exercise_data(
        0,
        type="multiple_choice",
        mode="read" if False else "write",
        expected=["bin"],
        choices=["bin", "bist"],
        wrong_answers=[],
    )
    found = texts_of(lesson_with(exercises=[exercise]))
    assert not found["exercises.0.choices.0"].wrong
    assert found["exercises.0.choices.1"].wrong


def test_answers_of_a_listening_choice_question_are_not_read() -> None:
    exercise = exercise_data(
        0,
        type="multiple_choice",
        mode="listen",
        audio_de="Ich bin Koch.",
        expected=["Koch"],
        choices=["Koch", "Lehrer"],
        wrong_answers=[],
    )
    found = texts_of(lesson_with(exercises=[exercise]))
    assert "exercises.0.choices.0" not in found and "exercises.0.expected.0" not in found
    assert found["exercises.0.audio_de"].text == "Ich bin Koch."


def test_english_answers_of_a_meaning_question_are_not_read() -> None:
    exercise = exercise_data(
        0,
        type="multiple_choice",
        expected=["You must not come."],
        choices=["You must not come.", "Du musst kommen."],
        wrong_answers=[],
    )
    found = texts_of(lesson_with(exercises=[exercise]))
    assert "exercises.0.expected.0" not in found
    assert found["exercises.0.choices.1"].wrong


def test_looks_english() -> None:
    assert looks_english("You don't have to come.")
    assert looks_english("where you are from")
    assert not looks_english("Ich bin Lehrer.")
    assert not looks_english("Wie heißt du?")


def test_a_skill_item_belongs_to_the_lessons_that_teach_it() -> None:
    spec = Sourced("skills/grammar.a.yaml", skill("grammar.a"))
    found = [t for t in german_texts([spec], [lesson_with()]) if t.source.startswith("skills/")]
    assert found and all(t.units == ("L1",) for t in found)


def test_a_skill_without_a_lesson_is_its_own_unit() -> None:
    spec = Sourced("skills/grammar.b.yaml", skill("grammar.b"))
    found = german_texts([spec], [])
    assert {t.units for t in found} == {("skill:grammar.b",)}


def test_skill_common_errors_are_marked_wrong() -> None:
    spec = Sourced(
        "skills/grammar.a.yaml",
        skill(
            "grammar.a",
            common_errors=[{"wrong": "Ich lernt.", "right": "Ich lerne.", "note_en": "x"}],
        ),
    )
    found = {t.field: t for t in german_texts([spec], [])}
    assert found["common_errors.0.wrong"].wrong and not found["common_errors.0.right"].wrong


def usage_of(*items: tuple[str, bool]) -> dict[str, Any]:
    return form_usage(
        GermanText("s", f"f{i}", text, ("L1",), wrong) for i, (text, wrong) in enumerate(items)
    )


def test_form_usage_counts_tokens_case_and_umlaut_insensitively() -> None:
    usage = usage_of(("Der Hund, der Hund!", False), ("Über Straße", False))
    assert usage["der"].count == 2 and usage["hund"].count == 2
    assert "strasse" in usage and "über" in usage  # ß folds like tokenize()


def test_form_usage_skips_digits_and_blanks() -> None:
    assert set(usage_of(("Ich bin 25 und ___ alt, 20-30", False))) == {"ich", "bin", "und", "alt"}


def test_a_form_only_used_in_mistakes_is_wrong_only() -> None:
    usage = usage_of(("Ich lernt.", True), ("Ich lerne.", False))
    assert (
        usage["lernt"].wrong_only and not usage["lerne"].wrong_only and not usage["ich"].wrong_only
    )


def test_example_prefers_a_correct_sentence_then_the_shortest() -> None:
    usage = usage_of(
        ("Er hat ein Hund gesehen und mehr.", True),
        ("Ich habe einen Hund und noch viel mehr.", False),
        ("Ein Hund.", False),
    )
    assert usage["hund"].example == "Ein Hund."
    assert (
        usage["gesehen"].example == "Er hat ein Hund gesehen und mehr."
        and usage["gesehen"].wrong_only
    )


def test_skipped_tokens() -> None:
    assert is_skipped_token("7") and is_skipped_token("20-30") and is_skipped_token("___")
    assert not is_skipped_token("7b") and not is_skipped_token("e-mail")
