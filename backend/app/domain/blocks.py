"""The block catalog: named, typed building blocks that lesson JSON references by ``type``.

A block is one interactive or visual element of a slide or exercise (a noun card, a case table, an
animated word-order sentence, a dialogue, ...). Lessons only name a block and give its props; the
React components in `frontend/src/components/blocks/` draw them. Whatever the front end needs to
compute (table cells, the diff of a ``transform``) is derived from the props there, so the props
stay small and cannot contradict built-in grammar data.

The class docstrings and the ``*_EXAMPLE`` constants feed ``content/BLOCKS.md`` (see
``domain.blocks_catalog``), the reference the lesson-generating AI works from. Every example is
validated by a test, so the catalog cannot drift from the models.
"""

from collections.abc import Hashable, Sequence
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import Field, StringConstraints, model_validator

from app.domain.base import DomainModel, PictureId, Text
from app.domain.text import missing_words, tokenize

Article = Literal["der", "die", "das"]
Case = Literal["nominative", "accusative", "dative"]
Gender = Literal["masculine", "feminine", "neuter", "plural"]
ArticleRow = Literal["definite", "indefinite", "negative", "possessive_mein"]
Tense = Literal["present", "perfect", "praeteritum"]
CalloutTone = Literal["tip", "warning", "culture", "memory_trick"]
WordRole = Literal[
    "subject",
    "verb",
    "verb_part",
    "object",
    "time",
    "place",
    "manner",
    "question_word",
    "conjunction",
    "negation",
    "other",
]
ConjugationKey = Literal["ich", "du", "er_sie_es", "wir", "ihr", "sie_Sie"]

ALL_GENDERS: tuple[Gender, ...] = get_args(Gender)
DEFAULT_ARTICLE_ROWS: tuple[ArticleRow, ...] = ("definite", "indefinite", "negative")

_CLOCK_TIME = r"^(?:[01]\d|2[0-3]):[0-5]\d$"


def _require_unique(values: Sequence[Hashable], field: str) -> None:
    if len(set(values)) != len(values):
        raise ValueError(f"{field} must not repeat an entry")


# --- Vocabulary -----------------------------------------------------------------------------


class NounCardBlock(DomainModel):
    """One noun as a gender-coloured card (der blue, die red, das green) with audio.

    Use it to introduce a single noun that deserves attention, with its article, plural and a
    picture. For many nouns at once use ``vocab_grid``.

    Rules: ``noun`` starts with a capital letter; ``plural`` is the full plural noun
    ("Hunde"), or null when the noun has no plural.
    """

    type: Literal["noun_card"]
    noun: Text = Field(description="The noun without its article, capitalised.")
    article: Article
    plural: Text | None = Field(
        description='The full plural noun without article ("Hunde"); null = no plural.'
    )
    en: Text = Field(description="English meaning.")
    picture: PictureId | None = None

    @model_validator(mode="after")
    def _noun_is_capitalised(self) -> Self:
        if not self.noun[0].isupper():
            raise ValueError(f"noun {self.noun!r} must start with a capital letter")
        return self


NOUN_CARD_EXAMPLE: dict[str, Any] = {
    "type": "noun_card",
    "noun": "Hund",
    "article": "der",
    "plural": "Hunde",
    "en": "dog",
    "picture": "dog",
}


class VocabGridItem(DomainModel):
    de: Text = Field(description='German word; nouns with their article ("der Hund").')
    en: Text
    picture: PictureId | None = None


class VocabGridBlock(DomainModel):
    """A grid of picture cards; tapping a card plays the German word.

    Use it to present or review a themed set of words (2 to 24). Give nouns with their article.
    """

    type: Literal["vocab_grid"]
    title_en: Text | None = None
    items: Annotated[tuple[VocabGridItem, ...], Field(min_length=2, max_length=24)]


VOCAB_GRID_EXAMPLE: dict[str, Any] = {
    "type": "vocab_grid",
    "title_en": "Pets",
    "items": [
        {"de": "der Hund", "en": "dog", "picture": "dog"},
        {"de": "die Katze", "en": "cat", "picture": "cat"},
    ],
}


class PictureSceneItem(DomainModel):
    picture: PictureId
    label_de: Text | None = Field(
        default=None, description="German label shown under the picture; null = no label."
    )


class PictureSceneBlock(DomainModel):
    """One to eight pictures shown together as a scene.

    Use it for ``describe_picture`` exercises (leave ``label_de`` empty so the learner has to
    find the words) and for slides that set a scene.
    """

    type: Literal["picture_scene"]
    pictures: Annotated[tuple[PictureSceneItem, ...], Field(min_length=1, max_length=8)]
    caption_en: Text | None = None


PICTURE_SCENE_EXAMPLE: dict[str, Any] = {
    "type": "picture_scene",
    "pictures": [{"picture": "dog", "label_de": None}, {"picture": "house"}],
    "caption_en": "Describe what you see.",
}


