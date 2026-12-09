from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.schemas import Narration, NarrationCue, QuickCheck, Slide
from tests.content_builders import narration_data, slide_data


def test_valid_narration_parses_from_json_shape() -> None:
    narration = Narration.model_validate(narration_data())
    assert narration.steps[0].cue == NarrationCue(target="example", index=0)
    assert narration.checks[0].expected == ("Ich sehe den Hund.",)


def test_slide_narration_is_optional_in_the_model() -> None:
    assert Slide.model_validate(slide_data(0, narration=None)).narration is None


@pytest.mark.parametrize("target", ["example", "block"])
def test_indexed_cue_needs_an_index(target: str) -> None:
    with pytest.raises(ValidationError, match="needs an index"):
        NarrationCue(target=target)


@pytest.mark.parametrize("target", ["title", "explanation", "say_it"])
def test_unindexed_cue_rejects_an_index(target: str) -> None:
    with pytest.raises(ValidationError, match="takes no index"):
        NarrationCue(target=target, index=0)


def test_cue_index_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        NarrationCue(target="example", index=-1)


def test_unknown_cue_target_is_rejected() -> None:
    with pytest.raises(ValidationError):
        NarrationCue(target="footer")


def test_narration_needs_at_least_one_step() -> None:
    with pytest.raises(ValidationError):
        Narration.model_validate(narration_data(steps=[]))


@pytest.mark.parametrize("count", [0, 3])
def test_narration_needs_one_or_two_checks(count: int) -> None:
    check: dict[str, Any] = {"question": "Say it.", "expected": ["Ja."]}
    with pytest.raises(ValidationError):
        Narration.model_validate(narration_data(checks=[check] * count))


def test_two_checks_are_allowed() -> None:
    check: dict[str, Any] = {"question": "Say it.", "expected": ["Ja."]}
    assert len(Narration.model_validate(narration_data(checks=[check, check])).checks) == 2


def test_quick_check_needs_an_expected_answer() -> None:
    with pytest.raises(ValidationError):
        QuickCheck(question="Say it.", expected=())


@pytest.mark.parametrize("say", ["Unclosed {de:Hund.", "Stray } brace.", "{fr:Chien.}"])
def test_malformed_speech_markup_is_rejected(say: str) -> None:
    with pytest.raises(ValidationError, match="speech markup"):
        Narration.model_validate(narration_data(steps=[{"say": say}]))


def test_malformed_question_markup_is_rejected() -> None:
    with pytest.raises(ValidationError, match="speech markup"):
        QuickCheck(question="Unclosed {de:Hund.", expected=("Hund.",))


def test_unknown_narration_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Narration.model_validate(narration_data(voice="fast"))


def test_narration_is_immutable() -> None:
    narration = Narration.model_validate(narration_data())
    with pytest.raises(ValidationError):
        narration.steps = ()  # type: ignore[misc]
