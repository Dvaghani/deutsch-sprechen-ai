"""Unit tests for level guard, markdown checks, misleading praise, and sentence buffering."""

from pathlib import Path

from app.adapters.content.files import read_content_dir
from app.domain.conductor import (
    RequestAdvanceAction,
    ShowVisualAction,
    TutorTurnReply,
    VisualExample,
    VisualRow,
)
from app.domain.level_guard import (
    SentenceBuffer,
    build_allowed_vocab,
    check_tutor_speech,
    has_markdown,
    has_misleading_praise,
    keep_level_safe_visuals,
    strip_markdown,
    visual_issues,
)
from app.settings import REPO_ROOT


def test_markdown_detection_and_stripping() -> None:
    raw = "Look at **den Hund** and *einen Apfel* and `der`."
    assert has_markdown(raw)
    cleaned = strip_markdown(raw)
    assert cleaned == "Look at den Hund and einen Apfel and der."
    assert not has_markdown(cleaned)


def test_misleading_praise_detected_only_on_wrong_answer() -> None:
    assert has_misleading_praise("{de:Fast richtig!} Try again.")
    assert has_misleading_praise("Almost right! Check the article.")
    assert not has_misleading_praise("Not quite yet. Check the masculine article.")

    allowed = frozenset({"hund", "sehe", "den", "ich"})
    bad = check_tutor_speech(
        "Almost right! Listen carefully. {de:Ich sehe den Hund.}",
        allowed,
        last_answer_wrong=True,
    )
    assert not bad.ok
    assert any("misleading praise" in issue for issue in bad.issues)

    # Same phrase when answer was not wrong is not flagged as misleading praise.
    ok = check_tutor_speech(
        "Good job! Listen carefully. {de:Ich sehe den Hund.}",
        allowed,
        last_answer_wrong=False,
    )
    assert ok.ok


def test_level_guard_blocks_untaught_german_words_and_bad_narration_style() -> None:
    allowed = frozenset({"hund", "sehe", "den", "ich"})

    # Clean speech passes.
    clean = check_tutor_speech("Listen to this sentence. {de:Ich sehe den Hund.}", allowed)
    assert clean.ok
    assert clean.disallowed_words == ()

    # Untaught C1 word is rejected.
    too_hard = check_tutor_speech(
        "Try this example. {de:Ich übernehme Verantwortung.}",
        allowed,
    )
    assert not too_hard.ok
    assert "verantwortung" in too_hard.disallowed_words

    # Inline German inside English sentence violates narration_style_issues.
    inline = check_tutor_speech("Use {de:den} before the noun.", allowed)
    assert not inline.ok
    assert any("narration style" in issue for issue in inline.issues)

    # Markdown is rejected.
    md = check_tutor_speech("Look at **this**. {de:Ich sehe den Hund.}", allowed)
    assert not md.ok
    assert any("markdown" in issue for issue in md.issues)


def test_build_allowed_vocab_from_real_a1_akk_01_content() -> None:
    content_dir: Path = REPO_ROOT / "content"
    report = read_content_dir(content_dir)
    assert not report.errors

    allowed = build_allowed_vocab(
        [s.item for s in report.skills],
        [b.item for b in report.bundles],
        "A1-akk-01",
    )
    assert "hund" in allowed
    assert "einen" in allowed
    assert "kaffee" in allowed
    assert "verantwortung" not in allowed


def test_sentence_buffer_splits_cleanly_around_de_tags() -> None:
    buf = SentenceBuffer()
    out: list[str] = []
    chunks = [
        "Listen carefully. ",
        "{de:Ich sehe ",
        "den Hund.} ",
        "Now you try!",
    ]
    for chunk in chunks:
        out.extend(buf.push(chunk))
    out.extend(buf.flush())
    assert out == [
        "Listen carefully.",
        "{de:Ich sehe den Hund.}",
        "Now you try!",
    ]


# --- Tutor-made visuals (show_visual) --------------------------------------------------------

VISUAL_VOCAB = frozenset({"hund", "mann", "ich", "sehe", "habe", "einen"})


def _table(
    *rows: tuple[str | None, tuple[str, ...]], columns: tuple[str, ...] = ("Subject", "Object")
) -> ShowVisualAction:
    return ShowVisualAction(
        kind="table",
        title="Masculine articles",
        columns=columns,
        rows=tuple(VisualRow(label=label, cells=cells) for label, cells in rows),
    )


def _examples(*examples: tuple[str, str, str | None]) -> ShowVisualAction:
    return ShowVisualAction(
        kind="examples",
        title="More examples",
        examples=tuple(VisualExample(de=de, en=en, highlight=hl) for de, en, hl in examples),
    )


def test_table_with_taught_german_has_no_issues() -> None:
    table = _table(("the", ("der Hund", "den Hund")), (None, ("der Mann", "den Mann")))
    assert visual_issues(table, VISUAL_VOCAB) == ()


def test_table_with_untaught_german_is_rejected() -> None:
    table = _table(("the", ("der Elefant", "den Elefanten")))
    issues = visual_issues(table, VISUAL_VOCAB)
    assert any("elefant" in issue for issue in issues)


def test_table_row_with_wrong_cell_count_is_rejected() -> None:
    table = _table(("the", ("der Hund",)))
    assert "every table row needs one cell per column" in visual_issues(table, VISUAL_VOCAB)


def test_empty_example_list_and_markdown_are_rejected() -> None:
    assert visual_issues(_examples(), VISUAL_VOCAB) == ("an example list needs examples",)
    bold = _examples(("Ich sehe **den** Hund.", "I see the dog.", None))
    assert "contains markdown" in visual_issues(bold, VISUAL_VOCAB)


def test_english_in_titles_and_labels_is_not_level_checked() -> None:
    table = _table(
        ("masculine accusative", ("der Hund", "den Hund")), columns=("Nominative", "Accusative")
    )
    assert visual_issues(table, VISUAL_VOCAB) == ()


def test_keep_level_safe_visuals_keeps_only_the_last_good_visual() -> None:
    first = _examples(("Ich sehe den Hund.", "I see the dog.", "den"))
    bad = _table(("the", ("der Elefant", "den Elefanten")))
    last = _examples(("Ich habe einen Hund.", "I have a dog.", "einen"))
    other = RequestAdvanceAction(reason="ready")

    kept, dropped = keep_level_safe_visuals((first, other, bad, last), VISUAL_VOCAB)

    assert kept == (other, last)
    assert dropped == 2


def test_keep_level_safe_visuals_clears_a_highlight_not_in_the_sentence() -> None:
    visual = _examples(("Ich sehe den Hund.", "I see the dog.", "einen"))
    kept, dropped = keep_level_safe_visuals((visual,), VISUAL_VOCAB)
    assert dropped == 0
    assert isinstance(kept[0], ShowVisualAction)
    assert kept[0].examples[0].highlight is None


def test_show_visual_parses_inside_a_tutor_reply() -> None:
    reply = TutorTurnReply.model_validate(
        {
            "say": "Look at these examples.",
            "actions": [
                {
                    "type": "show_visual",
                    "kind": "examples",
                    "title": "More examples",
                    "examples": [{"de": "Ich sehe den Hund.", "en": "I see the dog."}],
                }
            ],
        }
    )
    assert isinstance(reply.actions[0], ShowVisualAction)
