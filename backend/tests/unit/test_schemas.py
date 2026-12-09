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
