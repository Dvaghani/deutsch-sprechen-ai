"""The five SPEC schemas as Pydantic v2 models (lesson, exercise, error record, learner
profile with patterns, session summary), plus the small value types they share.

All models are frozen and reject unknown fields. Sequences are tuples so instances stay
immutable; they accept and emit JSON lists. Domain logic returns updated copies.

``Levels`` follows the SPEC faithfully: speaking, listening, grammar and vocabulary carry a CEFR
level, while pronunciation is a 0..1 score (the SPEC example has ``"pronunciation": 0.62``).
"""

from datetime import date as Date
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.domain.base import DomainModel, PictureId, Text
from app.domain.blocks import Block, DialogueBlock
from app.domain.speech_markup import SpeechMarkupError, parse_speech_markup
from app.domain.text import normalize_answer

# Ids are used in file names, URLs and (hashed) keys, so the charset is restricted. Dots, colons
# and hyphens appear in the SPEC ids ("grammar.accusative.articles", "A1-akk-01", "s-0142").
IdStr = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")]
Score = Annotated[float, Field(ge=0.0, le=1.0)]
Difficulty = Annotated[int, Field(ge=1, le=5)]
MIN_CHOICES = 2

CefrLevel = Literal["A1", "A2", "B1", "B2"]
CEFR_ORDER: dict[CefrLevel, int] = {"A1": 1, "A2": 2, "B1": 3, "B2": 4}

ExerciseMode = Literal["speak", "write", "listen"]
ExerciseType = Literal[
    "fill_blank",
    "reorder",
    "translate",
    "read_aloud",
    "answer_question",
    "describe_picture",
    "roleplay",
    "multiple_choice",
    "dictation",
]
ErrorCategory = Literal["grammar", "vocabulary", "word_order", "pronunciation", "naturalness"]
Severity = Literal["meaning_ok", "meaning_unclear", "meaning_wrong"]
ErrorSource = Literal["speech", "text"]
PatternStatus = Literal["active", "improving", "resolved"]
SessionPhase = Literal[
    "lesson",
    "writing_drill",
    "speaking_drill",
    "guided_practice",
    "free_conversation",
    "review",
]


# --- Lesson -------------------------------------------------------------------------------


class Example(DomainModel):
    de: Text
    en: Text
    highlight: tuple[Text, ...] = ()


CueTarget = Literal["title", "explanation", "example", "say_it", "block"]
_INDEXED_CUE_TARGETS: tuple[CueTarget, ...] = ("example", "block")
MIN_CHECKS_PER_NARRATION = 1
MAX_CHECKS_PER_NARRATION = 2


def _require_speech_markup(value: str) -> str:
    try:
        parse_speech_markup(value)
    except SpeechMarkupError as exc:
        raise ValueError(f"invalid speech markup: {exc}") from exc
    return value


class NarrationCue(DomainModel):
    """What the slide highlights while a narration step plays.

    ``index`` is required for ``example`` and ``block`` (position in the slide's list, from 0)
    and forbidden for the other targets.
    """

    target: CueTarget
    index: Annotated[int, Field(ge=0)] | None = None

    @model_validator(mode="after")
    def _index_matches_target(self) -> Self:
        if self.target in _INDEXED_CUE_TARGETS and self.index is None:
            raise ValueError(f"a {self.target!r} cue needs an index")
        if self.target not in _INDEXED_CUE_TARGETS and self.index is not None:
            raise ValueError(f"a {self.target!r} cue takes no index")
        return self


class NarrationStep(DomainModel):
    say: Text  # speech markup: English by default, German inside {de:...}
    cue: NarrationCue | None = None

    @field_validator("say")
    @classmethod
    def _say_is_speech_markup(cls, value: str) -> str:
        return _require_speech_markup(value)


class QuickCheck(DomainModel):
    question: Text  # speech markup, spoken to the learner
    expected: Annotated[tuple[Text, ...], Field(min_length=1)]  # accepted German answers
    hint_en: Text | None = None

    @field_validator("question")
    @classmethod
    def _question_is_speech_markup(cls, value: str) -> str:
        return _require_speech_markup(value)


