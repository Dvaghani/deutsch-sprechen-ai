"""Lesson conductor: pure-domain state machine for live conversational lessons.

No I/O, no clock, no LLM calls. The conductor turns a lesson JSON (+ exercises and optional
``SessionPlan``) into six structured phases:
  1. ``warmup``: resume point + up to 3 active recurring error patterns (or quick goal warm-up)
  2. ``present``: walk through the lesson's slides using slide blocks as the whiteboard
  3. ``guided_practice``: slide quick checks and say-it lines
  4. ``drill``: lesson exercises
  5. ``free_use``: short open conversation that forces the lesson's target point
  6. ``wrap_up``: session summary and encouragement

Code owns every phase transition, exit criterion, turn budget, and correction policy. The LLM
speaks inside the current phase and may only *request* an advance.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.domain.base import DomainModel, Text
from app.domain.content import CommonError, SkillItemSpec
from app.domain.mastery import PracticeContext, PracticeOutcome
from app.domain.mistake_engine import AnswerEvaluation
from app.domain.patterns import plain_label
from app.domain.schemas import (
    CefrLevel,
    ErrorRecord,
    Exercise,
    IdStr,
    Lesson,
    Pattern,
    SessionPhase,
    SessionSummary,
    StoppedAt,
)
from app.domain.session_plan import SessionPlan

TUTOR_TURN_PROMPT_ID = "tutor_turn"
TUTOR_REWRITE_PROMPT_ID = "tutor_rewrite"
SESSION_SUMMARY_PROMPT_ID = "session_summary"

LivePhase = Literal["warmup", "present", "guided_practice", "drill", "free_use", "wrap_up"]
LIVE_PHASE_ORDER: tuple[LivePhase, ...] = (
    "warmup",
    "present",
    "guided_practice",
    "drill",
    "free_use",
    "wrap_up",
)

LIVE_PHASE_LABELS: Mapping[LivePhase, str] = {
    "warmup": "Warm-up",
    "present": "Present",
    "guided_practice": "Guided practice",
    "drill": "Drill",
    "free_use": "Free use",
    "wrap_up": "Wrap-up",
}

# Named constants for phase exit criteria and turn budgets.
GUIDED_STREAK_TO_PASS = 3
DRILL_STREAK_TO_PASS = 3
MAX_ITEM_ATTEMPTS = 2
MAX_GUIDED_ITEMS = 6
MAX_DRILL_ITEMS = 8
FREE_USE_MIN_TURNS = 3
FREE_USE_TURN_BUDGET = 6
WRAP_UP_TURN_BUDGET = 2
WARMUP_EMPTY_TURN_BUDGET = 2
RECENT_HISTORY_TURNS = 6
NEXT_STEP_STAY = (
    "Stay on the current item. End your reply with one clear question or request about "
    "the current item."
)


# --- Structured LLM actions & reply -------------------------------------------------------


class ShowBlockAction(DomainModel):
    type: Literal["show_block"] = "show_block"
    slide_index: Annotated[int, Field(ge=0)]
    block_index: Annotated[int, Field(ge=0)]


class AskCheckAction(DomainModel):
    type: Literal["ask_check"] = "ask_check"
    item_id: Text


class RecordAttemptAction(DomainModel):
    type: Literal["record_attempt"] = "record_attempt"
    item_id: Text
    correct: bool


class RequestAdvanceAction(DomainModel):
    type: Literal["request_advance"] = "request_advance"
    reason: str | None = None


class EndSessionAction(DomainModel):
    type: Literal["end_session"] = "end_session"


# Size caps for tutor-made visuals: small enough to read at a glance on the whiteboard.
MAX_VISUAL_COLUMNS = 4
MAX_VISUAL_ROWS = 8
MAX_VISUAL_EXAMPLES = 6
MAX_VISUAL_CELL_CHARS = 80
MAX_VISUAL_TITLE_CHARS = 80
MAX_VISUAL_SENTENCE_CHARS = 160


class VisualRow(DomainModel):
    """One table row: an optional English row label, then German cells (one per column)."""

    label: Annotated[str, Field(max_length=MAX_VISUAL_CELL_CHARS)] | None = None
    cells: tuple[Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_CELL_CHARS)], ...]


class VisualExample(DomainModel):
    """One German example sentence with its English meaning and the word(s) to highlight."""

    de: Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_SENTENCE_CHARS)]
    en: Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_SENTENCE_CHARS)]
    highlight: Annotated[str, Field(max_length=MAX_VISUAL_CELL_CHARS)] | None = None


class ShowVisualAction(DomainModel):
    """A table or example list the tutor makes on the spot (e.g. "give me more examples").

    Only spoken-aid material for this turn: it is never stored as lesson content. The service
    drops a visual whose German uses untaught words or whose rows do not match its columns.
    """

    type: Literal["show_visual"] = "show_visual"
    kind: Literal["table", "examples"]
    title: Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_TITLE_CHARS)]
    columns: tuple[Annotated[str, Field(min_length=1, max_length=MAX_VISUAL_CELL_CHARS)], ...] = (
        Field(default=(), max_length=MAX_VISUAL_COLUMNS)
    )
    rows: tuple[VisualRow, ...] = Field(default=(), max_length=MAX_VISUAL_ROWS)
    examples: tuple[VisualExample, ...] = Field(default=(), max_length=MAX_VISUAL_EXAMPLES)


TutorAction = Annotated[
    ShowBlockAction
    | ShowVisualAction
    | AskCheckAction
    | RecordAttemptAction
    | RequestAdvanceAction
    | EndSessionAction,
    Field(discriminator="type"),
]


class TutorTurnReply(DomainModel):
    """Structured LLM reply for one live turn. ``say`` is listed first so streaming emits it
    before ``actions``."""

    say: Text
    actions: tuple[TutorAction, ...] = ()


# --- Phase plan models --------------------------------------------------------------------


@dataclass(frozen=True)
class CorrectionPolicy:
    """Explicit correction rules computed from phase, CEFR level, and attempt number."""

    interrupt_immediately: bool
    prompt_self_correct_first: bool
    give_model_sentence: bool
    defer_feedback: bool
    english_guidance: str

    def describe(self) -> str:
        parts = [self.english_guidance]
        if self.defer_feedback:
            parts.append(
                "Do NOT interrupt with grammar drills during free conversation: recast naturally "
                "inside your reply unless meaning breaks down, and save review for wrap-up."
            )
        elif self.prompt_self_correct_first:
            parts.append(
                "The learner just made a mistake on their first try. Do NOT give away the full "
                "corrected sentence yet and NEVER praise a wrong answer as 'almost right' or "
                "'Fast richtig!'. Point out the spot gently and prompt them to self-correct "
                "(e.g. 'Check the masculine article: der or den?')."
            )
        elif self.give_model_sentence:
            parts.append(
                "The learner missed again. Never say 'almost right'. Give the clear model sentence "
                "in {de:...}, state the one-line rule in English, and move on warmly."
            )
        else:
            parts.append(
                "Correct target-point mistakes clearly and briefly; never praise a wrong answer."
            )
        return " ".join(parts)


@dataclass(frozen=True)
class PhaseItem:
    """One teachable or testable step inside a phase."""

    item_id: str
    phase: LivePhase
    title: str
    prompt_en: str
    prompt_de: str | None = None
    expected: tuple[str, ...] = ()
    wrong_answers: tuple[str, ...] = ()
    accept_rule: str | None = None
    hint_en: str | None = None
    skill_id: str | None = None
    exercise_id: str | None = None
    slide_index: int | None = None
    block_indices: tuple[int, ...] = ()
    examples: tuple[tuple[str, str], ...] = ()
    say_it: str | None = None
    pattern_id: str | None = None
    # What the learner sees on the stage card. ``title`` and ``prompt_en`` brief the tutor LLM
    # and may hold instructions ("Ask the learner to ..."), so they never go to the screen when
    # these are set.
    card_title: str | None = None
    card_prompt: str | None = None

    @property
    def learner_title(self) -> str:
        return self.card_title or self.title

    @property
    def learner_prompt(self) -> str:
        return self.card_prompt or self.prompt_en


@dataclass(frozen=True)
class PhaseSpec:
    """Goal, items, exit rules, and turn budget of one phase."""

    phase: LivePhase
    goal: str
    items: tuple[PhaseItem, ...]
    streak_to_pass: int | None
    turn_budget: int


@dataclass(frozen=True)
class LessonPhasePlan:
    """Deterministic six-phase teaching plan generated from a lesson bundle and session plan."""

    lesson: Lesson
    exercises: tuple[Exercise, ...]
    phases: Mapping[LivePhase, PhaseSpec]
    resume_note: str | None
    warmup_patterns: tuple[Pattern, ...]

    def phase_spec(self, phase: LivePhase) -> PhaseSpec:
        return self.phases[phase]

    def current_item(self, state: "ConductorState") -> PhaseItem | None:
        spec = self.phases[state.phase]
        if 0 <= state.item_index < len(spec.items):
            return spec.items[state.item_index]
        return None


# --- Persisted live session state ---------------------------------------------------------


class BoardItemRef(DomainModel):
    """A slide block currently displayed on the learner's whiteboard."""

    slide_index: Annotated[int, Field(ge=0)]
    block_index: Annotated[int, Field(ge=0)]


