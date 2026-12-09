from pathlib import Path

import pytest
from pydantic import ValidationError

from app.adapters.llm.prompts import FilePromptLoader
from app.domain.schemas import Exercise
from app.domain.tutor import (
    TUTOR_ASK_PROMPT_ID,
    TutorReply,
    TutorTurn,
    build_exercise_context,
    build_lesson_overview_context,
    build_slide_context,
    format_conversation_history,
)
from tests.content_builders import bundle, exercise_data

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


def test_tutor_ask_prompt_file_parses_and_renders() -> None:
    loader = FilePromptLoader(PROMPTS_DIR)
    template = loader.load(TUTOR_ASK_PROMPT_ID)
    assert template.version >= 1
    assert template.placeholders == frozenset({"context", "history", "question"})
    rendered = template.render({"context": "Slide 1", "history": "(none)", "question": "Why den?"})
    assert "Slide 1" in rendered
    assert "Why den?" in rendered


def test_tutor_reply_validates_speech_markup() -> None:
    ok = TutorReply(reply="Only masculine changes. {de:Ich sehe den Hund.}")
    assert ok.reply == "Only masculine changes. {de:Ich sehe den Hund.}"

    with pytest.raises(ValidationError, match="speech markup"):
        TutorReply(reply="Unclosed {de:Ich sehe den Hund.")

    with pytest.raises(ValidationError, match="speech markup"):
        TutorReply(reply="Wrong tag {fr:Bonjour.}")

    with pytest.raises(ValidationError):
        TutorReply(reply="   ")


def test_build_slide_context_includes_slide_narration_and_key_points() -> None:
    lesson = bundle("L-a", key_points=["der -> den (masc. accusative)"]).lesson
    ctx = build_slide_context(lesson, 0)
    assert "L-a" in ctx
    assert "Slide 1 of 6 — Slide 0" in ctx
    assert "Explanation: Text" in ctx
    assert "Ich sehe den Hund." in ctx
    assert "Look at this sentence." in ctx
    assert "der -> den (masc. accusative)" in ctx

    with pytest.raises(ValueError, match="out of range"):
        build_slide_context(lesson, 99)


def test_build_exercise_context_includes_prompt_expected_hint_and_coaching_rule() -> None:
    lesson = bundle("L-a", key_points=["der -> den"]).lesson
    ex = Exercise.model_validate(
        exercise_data(
            0,
            lesson_id="L-a",
            prompt_en="Translate: I see the dog.",
            prompt_de="Ich sehe ___ Hund.",
            expected=["Ich sehe den Hund."],
            accept_rule="exact masculine accusative article",
            hint_en="Hund is masculine.",
        )
    )
    ctx = build_exercise_context(lesson, ex)
    assert "Translate: I see the dog." in ctx
    assert "Ich sehe ___ Hund." in ctx
    assert "Ich sehe den Hund." in ctx
    assert "exact masculine accusative article" in ctx
    assert "Hund is masculine." in ctx
    assert "hint" in ctx.lower()
    assert "der -> den" in ctx


def test_build_lesson_overview_context_and_history_formatting() -> None:
    lesson = bundle("L-a", key_points=["Point 1"]).lesson
    ctx = build_lesson_overview_context(lesson)
    assert "Lesson overview" in ctx
    assert "Point 1" in ctx
    assert "1. Slide 0" in ctx

    assert "No earlier messages" in format_conversation_history([])
    turns = [
        TutorTurn(role="learner", text=f"Q{i}")
        if i % 2 == 0
        else TutorTurn(role="tutor", text=f"A{i}")
        for i in range(8)
    ]
    formatted = format_conversation_history(turns)
    # Only the last 6 turns are kept.
    assert "Q0" not in formatted
    assert "A1" not in formatted
    assert "Learner: Q2" in formatted
    assert "Tutor: A7" in formatted