# --- Grammar visuals ------------------------------------------------------------------------


class ArticleTableBlock(DomainModel):
    """The article table of one case, with changed cells optionally highlighted and animated.

    Use it to show how articles (der/die/das, ein/eine, kein, mein) behave in a case. The cell
    content is computed by the front end from built-in grammar data; the props only select what
    to show.

    Rules: ``columns`` and ``rows`` are non-empty and do not repeat an entry;
    ``highlight_changes_from`` differs from ``case``.
    """

    type: Literal["article_table"]
    case: Case
    columns: Annotated[tuple[Gender, ...], Field(min_length=1)] = ALL_GENDERS
    rows: Annotated[tuple[ArticleRow, ...], Field(min_length=1)] = DEFAULT_ARTICLE_ROWS
    highlight_changes_from: Case | None = Field(
        default=None,
        description="Cells that differ from this case are highlighted and animated; null = none.",
    )

    @model_validator(mode="after")
    def _selection_is_sound(self) -> Self:
        _require_unique(self.columns, "columns")
        _require_unique(self.rows, "rows")
        if self.highlight_changes_from == self.case:
            raise ValueError("highlight_changes_from must differ from case")
        return self


ARTICLE_TABLE_EXAMPLE: dict[str, Any] = {
    "type": "article_table",
    "case": "accusative",
    "columns": ["masculine", "feminine", "neuter", "plural"],
    "rows": ["definite", "indefinite", "negative"],
    "highlight_changes_from": "nominative",
}


class TransformBlock(DomainModel):
    """An animated change from one sentence to another; the front end computes the diff.

    Use it to show a correction or a rule in action: the wrong or old form morphs into the right
    or new one (for example nominative to accusative, or statement to question).

    Rules: ``before`` differs from ``after``.
    """

    type: Literal["transform"]
    before: Text
    after: Text
    label_en: Text | None = Field(default=None, description="What changes, in a few words.")

    @model_validator(mode="after")
    def _differ(self) -> Self:
        if self.before == self.after:
            raise ValueError("before and after must differ")
        return self


TRANSFORM_EXAMPLE: dict[str, Any] = {
    "type": "transform",
    "before": "Ich sehe der Hund.",
    "after": "Ich sehe den Hund.",
    "label_en": "Masculine object: der becomes den",
}


class WordToken(DomainModel):
    text: Text
    role: WordRole


class WordOrderBlock(DomainModel):
    """A sentence as colour-coded slots; tokens animate into place.

    Use it for verb position (conjugated verb in slot 2, separable prefix or second verb at the
    end), questions, subordinate clauses and the time-manner-place order. ``tokens`` is the
    sentence in its correct order, in sentence order.

    Rules: at least 2 tokens; at least one token has role ``verb``; ``highlight_position`` is a
    1-based slot number within the tokens.
    """

    type: Literal["word_order"]
    tokens: Annotated[tuple[WordToken, ...], Field(min_length=2)]
    highlight_position: int | None = Field(
        default=None, description="1-based slot to emphasise, for example 2 for the verb."
    )
    caption_en: Text | None = None

    @model_validator(mode="after")
    def _slots_are_sound(self) -> Self:
        if not any(token.role == "verb" for token in self.tokens):
            raise ValueError("at least one token must have the role 'verb'")
        position = self.highlight_position
        if position is not None and not 1 <= position <= len(self.tokens):
            raise ValueError(
                f"highlight_position {position} is outside 1..{len(self.tokens)} "
                "(slots are 1-based)"
            )
        return self


WORD_ORDER_EXAMPLE: dict[str, Any] = {
    "type": "word_order",
    "tokens": [
        {"text": "Ich", "role": "subject"},
        {"text": "stehe", "role": "verb"},
        {"text": "um sieben Uhr", "role": "time"},
        {"text": "auf", "role": "verb_part"},
    ],
    "highlight_position": 2,
    "caption_en": "The conjugated verb is always in position 2; the prefix goes to the end.",
}


class SeparableVerbBlock(DomainModel):
    """An animation that splits a separable verb: the prefix jumps to the end of the sentence.

    Use it when teaching separable verbs (aufstehen, anrufen, einkaufen, ...).

    Rules: ``infinitive`` starts with ``prefix`` and is longer than it; ``prefix`` occurs as a
    word in ``sentence``.
    """

    type: Literal["separable_verb"]
    infinitive: Text = Field(description='The verb as in a dictionary, e.g. "aufstehen".')
    prefix: Text = Field(description='The separable prefix, e.g. "auf".')
    sentence: Text = Field(description="A sentence with the verb split, e.g. 'Ich stehe um 7 auf.'")

    @model_validator(mode="after")
    def _prefix_fits(self) -> Self:
        if not self.infinitive.casefold().startswith(self.prefix.casefold()) or len(
            self.infinitive
        ) <= len(self.prefix):
            raise ValueError(
                f"infinitive {self.infinitive!r} must start with the prefix {self.prefix!r} "
                "and be longer"
            )
        if self.prefix.casefold() not in tokenize(self.sentence):
            raise ValueError(f"prefix {self.prefix!r} does not occur as a word in the sentence")
        return self