class LiveMessage(DomainModel):
    """One persisted turn in the live lesson conversation."""

    role: Literal["tutor", "learner"]
    text: Text
    phase: LivePhase
    actions: tuple[TutorAction, ...] = ()


class ConductorState(DomainModel):
    """Full serializable state of an in-progress or completed live lesson session."""

    session_id: IdStr
    lesson_id: IdStr
    level: CefrLevel
    phase: LivePhase = "warmup"
    item_index: Annotated[int, Field(ge=0)] = 0
    item_attempts: Annotated[int, Field(ge=0)] = 0
    item_hint_given: bool = False
    phase_turns: Annotated[int, Field(ge=0)] = 0
    total_turns: Annotated[int, Field(ge=0)] = 0
    phase_correct_streak: Annotated[int, Field(ge=0)] = 0
    phase_correct_count: Annotated[int, Field(ge=0)] = 0
    phase_error_count: Annotated[int, Field(ge=0)] = 0
    board_items: tuple[BoardItemRef, ...] = ()
    active_check_id: str | None = None
    completed: bool = False
    messages: tuple[LiveMessage, ...] = ()
    session_correct_drill: Annotated[int, Field(ge=0)] = 0
    session_correct_guided: Annotated[int, Field(ge=0)] = 0
    session_correct_free: Annotated[int, Field(ge=0)] = 0
    session_error_count: Annotated[int, Field(ge=0)] = 0
    session_error_pattern_ids: tuple[str, ...] = ()
    session_wins: tuple[str, ...] = ()
    # The tutor model this learner chose when the session started (None: the server default).
    llm_model: Annotated[str, Field(min_length=1, max_length=100)] | None = None


@dataclass(frozen=True)
class TransitionResult:
    """Pure output of advancing the conductor by one turn."""

    state: ConductorState
    accepted_actions: tuple[TutorAction, ...]
    advanced_item: bool
    advanced_phase: bool
    session_completed: bool
    practice_outcome: PracticeOutcome | None


# --- Plan construction --------------------------------------------------------------------


