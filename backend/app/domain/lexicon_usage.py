"""Which German words does ``content/`` use, and where? Pure logic over parsed content.

``german_texts`` lists every German string of the skills and lesson bundles (slide examples,
``say_it``, all block types, vocab, narration ``{de:...}`` segments, exercises). A text that is
deliberately wrong (``wrong_answers``, the wrong side of a contrast pair, a skill's common
errors) is flagged ``wrong`` so its tokens can be skipped by the dictionary. ``form_usage``
aggregates the texts into one record per surface form.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.blocks import (
    BlockModel,
    ClockBlock,
    ConjugationTableBlock,
    ContrastPairBlock,
    DialogueBlock,
    NounCardBlock,
    PictureSceneBlock,
    SeparableVerbBlock,
    TransformBlock,
    VocabGridBlock,
    WordOrderBlock,
)
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.schemas import Exercise, Narration, Slide
from app.domain.speech_markup import SpeechMarkupError, parse_speech_markup
from app.domain.text import tokenize


class SourcedItem[T](Protocol):
    """A parsed item and the file it came from (``content_validation.Sourced`` fits)."""

    @property
    def source(self) -> str: ...

    @property
    def item(self) -> T: ...


@dataclass(frozen=True)
class GermanText:
    """One German string of the content.

    ``units`` are the lesson ids it belongs to (a skill item's text belongs to every lesson that
    teaches the skill; ``skill:<id>`` when none does). ``wrong`` marks a deliberate mistake.
    """

    source: str
    field: str
    text: str
    units: tuple[str, ...]
    wrong: bool = False


@dataclass
class FormUsage:
    """Everything known about one surface form across the content."""

    form: str
    count: int = 0
    units: set[str] = field(default_factory=set)
    example: str = ""
    wrong_only: bool = True


# Words that only English has. An exercise answer containing one is an English meaning (the
# options of "What does ... mean?"), not German, and the dictionary skips it.
_ENGLISH_MARKERS = frozenset(
    {"you", "he", "she", "we", "they", "the", "to", "where", "are", "is", "have", "has", "must"}
    | {"may", "doesn't", "don't", "can't", "yes", "her", "his", "it's", "i'm"}
)


def is_skipped_token(token: str) -> bool:
    """A token that is not a dictionary word: digits ("7", "20-30") or a blank ("___")."""
    parts = token.replace("'", "-").replace("\u2019", "-").split("-")
    return all(part.isdigit() or set(part) == {"_"} for part in parts)


def looks_english(text: str) -> bool:
    """True when ``text`` contains a word that only English has (see ``_ENGLISH_MARKERS``)."""
    return not _ENGLISH_MARKERS.isdisjoint(tokenize(text))


def _block_texts(block: BlockModel) -> list[tuple[str, str, bool]]:
    """(field, German text, deliberately wrong) of one block."""
    out: list[tuple[str, str, bool]] = []
    if isinstance(block, NounCardBlock):
        out.append(("noun", block.noun, False))
        if block.plural:
            out.append(("plural", block.plural, False))
    elif isinstance(block, VocabGridBlock):
        out.extend((f"items.{i}.de", it.de, False) for i, it in enumerate(block.items))
    elif isinstance(block, PictureSceneBlock):
        out.extend(
            (f"pictures.{i}.label_de", it.label_de, False)
            for i, it in enumerate(block.pictures)
            if it.label_de
        )
    elif isinstance(block, TransformBlock):
        # "before" is often the deliberate mistake that morphs into "after".
        out.extend([("before", block.before, True), ("after", block.after, False)])
    elif isinstance(block, WordOrderBlock):
        out.append(("tokens", " ".join(t.text for t in block.tokens), False))
    elif isinstance(block, SeparableVerbBlock):
        out.extend([("infinitive", block.infinitive, False), ("sentence", block.sentence, False)])
    elif isinstance(block, ConjugationTableBlock):
        out.append(("verb", block.verb, False))
        out.extend((f"forms.{k}", v, False) for k, v in block.forms.model_dump().items())
    elif isinstance(block, ContrastPairBlock):
        out.extend([("wrong.de", block.wrong.de, True), ("right.de", block.right.de, False)])
    elif isinstance(block, DialogueBlock):
        out.extend((f"lines.{i}.de", line.de, False) for i, line in enumerate(block.lines))
    elif isinstance(block, ClockBlock):
        out.append(("formal_de", block.formal_de, False))
        if block.informal_de:
            out.append(("informal_de", block.informal_de, False))
    return out


def _spoken_segments(markup: str) -> list[str]:
    try:
        return [s.text for s in parse_speech_markup(markup) if s.language == "de"]
    except SpeechMarkupError:
        return []  # malformed markup is reported by the model validator, not here


def _narration_texts(narration: Narration | None) -> list[tuple[str, str]]:
    if narration is None:
        return []
    out: list[tuple[str, str]] = []
    for i, step in enumerate(narration.steps):
        out.extend((f"narration.steps.{i}.say", t) for t in _spoken_segments(step.say))
    for i, check in enumerate(narration.checks):
        out.extend((f"narration.checks.{i}.question", t) for t in _spoken_segments(check.question))
        out.extend((f"narration.checks.{i}.expected.{j}", e) for j, e in enumerate(check.expected))
    return out


def _slide_texts(index: int, slide: Slide) -> list[tuple[str, str, bool]]:
    prefix = f"lesson.slides.{index}"
    out: list[tuple[str, str, bool]] = [
        (f"{prefix}.examples.{i}.de", ex.de, False) for i, ex in enumerate(slide.examples)
    ]
    if slide.say_it:
        out.append((f"{prefix}.say_it", slide.say_it, False))
    for b_index, block in enumerate(slide.blocks):
        out.extend((f"{prefix}.blocks.{b_index}.{f}", t, w) for f, t, w in _block_texts(block))
    out.extend((f"{prefix}.{f}", t, False) for f, t in _narration_texts(slide.narration))
    return out


def _answer_texts(prefix: str, exercise: Exercise) -> list[tuple[str, str, bool]]:
    """Expected answers, wrong answers and choices of one exercise. Choices that are not an
    expected answer are distractors, so they count as deliberate mistakes. The answers of a
    listening multiple-choice question are left out (they may be English, and the German they
    answer about is the exercise's audio or dialogue, which is read); so is any answer with an
    English-only word."""
    if exercise.type == "multiple_choice" and exercise.mode == "listen":
        return [
            (f"{prefix}.wrong_answers.{i}", t, True) for i, t in enumerate(exercise.wrong_answers)
        ]
    out: list[tuple[str, str, bool]] = [
        (f"{prefix}.expected.{i}", t, False) for i, t in enumerate(exercise.expected)
    ]
    out.extend(
        (f"{prefix}.wrong_answers.{i}", t, True) for i, t in enumerate(exercise.wrong_answers)
    )
    out.extend(
        (f"{prefix}.choices.{i}", t, t not in exercise.expected)
        for i, t in enumerate(exercise.choices)
    )
    return [item for item in out if not looks_english(item[1])]


def _bundle_texts(entry: SourcedItem[LessonBundle]) -> list[GermanText]:
    bundle, source = entry.item, entry.source
    units = (bundle.lesson.lesson_id,)
    raw: list[tuple[str, str, bool]] = [
        (f"lesson.vocab.{i}.de", v.de, False) for i, v in enumerate(bundle.lesson.vocab)
    ]
    for s_index, slide in enumerate(bundle.lesson.slides):
        raw.extend(_slide_texts(s_index, slide))
    for e_index, ex in enumerate(bundle.exercises):
        prefix = f"exercises.{e_index}"
        raw.extend(_answer_texts(prefix, ex))
        if ex.prompt_de:
            raw.append((f"{prefix}.prompt_de", ex.prompt_de, False))
        if ex.audio_de:
            raw.append((f"{prefix}.audio_de", ex.audio_de, False))
        for b_index, block in enumerate(ex.blocks):
            raw.extend((f"{prefix}.blocks.{b_index}.{f}", t, w) for f, t, w in _block_texts(block))
    return [GermanText(source, f, t, units, w) for f, t, w in raw]


def _skill_texts(entry: SourcedItem[SkillItemSpec], units: tuple[str, ...]) -> list[GermanText]:
    spec, source = entry.item, entry.source
    out = [GermanText(source, f"examples.{i}.de", e.de, units) for i, e in enumerate(spec.examples)]
    out.extend(GermanText(source, f"vocab.{i}.de", v.de, units) for i, v in enumerate(spec.vocab))
    for i, err in enumerate(spec.common_errors):
        out.append(GermanText(source, f"common_errors.{i}.wrong", err.wrong, units, wrong=True))
        out.append(GermanText(source, f"common_errors.{i}.right", err.right, units))
    return out


def german_texts(
    skills: Sequence[SourcedItem[SkillItemSpec]], bundles: Sequence[SourcedItem[LessonBundle]]
) -> list[GermanText]:
    """Every German string in the content, in file order."""
    teaching: dict[str, list[str]] = defaultdict(list)
    for entry in bundles:
        for skill_id in entry.item.lesson.skill_ids:
            teaching[skill_id].append(entry.item.lesson.lesson_id)
    texts: list[GermanText] = []
    for bundle in bundles:
        texts.extend(_bundle_texts(bundle))
    for skill in skills:
        skill_id = skill.item.skill_id
        units = tuple(teaching[skill_id]) or (f"skill:{skill_id}",)
        texts.extend(_skill_texts(skill, units))
    return texts


def form_usage(texts: Iterable[GermanText]) -> dict[str, FormUsage]:
    """One record per surface form (digit-only tokens left out).

    ``example`` is the shortest non-wrong sentence the form occurs in (any sentence when it only
    occurs in wrong ones); ``wrong_only`` is true when every occurrence is a deliberate mistake.
    """
    usage: dict[str, FormUsage] = {}
    for item in texts:
        for token in tokenize(item.text):
            if is_skipped_token(token):
                continue
            record = usage.setdefault(token, FormUsage(token))
            record.count += 1
            record.units.update(item.units)
            better = (record.wrong_only and not item.wrong) or not record.example
            shorter = item.wrong == record.wrong_only and len(item.text) < len(record.example)
            if better or shorter:
                record.example = item.text
            record.wrong_only = record.wrong_only and item.wrong
    return usage