SEPARABLE_VERB_EXAMPLE: dict[str, Any] = {
    "type": "separable_verb",
    "infinitive": "aufstehen",
    "prefix": "auf",
    "sentence": "Ich stehe um sieben Uhr auf.",
}


class ConjugationForms(DomainModel):
    ich: Text
    du: Text
    er_sie_es: Text
    wir: Text
    ihr: Text
    sie_Sie: Text


class ConjugationTableBlock(DomainModel):
    """The six forms of one verb in one tense, with chosen forms highlighted.

    Use it when introducing or reviewing a verb's conjugation. Put the forms the lesson is about
    (stem changes, irregular forms) in ``highlight`` and explain them in ``irregular_note_en``.

    Rules: ``forms`` has exactly the six keys, none empty; ``highlight`` does not repeat a key.
    """

    type: Literal["conjugation_table"]
    verb: Text = Field(description='Infinitive, e.g. "sprechen".')
    en: Text = Field(description="English meaning of the verb.")
    tense: Tense
    forms: ConjugationForms
    highlight: tuple[ConjugationKey, ...] = ()
    irregular_note_en: Text | None = None

    @model_validator(mode="after")
    def _highlight_is_unique(self) -> Self:
        _require_unique(self.highlight, "highlight")
        return self


CONJUGATION_TABLE_EXAMPLE: dict[str, Any] = {
    "type": "conjugation_table",
    "verb": "sprechen",
    "en": "to speak",
    "tense": "present",
    "forms": {
        "ich": "spreche",
        "du": "sprichst",
        "er_sie_es": "spricht",
        "wir": "sprechen",
        "ihr": "sprecht",
        "sie_Sie": "sprechen",
    },
    "highlight": ["du", "er_sie_es"],
    "irregular_note_en": "e becomes i in the du and er/sie/es forms.",
}


class ContrastPairSide(DomainModel):
    de: Text
    en: Text | None = None


class ContrastRightSide(DomainModel):
    de: Text
    en: Text


class ContrastPairBlock(DomainModel):
    """A wrong sentence and its correction side by side, marked with a cross and a tick.

    Use it for the typical mistake of the skill (take them from the skill item's common errors)
    with a one-line reason in ``note_en``.

    Rules: ``wrong.de`` differs from ``right.de``.
    """

    type: Literal["contrast_pair"]
    wrong: ContrastPairSide
    right: ContrastRightSide
    note_en: Text

    @model_validator(mode="after")
    def _differ(self) -> Self:
        if self.wrong.de == self.right.de:
            raise ValueError("wrong.de and right.de must differ")
        return self


CONTRAST_PAIR_EXAMPLE: dict[str, Any] = {
    "type": "contrast_pair",
    "wrong": {"de": "Ich habe ein Hund.", "en": None},
    "right": {"de": "Ich habe einen Hund.", "en": "I have a dog."},
    "note_en": "Hund is masculine, so the object takes einen.",
}


# --- Context --------------------------------------------------------------------------------


class DialogueLine(DomainModel):
    speaker: Text
    voice: Literal["female", "male"] = Field(
        description="The speaker's voice for text-to-speech: female or male, matching the avatar."
    )
    avatar: PictureId | None = Field(
        default=None, description="Picture shown next to the speaker, e.g. a person emoji."
    )
    de: Text
    en: Text
    highlight: tuple[Text, ...] = Field(
        default=(), description="Words or phrases of ``de`` to colour; they must occur in it."
    )

    @model_validator(mode="after")
    def _highlight_occurs(self) -> Self:
        if missing := missing_words(self.de, self.highlight):
            raise ValueError(f"highlight {', '.join(map(repr, missing))} not found in {self.de!r}")
        return self


class DialogueBlock(DomainModel):
    """A short conversation as chat bubbles; each line can be played with text-to-speech.

    Use it to show the target language in a realistic situation. Every lesson needs at least one
    in its slides. Keep to 2 to 12 short lines at the lesson's level.

    Rules: every ``highlight`` entry occurs as a word (or word sequence) in the line's ``de``.
    The same ``speaker`` always has the same ``voice`` within the block. Pick ``voice`` to match
    the speaker (a woman is ``female``, a man ``male``) and the ``avatar``.
    """

    type: Literal["dialogue"]
    title_en: Text | None = None
    lines: Annotated[tuple[DialogueLine, ...], Field(min_length=2, max_length=12)]

    @model_validator(mode="after")
    def _one_voice_per_speaker(self) -> Self:
        voices: dict[str, str] = {}
        for line in self.lines:
            if voices.setdefault(line.speaker, line.voice) != line.voice:
                raise ValueError(f"speaker {line.speaker!r} has more than one voice")
        return self