def correction_policy_for(
    phase: LivePhase, level: CefrLevel, attempt_number: int
) -> CorrectionPolicy:
    """Compute the correction policy from phase, CEFR level, and attempt count (1-based)."""
    if level == "A1":
        english_guidance = (
            "Explain in simple, warm English. Use German ONLY as whole practice sentences inside "
            "{de:...}."
        )
    elif level == "A2":
        english_guidance = (
            "Use brief English explanations and short German practice sentences inside {de:...}."
        )
    else:
        english_guidance = (
            "Teach mostly in German inside {de:...}, with brief English only for tricky grammar."
        )

    is_beginner = level in ("A1", "A2")
    if phase == "free_use":
        return CorrectionPolicy(
            interrupt_immediately=False,
            prompt_self_correct_first=False,
            give_model_sentence=False,
            defer_feedback=True,
            english_guidance=english_guidance,
        )
    if phase in ("drill", "guided_practice", "warmup"):
        prompt_first = is_beginner and attempt_number <= 1
        return CorrectionPolicy(
            interrupt_immediately=True,
            prompt_self_correct_first=prompt_first,
            give_model_sentence=not prompt_first,
            defer_feedback=False,
            english_guidance=english_guidance,
        )
    return CorrectionPolicy(
        interrupt_immediately=False,
        prompt_self_correct_first=False,
        give_model_sentence=False,
        defer_feedback=False,
        english_guidance=english_guidance,
    )


def _warmup_items(
    lesson: Lesson, session_plan: SessionPlan | None
) -> tuple[tuple[PhaseItem, ...], str | None, tuple[Pattern, ...]]:
    resume_note: str | None = None
    if session_plan is not None and session_plan.resume is not None:
        r = session_plan.resume
        resume_note = f"Last session stopped in {r.lesson_id} ({r.phase})"

    warmup_patterns = session_plan.warmup if session_plan is not None else ()
    items: list[PhaseItem] = []
    for idx, pat in enumerate(warmup_patterns):
        items.append(
            PhaseItem(
                item_id=f"warmup-{idx}",
                phase="warmup",
                title=f"Review recurring mistake: {pat.description}",
                prompt_en=(
                    f"Warm-up check on recurring pattern ({pat.description}; seen {pat.count}x). "
                    "Ask the learner to produce one short German sentence testing this point."
                ),
                skill_id=pat.rule_id or lesson.skill_ids[0],
                pattern_id=pat.pattern_id,
                card_title=plain_label(pat),
                card_prompt="Say one short German sentence that uses this.",
            )
        )
    if not items:
        items.append(
            PhaseItem(
                item_id="warmup-intro",
                phase="warmup",
                title="Welcome & goal preview",
                prompt_en=(
                    f"Greet the learner warmly, preview today's goal ({lesson.goal}), and ask "
                    "if they are ready to start."
                ),
                skill_id=lesson.skill_ids[0],
                card_title="Welcome",
                card_prompt=f"Today: {lesson.goal}",
            )
        )
    return tuple(items), resume_note, warmup_patterns


def _present_items(lesson: Lesson) -> tuple[PhaseItem, ...]:
    items: list[PhaseItem] = []
    for s_idx, slide in enumerate(lesson.slides):
        items.append(
            PhaseItem(
                item_id=f"slide-{s_idx}",
                phase="present",
                title=slide.title,
                prompt_en=slide.explanation_en,
                skill_id=lesson.skill_ids[0],
                slide_index=s_idx,
                block_indices=tuple(range(len(slide.blocks))),
                examples=tuple((ex.de, ex.en) for ex in slide.examples),
                say_it=slide.say_it,
            )
        )
    return tuple(items)


def _guided_items(lesson: Lesson) -> tuple[PhaseItem, ...]:
    items: list[PhaseItem] = []
    primary_skill = lesson.skill_ids[0]
    for s_idx, slide in enumerate(lesson.slides):
        if slide.narration is not None:
            for c_idx, check in enumerate(slide.narration.checks):
                items.append(
                    PhaseItem(
                        item_id=f"check-{s_idx}-{c_idx}",
                        phase="guided_practice",
                        title=f"Quick check ({slide.title})",
                        prompt_en=check.question,
                        card_title=slide.title,
                        expected=check.expected,
                        hint_en=check.hint_en,
                        skill_id=primary_skill,
                        slide_index=s_idx,
                        block_indices=tuple(range(len(slide.blocks))),
                    )
                )
        if slide.say_it is not None:
            items.append(
                PhaseItem(
                    item_id=f"sayit-{s_idx}",
                    phase="guided_practice",
                    title=f"Say it aloud ({slide.title})",
                    prompt_en=f"Ask the learner to say this German sentence aloud: {slide.say_it}",
                    card_title=slide.title,
                    card_prompt="Say this sentence out loud.",
                    prompt_de=slide.say_it,
                    expected=(slide.say_it,),
                    skill_id=primary_skill,
                    slide_index=s_idx,
                    block_indices=tuple(range(len(slide.blocks))),
                    say_it=slide.say_it,
                )
            )
    # Prefer quick checks first (spread across slides), capped to keep guided practice brisk.
    checks = [it for it in items if it.item_id.startswith("check-")]
    say_its = [it for it in items if it.item_id.startswith("sayit-")]
    ordered = (checks + say_its)[:MAX_GUIDED_ITEMS]
    return tuple(ordered)


