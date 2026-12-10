import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from app.domain.schemas import (
    ErrorRecord,
    Exercise,
    LearnerProfile,
    Lesson,
    Levels,
    Pattern,
    SessionSummary,
    SkillState,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schemas"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("lesson", Lesson),
        ("exercise", Exercise),
        ("error_record", ErrorRecord),
        ("learner_profile", LearnerProfile),
        ("session_summary", SessionSummary),
    ],
)
def test_spec_example_validates_and_round_trips(name: str, model: type[BaseModel]) -> None:
    parsed = model.model_validate(load(name))
    again = model.model_validate(json.loads(parsed.model_dump_json()))
    assert again == parsed


def test_profile_levels_mix_cefr_strings_and_a_pronunciation_score() -> None:
    profile = LearnerProfile.model_validate(load("learner_profile"))
    assert profile.levels.speaking == "A2"
    assert profile.levels.pronunciation == pytest.approx(0.62)
    assert profile.skills["grammar.accusative.articles"].skill_id == "grammar.accusative.articles"


def test_profile_rejects_skill_key_that_differs_from_skill_id() -> None:
    data = load("learner_profile")
    data["skills"]["grammar.accusative.articles"]["skill_id"] = "other"
    with pytest.raises(ValidationError):
        LearnerProfile.model_validate(data)


def test_unknown_fields_are_rejected() -> None:
    data = load("exercise")
    data["surprise"] = 1
    with pytest.raises(ValidationError):
        Exercise.model_validate(data)


def test_models_are_frozen() -> None:
    exercise = Exercise.model_validate(load("exercise"))
    with pytest.raises(ValidationError):
        exercise.difficulty = 3  # type: ignore[misc]  # frozen: the assignment is the test


@pytest.mark.parametrize("difficulty", [0, 6, -1])
def test_difficulty_outside_one_to_five_is_rejected(difficulty: int) -> None:
    data = load("exercise")
    data["difficulty"] = difficulty
    with pytest.raises(ValidationError):
        Exercise.model_validate(data)


@pytest.mark.parametrize("difficulty", [1, 5])
def test_difficulty_bounds_are_accepted(difficulty: int) -> None:
    data = load("exercise")
    data["difficulty"] = difficulty
    assert Exercise.model_validate(data).difficulty == difficulty


@pytest.mark.parametrize("bad_id", ["", " ", "has space", "a/b", "../x", "ä", "-lead", "x" * 129])
def test_unsafe_ids_are_rejected(bad_id: str) -> None:
    data = load("exercise")
    data["exercise_id"] = bad_id
    with pytest.raises(ValidationError):
        Exercise.model_validate(data)


@pytest.mark.parametrize("mastery", [-0.01, 1.01])
def test_mastery_outside_zero_to_one_is_rejected(mastery: float) -> None:
    with pytest.raises(ValidationError):
        SkillState(skill_id="s1", mastery=mastery)


@pytest.mark.parametrize("field", ["mode", "type", "difficulty"])
def test_enumerated_exercise_fields_reject_other_values(field: str) -> None:
    data = load("exercise")
    data[field] = "nonsense"
    with pytest.raises(ValidationError):
        Exercise.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [("category", "spelling"), ("severity", "bad"), ("source", "video")],
)
def test_enumerated_error_fields_reject_other_values(field: str, value: str) -> None:
    data = load("error_record")
    data[field] = value
    with pytest.raises(ValidationError):
        ErrorRecord.model_validate(data)


def test_error_record_without_rule_or_pattern_is_valid() -> None:
    data = load("error_record")
    for key in ("rule_id", "pattern_id", "explanation_en", "span"):
        del data[key]
    record = ErrorRecord.model_validate(data)
    assert record.rule_id is None
    assert record.pattern_id is None


def test_umlauts_and_emoji_are_valid_text() -> None:
    data = load("error_record")
    data["learner_said"] = "Ich möchte einen Käse 🧀"
    assert ErrorRecord.model_validate(data).learner_said.endswith("🧀")


def test_pattern_last_seen_before_first_seen_is_rejected() -> None:
    data = load("learner_profile")["patterns"][0]
    data["last_seen"] = "2020-01-01"
    with pytest.raises(ValidationError):
        Pattern.model_validate(data)


def test_levels_pronunciation_must_be_a_score() -> None:
    with pytest.raises(ValidationError):
        Levels(pronunciation=1.5)
    with pytest.raises(ValidationError):
        Levels.model_validate({"speaking": "C2"})


def test_session_phase_must_be_known() -> None:
    data = load("session_summary")
    data["stopped_at"]["phase"] = "nap"
    with pytest.raises(ValidationError):
        SessionSummary.model_validate(data)


# --- blocks, pictures and the exercise types added with the block catalog ------------------


