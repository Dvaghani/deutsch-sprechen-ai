"""Live conversational tutor orchestration service.

Wires the pure-domain conductor, level guard, mistake engine, mastery/pattern updates, and
session planner to the database repositories and the streaming ``LLMClient`` port.
Database I/O runs via ``run_in_threadpool`` so the asyncio event loop is never blocked.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from fastapi.concurrency import run_in_threadpool
from pydantic import Field
from sqlalchemy.orm import Session

from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import (
    SqlContentRepository,
    SqlErrorRepository,
    SqlLiveSessionRepository,
    SqlPatternRepository,
    SqlProgressRepository,
    SqlSessionSummaryRepository,
    SqlSkillStateRepository,
)
from app.api.deps import ensure_learner
from app.domain.base import DomainModel, Text
from app.domain.blocks import Block
from app.domain.conductor import (
    LIVE_PHASE_LABELS,
    LIVE_PHASE_ORDER,
    SESSION_SUMMARY_PROMPT_ID,
    TUTOR_REWRITE_PROMPT_ID,
    TUTOR_TURN_PROMPT_ID,
    BoardItemRef,
    ConductorState,
    LessonPhasePlan,
    LiveMessage,
    LivePhase,
    PhaseItem,
    TutorAction,
    TutorTurnReply,
    advance_conductor,
    build_fallback_session_summary,
    build_lesson_phase_plan,
    build_turn_briefing,
    common_errors_for_lesson,
    initial_conductor_state,
    live_phase_to_session_phase,
    scripted_fallback_say,
)
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.level_guard import (
    SentenceBuffer,
    build_allowed_vocab,
    check_tutor_speech,
    keep_level_safe_visuals,
    strip_markdown,
)
from app.domain.mastery import PracticeContext, PracticeOutcome, apply_outcome, new_skill_state
from app.domain.mistake_engine import (
    MISTAKE_CHECK_PROMPT_ID,
    AnswerEvaluation,
    MistakeCheckReply,
    evaluate_answer_in_code,
    looks_like_english_answer,
    sanitize_llm_mistakes,
)
from app.domain.patterns import apply_session_result, pattern_id_for, record_error
from app.domain.progress import apply_exercise_attempt, recompute_lesson_progress
from app.domain.schemas import (
    CEFR_ORDER,
    ErrorRecord,
    ErrorSource,
    Exercise,
    Lesson,
    Pattern,
    SessionSummary,
    SkillState,
    StoppedAt,
)
from app.domain.session_plan import SessionPlan, plan_session_start
from app.ports.llm import LLMClient, LLMError, LLMUnsupportedError
from app.ports.repositories import NotFoundError

logger = logging.getLogger(__name__)


class SessionCompletedError(Exception):
    """Raised when a turn is sent to a live session that has already ended."""


class TutorRewriteReply(DomainModel):
    """Structured output of ``tutor_rewrite.md``."""

    say: Text


class SessionSummaryDraft(DomainModel):
    """Structured LLM draft for the end-of-session summary (``session_summary.md``)."""

    wins: tuple[Text, ...] = Field(min_length=1, max_length=3)
    mood: Text
    next_time: Text


class ResolvedBoardItem(DomainModel):
    """A whiteboard block resolved with its slide context and concrete block payload."""

    slide_index: int
    block_index: int
    slide_title: str
    block: Block


class PhaseStatusView(DomainModel):
    phase: LivePhase
    label: str
    status: Literal["done", "active", "pending"]


class ActiveCheckView(DomainModel):
    item_id: str
    title: str
    prompt_en: str
    prompt_de: str | None = None
    choices: tuple[str, ...] = ()
    blocks: tuple[Block, ...] = ()


class LiveSessionSnapshot(DomainModel):
    """Full client-facing snapshot of a live lesson session."""

    session_id: str
    lesson_id: str
    lesson_goal: str
    level: str
    phase: LivePhase
    phases: tuple[PhaseStatusView, ...]
    board: tuple[ResolvedBoardItem, ...]
    active_check: ActiveCheckView | None
    messages: tuple[LiveMessage, ...]
    active_patterns: tuple[Pattern, ...]
    resume_note: str | None
    completed: bool
    summary: SessionSummary | None
    stats: dict[str, int]


class EvaluationView(DomainModel):
    kind: str
    correct: bool | None
    checked_by: str
    error_count: int


# --- Stream events emitted by LiveSessionService.stream_turn ------------------------------


@dataclass(frozen=True)
class LiveDeltaEvent:
    text: str


@dataclass(frozen=True)
class LiveSentenceEvent:
    index: int
    markup: str


@dataclass(frozen=True)
class LiveReplaceEvent:
    say: str


@dataclass(frozen=True)
class LiveActionsEvent:
    actions: tuple[TutorAction, ...]
    board: tuple[ResolvedBoardItem, ...]
    active_check: ActiveCheckView | None
    phase: LivePhase
    phases: tuple[PhaseStatusView, ...]
    evaluation: EvaluationView | None


@dataclass(frozen=True)
class LiveDoneEvent:
    session_id: str
    phase: LivePhase
    completed: bool
    say: str
    summary: SessionSummary | None
    ttft_ms: float | None
    guard_rewrote: bool
    used_fallback: bool


LiveStreamEvent = (
    LiveDeltaEvent | LiveSentenceEvent | LiveReplaceEvent | LiveActionsEvent | LiveDoneEvent
)


@dataclass(frozen=True)
class _TurnContext:
    state: ConductorState
    plan: LessonPhasePlan
    skills_by_id: Mapping[str, SkillItemSpec]
    lesson_skills: tuple[SkillItemSpec, ...]
    active_patterns: tuple[Pattern, ...]
    allowed_vocab: frozenset[str]
    session_errors: tuple[ErrorRecord, ...]


def _resolve_board(lesson: Lesson, refs: Sequence[BoardItemRef]) -> tuple[ResolvedBoardItem, ...]:
    out: list[ResolvedBoardItem] = []
    for ref in refs:
        if 0 <= ref.slide_index < len(lesson.slides):
            slide = lesson.slides[ref.slide_index]
            if 0 <= ref.block_index < len(slide.blocks):
                out.append(
                    ResolvedBoardItem(
                        slide_index=ref.slide_index,
                        block_index=ref.block_index,
                        slide_title=slide.title,
                        block=slide.blocks[ref.block_index],
                    )
                )
    return tuple(out)


def _resolve_active_check(plan: LessonPhasePlan, state: ConductorState) -> ActiveCheckView | None:
    if state.completed or state.phase not in ("guided_practice", "drill", "warmup"):
        return None
    item = plan.current_item(state)
    if item is None:
        return None
    exercise: Exercise | None = (
        next((e for e in plan.exercises if e.exercise_id == item.exercise_id), None)
        if item.exercise_id is not None
        else None
    )
    return ActiveCheckView(
        item_id=item.item_id,
        title=item.title,
        prompt_en=item.prompt_en,
        prompt_de=item.prompt_de,
        choices=exercise.choices if exercise is not None else (),
        blocks=exercise.blocks if exercise is not None else (),
    )


def _build_phase_statuses(current: LivePhase, completed: bool) -> tuple[PhaseStatusView, ...]:
    current_idx = LIVE_PHASE_ORDER.index(current)
    views: list[PhaseStatusView] = []
    for idx, phase in enumerate(LIVE_PHASE_ORDER):
        if completed or idx < current_idx:
            status: Literal["done", "active", "pending"] = "done"
        elif idx == current_idx:
            status = "active"
        else:
            status = "pending"
        views.append(PhaseStatusView(phase=phase, label=LIVE_PHASE_LABELS[phase], status=status))
    return tuple(views)


def _build_snapshot(
    *,
    plan: LessonPhasePlan,
    state: ConductorState,
    active_patterns: Sequence[Pattern],
    summary: SessionSummary | None,
) -> LiveSessionSnapshot:
    return LiveSessionSnapshot(
        session_id=state.session_id,
        lesson_id=state.lesson_id,
        lesson_goal=plan.lesson.goal,
        level=state.level,
        phase=state.phase,
        phases=_build_phase_statuses(state.phase, state.completed),
        board=_resolve_board(plan.lesson, state.board_items),
        active_check=_resolve_active_check(plan, state),
        messages=state.messages,
        active_patterns=tuple(active_patterns),
        resume_note=plan.resume_note,
        completed=state.completed,
        summary=summary,
        stats={
            "total_turns": state.total_turns,
            "correct_drill": state.session_correct_drill,
            "correct_guided": state.session_correct_guided,
            "correct_free": state.session_correct_free,
            "errors": state.session_error_count,
        },
    )


def _load_all_bundles(content: SqlContentRepository) -> list[LessonBundle]:
    bundles: list[LessonBundle] = []
    for level in CEFR_ORDER:
        for lesson in content.list_lessons(level):
            bundles.append(
                LessonBundle(lesson=lesson, exercises=content.list_exercises(lesson.lesson_id))
            )
    return bundles


def _build_session_plan_for_learner(
    *,
    session_factory_session: SqlContentRepository,
    summaries: Sequence[SessionSummary],
    patterns: Sequence[Pattern],
    skill_states: Sequence[SkillState],
    today: date,
) -> SessionPlan:
    curriculum = [spec.to_skill_item() for spec in session_factory_session.list_skill_items()]
    return plan_session_start(
        today=today,
        sessions=summaries,
        patterns=patterns,
        skill_states=skill_states,
        curriculum=curriculum,
    )


def _error_id_factory() -> str:
    return f"err-{uuid.uuid4().hex[:12]}"


def _new_session_id() -> str:
    return f"live-{uuid.uuid4().hex[:12]}"


class LiveSessionService:
    """Application service for live conversational lessons."""

    def __init__(
        self,
        session_factory: SessionFactory,
        llm: LLMClient | None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session_factory = session_factory
        self._llm = llm
        self._clock = clock

    async def start_session(self, learner_id: str, lesson_id: str) -> LiveSessionSnapshot:
        return await run_in_threadpool(self._start_session_sync, learner_id, lesson_id)

    async def get_session(self, learner_id: str, session_id: str) -> LiveSessionSnapshot:
        return await run_in_threadpool(self._get_session_sync, learner_id, session_id)

    async def end_session(self, learner_id: str, session_id: str) -> SessionSummary:
        ctx = await run_in_threadpool(self._load_turn_context_sync, learner_id, session_id)
        existing_summary = await run_in_threadpool(
            self._get_existing_summary_sync, learner_id, session_id
        )
        if ctx.state.completed and existing_summary is not None:
            return existing_summary

        now = self._clock()
        completed_state = ctx.state.model_copy(update={"completed": True})
        summary = await self._write_session_summary(
            plan=ctx.plan,
            state=completed_state,
            today=now.date(),
            errors=ctx.session_errors,
            active_patterns=ctx.active_patterns,
        )
        await run_in_threadpool(
            self._finalize_session_sync, learner_id, completed_state, summary, now
        )
        return summary

    async def stream_turn(
        self,
        learner_id: str,
        session_id: str,
        learner_text: str,
        *,
        source: ErrorSource = "text",
        is_opening: bool = False,
    ) -> AsyncIterator[LiveStreamEvent]:
        ctx = await run_in_threadpool(self._load_turn_context_sync, learner_id, session_id)
        if ctx.state.completed:
            raise SessionCompletedError(f"Live session {session_id!r} is already completed")

        now = self._clock()
        current_item = ctx.plan.current_item(ctx.state)
        evaluation: AnswerEvaluation | None = None
        if not is_opening:
            evaluation = await self._evaluate_learner_turn(
                ctx=ctx,
                item=current_item,
                learner_text=learner_text,
                source=source,
            )

        last_answer_wrong = evaluation is not None and evaluation.correct is False
        briefing = build_turn_briefing(
            plan=ctx.plan,
            state=ctx.state,
            learner_text="" if is_opening else learner_text,
            evaluation=evaluation,
            active_patterns=ctx.active_patterns,
            skill_specs=ctx.lesson_skills,
        )

        # Stream the tutor's reply, checking each completed sentence before emitting it for TTS.
        raw_reply: TutorTurnReply | None = None
        streamed_deltas: list[str] = []
        sentence_buf = SentenceBuffer()
        emitted_sentences = 0
        guard_clean_so_far = True
        ttft_ms: float | None = None
        started = time.perf_counter()

        if self._llm is not None:
            try:
                async for event in self._stream_or_generate(briefing):
                    if event[0] == "delta":
                        raw_delta = event[1]
                        if ttft_ms is None and raw_delta:
                            ttft_ms = (time.perf_counter() - started) * 1000
                        clean_delta = strip_markdown(raw_delta) if "**" in raw_delta else raw_delta
                        streamed_deltas.append(raw_delta)
                        yield LiveDeltaEvent(text=clean_delta)
                        for sentence in sentence_buf.push(raw_delta):
                            if not guard_clean_so_far:
                                continue
                            check = check_tutor_speech(
                                sentence,
                                ctx.allowed_vocab,
                                last_answer_wrong=(last_answer_wrong and emitted_sentences == 0),
                            )
                            if check.ok:
                                yield LiveSentenceEvent(index=emitted_sentences, markup=sentence)
                                emitted_sentences += 1
                            else:
                                guard_clean_so_far = False
                    else:
                        raw_reply = event[1]
            except LLMError as exc:
                logger.warning("live_turn LLM error session=%s: %s", session_id, exc)
                raw_reply = None

        # Validate the full reply, retry once with tutor_rewrite, then scripted fallback.
        guard_rewrote = False
        used_fallback = False
        raw_actions: tuple[TutorAction, ...] = raw_reply.actions if raw_reply is not None else ()
        candidate_say = raw_reply.say if raw_reply is not None else ""

        if candidate_say:
            full_check = check_tutor_speech(
                candidate_say,
                ctx.allowed_vocab,
                last_answer_wrong=last_answer_wrong,
            )
            if full_check.ok:
                final_say = candidate_say
            else:
                logger.info(
                    "live_turn guard violation session=%s issues=%d",
                    session_id,
                    len(full_check.issues),
                )
                rewritten = await self._attempt_rewrite(
                    original_say=candidate_say,
                    issues=full_check.issues,
                    ctx=ctx,
                    last_answer_wrong=last_answer_wrong,
                )
                if rewritten is not None:
                    final_say = rewritten
                    guard_rewrote = True
                else:
                    final_say = scripted_fallback_say(ctx.plan, ctx.state, evaluation)
                    used_fallback = True
        else:
            final_say = scripted_fallback_say(ctx.plan, ctx.state, evaluation)
            used_fallback = True

        # Strip any residual markdown defensively before anything reaches the client or TTS.
        final_say = strip_markdown(final_say)

        # Emit either remaining buffered sentences or a clean replacement when rewritten/fallback.
        if guard_rewrote or used_fallback or not guard_clean_so_far:
            if streamed_deltas:
                yield LiveReplaceEvent(say=final_say)
            else:
                yield LiveDeltaEvent(text=final_say)
            repl_buf = SentenceBuffer()
            repl_sentences = repl_buf.push(final_say) + repl_buf.flush()
            for idx, sentence in enumerate(repl_sentences):
                yield LiveSentenceEvent(index=idx, markup=sentence)
        else:
            for trailing in sentence_buf.flush():
                yield LiveSentenceEvent(index=emitted_sentences, markup=trailing)
                emitted_sentences += 1

        # A tutor-made table or example list must use taught German only, like its speech.
        raw_actions, dropped_visuals = keep_level_safe_visuals(raw_actions, ctx.allowed_vocab)
        if dropped_visuals:
            logger.info(
                "live_turn dropped visuals session=%s count=%d", session_id, dropped_visuals
            )

        # Advance the conductor deterministically in code.
        transition = advance_conductor(
            ctx.plan,
            ctx.state,
            evaluation,
            raw_actions,
            now=now,
            is_opening=is_opening,
        )

        # Record messages in state.
        new_messages = list(transition.state.messages)
        if not is_opening:
            new_messages.append(
                LiveMessage(
                    role="learner",
                    text=learner_text.strip() or "(silence)",
                    phase=ctx.state.phase,
                )
            )
        new_messages.append(
            LiveMessage(
                role="tutor",
                text=final_say,
                phase=ctx.state.phase,
                actions=transition.accepted_actions,
            )
        )
        final_state = transition.state.model_copy(update={"messages": tuple(new_messages)})

        # Persist errors, patterns, mastery, progress, and conductor state.
        persisted_errors = evaluation.errors if evaluation is not None else ()
        all_session_errors = (*ctx.session_errors, *persisted_errors)

        summary: SessionSummary | None = None
        if transition.session_completed:
            summary = await self._write_session_summary(
                plan=ctx.plan,
                state=final_state,
                today=now.date(),
                errors=all_session_errors,
                active_patterns=ctx.active_patterns,
            )

        await run_in_threadpool(
            self._persist_turn_sync,
            learner_id,
            final_state,
            current_item,
            learner_text,
            evaluation,
            transition.practice_outcome,
            summary,
            now,
        )

        eval_view = (
            EvaluationView(
                kind=evaluation.kind,
                correct=evaluation.correct,
                checked_by=evaluation.checked_by,
                error_count=len(evaluation.errors),
            )
            if evaluation is not None
            else None
        )
        yield LiveActionsEvent(
            actions=transition.accepted_actions,
            board=_resolve_board(ctx.plan.lesson, final_state.board_items),
            active_check=_resolve_active_check(ctx.plan, final_state),
            phase=final_state.phase,
            phases=_build_phase_statuses(final_state.phase, final_state.completed),
            evaluation=eval_view,
        )
        yield LiveDoneEvent(
            session_id=session_id,
            phase=final_state.phase,
            completed=final_state.completed,
            say=final_say,
            summary=summary,
            ttft_ms=ttft_ms,
            guard_rewrote=guard_rewrote,
            used_fallback=used_fallback,
        )

    async def _stream_or_generate(
        self, briefing: Mapping[str, str]
    ) -> AsyncIterator[tuple[Literal["delta"], str] | tuple[Literal["final"], TutorTurnReply]]:
        llm = self._llm
        if llm is None:
            return
        try:
            async for event in llm.generate_stream(
                TUTOR_TURN_PROMPT_ID,
                briefing,
                TutorTurnReply,
                stream_field="say",
            ):
                if event.text_delta:
                    yield ("delta", event.text_delta)
                if event.final is not None:
                    yield ("final", event.final)
        except LLMUnsupportedError:
            reply = await llm.generate(TUTOR_TURN_PROMPT_ID, briefing, TutorTurnReply)
            yield ("delta", reply.say)
            yield ("final", reply)

    async def _evaluate_learner_turn(
        self,
        *,
        ctx: _TurnContext,
        item: PhaseItem | None,
        learner_text: str,
        source: ErrorSource,
    ) -> AnswerEvaluation:
        phase = ctx.state.phase
        skill_spec = (
            ctx.skills_by_id.get(item.skill_id)
            if item is not None and item.skill_id is not None
            else (ctx.lesson_skills[0] if ctx.lesson_skills else None)
        )
        common_errors = common_errors_for_lesson(ctx.plan.lesson, ctx.skills_by_id)
        allow_open = phase == "free_use" or (phase == "warmup" and bool(ctx.plan.warmup_patterns))

        code_eval = evaluate_answer_in_code(
            learner_text=learner_text,
            expected=item.expected if item is not None else (),
            wrong_answers=item.wrong_answers if item is not None else (),
            common_errors=common_errors,
            skill_spec=skill_spec,
            session_id=ctx.state.session_id,
            exercise_id=item.exercise_id if item is not None else None,
            source=source,
            error_id_factory=_error_id_factory,
            allow_open_check=allow_open,
        )

        if not code_eval.needs_llm_check:
            return code_eval

        if phase in ("present", "wrap_up") or (phase == "warmup" and not ctx.plan.warmup_patterns):
            return AnswerEvaluation(
                kind="open", correct=None, needs_llm_check=False, checked_by="none"
            )

        if self._llm is None:
            if looks_like_english_answer(learner_text, ctx.allowed_vocab):
                return AnswerEvaluation(
                    kind="answered_in_english",
                    correct=False,
                    needs_llm_check=False,
                    checked_by="code",
                )
            return AnswerEvaluation(
                kind="incorrect" if item is not None and item.expected else "open",
                correct=False if item is not None and item.expected else None,
                needs_llm_check=False,
                checked_by="code",
            )

        valid_rules = "\n".join(f"- {s.skill_id}: {s.title}" for s in ctx.skills_by_id.values())
        expected_or_rule = (
            "Expected: " + " | ".join(item.expected)
            if item is not None and item.expected
            else (
                item.accept_rule if item is not None and item.accept_rule else ctx.plan.lesson.goal
            )
        )
        prompt_context = (
            f"{item.title}: {item.prompt_en}" + (f" ({item.prompt_de})" if item.prompt_de else "")
            if item is not None
            else ctx.plan.lesson.goal
        )
        try:
            reply = await self._llm.generate(
                MISTAKE_CHECK_PROMPT_ID,
                {
                    "level": ctx.state.level,
                    "phase": phase,
                    "prompt_context": prompt_context,
                    "expected_or_rule": expected_or_rule,
                    "valid_rules": valid_rules,
                    "learner_text": learner_text,
                },
                MistakeCheckReply,
            )
            return sanitize_llm_mistakes(
                reply,
                session_id=ctx.state.session_id,
                exercise_id=item.exercise_id if item is not None else None,
                source=source,
                valid_skills=ctx.skills_by_id,
                error_id_factory=_error_id_factory,
            )
        except LLMError as exc:
            logger.warning(
                "mistake_check failed session=%s, falling back to code heuristic: %s",
                ctx.state.session_id,
                exc,
            )
            if looks_like_english_answer(learner_text, ctx.allowed_vocab):
                return AnswerEvaluation(
                    kind="answered_in_english",
                    correct=False,
                    needs_llm_check=False,
                    checked_by="code",
                )
            return AnswerEvaluation(
                kind="incorrect" if item is not None and item.expected else "open",
                correct=False if item is not None and item.expected else None,
                needs_llm_check=False,
                checked_by="code",
            )

    async def _attempt_rewrite(
        self,
        *,
        original_say: str,
        issues: Sequence[str],
        ctx: _TurnContext,
        last_answer_wrong: bool,
    ) -> str | None:
        if self._llm is None:
            return None
        examples = [
            f"- {ex.de} ({ex.en})"
            for slide in ctx.plan.lesson.slides[:3]
            for ex in slide.examples[:2]
        ]
        vocab_hint = ", ".join(v.de for v in ctx.plan.lesson.vocab[:16])
        allowed_examples = "\n".join(examples) + (f"\nVocab: {vocab_hint}" if vocab_hint else "")
        try:
            rewrite = await self._llm.generate(
                TUTOR_REWRITE_PROMPT_ID,
                {
                    "original_say": original_say,
                    "violations": "\n".join(f"- {issue}" for issue in issues),
                    "level": ctx.state.level,
                    "allowed_examples": allowed_examples,
                },
                TutorRewriteReply,
            )
        except LLMError as exc:
            logger.warning("tutor_rewrite failed session=%s: %s", ctx.state.session_id, exc)
            return None

        recheck = check_tutor_speech(
            rewrite.say,
            ctx.allowed_vocab,
            last_answer_wrong=last_answer_wrong,
        )
        return rewrite.say if recheck.ok else None

    async def _write_session_summary(
        self,
        *,
        plan: LessonPhasePlan,
        state: ConductorState,
        today: date,
        errors: Sequence[ErrorRecord],
        active_patterns: Sequence[Pattern],
    ) -> SessionSummary:
        fallback = build_fallback_session_summary(plan, state, today, errors)
        if self._llm is None:
            return fallback

        errors_text = (
            "\n".join(
                f"- Said {e.learner_said!r} -> {e.correct!r} ({e.rule_id or 'no rule'})"
                for e in errors[:6]
            )
            if errors
            else "(No errors recorded.)"
        )
        patterns_text = (
            "\n".join(
                f"- {p.pattern_id}: {p.description} (count={p.count})" for p in active_patterns[:3]
            )
            if active_patterns
            else "(None)"
        )
        recent_turns = "\n".join(f"{m.role}: {m.text}" for m in state.messages[-6:]) or "(None)"
        stats = (
            f"turns={state.total_turns}, drill_correct={state.session_correct_drill}, "
            f"guided_correct={state.session_correct_guided}, "
            f"free_correct={state.session_correct_free}, errors={state.session_error_count}"
        )
        try:
            draft = await self._llm.generate(
                SESSION_SUMMARY_PROMPT_ID,
                {
                    "session_id": state.session_id,
                    "lesson_id": plan.lesson.lesson_id,
                    "lesson_goal": plan.lesson.goal,
                    "phase": state.phase,
                    "stats": stats,
                    "errors": errors_text,
                    "patterns": patterns_text,
                    "recent_turns": recent_turns,
                },
                SessionSummaryDraft,
            )
        except LLMError as exc:
            logger.warning("session_summary LLM call failed, using fallback: %s", exc)
            return fallback

        item = plan.current_item(state)
        return SessionSummary(
            session_id=state.session_id,
            date=today,
            taught=(plan.lesson.lesson_id,),
            stopped_at=StoppedAt(
                lesson_id=plan.lesson.lesson_id,
                phase=live_phase_to_session_phase(state.phase),
                exercise_id=item.exercise_id if item is not None else None,
            ),
            wins=tuple(strip_markdown(w) for w in draft.wins),
            mood=strip_markdown(draft.mood),
            next_time=strip_markdown(draft.next_time),
        )

    # --- Synchronous DB helpers (always invoked via run_in_threadpool) --------------------

    def _start_session_sync(self, learner_id: str, lesson_id: str) -> LiveSessionSnapshot:
        now = self._clock()
        with session_scope(self._session_factory) as session:
            ensure_learner(session, learner_id, now)
            content = SqlContentRepository(session)
            lesson = content.get_lesson(lesson_id)
            exercises = content.list_exercises(lesson_id)
            summaries = SqlSessionSummaryRepository(session).list_recent(learner_id, limit=5)
            patterns = SqlPatternRepository(session).list_all(learner_id)
            skill_states = SqlSkillStateRepository(session).list_all(learner_id)
            session_plan = _build_session_plan_for_learner(
                session_factory_session=content,
                summaries=summaries,
                patterns=patterns,
                skill_states=skill_states,
                today=now.date(),
            )
            plan = build_lesson_phase_plan(lesson, exercises, session_plan)
            state = initial_conductor_state(_new_session_id(), plan)
            SqlLiveSessionRepository(session).save(learner_id, state, now)
            return _build_snapshot(
                plan=plan,
                state=state,
                active_patterns=session_plan.warmup,
                summary=None,
            )

    def _get_session_sync(self, learner_id: str, session_id: str) -> LiveSessionSnapshot:
        now = self._clock()
        with session_scope(self._session_factory) as session:
            state = SqlLiveSessionRepository(session).get(learner_id, session_id)
            if state is None:
                raise NotFoundError(f"live session {session_id!r} does not exist")
            content = SqlContentRepository(session)
            lesson = content.get_lesson(state.lesson_id)
            exercises = content.list_exercises(state.lesson_id)
            summaries = SqlSessionSummaryRepository(session).list_recent(learner_id, limit=5)
            patterns = SqlPatternRepository(session).list_all(learner_id)
            skill_states = SqlSkillStateRepository(session).list_all(learner_id)
            session_plan = _build_session_plan_for_learner(
                session_factory_session=content,
                summaries=summaries,
                patterns=patterns,
                skill_states=skill_states,
                today=now.date(),
            )
            plan = build_lesson_phase_plan(lesson, exercises, session_plan)
            summary = SqlSessionSummaryRepository(session).get(learner_id, session_id)
            return _build_snapshot(
                plan=plan,
                state=state,
                active_patterns=session_plan.warmup,
                summary=summary,
            )

    def _load_turn_context_sync(self, learner_id: str, session_id: str) -> _TurnContext:
        now = self._clock()
        with session_scope(self._session_factory) as session:
            state = SqlLiveSessionRepository(session).get(learner_id, session_id)
            if state is None:
                raise NotFoundError(f"live session {session_id!r} does not exist")
            content = SqlContentRepository(session)
            lesson = content.get_lesson(state.lesson_id)
            exercises = content.list_exercises(state.lesson_id)
            all_skills = content.list_skill_items()
            skills_by_id = {spec.skill_id: spec for spec in all_skills}
            lesson_skills = tuple(
                skills_by_id[sid] for sid in lesson.skill_ids if sid in skills_by_id
            )
            all_bundles = _load_all_bundles(content)
            allowed_vocab = build_allowed_vocab(all_skills, all_bundles, lesson.lesson_id)

            summaries = SqlSessionSummaryRepository(session).list_recent(learner_id, limit=5)
            patterns = SqlPatternRepository(session).list_all(learner_id)
            skill_states = SqlSkillStateRepository(session).list_all(learner_id)
            session_plan = _build_session_plan_for_learner(
                session_factory_session=content,
                summaries=summaries,
                patterns=patterns,
                skill_states=skill_states,
                today=now.date(),
            )
            plan = build_lesson_phase_plan(lesson, exercises, session_plan)
            session_errors = tuple(
                SqlErrorRepository(session).list_for_session(learner_id, session_id)
            )
            return _TurnContext(
                state=state,
                plan=plan,
                skills_by_id=skills_by_id,
                lesson_skills=lesson_skills,
                active_patterns=session_plan.warmup,
                allowed_vocab=allowed_vocab,
                session_errors=session_errors,
            )

    def _get_existing_summary_sync(self, learner_id: str, session_id: str) -> SessionSummary | None:
        with session_scope(self._session_factory) as session:
            return SqlSessionSummaryRepository(session).get(learner_id, session_id)

    def _persist_turn_sync(
        self,
        learner_id: str,
        state: ConductorState,
        item: PhaseItem | None,
        learner_text: str,
        evaluation: AnswerEvaluation | None,
        practice_outcome: PracticeOutcome | None,
        summary: SessionSummary | None,
        now: datetime,
    ) -> None:
        today = now.date()
        with session_scope(self._session_factory) as session:
            ensure_learner(session, learner_id, now)
            err_repo = SqlErrorRepository(session)
            pat_repo = SqlPatternRepository(session)
            skill_repo = SqlSkillStateRepository(session)

            # 1. Persist every detected error record and update error patterns.
            if evaluation is not None:
                for err in evaluation.errors:
                    err_repo.add(learner_id, err, now)
                    pid = pattern_id_for(err)
                    existing_pat = pat_repo.get(learner_id, pid)
                    updated_pat = record_error(existing_pat, err, today)
                    pat_repo.save(learner_id, updated_pat)

            # 2. Update skill mastery with Phase 3 domain logic.
            if practice_outcome is not None:
                existing_skill = skill_repo.get(
                    learner_id, practice_outcome.skill_id
                ) or new_skill_state(practice_outcome.skill_id)
                updated_skill = apply_outcome(existing_skill, practice_outcome, today)
                skill_repo.save(learner_id, updated_skill)

            # 3. Also record drill exercise result in Phase 5 progress tables when scored.
            if (
                item is not None
                and item.exercise_id is not None
                and evaluation is not None
                and evaluation.correct is not None
            ):
                content = SqlContentRepository(session)
                progress_repo = SqlProgressRepository(session)
                prev_res = progress_repo.get_exercise_result(learner_id, item.exercise_id)
                updated_res = apply_exercise_attempt(
                    prev_res,
                    exercise_id=item.exercise_id,
                    lesson_id=state.lesson_id,
                    answer=learner_text.strip() or "(empty)",
                    correct=evaluation.correct,
                    now=now,
                )
                progress_repo.save_exercise_result(learner_id, updated_res)
                lesson = content.get_lesson(state.lesson_id)
                all_exercises = content.list_exercises(state.lesson_id)
                active_ids = {e.exercise_id for e in all_exercises}
                active_results = [
                    r
                    for r in progress_repo.list_exercise_results(learner_id, state.lesson_id)
                    if r.exercise_id in active_ids
                ]
                prev_prog = progress_repo.get_lesson_progress(learner_id, state.lesson_id)
                updated_prog = recompute_lesson_progress(
                    prev_prog,
                    active_results,
                    lesson_id=state.lesson_id,
                    slide_count=len(lesson.slides),
                    exercise_count=len(all_exercises),
                    now=now,
                )
                progress_repo.save_lesson_progress(learner_id, updated_prog)

            # 4. Save updated live session state.
            SqlLiveSessionRepository(session).save(learner_id, state, now)

            # 5. If completed, close out patterns and store session summary.
            if state.completed and summary is not None:
                self._close_out_patterns_and_summary(session, learner_id, state, summary)

    def _finalize_session_sync(
        self,
        learner_id: str,
        state: ConductorState,
        summary: SessionSummary,
        now: datetime,
    ) -> None:
        with session_scope(self._session_factory) as session:
            ensure_learner(session, learner_id, now)
            SqlLiveSessionRepository(session).save(learner_id, state, now)
            self._close_out_patterns_and_summary(session, learner_id, state, summary)

    @staticmethod
    def _close_out_patterns_and_summary(
        session: Session,
        learner_id: str,
        state: ConductorState,
        summary: SessionSummary,
    ) -> None:
        err_repo = SqlErrorRepository(session)
        pat_repo = SqlPatternRepository(session)
        sum_repo = SqlSessionSummaryRepository(session)

        session_errors = err_repo.list_for_session(learner_id, state.session_id)
        errored_pids = {pattern_id_for(e) for e in session_errors}
        uses_by_context: dict[PracticeContext, int] = {
            "drill": state.session_correct_drill,
            "guided": state.session_correct_guided,
            "free_talk": state.session_correct_free,
        }
        for pat in pat_repo.list_all(learner_id):
            if pat.status == "resolved":
                continue
            updated = apply_session_result(
                pat,
                session_id=state.session_id,
                correct_uses_by_context=uses_by_context,
                had_error=pat.pattern_id in errored_pids,
            )
            if updated != pat:
                pat_repo.save(learner_id, updated)

        if sum_repo.get(learner_id, summary.session_id) is None:
            sum_repo.add(learner_id, summary)