def _drill_items(exercises: Sequence[Exercise]) -> tuple[PhaseItem, ...]:
    # Prefer interactive spoken/fill_blank/translate exercises, easiest first, capped for live flow.
    scored = sorted(
        exercises,
        key=lambda ex: (
            0 if ex.mode == "speak" else (1 if ex.type in ("fill_blank", "translate") else 2),
            ex.difficulty,
            ex.exercise_id,
        ),
    )
    selected = scored[:MAX_DRILL_ITEMS]
    return tuple(
        PhaseItem(
            item_id=ex.exercise_id,
            phase="drill",
            title=f"Drill ({ex.type.replace('_', ' ')})",
            prompt_en=ex.prompt_en,
            card_title=ex.type.replace("_", " ").capitalize(),
            prompt_de=ex.prompt_de,
            expected=ex.expected,
            wrong_answers=ex.wrong_answers,
            accept_rule=ex.accept_rule,
            hint_en=ex.hint_en,
            skill_id=ex.skill_id,
            exercise_id=ex.exercise_id,
        )
        for ex in selected
    )


def _free_use_items(lesson: Lesson) -> tuple[PhaseItem, ...]:
    # Ground the conversation topic in the lesson's dialogue slide (if any) or lesson goal/vocab.
    dialogue_slide = next(
        (
            (idx, slide)
            for idx, slide in enumerate(lesson.slides)
            if any(block.type == "dialogue" for block in slide.blocks)
        ),
        None,
    )
    vocab_sample = ", ".join(v.de for v in lesson.vocab[:6])
    if dialogue_slide is not None:
        s_idx, slide = dialogue_slide
        scenario = (
            f"Short role-play inspired by '{slide.title}': invite the learner to make 2-3 natural "
            f"German sentences practising '{lesson.goal}'. Useful words: {vocab_sample}."
        )
        blocks = tuple(range(len(slide.blocks)))
    else:
        s_idx = None
        blocks = ()
        scenario = (
            f"Short natural German chat practising '{lesson.goal}'. Ask open questions that "
            f"encourage the learner to use: {vocab_sample}."
        )
    return (
        PhaseItem(
            item_id="free-use-0",
            phase="free_use",
            title="Free conversation",
            prompt_en=scenario,
            skill_id=lesson.skill_ids[0],
            slide_index=s_idx,
            block_indices=blocks,
        ),
    )


def _wrap_up_items(lesson: Lesson) -> tuple[PhaseItem, ...]:
    return (
        PhaseItem(
            item_id="wrap-up-0",
            phase="wrap_up",
            title="Session wrap-up",
            prompt_en=(
                f"Wrap up '{lesson.goal}': praise one concrete win, review up to 2 mistakes made "
                "today if any, and say goodbye warmly. Include the end_session action."
            ),
            skill_id=lesson.skill_ids[0],
        ),
    )


def build_lesson_phase_plan(
    lesson: Lesson,
    exercises: Sequence[Exercise],
    session_plan: SessionPlan | None = None,
) -> LessonPhasePlan:
    """Build the deterministic six-phase live teaching plan from the lesson JSON."""
    warmup_items, resume_note, warmup_patterns = _warmup_items(lesson, session_plan)
    present_items = _present_items(lesson)
    guided_items = _guided_items(lesson)
    drill_items = _drill_items(exercises)
    free_items = _free_use_items(lesson)
    wrap_items = _wrap_up_items(lesson)

    warmup_budget = (
        max(WARMUP_EMPTY_TURN_BUDGET, len(warmup_items) * 2 + 1)
        if warmup_patterns
        else WARMUP_EMPTY_TURN_BUDGET
    )
    phases: dict[LivePhase, PhaseSpec] = {
        "warmup": PhaseSpec(
            phase="warmup",
            goal=(
                "Warm up on recurring mistakes from previous sessions"
                if warmup_patterns
                else "Greet the learner and preview the lesson goal"
            ),
            items=warmup_items,
            streak_to_pass=None,
            turn_budget=warmup_budget,
        ),
        "present": PhaseSpec(
            phase="present",
            goal="Teach the grammar point step by step using the slide blocks on the whiteboard",
            items=present_items,
            streak_to_pass=None,
            turn_budget=max(4, len(present_items) * 2 + 2),
        ),
        "guided_practice": PhaseSpec(
            phase="guided_practice",
            goal=f"Practise with quick checks and say-it lines ({GUIDED_STREAK_TO_PASS} in a row)",
            items=guided_items,
            streak_to_pass=GUIDED_STREAK_TO_PASS,
            turn_budget=max(6, len(guided_items) * 2 + 2),
        ),
        "drill": PhaseSpec(
            phase="drill",
            goal=f"Drill the lesson exercises ({DRILL_STREAK_TO_PASS} correct in a row)",
            items=drill_items,
            streak_to_pass=DRILL_STREAK_TO_PASS,
            turn_budget=max(8, len(drill_items) * 2 + 2),
        ),
        "free_use": PhaseSpec(
            phase="free_use",
            goal="Use the grammar point naturally in a short German conversation",
            items=free_items,
            streak_to_pass=None,
            turn_budget=FREE_USE_TURN_BUDGET,
        ),
        "wrap_up": PhaseSpec(
            phase="wrap_up",
            goal="Recap wins and mistakes, then close the session",
            items=wrap_items,
            streak_to_pass=None,
            turn_budget=WRAP_UP_TURN_BUDGET,
        ),
    }
    return LessonPhasePlan(
        lesson=lesson,
        exercises=tuple(exercises),
        phases=phases,
        resume_note=resume_note,
        warmup_patterns=warmup_patterns,
    )


def initial_conductor_state(
    session_id: str,
    plan: LessonPhasePlan,
) -> ConductorState:
    """Create the initial state at the start of a live lesson session."""
    return ConductorState(
        session_id=session_id,
        lesson_id=plan.lesson.lesson_id,
        level=plan.lesson.level,
        phase="warmup",
    )


# --- Action filtering & phase transitions -------------------------------------------------


def _next_phase(current: LivePhase, plan: LessonPhasePlan) -> LivePhase | None:
    idx = LIVE_PHASE_ORDER.index(current)
    for candidate in LIVE_PHASE_ORDER[idx + 1 :]:
        if plan.phases[candidate].items:
            return candidate
    return None


