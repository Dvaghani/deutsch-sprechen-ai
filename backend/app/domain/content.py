"""Content file formats: the hand-written skill item and the generated lesson bundle.

A skill item is one curriculum entry (``content/skills/<skill_id>.yaml``). Its ``rule_en`` is the
curated text that explanations are generated from, so a wrong rule means wrong feedback. A lesson
bundle (``content/lessons/<lesson_id>.json``) holds one lesson and its exercises. Cross-file rules
live in ``domain.content_validation``.
"""

from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.base import DomainModel, PictureId, Text
from app.domain.blocks import block_picture_ids
from app.domain.curriculum import SkillItem
from app.domain.schemas import CefrLevel, Example, Exercise, IdStr, Lesson
from app.domain.text import missing_words, normalize_answer, tokenize

SkillKind = Literal["grammar", "vocabulary", "sound", "chunk"]

MIN_EXAMPLES = 3
MAX_EXAMPLES = 5

MIN_VOCABULARY_ITEM_WORDS = 10


def missing_highlights(example: Example) -> tuple[str, ...]:
    """The highlight entries that do not occur as whole words, in order, in ``example.de``."""
    return missing_words(example.de, example.highlight)


class CommonError(DomainModel):
    """A typical learner mistake for one skill item: feeds the mistake engine and drill checker."""

    wrong: Text
    right: Text
    note_en: Text

    @model_validator(mode="after")
    def _differ(self) -> Self:
        if normalize_answer(self.wrong) == normalize_answer(self.right):
            raise ValueError("'wrong' and 'right' must differ")
        return self


class SkillVocab(DomainModel):
    """One word of a vocabulary skill item. Nouns are written with their article ("der Hund")."""

    de: Text
    en: Text
    picture: PictureId | None = None


def is_bare_noun(de: str) -> bool:
    """True for a single capitalised word ("Hund"): a noun written without its article.

    Deliberately simple: multi-word entries ("die Eltern", "guten Tag") are never flagged, and
    capitalised non-nouns written alone (a formal "Sie") would be, which the item can avoid by
    giving a phrase.
    """
    words = tokenize(de)
    stripped = de.strip()
    return len(words) == 1 and stripped[:1].isupper()


class SkillItemSpec(DomainModel):
    skill_id: IdStr
    kind: SkillKind
    level: CefrLevel
    order: Annotated[int, Field(ge=0)]
    title: Text
    rule_en: Text
    examples: Annotated[
        tuple[Example, ...], Field(min_length=MIN_EXAMPLES, max_length=MAX_EXAMPLES)
    ]
    prerequisites: tuple[IdStr, ...] = ()
    common_errors: tuple[CommonError, ...] = ()
    # Goethe A1 theme the item belongs to, e.g. "Familie" or "Essen und Trinken".
    topic: Text | None = None
    vocab: tuple[SkillVocab, ...] = ()

    @model_validator(mode="after")
    def _examples_and_prerequisites_are_sound(self) -> Self:
        for index, example in enumerate(self.examples):
            if missing := missing_highlights(example):
                raise ValueError(
                    f"examples.{index}.highlight: {', '.join(map(repr, missing))} "
                    f"not found as a word in {example.de!r}"
                )
        if len(set(self.prerequisites)) != len(self.prerequisites):
            raise ValueError("prerequisites must not repeat a skill_id")
        if self.kind == "vocabulary":
            self._check_vocabulary()
        return self

    def _check_vocabulary(self) -> None:
        if len(self.vocab) < MIN_VOCABULARY_ITEM_WORDS:
            raise ValueError(
                f"vocab: a vocabulary item needs at least {MIN_VOCABULARY_ITEM_WORDS} entries, "
                f"found {len(self.vocab)}"
            )
        for index, entry in enumerate(self.vocab):
            if is_bare_noun(entry.de):
                raise ValueError(
                    f"vocab.{index}.de: {entry.de!r} looks like a noun without its article "
                    "(write 'der Hund', 'die Katze', 'das Haus')"
                )

    def to_skill_item(self) -> SkillItem:
        """The slim curriculum view used by the session planner."""
        return SkillItem(
            skill_id=self.skill_id,
            level=self.level,
            order=self.order,
            prerequisites=self.prerequisites,
            title=self.title,
        )


class LessonBundle(DomainModel):
    """One lesson and its exercises, as stored in a single JSON file."""

    lesson: Lesson
    exercises: tuple[Exercise, ...]


def skill_picture_refs(spec: SkillItemSpec) -> tuple[tuple[str, PictureId], ...]:
    """Every picture a skill item uses, as (field path, picture id)."""
    return tuple(
        (f"vocab.{index}.picture", entry.picture)
        for index, entry in enumerate(spec.vocab)
        if entry.picture is not None
    )


def bundle_picture_refs(bundle: LessonBundle) -> tuple[tuple[str, PictureId], ...]:
    """Every picture a lesson bundle uses (vocab, slide blocks, exercise blocks), as
    (field path, picture id)."""
    refs: list[tuple[str, PictureId]] = [
        (f"lesson.vocab.{index}.picture", item.picture)
        for index, item in enumerate(bundle.lesson.vocab)
        if item.picture is not None
    ]
    for s_index, slide in enumerate(bundle.lesson.slides):
        for b_index, block in enumerate(slide.blocks):
            refs.extend(
                (f"lesson.slides.{s_index}.blocks.{b_index}", pid)
                for pid in block_picture_ids(block)
            )
    for e_index, exercise in enumerate(bundle.exercises):
        for b_index, block in enumerate(exercise.blocks):
            refs.extend(
                (f"exercises.{e_index}.blocks.{b_index}", pid) for pid in block_picture_ids(block)
            )
    return tuple(refs)


@dataclass(frozen=True)
class SyncCounts:
    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0


@dataclass(frozen=True)
class ContentSyncResult:
    """What ``ContentRepository.replace_all`` changed, per table."""

    skills: SyncCounts
    lessons: SyncCounts
    exercises: SyncCounts

    @property
    def changed(self) -> bool:
        return any(
            c.inserted or c.updated or c.deleted
            for c in (self.skills, self.lessons, self.exercises)
        )
