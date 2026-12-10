"""Small valid content objects for tests; override a field by keyword."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.adapters.pictures.manifest_file import manifest_path, write_manifest
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.pictures import PictureManifest


def skill_data(skill_id: str = "grammar.a", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "skill_id": skill_id,
        "kind": "grammar",
        "level": "A1",
        "order": 10,
        "title": "Title",
        "rule_en": "The rule.",
        "examples": [
            {"de": "Der Hund ist klein.", "en": "The dog is small.", "highlight": ["Der"]},
            {"de": "Die Katze schläft.", "en": "The cat sleeps.", "highlight": ["Die"]},
            {"de": "Das Haus ist groß.", "en": "The house is big.", "highlight": ["Das"]},
        ],
    }
    data.update(overrides)
    return data


def skill(skill_id: str = "grammar.a", **overrides: Any) -> SkillItemSpec:
    return SkillItemSpec.model_validate(skill_data(skill_id, **overrides))


# The picture ids the default test lesson uses; pass this set to ``validate_content``.
PICTURE_IDS = frozenset({"dog", "cat", "house", "woman", "man"})

DEFAULT_EXERCISE_COUNT = 20
TEST_COMMIT = "0123456789abcdef0123456789abcdef01234567"


def write_test_manifest(content_dir: Path, ids: Iterable[str] = PICTURE_IDS) -> Path:
    """Write a picture manifest with the given ids (the default test lesson's) into a content
    folder."""
    manifest = PictureManifest(
        source="microsoft/fluentui-emoji",
        commit=TEST_COMMIT,
        license="MIT",
        pictures={pid: f"assets/{pid.title()}/Flat/{pid}_flat.svg" for pid in ids},
    )
    path = manifest_path(content_dir)
    write_manifest(path, manifest)
    return path


def exercise_data(
    number: int,
    lesson_id: str = "L1",
    skill_id: str = "grammar.a",
    **overrides: Any,
) -> dict[str, Any]:
    """Exercise ``number``. The default cycle (write fill_blank, speak answer_question, listen
    dictation, write translate) gives a lesson both modes, four types and listening exercises."""
    sentence = f"Ich habe einen Hund {number}."
    data: dict[str, Any] = {
        "exercise_id": f"{lesson_id}-ex-{number}",
        "lesson_id": lesson_id,
        "skill_id": skill_id,
        "mode": "write",
        "type": "fill_blank",
        "prompt_en": "Fill in the article.",
        "expected": [sentence],
        "wrong_answers": [f"Ich habe ein Hund {number}."],
        "difficulty": 1 + number % 5,
    }
    kind = number % 4
    if kind == 1:
        data.update(mode="speak", type="answer_question")
    elif kind == 2:
        data.update(mode="listen", type="dictation", audio_de=sentence)
    elif kind == 3:
        data.update(type="translate")
    data.update(overrides)
    return data


def narration_data(**overrides: Any) -> dict[str, Any]:
    """A valid narration for the default slide (one example, no blocks, no say_it)."""
    data: dict[str, Any] = {
        "steps": [
            {"say": "Look at this sentence.", "cue": {"target": "example", "index": 0}},
            {"say": "{de:Ich sehe den Hund.}", "cue": {"target": "example", "index": 0}},
        ],
        "checks": [
            {"question": "How do you say: I see the dog?", "expected": ["Ich sehe den Hund."]}
        ],
    }
    data.update(overrides)
    return data


def slide_data(number: int, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": f"Slide {number}",
        "explanation_en": "Text",
        "examples": [{"de": "Ich sehe den Hund.", "en": "I see the dog.", "highlight": ["den"]}],
        "narration": narration_data(),
    }
    data.update(overrides)
    return data


def dialogue_block_data() -> dict[str, Any]:
    return {
        "type": "dialogue",
        "lines": [
            {
                "speaker": "Anna",
                "voice": "female",
                "avatar": "woman",
                "de": "Hast du einen Hund?",
                "en": "A dog?",
            },
            {
                "speaker": "Tom",
                "voice": "male",
                "avatar": "man",
                "de": "Ja, ich habe einen Hund.",
                "en": "Yes.",
            },
        ],
    }


def bundle_data(
    lesson_id: str = "L1",
    skill_ids: tuple[str, ...] = ("grammar.a",),
    exercise_count: int = DEFAULT_EXERCISE_COUNT,
    level: str = "A1",
    **lesson_overrides: Any,
) -> dict[str, Any]:
    """A lesson that meets every size rule (6 slides with a dialogue, 20 vocab items)."""
    slides = [slide_data(n) for n in range(6)]
    slides[1]["blocks"] = [dialogue_block_data()]
    lesson: dict[str, Any] = {
        "lesson_id": lesson_id,
        "skill_ids": list(skill_ids),
        "level": level,
        "goal": "Goal",
        "slides": slides,
        "vocab": [{"de": f"das Wort {n}", "en": f"word {n}"} for n in range(20)],
    }
    lesson.update(lesson_overrides)
    return {
        "lesson": lesson,
        "exercises": [exercise_data(n, lesson_id, skill_ids[0]) for n in range(exercise_count)],
    }


def bundle(lesson_id: str = "L1", **kwargs: Any) -> LessonBundle:
    return LessonBundle.model_validate(bundle_data(lesson_id, **kwargs))