def _practice_context_for(phase: LivePhase) -> PracticeContext | None:
    if phase == "drill":
        return "drill"
    if phase in ("guided_practice", "warmup"):
        return "guided"
    if phase == "free_use":
        return "free_talk"
    return None


def filter_valid_actions(
    actions: Sequence[TutorAction],
    lesson: Lesson,
    phase: LivePhase,
) -> tuple[TutorAction, ...]:
    """Keep only actions whose indices and types are valid for the lesson and current phase."""
    valid: list[TutorAction] = []
    for action in actions:
        if isinstance(action, ShowBlockAction):
            if 0 <= action.slide_index < len(lesson.slides):
                slide = lesson.slides[action.slide_index]
                if 0 <= action.block_index < len(slide.blocks):
                    valid.append(action)
        elif isinstance(action, EndSessionAction):
            if phase == "wrap_up":
                valid.append(action)
        else:
            valid.append(action)
    return tuple(valid)


def _update_board(
    existing: tuple[BoardItemRef, ...],
    actions: Sequence[TutorAction],
) -> tuple[BoardItemRef, ...]:
    board = list(existing)
    for action in actions:
        if isinstance(action, ShowBlockAction):
            ref = BoardItemRef(slide_index=action.slide_index, block_index=action.block_index)
            if ref in board:
                board.remove(ref)
            board.append(ref)
    # Keep the board calm and uncluttered (most recent 3 blocks).
    return tuple(board[-3:])


