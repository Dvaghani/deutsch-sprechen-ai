import pytest

from app.domain.narration import NarrationNotFoundError, check_markup, step_markup
from app.domain.schemas import Lesson
from tests.content_builders import bundle_data


def lesson(**overrides: object) -> Lesson:
    return Lesson.model_validate(bundle_data(**overrides)["lesson"])  # type: ignore[arg-type]


def test_step_and_check_markup_are_found_by_position() -> None:
    les = lesson()
    assert step_markup(les, 0, 1) == "{de:Ich sehe den Hund.}"
    assert check_markup(les, 5, 0) == "How do you say: I see the dog?"


@pytest.mark.parametrize(("slide", "step"), [(-1, 0), (6, 0), (0, -1), (0, 2)])
def test_out_of_range_step_raises(slide: int, step: int) -> None:
    with pytest.raises(NarrationNotFoundError):
        step_markup(lesson(), slide, step)


def test_out_of_range_check_raises() -> None:
    with pytest.raises(NarrationNotFoundError):
        check_markup(lesson(), 0, 1)


def test_slide_without_narration_raises() -> None:
    data = bundle_data()["lesson"]
    data["slides"][0]["narration"] = None
    with pytest.raises(NarrationNotFoundError, match="no narration"):
        step_markup(Lesson.model_validate(data), 0, 0)