class Narration(DomainModel):
    """The scripted voice-over of one slide, followed by one or two quick-check questions."""

    steps: Annotated[tuple[NarrationStep, ...], Field(min_length=1)]
    checks: Annotated[
        tuple[QuickCheck, ...],
        Field(min_length=MIN_CHECKS_PER_NARRATION, max_length=MAX_CHECKS_PER_NARRATION),
    ]


class Slide(DomainModel):
    title: Text
    explanation_en: Text
    examples: tuple[Example, ...] = ()
    say_it: Text | None = None
    # Interactive blocks shown after the explanation and examples (see ``domain.blocks``).
    blocks: tuple[Block, ...] = ()
    # Spoken script with highlight cues and quick checks; ``make content-check`` requires it.
    narration: Narration | None = None


class VocabItem(DomainModel):
    de: Text
    en: Text
    audio: bool = False
    picture: PictureId | None = None


class Lesson(DomainModel):
    lesson_id: IdStr
    skill_ids: Annotated[tuple[IdStr, ...], Field(min_length=1)]
    level: CefrLevel
    goal: Text
    slides: Annotated[tuple[Slide, ...], Field(min_length=1)]
    key_points: tuple[Text, ...] = ()
    vocab: tuple[VocabItem, ...] = ()


# --- Exercise -----------------------------------------------------------------------------


class Exercise(DomainModel):
    exercise_id: IdStr
    lesson_id: IdStr
    skill_id: IdStr
    mode: ExerciseMode
    type: ExerciseType
    prompt_en: Text
    prompt_de: Text | None = None
    expected: tuple[Text, ...] = ()
    # Answers learners typically give that are wrong; the drill checker scores them against
    # ``expected`` (see docs/adr/0003).
    wrong_answers: tuple[Text, ...] = ()
    accept_rule: Text | None = None
    hint_en: Text | None = None
    difficulty: Difficulty
    # Blocks shown with the prompt (a picture_scene for describe_picture, a dialogue to listen to).
    blocks: tuple[Block, ...] = ()
    # The options of a multiple_choice exercise; every expected answer is one of them.
    choices: tuple[Text, ...] = ()
    # The German text the app speaks with text-to-speech in a listening exercise.
    audio_de: Text | None = None

    @model_validator(mode="after")
    def _type_and_mode_rules(self) -> Self:
        if self.type == "multiple_choice":
            self._check_multiple_choice()
        if self.mode == "listen" and not (
            self.audio_de or any(isinstance(b, DialogueBlock) for b in self.blocks)
        ):
            raise ValueError("a listen exercise needs audio_de or a dialogue block")
        if self.type == "dictation":
            self._check_dictation()
        return self

    def _check_multiple_choice(self) -> None:
        keys = {normalize_answer(choice) for choice in self.choices}
        if len(keys) < MIN_CHOICES or len(keys) != len(self.choices):
            raise ValueError(f"multiple_choice needs at least {MIN_CHOICES} distinct choices")
        if not self.expected:
            raise ValueError("multiple_choice needs at least one expected answer")
        if outside := [a for a in self.expected if a not in self.choices]:
            raise ValueError(f"expected {', '.join(map(repr, outside))} is not one of the choices")

    def _check_dictation(self) -> None:
        if self.mode != "listen":
            raise ValueError("dictation must use mode 'listen'")
        if not self.audio_de:
            raise ValueError("dictation needs audio_de")
        if self.expected != (self.audio_de,):
            raise ValueError("dictation expected must be exactly [audio_de]")


# --- Error record -------------------------------------------------------------------------


class Span(DomainModel):
    wrong: str
    right: str


class ErrorRecord(DomainModel):
    """One mistake from the mistake engine. ``rule_id`` and ``pattern_id`` are optional: an
    error the engine cannot map to a curated rule is still logged and still grouped."""

    error_id: IdStr
    session_id: IdStr
    exercise_id: IdStr | None = None
    source: ErrorSource
    learner_said: Text
    correct: Text
    category: ErrorCategory
    subtype: IdStr
    span: Span | None = None
    rule_id: IdStr | None = None
    explanation_en: Text | None = None
    severity: Severity
    pattern_id: IdStr | None = None