DIALOGUE_EXAMPLE: dict[str, Any] = {
    "type": "dialogue",
    "title_en": "At the dog park",
    "lines": [
        {
            "speaker": "Anna",
            "voice": "female",
            "avatar": "woman",
            "de": "Hast du einen Hund?",
            "en": "Do you have a dog?",
            "highlight": ["einen Hund"],
        },
        {
            "speaker": "Tom",
            "voice": "male",
            "avatar": "man",
            "de": "Ja, ich habe einen Hund.",
            "en": "Yes, I have a dog.",
            "highlight": ["einen Hund"],
        },
    ],
}


class ClockBlock(DomainModel):
    """An analogue clock face with the time written out in German.

    Use it for telling the time (formal 24-hour reading and, if useful, the everyday one).

    Rules: ``time`` is "HH:MM" from 00:00 to 23:59.
    """

    type: Literal["clock"]
    time: Annotated[str, StringConstraints(pattern=_CLOCK_TIME)] = Field(
        description='24-hour "HH:MM", 00:00 to 23:59.'
    )
    formal_de: Text = Field(description='Formal reading, e.g. "vierzehn Uhr dreißig".')
    informal_de: Text | None = Field(default=None, description='Everyday reading, "halb drei".')


CLOCK_EXAMPLE: dict[str, Any] = {
    "type": "clock",
    "time": "14:30",
    "formal_de": "vierzehn Uhr dreißig",
    "informal_de": "halb drei",
}


class CalloutBlock(DomainModel):
    """A highlighted note: a tip, a warning, a cultural remark or a memory trick.

    Use it sparingly for the one thing the learner must not miss.
    """

    type: Literal["callout"]
    tone: CalloutTone
    text_en: Text


CALLOUT_EXAMPLE: dict[str, Any] = {
    "type": "callout",
    "tone": "memory_trick",
    "text_en": "Only masculine changes: der, ein and kein gain an -en.",
}


Block = Annotated[
    NounCardBlock
    | ArticleTableBlock
    | TransformBlock
    | WordOrderBlock
    | SeparableVerbBlock
    | ConjugationTableBlock
    | DialogueBlock
    | VocabGridBlock
    | PictureSceneBlock
    | ContrastPairBlock
    | ClockBlock
    | CalloutBlock,
    Field(discriminator="type"),
]

BlockModel = (
    NounCardBlock
    | ArticleTableBlock
    | TransformBlock
    | WordOrderBlock
    | SeparableVerbBlock
    | ConjugationTableBlock
    | DialogueBlock
    | VocabGridBlock
    | PictureSceneBlock
    | ContrastPairBlock
    | ClockBlock
    | CalloutBlock
)

# Catalog order (also the order in content/BLOCKS.md): each block model with its example.
BLOCK_CATALOG: tuple[tuple[type[BlockModel], dict[str, Any]], ...] = (
    (NounCardBlock, NOUN_CARD_EXAMPLE),
    (VocabGridBlock, VOCAB_GRID_EXAMPLE),
    (PictureSceneBlock, PICTURE_SCENE_EXAMPLE),
    (ArticleTableBlock, ARTICLE_TABLE_EXAMPLE),
    (TransformBlock, TRANSFORM_EXAMPLE),
    (WordOrderBlock, WORD_ORDER_EXAMPLE),
    (SeparableVerbBlock, SEPARABLE_VERB_EXAMPLE),
    (ConjugationTableBlock, CONJUGATION_TABLE_EXAMPLE),
    (ContrastPairBlock, CONTRAST_PAIR_EXAMPLE),
    (DialogueBlock, DIALOGUE_EXAMPLE),
    (ClockBlock, CLOCK_EXAMPLE),
    (CalloutBlock, CALLOUT_EXAMPLE),
)


def block_type_name(model: type[BlockModel]) -> str:
    """The ``type`` value of a block model."""
    return str(get_args(model.model_fields["type"].annotation)[0])


def block_picture_ids(block: BlockModel) -> tuple[PictureId, ...]:
    """Every picture id a block refers to, in order (duplicates kept)."""
    ids: list[str | None] = []
    if isinstance(block, NounCardBlock):
        ids.append(block.picture)
    elif isinstance(block, VocabGridBlock):
        ids.extend(item.picture for item in block.items)
    elif isinstance(block, PictureSceneBlock):
        ids.extend(item.picture for item in block.pictures)
    elif isinstance(block, DialogueBlock):
        ids.extend(line.avatar for line in block.lines)
    return tuple(i for i in ids if i is not None)
