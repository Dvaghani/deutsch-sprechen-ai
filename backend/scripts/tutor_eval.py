"""Run the Phase 6 live-tutor evaluation scenarios (``eval/tutor/scenarios.json``).

Defaults to a deterministic offline fake LLM so it can run in CI or without GCP billing.
Pass ``--live`` to run against the configured live LLM (``TUTOR_LIVE_LLM_BACKEND``; the CLIs use
plan usage, Gemini on Vertex is billed). In live mode a turn that falls back to a scripted line
fails. ``--max-scenarios`` bounds the call count; ``--show`` prints the conversation.
"""

import argparse
import asyncio
import json
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from alembic import command
from alembic.config import Config
from pydantic import BaseModel, Field

from app.adapters.content.files import read_content_dir
from app.adapters.db.engine import create_db_engine, create_session_factory, session_scope
from app.adapters.db.repositories import (
    SqlContentRepository,
    SqlErrorRepository,
    SqlLiveSessionRepository,
    SqlPatternRepository,
)
from app.adapters.llm.factory import create_live_llm
from app.api.deps import ensure_learner
from app.domain.conductor import (
    TUTOR_REWRITE_PROMPT_ID,
    TUTOR_TURN_PROMPT_ID,
    LivePhase,
    ShowBlockAction,
    ShowVisualAction,
    TutorTurnReply,
    VisualExample,
)
from app.domain.level_guard import (
    build_allowed_vocab,
    check_tutor_speech,
    has_markdown,
    has_misleading_praise,
)
from app.domain.mistake_engine import (
    MISTAKE_CHECK_PROMPT_ID,
    DetectedError,
    MistakeCheckReply,
    looks_like_english_answer,
)
from app.domain.schemas import ErrorSource, Pattern
from app.domain.speech_markup import narration_style_issues
from app.ports.llm import AsyncCloseable, LLMClient
from app.services.live_session import (
    LiveActionsEvent,
    LiveDoneEvent,
    LiveSessionService,
    TutorRewriteReply,
)
from app.settings import REPO_ROOT, Settings

DEFAULT_SCENARIOS_PATH = REPO_ROOT / "eval" / "tutor" / "scenarios.json"
DEFAULT_LEARNER = "eval-learner"


class PriorPatternSpec(BaseModel):
    pattern_id: str
    description: str
    count: int = Field(ge=1)
    rule_id: str | None = None


class TurnSpec(BaseModel):
    text: str
    source: ErrorSource = "text"
    expect_eval: str | None = None
    expect_no_praise: bool = False
    expect_visual: bool = False  # the tutor draws a level-safe table or example list


class ScenarioSpec(BaseModel):
    id: str
    description: str
    initial_phase: LivePhase
    prior_patterns: list[PriorPatternSpec] = Field(default_factory=list)
    turns: list[TurnSpec] = Field(min_length=1)
    expect_final_phase: LivePhase | None = None
    expect_min_errors: int | None = None
    expect_max_errors: int | None = None


class EvalSuiteSpec(BaseModel):
    lesson_id: str
    scenarios: list[ScenarioSpec]


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: str
    passed: bool
    failures: tuple[str, ...]
    final_phase: LivePhase
    error_count: int
    ttft_ms_values: tuple[float, ...]
    transcript: tuple[tuple[str, str], ...] = ()  # (learner text, tutor reply) per turn


def load_eval_suite(path: Path = DEFAULT_SCENARIOS_PATH) -> EvalSuiteSpec:
    return EvalSuiteSpec.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _migrate_sqlite(db_url: str) -> None:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")