def advance_conductor(
    plan: LessonPhasePlan,
    state: ConductorState,
    evaluation: AnswerEvaluation | None,
    llm_actions: Sequence[TutorAction],
    *,
    now: datetime,
    is_opening: bool = False,
) -> TransitionResult:
    """Deterministically advance item/phase state based on code rules.

    Code ALWAYS owns transitions; ``request_advance`` from the LLM is treated only as a hint
    and is ignored when phase exit criteria are not met.
    """
    if state.completed:
        return TransitionResult(
            state=state,
            accepted_actions=(),
            advanced_item=False,
            advanced_phase=False,
            session_completed=True,
            practice_outcome=None,
        )

    spec = plan.phase_spec(state.phase)
    current_item = plan.current_item(state)
    valid_actions = filter_valid_actions(llm_actions, plan.lesson, state.phase)
    requested_advance = any(isinstance(a, RequestAdvanceAction) for a in valid_actions)
    requested_end = any(isinstance(a, EndSessionAction) for a in valid_actions)

    new_board = _update_board(state.board_items, valid_actions)
    active_check_id = next(
        (a.item_id for a in reversed(valid_actions) if isinstance(a, AskCheckAction)),
        state.active_check_id,
    )

    # Opening turn only sets the whiteboard / initial prompt without consuming learner turns.
    if is_opening:
        updated = state.model_copy(
            update={"board_items": new_board, "active_check_id": active_check_id}
        )
        return TransitionResult(
            state=updated,
            accepted_actions=valid_actions,
            advanced_item=False,
            advanced_phase=False,
            session_completed=False,
            practice_outcome=None,
        )

    phase_turns = state.phase_turns + 1
    total_turns = state.total_turns + 1
    item_index = state.item_index
    item_attempts = state.item_attempts
    item_hint_given = state.item_hint_given
    phase_correct_streak = state.phase_correct_streak
    phase_correct_count = state.phase_correct_count
    phase_error_count = state.phase_error_count
    session_correct_drill = state.session_correct_drill
    session_correct_guided = state.session_correct_guided
    session_correct_free = state.session_correct_free
    session_error_count = state.session_error_count
    error_patterns = list(state.session_error_pattern_ids)
    wins = list(state.session_wins)
    practice_outcome: PracticeOutcome | None = None

    advanced_item = False
    advanced_phase = False
    session_completed = False

    eval_kind = evaluation.kind if evaluation is not None else "open"

    # Empty input, help requests, off-topic turns and answers the speech checker could not tell
    # apart stay on the current item: they never advance it, count as an attempt or break a streak.
    if eval_kind in ("empty", "help_requested", "off_topic", "unsure"):
        if eval_kind == "help_requested":
            item_hint_given = True
    else:
        context = _practice_context_for(state.phase)
        if state.phase in ("guided_practice", "drill"):
            item_attempts += 1
            if evaluation is not None and evaluation.correct is True:
                unprompted = not item_hint_given and item_attempts == 1
                phase_correct_count += 1
                phase_correct_streak = phase_correct_streak + 1 if unprompted else 1
                if context == "drill":
                    session_correct_drill += 1
                elif context == "guided":
                    session_correct_guided += 1
                if current_item is not None and current_item.skill_id is not None and context:
                    practice_outcome = PracticeOutcome(
                        skill_id=current_item.skill_id,
                        correct=True,
                        context=context,
                        hint_used=item_hint_given or item_attempts > 1,
                        at=now,
                        session_id=state.session_id,
                    )
                if len(wins) < 5 and current_item is not None:
                    wins.append(f"Got {current_item.title} right")
                item_index += 1
                item_attempts = 0
                item_hint_given = False
                advanced_item = True
            elif evaluation is not None and evaluation.correct is False:
                phase_error_count += 1
                session_error_count += 1
                phase_correct_streak = 0
                for err in evaluation.errors:
                    if err.pattern_id and err.pattern_id not in error_patterns:
                        error_patterns.append(err.pattern_id)
                if current_item is not None and current_item.skill_id is not None and context:
                    practice_outcome = PracticeOutcome(
                        skill_id=current_item.skill_id,
                        correct=False,
                        context=context,
                        hint_used=item_hint_given,
                        at=now,
                        session_id=state.session_id,
                    )
                if item_attempts >= MAX_ITEM_ATTEMPTS:
                    item_index += 1
                    item_attempts = 0
                    item_hint_given = False
                    advanced_item = True
                else:
                    item_hint_given = True
        elif state.phase == "warmup":
            item_attempts += 1
            if not plan.warmup_patterns:
                item_index += 1
                item_attempts = 0
                advanced_item = True
            elif evaluation is not None and evaluation.correct is True:
                phase_correct_count += 1
                session_correct_guided += 1
                if current_item is not None and current_item.skill_id is not None:
                    practice_outcome = PracticeOutcome(
                        skill_id=current_item.skill_id,
                        correct=True,
                        context="guided",
                        hint_used=item_hint_given or item_attempts > 1,
                        at=now,
                        session_id=state.session_id,
                    )
                item_index += 1
                item_attempts = 0
                item_hint_given = False
                advanced_item = True
            elif evaluation is not None and evaluation.correct is False:
                phase_error_count += 1
                session_error_count += 1
                if item_attempts >= MAX_ITEM_ATTEMPTS:
                    item_index += 1
                    item_attempts = 0
                    item_hint_given = False
                    advanced_item = True
                else:
                    item_hint_given = True
            elif requested_advance or item_attempts >= MAX_ITEM_ATTEMPTS:
                item_index += 1
                item_attempts = 0
                advanced_item = True
        elif state.phase == "present":
            item_attempts += 1
            # Advance to next slide after learner responds (or tutor requests advance).
            if requested_advance or item_attempts >= 1:
                item_index += 1
                item_attempts = 0
                item_hint_given = False
                advanced_item = True
        elif state.phase == "free_use":
            if evaluation is not None and evaluation.correct is True:
                phase_correct_count += 1
                session_correct_free += 1
                if current_item is not None and current_item.skill_id is not None:
                    practice_outcome = PracticeOutcome(
                        skill_id=current_item.skill_id,
                        correct=True,
                        context="free_talk",
                        hint_used=False,
                        at=now,
                        session_id=state.session_id,
                    )
            elif evaluation is not None and evaluation.correct is False:
                phase_error_count += 1
                session_error_count += 1
                if current_item is not None and current_item.skill_id is not None:
                    practice_outcome = PracticeOutcome(
                        skill_id=current_item.skill_id,
                        correct=False,
                        context="free_talk",
                        hint_used=False,
                        at=now,
                        session_id=state.session_id,
                    )
        elif state.phase == "wrap_up" and (requested_end or phase_turns >= 1):
            session_completed = True

    # Phase exit criteria (code decides!).
    next_phase = state.phase
    if not session_completed:
        should_advance_phase = False
        if state.phase == "wrap_up":
            if requested_end or phase_turns >= spec.turn_budget:
                session_completed = True
        elif state.phase in ("guided_practice", "drill"):
            streak_met = (
                spec.streak_to_pass is not None and phase_correct_streak >= spec.streak_to_pass
            )
            exhausted = item_index >= len(spec.items)
            budget_hit = phase_turns >= spec.turn_budget
            should_advance_phase = streak_met or exhausted or budget_hit
        elif state.phase == "free_use":
            min_turns_done = phase_turns >= FREE_USE_MIN_TURNS
            early_ok = requested_advance and phase_turns >= 2
            budget_hit = phase_turns >= spec.turn_budget
            should_advance_phase = min_turns_done or early_ok or budget_hit
        else:  # warmup or present
            exhausted = item_index >= len(spec.items)
            budget_hit = phase_turns >= spec.turn_budget
            should_advance_phase = exhausted or budget_hit

        if should_advance_phase:
            candidate = _next_phase(state.phase, plan)
            if candidate is None:
                session_completed = True
            else:
                next_phase = candidate
                item_index = 0
                item_attempts = 0
                item_hint_given = False
                phase_turns = 0
                phase_correct_streak = 0
                phase_correct_count = 0
                phase_error_count = 0
                advanced_phase = True

    updated_state = state.model_copy(
        update={
            "phase": next_phase,
            "item_index": item_index,
            "item_attempts": item_attempts,
            "item_hint_given": item_hint_given,
            "phase_turns": phase_turns,
            "total_turns": total_turns,
            "phase_correct_streak": phase_correct_streak,
            "phase_correct_count": phase_correct_count,
            "phase_error_count": phase_error_count,
            "board_items": new_board,
            "active_check_id": active_check_id,
            "completed": session_completed,
            "session_correct_drill": session_correct_drill,
            "session_correct_guided": session_correct_guided,
            "session_correct_free": session_correct_free,
            "session_error_count": session_error_count,
            "session_error_pattern_ids": tuple(error_patterns),
            "session_wins": tuple(wins),
        }
    )
    return TransitionResult(
        state=updated_state,
        accepted_actions=valid_actions,
        advanced_item=advanced_item,
        advanced_phase=advanced_phase,
        session_completed=session_completed,
        practice_outcome=practice_outcome,
    )


# --- Briefing builder & scripted fallback -------------------------------------------------


DIALOGUE_LISTEN_FIRST_NOTE = (
    "This step shows a dialogue on screen. Tell the learner to listen to the conversation "
    "first (with the 'Listen to the conversation' button on the card), then come back and "
    "say the sentence. Keep your own reply short; do not read the dialogue aloud yourself."
)


