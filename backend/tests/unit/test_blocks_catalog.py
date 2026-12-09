import json
import re
from typing import Any

import pytest

from app.domain.blocks import BLOCK_CATALOG, BlockModel, block_type_name
from app.domain.blocks_catalog import render_blocks_markdown, render_lesson_schema
from app.domain.content_validation import MIN_EXERCISES_PER_LESSON
from app.settings import REPO_ROOT

CONTENT = REPO_ROOT / "content"


def test_blocks_md_is_up_to_date() -> None:
    on_disk = (CONTENT / "BLOCKS.md").read_text(encoding="utf-8")
    assert on_disk == render_blocks_markdown(), (
        "content/BLOCKS.md is stale: run make blocks-catalog"
    )


def test_lesson_schema_file_is_up_to_date() -> None:
    path = CONTENT / "schema" / "lesson-bundle.schema.json"
    assert path.read_text(encoding="utf-8") == render_lesson_schema(), (
        "lesson-bundle.schema.json is stale: run make blocks-catalog"
    )


def test_the_catalog_starts_with_the_size_rules_and_the_composition_guide() -> None:
    text = render_blocks_markdown()
    assert text.index("## Lesson size rules") < text.index("## How to compose a lesson")
    assert f"At least {MIN_EXERCISES_PER_LESSON} exercises" in text
    assert "At least 6 slides" in text


@pytest.mark.parametrize("model_and_example", BLOCK_CATALOG, ids=lambda p: p[0].__name__)
def test_every_block_has_a_section_with_props_and_an_example(
    model_and_example: tuple[type[BlockModel], dict[str, Any]],
) -> None:
    model, example = model_and_example
    name = block_type_name(model)
    text = render_blocks_markdown()
    section = text.split(f"### `{name}`", 1)[1].split("\n### ", 1)[0]
    assert "| Prop | Type | Required |" in section
    assert json.dumps(example, indent=2, ensure_ascii=False) in section


def test_catalog_has_no_restructured_text_backticks() -> None:
    assert not re.search(r"(?<!`)``(?!`)", render_blocks_markdown())


def test_schema_is_valid_json_listing_every_block_type() -> None:
    schema = json.loads(render_lesson_schema())
    assert "LessonBundle" in schema.get("title", "LessonBundle")
    text = json.dumps(schema)
    for model, _ in BLOCK_CATALOG:
        assert f'"{block_type_name(model)}"' in text


def test_generation_is_deterministic() -> None:
    assert render_blocks_markdown() == render_blocks_markdown()
    assert render_lesson_schema() == render_lesson_schema()


def test_narration_example_in_the_catalog_is_a_valid_slide_without_issues() -> None:
    from app.domain.blocks_catalog import NARRATION_EXAMPLE
    from app.domain.content_validation import check_slide_narration
    from app.domain.schemas import Slide

    slide = Slide.model_validate(NARRATION_EXAMPLE)
    assert check_slide_narration("x.json", 0, slide, require=True) == []


def test_catalog_documents_narration() -> None:
    from app.domain.blocks_catalog import render_blocks_markdown

    text = render_blocks_markdown()
    assert "## Narration" in text
    assert "Der Mann sieht den Hund." in text
