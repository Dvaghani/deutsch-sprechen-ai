"""Find the speech markup of one narration step or quick-check question. Pure logic."""

from app.domain.schemas import Lesson


class NarrationNotFoundError(LookupError):
    """The lesson has no slide, narration step or quick check at that position."""


def _narration(lesson: Lesson, slide_index: int) -> tuple[list[str], list[str]]:
    if not 0 <= slide_index < len(lesson.slides):
        raise NarrationNotFoundError(f"slide {slide_index} does not exist")
    narration = lesson.slides[slide_index].narration
    if narration is None:
        raise NarrationNotFoundError(f"slide {slide_index} has no narration")
    return [s.say for s in narration.steps], [c.question for c in narration.checks]


def step_markup(lesson: Lesson, slide_index: int, step_index: int) -> str:
    steps, _ = _narration(lesson, slide_index)
    if not 0 <= step_index < len(steps):
        raise NarrationNotFoundError(f"narration step {step_index} does not exist")
    return steps[step_index]


def check_markup(lesson: Lesson, slide_index: int, check_index: int) -> str:
    _, questions = _narration(lesson, slide_index)
    if not 0 <= check_index < len(questions):
        raise NarrationNotFoundError(f"quick check {check_index} does not exist")
    return questions[check_index]


def lesson_markups(lesson: Lesson) -> tuple[str, ...]:
    """Every narration step and quick-check question of a lesson, in order, without repeats."""
    found: dict[str, None] = {}
    for slide in lesson.slides:
        if slide.narration is None:
            continue
        for step in slide.narration.steps:
            found.setdefault(step.say)
        for check in slide.narration.checks:
            found.setdefault(check.question)
    return tuple(found)