def build_offline_eval_llm(allowed_vocab: frozenset[str]) -> LLMClient:
    """Deterministic fake LLM for offline eval verification."""
    from tests.fakes.llm import FakeLLMClient  # local import keeps script standalone

    def tutor_reply(variables: Mapping[str, str]) -> TutorTurnReply:
        ev = variables["evaluation"]
        phase = variables["phase"]
        if "more examples" in variables["learner_turn"].lower():
            return TutorTurnReply(
                say="Look at these examples. {de:Ich sehe den Hund.}",
                actions=(
                    ShowVisualAction(
                        kind="examples",
                        title="Masculine objects",
                        examples=(
                            VisualExample(
                                de="Ich sehe den Hund.", en="I see the dog.", highlight="den"
                            ),
                            VisualExample(
                                de="Ich sehe den Mann.", en="I see the man.", highlight="den"
                            ),
                        ),
                    ),
                ),
            )
        if "empty" in ev:
            return TutorTurnReply(
                say="Take your time! Whenever you are ready, try saying your sentence aloud.",
                actions=(),
            )
        if "help_requested" in ev:
            return TutorTurnReply(
                say="No problem at all. Masculine objects change der to den. Try again when ready!",
                actions=(ShowBlockAction(slide_index=1, block_index=0),),
            )
        if "off_topic" in ev:
            return TutorTurnReply(
                say="Interesting question! Let us stay on our accusative lesson for now.",
                actions=(),
            )
        if "answered_in_english" in ev:
            return TutorTurnReply(
                say="Good thought, now try saying that in German!",
                actions=(),
            )
        if "incorrect" in ev:
            return TutorTurnReply(
                say="Not quite yet. Check the article carefully and try once more!",
                actions=(),
            )
        if phase == "free_use":
            return TutorTurnReply(
                say="Wonderful! {de:Was möchten Sie noch?}",
                actions=(),
            )
        return TutorTurnReply(
            say="Well done! {de:Ich sehe den Hund.}",
            actions=(),
        )

    def mistake_reply(variables: Mapping[str, str]) -> MistakeCheckReply:
        text = variables["learner_text"].strip()
        lower = text.lower()
        if "weather" in lower or "berlin" in lower:
            return MistakeCheckReply(is_correct=False, off_topic=True)
        if looks_like_english_answer(text, allowed_vocab):
            return MistakeCheckReply(is_correct=False, answered_in_english=True)
        if "einen auto" in lower:
            return MistakeCheckReply(
                is_correct=False,
                errors=(
                    DetectedError(
                        learner_said=text,
                        correct="Er braucht ein Auto.",
                        category="grammar",
                        subtype="accusative.articles",
                        span_wrong="einen",
                        span_right="ein",
                        rule_id="grammar.accusative.articles",
                        severity="meaning_ok",
                    ),
                ),
            )
        if "der hund" in lower:
            return MistakeCheckReply(
                is_correct=False,
                errors=(
                    DetectedError(
                        learner_said=text,
                        correct="Ich sehe den Hund.",
                        category="grammar",
                        subtype="accusative.articles",
                        span_wrong="der",
                        span_right="den",
                        rule_id="grammar.accusative.articles",
                        severity="meaning_ok",
                    ),
                ),
            )
        return MistakeCheckReply(is_correct=True, errors=())

    return FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: tutor_reply,
            MISTAKE_CHECK_PROMPT_ID: mistake_reply,
            TUTOR_REWRITE_PROMPT_ID: TutorRewriteReply(
                say="Listen carefully. {de:Ich sehe den Hund.}"
            ),
        }
    )


