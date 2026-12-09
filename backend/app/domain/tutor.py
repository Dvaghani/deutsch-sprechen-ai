"""Pure domain logic for the AI tutor: response model and prompt context builders.

No I/O. Everything here is deterministic and testable without an LLM or database.
"""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import StringConstraints, field_validator

from app.domain.base import DomainModel, Text
from app.domain.schemas import Exercise, Lesson
from app.domain.speech_markup import SpeechMarkupError, parse_speech_markup

TUTOR_ASK_PROMPT_ID = "tutor_ask"
MAX_TUTOR_QUESTION_CHARS = 500
MAX_TUTOR_HISTORY_TURNS = 6
MAX_TUTOR_HISTORY_TEXT_CHARS = 1500
MAX_SPEECH_MARKUP_CHARS = 1500

TutorRole = Literal["learner", "tutor"]


class TutorTurn(DomainModel):
    """One previous turn in the Ask-the-tutor conversation."""

    role: TutorRole
    text: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_TUTOR_HISTORY_TEXT_CHARS
        ),
    ]


class TutorReply(DomainModel):
    """Structured LLM reply to a learner's question.

    ``reply`` must parse as valid speech markup (English by default, German inside ``{de:...}``)
    so the speech endpoint can always synthesise it cleanly.
    """

    reply: Text

    @field_validator("reply")
    @classmethod
    def _reply_is_valid_speech_markup(cls, value: str) -> str:
        try:
            segments = parse_speech_markup(value)
        except SpeechMarkupError as exc:
            raise ValueError(f"invalid speech markup: {exc}") from exc
        if not segments:
            raise ValueError("reply must contain spoken text")
        return value


def build_slide_context(lesson: Lesson, slide_index: int) -> str:
    """Format the current slide and lesson key points as compact plain text for the prompt."""
    if not 0 <= slide_index < len(lesson.slides):
        raise ValueError(f"slide_index {slide_index} out of range for {len(lesson.slides)} slides")
    slide = lesson.slides[slide_index]
    lines: list[str] = [
        f"Lesson: {lesson.lesson_id} (Level {lesson.level})",
        f"Lesson goal: {lesson.goal}",
        f"Current view: Slide {slide_index + 1} of {len(lesson.slides)} — {slide.title}",
        f"Explanation: {slide.explanation_en}",
    ]
    if slide.examples:
        lines.append("Examples:")
        for example in slide.examples:
            highlight = f" [highlight: {', '.join(example.highlight)}]" if example.highlight else ""
            lines.append(f"  - DE: {example.de} | EN: {example.en}{highlight}")
    if slide.say_it is not None:
        lines.append(f"Say-it line: {slide.say_it}")
    if slide.narration is not None:
        lines.append("Slide narration:")
        for step in slide.narration.steps:
            lines.append(f"  - {step.say}")
        if slide.narration.checks:
            lines.append("Slide quick checks:")
            for check in slide.narration.checks:
                lines.append(f"  - Q: {check.question} | Expected: {', '.join(check.expected)}")
    if lesson.key_points:
        lines.append("Lesson key points:")
        for point in lesson.key_points:
            lines.append(f"  - {point}")
    return "\n".join(lines)


def build_exercise_context(lesson: Lesson, exercise: Exercise) -> str:
    """Format the active exercise for the prompt, reminding the tutor to give hints first."""
    lines: list[str] = [
        f"Lesson: {lesson.lesson_id} (Level {lesson.level})",
        f"Lesson goal: {lesson.goal}",
        (
            f"Current view: Active exercise ({exercise.mode} / {exercise.type}, "
            f"difficulty {exercise.difficulty}/5)"
        ),
        f"Prompt (EN): {exercise.prompt_en}",
    ]
    if exercise.prompt_de is not None:
        lines.append(f"Prompt (DE): {exercise.prompt_de}")
    if exercise.audio_de is not None:
        lines.append(f"Listening text (DE): {exercise.audio_de}")
    if exercise.choices:
        lines.append(f"Choices: {', '.join(exercise.choices)}")
    if exercise.expected:
        expected_str = ", ".join(exercise.expected)
        lines.append(
            f"Expected answers (do NOT reveal unless the learner gives up): {expected_str}"
        )
    if exercise.accept_rule is not None:
        lines.append(f"Accept rule: {exercise.accept_rule}")
    if exercise.hint_en is not None:
        lines.append(f"Hint: {exercise.hint_en}")
    if lesson.key_points:
        lines.append("Lesson key points:")
        for point in lesson.key_points:
            lines.append(f"  - {point}")
    lines.append(
        "Coaching rule: The learner is working on this exercise right now. "
        "Give a helpful hint without revealing the expected answer, unless the learner explicitly "
        "says they give up or asks to see the answer."
    )
    return "\n".join(lines)


def build_lesson_overview_context(lesson: Lesson) -> str:
    """Fallback context when the learner asks a question without a specific slide or exercise."""
    lines: list[str] = [
        f"Lesson: {lesson.lesson_id} (Level {lesson.level})",
        f"Lesson goal: {lesson.goal}",
        "Current view: Lesson overview",
    ]
    if lesson.key_points:
        lines.append("Lesson key points:")
        for point in lesson.key_points:
            lines.append(f"  - {point}")
    lines.append("Slides:")
    for index, slide in enumerate(lesson.slides, start=1):
        lines.append(f"  {index}. {slide.title}")
    return "\n".join(lines)


def format_conversation_history(history: Sequence[TutorTurn]) -> str:
    """Format up to the last ``MAX_TUTOR_HISTORY_TURNS`` turns for the prompt."""
    recent = history[-MAX_TUTOR_HISTORY_TURNS:]
    if not recent:
        return "(No earlier messages in this chat.)"
    return "\n".join(
        f"{'Learner' if turn.role == 'learner' else 'Tutor'}: {turn.text}" for turn in recent
    )