def _format_current_item(plan: LessonPhasePlan, state: ConductorState) -> str:
    item = plan.current_item(state)
    if item is None:
        return f"Phase {state.phase} complete; prepare to transition."
    lines = [
        f"Item id: {item.item_id} ({item.title})",
        f"Instruction: {item.prompt_en}",
    ]
    if item.prompt_de:
        lines.append(f"German prompt: {item.prompt_de}")
    if item.examples:
        lines.append("Examples:")
        for de, en in item.examples:
            lines.append(f"  - {de} ({en})")
    if item.say_it:
        lines.append(f"Say-it sentence: {item.say_it}")
    if item.expected:
        lines.append(
            "Expected German answer(s) (do NOT reveal on first wrong attempt): "
            + " | ".join(item.expected)
        )
    if item.hint_en:
        lines.append(f"Hint: {item.hint_en}")
    if item.accept_rule:
        lines.append(f"Accept rule: {item.accept_rule}")
    if item.slide_index is not None and item.block_indices:
        blocks_desc = [
            f"(slide={item.slide_index}, block={b_idx}: "
            f"{plan.lesson.slides[item.slide_index].blocks[b_idx].type})"
            for b_idx in item.block_indices
        ]
        lines.append("Slide blocks you can show with show_block: " + ", ".join(blocks_desc))
        if any(
            plan.lesson.slides[item.slide_index].blocks[b_idx].type == "dialogue"
            for b_idx in item.block_indices
        ):
            lines.append(DIALOGUE_LISTEN_FIRST_NOTE)
    return "\n".join(lines)


def _format_available_blocks(lesson: Lesson) -> str:
    entries: list[str] = []
    for s_idx, slide in enumerate(lesson.slides):
        for b_idx, block in enumerate(slide.blocks):
            entries.append(f"slide={s_idx}, block={b_idx}: {block.type} ({slide.title})")
    return "\n".join(entries) if entries else "(No blocks in this lesson.)"


def _format_evaluation(evaluation: AnswerEvaluation | None) -> str:
    if evaluation is None:
        return "(Opening turn: no learner answer yet.)"
    lines = [f"Result: {evaluation.kind} (checked by: {evaluation.checked_by})"]
    if evaluation.kind == "unsure":
        lines.append(
            "The speech checker could not tell what the learner said. "
            f"It may have heard {evaluation.heard!r}; the answer is {evaluation.target!r}. "
            "Do NOT say the answer was wrong. Ask warmly whether they meant the answer, say it "
            "as a whole German sentence, and ask them to say it once more. They can replay "
            "their own answer on screen."
        )
    elif evaluation.checked_by == "phoneme" and evaluation.heard:
        lines.append(
            f"Heard by the pronunciation checker: {evaluation.heard!r}. Follow the correction "
            "policy; once the corrected sentence has been given, ask the learner to say it once."
            if evaluation.correct is False
            else f"Heard by the pronunciation checker: {evaluation.heard!r}."
        )
    if evaluation.matched_expected:
        lines.append(f"Matched expected: {evaluation.matched_expected}")
    if evaluation.errors:
        lines.append("Detected errors:")
        for err in evaluation.errors:
            span_txt = f" [{err.span.wrong} -> {err.span.right}]" if err.span is not None else ""
            rule_txt = f" (rule: {err.rule_id})" if err.rule_id else " (no curated rule)"
            lines.append(
                f"  - Said: {err.learner_said!r} -> Correct: {err.correct!r}{span_txt}{rule_txt}"
            )
            if err.explanation_en:
                lines.append(f"    Rule note: {err.explanation_en}")
    return "\n".join(lines)


def _format_patterns(patterns: Sequence[Pattern]) -> str:
    if not patterns:
        return "(No active recurring patterns yet.)"
    return "\n".join(
        f"- {p.pattern_id}: {p.description} (count={p.count}, status={p.status})"
        for p in patterns[:3]
    )


def _format_recent_turns(messages: Sequence[LiveMessage]) -> str:
    recent = messages[-RECENT_HISTORY_TURNS:]
    if not recent:
        return "(Start of conversation.)"
    return "\n".join(f"{'Learner' if m.role == 'learner' else 'Tutor'}: {m.text}" for m in recent)


def format_next_step(
    plan: LessonPhasePlan,
    state: ConductorState,
    preview: TransitionResult,
    *,
    is_opening: bool,
) -> str:
    """What the reply must end with, decided by the brain from a preview of its own transition."""
    if is_opening:
        return (
            "This is the opening turn. Greet the learner briefly, then ask for the current "
            "item above."
        )
    if preview.session_completed:
        return (
            "This reply ends the lesson. Say a warm goodbye and name one thing the learner did "
            "well. Do not ask a new question."
        )
    if preview.advanced_phase:
        new_phase = preview.state.phase
        goal = plan.phase_spec(new_phase).goal
        return _moving_on_text(
            plan,
            preview,
            lead=(
                f"The brain moves on now, from {LIVE_PHASE_LABELS[state.phase]} to "
                f"{LIVE_PHASE_LABELS[new_phase]}. Name the new phase's goal briefly: {goal}"
            ),
        )
    if preview.advanced_item:
        return _moving_on_text(plan, preview, lead="The brain moves on to the next item now.")
    return NEXT_STEP_STAY


def _moving_on_text(plan: LessonPhasePlan, preview: TransitionResult, *, lead: str) -> str:
    return "\n".join(
        [
            lead,
            "Upcoming item (the learner sees it on screen now):",
            _format_current_item(plan, preview.state),
            "Acknowledge the learner's answer in one short sentence, then introduce and ask "
            "for THIS upcoming item. Do not ask the old item again.",
        ]
    )