async def run_scenario(
    scenario: ScenarioSpec,
    *,
    lesson_id: str,
    llm: LLMClient,
    skills_list: Sequence[object],
    bundles_list: Sequence[object],
    allowed_vocab: frozenset[str],
    valid_skill_ids: frozenset[str],
    require_llm_reply: bool = False,
) -> ScenarioResult:
    from app.domain.content import LessonBundle, SkillItemSpec

    skills = [s for s in skills_list if isinstance(s, SkillItemSpec)]
    bundles = [b for b in bundles_list if isinstance(b, LessonBundle)]
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    with tempfile.TemporaryDirectory(prefix="tutor-eval-") as tmp:
        db_url = f"sqlite:///{Path(tmp) / 'eval.db'}"
        _migrate_sqlite(db_url)
        engine = create_db_engine(db_url)
        try:
            factory = create_session_factory(engine)
            with session_scope(factory) as session:
                SqlContentRepository(session).replace_all(skills, bundles)
                ensure_learner(session, DEFAULT_LEARNER, now)
                pat_repo = SqlPatternRepository(session)
                for p in scenario.prior_patterns:
                    pat_repo.save(
                        DEFAULT_LEARNER,
                        Pattern(
                            pattern_id=p.pattern_id,
                            description=p.description,
                            count=p.count,
                            first_seen=now.date(),
                            last_seen=now.date(),
                            rule_id=p.rule_id,
                        ),
                    )

            service = LiveSessionService(factory, llm, clock=lambda: now)
            snap = await service.start_session(DEFAULT_LEARNER, lesson_id)
            session_id = snap.session_id

            # Position the session at the scenario's starting phase deterministically.
            if scenario.initial_phase != snap.phase:
                with session_scope(factory) as session:
                    live_repo = SqlLiveSessionRepository(session)
                    st = live_repo.get(DEFAULT_LEARNER, session_id)
                    if st is not None:
                        live_repo.save(
                            DEFAULT_LEARNER,
                            st.model_copy(update={"phase": scenario.initial_phase}),
                            now,
                        )

            failures: list[str] = []
            ttft_values: list[float] = []
            transcript: list[tuple[str, str]] = []
            final_phase: LivePhase = scenario.initial_phase

            for turn_idx, turn in enumerate(scenario.turns):
                actions_ev: LiveActionsEvent | None = None
                done_ev: LiveDoneEvent | None = None
                async for ev in service.stream_turn(
                    DEFAULT_LEARNER,
                    session_id,
                    turn.text,
                    source=turn.source,
                    is_opening=False,
                ):
                    if isinstance(ev, LiveActionsEvent):
                        actions_ev = ev
                    elif isinstance(ev, LiveDoneEvent):
                        done_ev = ev

                if done_ev is None or actions_ev is None:
                    failures.append(f"turn {turn_idx}: missing actions or done event")
                    continue

                final_phase = done_ev.phase
                transcript.append((turn.text, done_ev.say))
                if require_llm_reply and done_ev.used_fallback:
                    failures.append(f"turn {turn_idx}: LLM failed, scripted fallback line used")
                if done_ev.ttft_ms is not None:
                    ttft_values.append(done_ev.ttft_ms)

                # Universal speech & protocol checks on every turn.
                if has_markdown(done_ev.say):
                    failures.append(f"turn {turn_idx}: markdown leaked into spoken text")
                style_issues = narration_style_issues(done_ev.say)
                if style_issues:
                    failures.append(f"turn {turn_idx}: narration style issues: {style_issues}")
                guard = check_tutor_speech(
                    done_ev.say,
                    allowed_vocab,
                    last_answer_wrong=turn.expect_no_praise,
                )
                if not guard.ok:
                    failures.append(f"turn {turn_idx}: speech guard failed: {guard.issues}")
                if turn.expect_no_praise and has_misleading_praise(done_ev.say):
                    failures.append(f"turn {turn_idx}: misleading praise on wrong answer")

                if turn.expect_visual and not any(
                    isinstance(action, ShowVisualAction) for action in actions_ev.actions
                ):
                    failures.append(f"turn {turn_idx}: expected a level-safe visual, got none")

                if turn.expect_eval is not None:
                    actual_eval = actions_ev.evaluation.kind if actions_ev.evaluation else None
                    if actual_eval != turn.expect_eval:
                        failures.append(
                            f"turn {turn_idx}: expected eval {turn.expect_eval!r}, "
                            f"got {actual_eval!r}"
                        )

            # Check persisted error records for invented rule_ids and expected counts.
            with session_scope(factory) as session:
                errors = SqlErrorRepository(session).list_for_session(DEFAULT_LEARNER, session_id)
                for err in errors:
                    if err.rule_id is not None and err.rule_id not in valid_skill_ids:
                        failures.append(f"invented rule_id persisted: {err.rule_id!r}")
                error_count = len(errors)

            if (
                scenario.expect_final_phase is not None
                and final_phase != scenario.expect_final_phase
            ):
                failures.append(
                    f"expected final phase {scenario.expect_final_phase!r}, got {final_phase!r}"
                )
            if scenario.expect_min_errors is not None and error_count < scenario.expect_min_errors:
                failures.append(
                    f"expected >= {scenario.expect_min_errors} errors, got {error_count}"
                )
            if scenario.expect_max_errors is not None and error_count > scenario.expect_max_errors:
                failures.append(
                    f"expected <= {scenario.expect_max_errors} errors, got {error_count}"
                )

            return ScenarioResult(
                scenario_id=scenario.id,
                passed=not failures,
                failures=tuple(failures),
                final_phase=final_phase,
                error_count=error_count,
                ttft_ms_values=tuple(ttft_values),
                transcript=tuple(transcript),
            )
        finally:
            engine.dispose()