# --- Learner profile with patterns --------------------------------------------------------


class Levels(DomainModel):
    """CEFR level per language skill; pronunciation is a 0..1 score. ``None`` = not assessed."""

    speaking: CefrLevel | None = None
    listening: CefrLevel | None = None
    grammar: CefrLevel | None = None
    vocabulary: CefrLevel | None = None
    pronunciation: Score | None = None


class SkillState(DomainModel):
    """Mastery and spaced-review state of one curriculum item for one learner.

    ``review_step`` indexes ``REVIEW_LADDER_DAYS`` (see ``domain.mastery``). The interval in days
    is derived from it, so the two cannot disagree.
    """

    skill_id: IdStr
    mastery: Score = 0.0
    last_seen: Date | None = None
    next_review: Date | None = None
    review_step: Annotated[int, Field(ge=0)] = 0


class Pattern(DomainModel):
    """A group of recurring errors. See ``domain.patterns`` for how it evolves.

    ``last_closed_session_id`` is the last session that was counted as a correct session; it
    makes session close-out idempotent.
    """

    pattern_id: IdStr
    description: Text
    count: Annotated[int, Field(ge=0)]
    first_seen: Date
    last_seen: Date
    correct_streak_sessions: Annotated[int, Field(ge=0)] = 0
    seen_in_free_talk: bool = False
    status: PatternStatus = "active"
    rule_id: IdStr | None = None
    category: ErrorCategory | None = None
    subtype: IdStr | None = None
    last_closed_session_id: IdStr | None = None

    @model_validator(mode="after")
    def _dates_in_order(self) -> Self:
        if self.last_seen < self.first_seen:
            raise ValueError("last_seen must not be before first_seen")
        return self


class Learner(DomainModel):
    """The learner's own data, without the progress records kept in their own tables."""

    learner_id: IdStr
    native_language: Annotated[str, StringConstraints(min_length=2, max_length=16)]
    goals: tuple[Text, ...] = ()
    interests: tuple[Text, ...] = ()
    levels: Levels = Levels()


class LearnerProfile(Learner):
    """The full SPEC profile: the learner plus skills, patterns and personal facts."""

    skills: dict[IdStr, SkillState] = Field(default_factory=dict)
    patterns: tuple[Pattern, ...] = ()
    facts: tuple[Text, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def _fill_skill_ids(cls, data: object) -> object:
        """In the SPEC JSON a skill's id is the dict key; copy it into the value."""
        if not isinstance(data, dict):
            return data
        skills = data.get("skills")
        if not isinstance(skills, dict):
            return data
        filled = {
            key: {"skill_id": key, **value} if isinstance(value, dict) else value
            for key, value in skills.items()
        }
        return {**data, "skills": filled}

    @model_validator(mode="after")
    def _skill_keys_match_ids(self) -> Self:
        for key, state in self.skills.items():
            if key != state.skill_id:
                raise ValueError(f"skills key {key!r} does not match skill_id {state.skill_id!r}")
        return self


# --- Session summary ----------------------------------------------------------------------


class StoppedAt(DomainModel):
    lesson_id: IdStr
    phase: SessionPhase
    exercise_id: IdStr | None = None


class PatternUpdate(DomainModel):
    pattern_id: IdStr
    change: PatternStatus


class Fluency(DomainModel):
    words_per_min: Annotated[float, Field(ge=0)]
    mean_pause_s: Annotated[float, Field(ge=0)]


class SessionSummary(DomainModel):
    session_id: IdStr
    date: Date
    taught: tuple[IdStr, ...] = ()
    stopped_at: StoppedAt | None = None
    wins: tuple[Text, ...] = ()
    pattern_updates: tuple[PatternUpdate, ...] = ()
    fluency: Fluency | None = None
    mood: Text | None = None
    next_time: Text | None = None