def build_turn_briefing(
    *,
    plan: LessonPhasePlan,
    state: ConductorState,
    learner_text: str,
    evaluation: AnswerEvaluation | None,
    active_patterns: Sequence[Pattern],
    skill_specs: Sequence[SkillItemSpec],
    next_step: str = NEXT_STEP_STAY,
) -> dict[str, str]:
    """Build the compact prompt variables for ``backend/prompts/tutor_turn.md``."""
    spec = plan.phase_spec(state.phase)
    attempt_num = state.item_attempts + (1 if evaluation and evaluation.correct is False else 0)
    policy = correction_policy_for(state.phase, state.level, max(1, attempt_num))

    rule_lines = [f"- {s.skill_id}: {s.rule_en}" for s in skill_specs]
    rule_summary = "\n".join(rule_lines) if rule_lines else plan.lesson.goal
    vocab_hint = ", ".join(v.de for v in plan.lesson.vocab[:20])
    resume_line = f"Resume note: {plan.resume_note}\n" if plan.resume_note else ""

    return {
        "level": state.level,
        "lesson_id": plan.lesson.lesson_id,
        "lesson_goal": plan.lesson.goal,
        "rule_summary": rule_summary,
        "phase": state.phase,
        "phase_goal": (
            f"{resume_line}{spec.goal} "
            f"(item {state.item_index + 1}/{max(1, len(spec.items))}, "
            f"turn {state.phase_turns + 1}/{spec.turn_budget}, "
            f"streak {state.phase_correct_streak})"
        ),
        "correction_policy": policy.describe(),
        "current_item": _format_current_item(plan, state),
        "available_blocks": _format_available_blocks(plan.lesson),
        "learner_turn": learner_text if learner_text.strip() else "(silence / empty input)",
        "evaluation": _format_evaluation(evaluation),
        "active_patterns": _format_patterns(active_patterns),
        "allowed_vocab_hint": vocab_hint or "(use only words from the examples above)",
        "recent_turns": _format_recent_turns(state.messages),
        "next_step": next_step,
    }


def _ensure_german_sentence(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return ""
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return f"{{de:{cleaned}}}"


def scripted_fallback_say(
    plan: LessonPhasePlan,
    state: ConductorState,
    evaluation: AnswerEvaluation | None,
) -> str:
    """Guaranteed safe, clean, in-level spoken fallback derived purely from the lesson JSON."""
    item = plan.current_item(state)

    if evaluation is not None:
        if evaluation.kind == "empty":
            return (
                "Take your time. Whenever you are ready, try saying your answer aloud or typing it."
            )
        if evaluation.kind == "help_requested":
            hint = item.hint_en if item is not None and item.hint_en else plan.lesson.goal
            return f"No problem at all. Here is a hint: {hint}. Try once more when ready."
        if evaluation.kind == "answered_in_english":
            return "Good, now try saying that in German."
        if evaluation.kind == "off_topic":
            return f"Good question! Let us stay focused on today's goal: {plan.lesson.goal}."
        if evaluation.kind == "unsure" and evaluation.target:
            target_de = _ensure_german_sentence(evaluation.target)
            return (
                f"I'm not quite sure what I heard. Did you mean this? {target_de} "
                "Please say it once more."
            )
        if evaluation.correct is False:
            if state.item_attempts == 0 and state.level in ("A1", "A2"):
                hint = (
                    item.hint_en
                    if item is not None and item.hint_en
                    else "Check the masculine article."
                )
                return f"Not quite yet. {hint} Can you try fixing it?"
            if item is not None and item.expected:
                model_de = _ensure_german_sentence(item.expected[0])
                return f"Let us try the model sentence together. {model_de}"
            return "Not quite yet. Let us try that again carefully."
        if evaluation.correct is True:
            return "Well done! Let us move to the next one."

    if state.phase == "wrap_up":
        return f"Great work today on {plan.lesson.goal}! We will warm up on this next time."

    if item is not None:
        if item.examples:
            example_de = _ensure_german_sentence(item.examples[0][0])
            return f"{item.title}. Listen to this example: {example_de}"
        if item.say_it:
            return f"Now try saying this sentence. {_ensure_german_sentence(item.say_it)}"
        return f"Let us work on this step: {item.title}."

    return f"Welcome! Today we are practising: {plan.lesson.goal}."


def live_phase_to_session_phase(phase: LivePhase) -> SessionPhase:
    """Map conductor phases onto the SPEC ``SessionPhase`` enum stored in ``SessionSummary``."""
    mapping: dict[LivePhase, SessionPhase] = {
        "warmup": "review",
        "present": "lesson",
        "guided_practice": "guided_practice",
        "drill": "speaking_drill",
        "free_use": "free_conversation",
        "wrap_up": "review",
    }
    return mapping[phase]


def build_fallback_session_summary(
    plan: LessonPhasePlan,
    state: ConductorState,
    today: date,
    errors: Sequence[ErrorRecord],
) -> SessionSummary:
    """Deterministic session summary used when no LLM summary call is available."""
    item = plan.current_item(state)
    wins = state.session_wins or (f"Practised {plan.lesson.goal}",)
    next_time = (
        "Warm up on today's tricky articles, then keep practising in free speech."
        if errors
        else f"Review {plan.lesson.goal} briefly and move on to the next lesson."
    )
    return SessionSummary(
        session_id=state.session_id,
        date=today,
        taught=(plan.lesson.lesson_id,),
        stopped_at=StoppedAt(
            lesson_id=plan.lesson.lesson_id,
            phase=live_phase_to_session_phase(state.phase),
            exercise_id=item.exercise_id if item is not None else None,
        ),
        wins=wins,
        mood="steady",
        next_time=next_time,
    )


def common_errors_for_lesson(
    lesson: Lesson, skills: Mapping[str, SkillItemSpec]
) -> tuple[CommonError, ...]:
    """Collect curated common errors from all skills taught by ``lesson``."""
    out: list[CommonError] = []
    for sid in lesson.skill_ids:
        spec = skills.get(sid)
        if spec is not None:
            out.extend(spec.common_errors)
    return tuple(out)