def exercise(**overrides: Any) -> dict[str, Any]:
    return {**load("exercise"), **overrides}


def dialogue_block() -> dict[str, Any]:
    line = {"speaker": "A", "voice": "female", "de": "Hallo.", "en": "Hello."}
    return {"type": "dialogue", "lines": [line, {**line, "speaker": "B", "voice": "male"}]}


def test_slide_blocks_and_vocab_pictures_are_parsed_as_typed_models() -> None:
    lesson = Lesson.model_validate(load("lesson"))
    assert lesson.slides[0].blocks[0].type == "contrast_pair"
    assert lesson.vocab[0].picture == "dog"


def test_blocks_default_to_empty_so_old_lessons_still_parse() -> None:
    data = load("lesson")
    del data["slides"][0]["blocks"]
    del data["vocab"][0]["picture"]
    lesson = Lesson.model_validate(data)
    assert lesson.slides[0].blocks == ()
    assert lesson.vocab[0].picture is None


def test_a_slide_with_an_unknown_block_type_is_rejected() -> None:
    data = load("lesson")
    data["slides"][0]["blocks"] = [{"type": "hologram"}]
    with pytest.raises(ValidationError):
        Lesson.model_validate(data)


def test_a_slide_block_with_a_bad_prop_is_rejected_with_its_path() -> None:
    data = load("lesson")
    data["slides"][0]["blocks"] = [{"type": "clock", "time": "25:00", "formal_de": "x"}]
    with pytest.raises(ValidationError, match=r"slides\.0\.blocks\.0\.clock\.time"):
        Lesson.model_validate(data)


def test_exercise_blocks_are_parsed() -> None:
    parsed = Exercise.model_validate(load("exercise"))
    assert parsed.blocks[0].type == "picture_scene"


def test_multiple_choice_with_valid_choices_parses() -> None:
    parsed = Exercise.model_validate(
        exercise(
            type="multiple_choice",
            choices=["einen", "ein", "eine"],
            expected=["einen"],
            wrong_answers=[],
        )
    )
    assert parsed.choices == ("einen", "ein", "eine")


@pytest.mark.parametrize(
    ("choices", "expected", "message"),
    [
        (["einen"], ["einen"], "at least 2 distinct"),
        ([], ["einen"], "at least 2 distinct"),
        (["einen", "Einen"], ["einen"], "at least 2 distinct"),
        (["einen", "ein"], [], "at least one expected"),
        (["einen", "ein"], ["eine"], "not one of the choices"),
        (["einen", "ein"], ["einen", "eine"], "'eine'"),
    ],
)
def test_multiple_choice_rules(choices: list[str], expected: list[str], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Exercise.model_validate(
            exercise(type="multiple_choice", choices=choices, expected=expected, wrong_answers=[])
        )


def test_listen_exercise_needs_audio_or_a_dialogue_block() -> None:
    with pytest.raises(ValidationError, match="audio_de or a dialogue"):
        Exercise.model_validate(exercise(mode="listen", type="answer_question", blocks=[]))
    assert Exercise.model_validate(exercise(mode="listen", audio_de="Hast du Haustiere?"))
    assert Exercise.model_validate(
        exercise(mode="listen", type="answer_question", blocks=[dialogue_block()])
    )


def test_a_non_dialogue_block_does_not_satisfy_a_listen_exercise() -> None:
    with pytest.raises(ValidationError, match="audio_de or a dialogue"):
        Exercise.model_validate(exercise(mode="listen", type="answer_question"))


def dictation(**overrides: Any) -> dict[str, Any]:
    base = {
        "mode": "listen",
        "type": "dictation",
        "audio_de": "Ich habe einen Hund.",
        "expected": ["Ich habe einen Hund."],
        "wrong_answers": [],
    }
    return exercise(**{**base, **overrides})


def test_valid_dictation_parses() -> None:
    assert Exercise.model_validate(dictation()).audio_de == "Ich habe einen Hund."


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"mode": "write"}, "mode 'listen'"),
        ({"audio_de": None}, "audio_de"),
        ({"expected": ["Ich habe einen Hund"]}, r"exactly \[audio_de\]"),
        ({"expected": ["Ich habe einen Hund.", "Ich habe keinen Hund."]}, r"exactly \[audio_de\]"),
        ({"expected": []}, r"exactly \[audio_de\]"),
    ],
)
def test_dictation_rules(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Exercise.model_validate(dictation(**changes))


def test_new_exercise_fields_default_to_empty_for_old_exercises() -> None:
    data = load("exercise")
    del data["blocks"]
    parsed = Exercise.model_validate(data)
    assert (parsed.blocks, parsed.choices, parsed.audio_de) == ((), (), None)
