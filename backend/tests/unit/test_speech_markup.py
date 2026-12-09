import pytest
from pydantic import ValidationError

from app.domain.speech_markup import (
    SpeechMarkupError,
    SpeechSegment,
    narration_style_issues,
    parse_speech_markup,
)


def pairs(markup: str) -> list[tuple[str, str]]:
    return [(s.language, s.text) for s in parse_speech_markup(markup)]


def test_mixed_sentence_alternates_languages() -> None:
    markup = "Hund is masculine, so {de:der} becomes {de:den}. Listen: {de:Ich sehe den Hund.}"
    assert pairs(markup) == [
        ("en", "Hund is masculine, so"),
        ("de", "der"),
        ("en", "becomes"),
        ("de", "den."),
        ("en", "Listen:"),
        ("de", "Ich sehe den Hund."),
    ]


def test_plain_text_is_english() -> None:
    assert pairs("Hello there") == [("en", "Hello there")]


def test_only_german() -> None:
    assert pairs("{de:Guten Morgen}") == [("de", "Guten Morgen")]


@pytest.mark.parametrize("markup", ["", "   ", "\n\t", "{de:  }", "{de:}"])
def test_blank_input_gives_no_segments(markup: str) -> None:
    assert parse_speech_markup(markup) == []


def test_whitespace_is_collapsed_and_stripped() -> None:
    assert pairs("  one \n  two  {de:  eins \t zwei }  ") == [
        ("en", "one two"),
        ("de", "eins zwei"),
    ]


def test_adjacent_same_language_segments_merge() -> None:
    assert pairs("{de:der} {de:Hund}") == [("de", "der Hund")]
    assert pairs("{de:der}{de:Hund}") == [("de", "der Hund")]


def test_punctuation_between_segments_attaches_to_previous() -> None:
    assert pairs("{de:der}, {de:den}") == [("de", "der, den")]
    assert pairs("{de:der} ... then {de:den}") == [("de", "der..."), ("en", "then"), ("de", "den")]


def test_trailing_punctuation_stays_with_the_german_segment() -> None:
    assert pairs("Say {de:Hallo}.") == [("en", "Say"), ("de", "Hallo.")]


def test_leading_punctuation_only_is_dropped() -> None:
    assert pairs("... {de:Hallo}") == [("de", "Hallo")]


def test_unicode_is_kept() -> None:
    assert pairs("{de:Müßige Bären}") == [("de", "Müßige Bären")]
    assert pairs("Nice 😀 {de:schön}") == [("en", "Nice 😀"), ("de", "schön")]


def test_colon_inside_german_text_is_fine() -> None:
    assert pairs("{de:Achtung: Hund}") == [("de", "Achtung: Hund")]


@pytest.mark.parametrize(
    ("markup", "message"),
    [
        ("{de:Hallo", "Unclosed"),
        ("Hallo}", "Unmatched"),
        ("{de:a}}", "Unmatched"),
        ("{de:a {de:b}}", "Nested"),
        ("{ {de:x} }", "Nested"),
        ("{fr:Bonjour}", "Unknown language tag 'fr'"),
        ("{DE:Hallo}", "Unknown language tag"),
        ("{:Hallo}", "Unknown language tag"),
        ("{Hallo}", "Expected"),
        ("{de Hallo}", "Expected"),
    ],
)
def test_malformed_markup_raises_typed_error(markup: str, message: str) -> None:
    with pytest.raises(SpeechMarkupError, match=message):
        parse_speech_markup(markup)


def test_error_carries_position() -> None:
    with pytest.raises(SpeechMarkupError) as info:
        parse_speech_markup("ab {fr:x}")
    assert info.value.position == 4


def test_segment_rejects_blank_text_and_unknown_language() -> None:
    with pytest.raises(ValidationError):
        SpeechSegment(language="de", text="  ")
    with pytest.raises(ValidationError):
        SpeechSegment(language="fr", text="x")


def test_segment_is_frozen() -> None:
    segment = SpeechSegment(language="de", text="x")
    with pytest.raises(ValidationError):
        segment.text = "y"  # type: ignore[misc]


GOOD_NARRATION = (
    "Look at this sentence. {de:Ich sehe den Hund.} The dog is the object here. "
    "Listen. {de:Der Hund. Den Hund.} Your turn."
)


def test_narration_with_whole_german_sentences_has_no_issues() -> None:
    assert narration_style_issues(GOOD_NARRATION) == []


def test_german_word_inside_english_sentence_is_flagged_each_time() -> None:
    issues = narration_style_issues("so {de:der} becomes {de:den}.")
    assert len(issues) == 2
    assert "'der'" in issues[0]
    assert "'den'" in issues[1]


@pytest.mark.parametrize(
    "text", ["", "Only English here.", "{de:Guten Morgen!}", "Say: {de:Hallo?}"]
)
def test_narration_edges_are_clean(text: str) -> None:
    assert narration_style_issues(text) == []


def test_german_after_a_colon_is_allowed_but_after_a_comma_is_not() -> None:
    assert narration_style_issues("Say it like this: {de:Ich bin müde.}") == []
    assert len(narration_style_issues("Say it, {de:Ich bin müde.}")) == 1


def test_german_without_final_punctuation_is_flagged() -> None:
    issues = narration_style_issues("Listen. {de:Der Hund} Your turn.")
    assert len(issues) == 1
    assert "does not end with" in issues[0]


def test_english_continuing_in_lowercase_after_german_is_flagged() -> None:
    issues = narration_style_issues("Listen. {de:Der Hund.} and then the cat.")
    assert len(issues) == 1
    assert "does not start a new sentence" in issues[0]


def test_malformed_markup_raises_in_narration_check() -> None:
    with pytest.raises(SpeechMarkupError):
        narration_style_issues("Listen. {de:Der Hund.")
