"""Spoken-text markup: English by default, German inside ``{de:...}``.

``"Hund is masculine, so {de:der} becomes {de:den}."`` becomes the segments
en "Hund is masculine, so", de "der", en "becomes", de "den", en ".". Pure logic, no I/O.
"""

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, field_validator

SpeechLanguage = Literal["de", "en"]
SPEECH_LANGUAGES: tuple[SpeechLanguage, ...] = get_args(SpeechLanguage)
DEFAULT_LANGUAGE: SpeechLanguage = "en"
_OPEN = "{"
_CLOSE = "}"
_TAG_END = ":"


class SpeechMarkupError(ValueError):
    """The inline speech markup is malformed (unbalanced braces, unknown language tag)."""

    def __init__(self, message: str, position: int) -> None:
        super().__init__(f"{message} (at character {position})")
        self.position = position


class SpeechSegment(BaseModel):
    """A run of text read by the voice of one language."""

    model_config = ConfigDict(frozen=True)

    language: SpeechLanguage
    text: str

    @field_validator("text")
    @classmethod
    def _text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("SpeechSegment text must not be empty")
        return value


def _as_language(tag: str, position: int) -> SpeechLanguage:
    for language in SPEECH_LANGUAGES:
        if tag == language:
            return language
    raise SpeechMarkupError(f"Unknown language tag {tag!r}", position)


def _parse_tag(markup: str, open_index: int) -> tuple[SpeechLanguage, str, int]:
    """Parse ``{tag:text}`` starting at ``open_index``; return language, text, next index."""
    tag_end = markup.find(_TAG_END, open_index + 1)
    close = markup.find(_CLOSE, open_index + 1)
    if close == -1:
        raise SpeechMarkupError("Unclosed '{'", open_index)
    if tag_end == -1 or tag_end > close:
        raise SpeechMarkupError("Expected '{language:text}'", open_index)
    tag = markup[open_index + 1 : tag_end]
    if _OPEN in tag:
        raise SpeechMarkupError("Nested '{' is not allowed", open_index + 1 + tag.index(_OPEN))
    language = _as_language(tag, open_index + 1)
    body = markup[tag_end + 1 : close]
    if _OPEN in body:
        raise SpeechMarkupError("Nested '{' is not allowed", tag_end + 1 + body.index(_OPEN))
    return language, body, close + 1


def _split_pieces(markup: str) -> list[tuple[SpeechLanguage, str]]:
    pieces: list[tuple[SpeechLanguage, str]] = []
    index = 0
    plain_start = 0
    while index < len(markup):
        char = markup[index]
        if char == _CLOSE:
            raise SpeechMarkupError("Unmatched '}'", index)
        if char != _OPEN:
            index += 1
            continue
        pieces.append((DEFAULT_LANGUAGE, markup[plain_start:index]))
        language, body, index = _parse_tag(markup, index)
        pieces.append((language, body))
        plain_start = index
    pieces.append((DEFAULT_LANGUAGE, markup[plain_start:]))
    return pieces


def _split_leading_glue(text: str) -> tuple[str, str]:
    """Split off the punctuation before the first letter or digit (``", then"`` -> ``",", "then"``).

    Text with no letter or digit at all is all glue.
    """
    start = next((i for i, char in enumerate(text) if char.isalnum()), len(text))
    return text[:start].replace(" ", ""), text[start:]


def parse_speech_markup(markup: str) -> list[SpeechSegment]:
    """Split markup into ordered segments; raise ``SpeechMarkupError`` when it is malformed.

    Whitespace is collapsed. Punctuation in front of a piece's first letter or digit (the "." in
    ``{de:der}. Then``) is glued to the end of the segment before it, or dropped at the very
    start. Adjacent segments of the same
    language are merged, so ``{de:a} {de:b}`` is one German segment.
    """
    merged: list[tuple[SpeechLanguage, str]] = []
    for language, raw in _split_pieces(markup):
        glue, text = _split_leading_glue(" ".join(raw.split()))
        if glue and merged:
            merged[-1] = (merged[-1][0], merged[-1][1] + glue)
        if not text:
            continue
        if merged and merged[-1][0] == language:
            merged[-1] = (language, f"{merged[-1][1]} {text}")
        else:
            merged.append((language, text))
    return [SpeechSegment(language=language, text=text) for language, text in merged]


_SENTENCE_END = (".", "!", "?")
_ENGLISH_BEFORE_END = (*_SENTENCE_END, ":")


def _german_segment_problems(before: str, german: str, after: str) -> list[str]:
    problems: list[str] = []
    before, german, after = before.strip(), german.strip(), after.strip()
    if before and not before.endswith(_ENGLISH_BEFORE_END):
        problems.append("the English before it does not end a sentence")
    if not german.endswith(_SENTENCE_END):
        problems.append("it does not end with . ! or ?")
    if after and not (after[0].isupper() or after[0].isdigit()):
        problems.append("the English after it does not start a new sentence")
    return problems


def narration_style_issues(text: str) -> list[str]:
    """List every ``{de:...}`` segment that breaks the narration style; empty when it is clean.

    The style is audio-course narration: the English teacher voice and the German voice hand over
    only at sentence boundaries. A German segment must be whole sentences: the English before it
    is empty or ends with ``. ! ? :``, the segment ends with ``. ! ?``, and the English after it is
    empty or starts with a capital letter or digit. Raises ``SpeechMarkupError`` for malformed
    markup.
    """
    pieces = _split_pieces(text)
    issues: list[str] = []
    for index, (language, body) in enumerate(pieces):
        if language != "de":
            continue
        # Pieces alternate English, German, English, ...; the neighbours of a German piece are
        # always English text (possibly empty).
        problems = _german_segment_problems(
            pieces[index - 1][1], body, pieces[index + 1][1] if index + 1 < len(pieces) else ""
        )
        if problems:
            issues.append(
                f"German {body.strip()!r} sits inside an English sentence: " + "; ".join(problems)
            )
    return issues