async def run_eval_suite(
    *,
    scenarios_path: Path = DEFAULT_SCENARIOS_PATH,
    mode: Literal["fake", "live"] = "fake",
    max_scenarios: int | None = None,
) -> list[ScenarioResult]:
    suite = load_eval_suite(scenarios_path)
    report = read_content_dir(REPO_ROOT / "content")
    skills = [s.item for s in report.skills]
    bundles = [b.item for b in report.bundles if b.item.lesson.lesson_id == suite.lesson_id]
    allowed_vocab = build_allowed_vocab(skills, [b.item for b in report.bundles], suite.lesson_id)
    valid_skill_ids = frozenset(s.skill_id for s in skills)

    llm: LLMClient = (
        create_live_llm(Settings()) if mode == "live" else build_offline_eval_llm(allowed_vocab)
    )
    selected = suite.scenarios[:max_scenarios] if max_scenarios is not None else suite.scenarios
    results: list[ScenarioResult] = []
    try:
        for scenario in selected:
            results.append(
                await run_scenario(
                    scenario,
                    lesson_id=suite.lesson_id,
                    llm=llm,
                    skills_list=skills,
                    bundles_list=bundles,
                    allowed_vocab=allowed_vocab,
                    valid_skill_ids=valid_skill_ids,
                    require_llm_reply=mode == "live",
                )
            )
    finally:
        if isinstance(llm, AsyncCloseable):
            await llm.aclose()
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run live tutor evaluation scenarios.")
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS_PATH)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use the configured live LLM (TUTOR_LIVE_LLM_BACKEND) instead of the offline fake.",
    )
    parser.add_argument("--max-scenarios", type=int, default=None)
    parser.add_argument(
        "--show", action="store_true", help="Print each learner turn and the tutor's reply."
    )
    args = parser.parse_args(argv)

    mode: Literal["fake", "live"] = "live" if args.live else "fake"
    results = asyncio.run(
        run_eval_suite(
            scenarios_path=args.scenarios,
            mode=mode,
            max_scenarios=args.max_scenarios,
        )
    )
    passed = sum(1 for r in results if r.passed)
    all_ttft = [v for r in results for v in r.ttft_ms_values]
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        ttft_note = (
            f" ttft_ms={sum(r.ttft_ms_values) / len(r.ttft_ms_values):.0f}"
            if r.ttft_ms_values
            else ""
        )
        print(
            f"[{status}] {r.scenario_id} (phase={r.final_phase}, errors={r.error_count}{ttft_note})"
        )
        for failure in r.failures:
            print(f"       - {failure}")
        if args.show:
            for learner, tutor in r.transcript:
                print(f"       learner: {learner}\n       tutor:   {tutor}")
    print(f"\nSummary ({mode}): {passed}/{len(results)} scenarios passed.")
    if all_ttft:
        print(f"Mean TTFT: {sum(all_ttft) / len(all_ttft):.0f} ms (n={len(all_ttft)} turns)")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
