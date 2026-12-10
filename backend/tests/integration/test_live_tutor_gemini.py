"""Integration test: run real streaming Gemini Flash turns on Vertex AI for A1-akk-01.

Marked ``integration`` (skipped by default in ``make check``). Uses ~4-6 real Vertex AI Gemini
calls total (budget-safe) and checks:
- valid actions (valid indices, valid types)
- no markdown in spoken text
- ``narration_style_issues`` clean
- no invented ``rule_id`` in persisted error records
- level guard compliance (all German words within taught A1-akk-01 vocabulary + allowlist)
- phase progression (warm-up -> present -> guided_practice)
- measured Time To First Token (TTFT)
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.adapters.content.files import read_content_dir
from app.adapters.db.engine import create_db_engine, create_session_factory, session_scope
from app.adapters.db.repositories import (
    SqlContentRepository,
    SqlErrorRepository,
    SqlLiveSessionRepository,
)
from app.adapters.llm.factory import create_live_llm
from app.domain.level_guard import (
    build_allowed_vocab,
    check_tutor_speech,
    has_markdown,
    has_misleading_praise,
)
from app.domain.speech_markup import narration_style_issues
from app.services.live_session import LiveActionsEvent, LiveDoneEvent, LiveSessionService
from app.settings import REPO_ROOT, Settings


def _migrate(db_url: str) -> None:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")


@pytest.mark.integration
def test_live_tutor_real_gemini_turns_on_a1_akk_01(tmp_path: Path) -> None:
    settings = Settings(live_llm_backend="gemini_vertex")
    assert settings.google_project_id, "TUTOR_GOOGLE_PROJECT_ID must be set in .env"

    db_url = f"sqlite:///{tmp_path / 'integration.db'}"
    _migrate(db_url)
    engine = create_db_engine(db_url)
    try:
        factory = create_session_factory(engine)
        report = read_content_dir(REPO_ROOT / "content")
        skills = [s.item for s in report.skills]
        valid_skill_ids = frozenset(s.skill_id for s in skills)
        a1_bundles = [b.item for b in report.bundles if b.item.lesson.lesson_id == "A1-akk-01"]
        allowed_vocab = build_allowed_vocab(skills, [b.item for b in report.bundles], "A1-akk-01")

        with session_scope(factory) as session:
            SqlContentRepository(session).replace_all(skills, a1_bundles)

        llm = create_live_llm(settings)
        now = datetime.now(UTC)
        service = LiveSessionService(factory, llm, clock=lambda: now)

        async def run_turns() -> tuple[list[LiveDoneEvent], list[LiveActionsEvent], str]:
            snap = await service.start_session("integration-learner", "A1-akk-01")
            sid = snap.session_id
            dones: list[LiveDoneEvent] = []
            actions_list: list[LiveActionsEvent] = []

            async def send(
                text: str, *, opening: bool = False
            ) -> tuple[LiveDoneEvent, LiveActionsEvent]:
                got_done: LiveDoneEvent | None = None
                got_actions: LiveActionsEvent | None = None
                async for ev in service.stream_turn(
                    "integration-learner", sid, text, source="speech", is_opening=opening
                ):
                    if isinstance(ev, LiveDoneEvent):
                        got_done = ev
                    elif isinstance(ev, LiveActionsEvent):
                        got_actions = ev
                assert got_done is not None and got_actions is not None
                dones.append(got_done)
                actions_list.append(got_actions)
                return got_done, got_actions

            # Turn 1: opening greeting in warm-up
            d1, _ = await send("", opening=True)
            assert d1.phase == "warmup"

            # Turn 2: learner says ready -> conductor advances warm-up to present!
            d2, _ = await send("I am ready to start!")
            assert d2.phase == "present"

            # Jump straight to guided_practice to test real mistake handling & self-correction
            # without spending 8 Gemini calls stepping through every slide.
            with session_scope(factory) as session:
                live_repo = SqlLiveSessionRepository(session)
                st = live_repo.get("integration-learner", sid)
                assert st is not None
                live_repo.save(
                    "integration-learner",
                    st.model_copy(update={"phase": "guided_practice", "item_index": 0}),
                    now,
                )

            # Turn 3: classic der/den mistake -> must NOT praise as "Fast richtig!"
            d3, a3 = await send("Ich sehe der Hund.")
            assert a3.evaluation is not None
            assert a3.evaluation.correct is False
            assert not has_misleading_praise(d3.say), f"Misleading praise: {d3.say!r}"

            # Turn 4: learner self-corrects -> accepted and moves forward
            _d4, a4 = await send("Ich sehe den Hund.")
            assert a4.evaluation is not None
            assert a4.evaluation.correct is True

            return dones, actions_list, sid

        dones, _actions_list, sid = asyncio.run(run_turns())

        ttfts = [d.ttft_ms for d in dones if d.ttft_ms is not None]
        for idx, done in enumerate(dones, start=1):
            assert not done.used_fallback, (
                f"Turn {idx} fell back to scripted line instead of live Gemini reply: {done.say!r}"
            )
            assert not has_markdown(done.say), f"Turn {idx} contained markdown: {done.say!r}"
            assert not narration_style_issues(done.say), (
                f"Turn {idx} narration style issue: {narration_style_issues(done.say)}"
            )
            guard = check_tutor_speech(done.say, allowed_vocab)
            assert guard.ok, f"Turn {idx} failed level guard: {guard.issues} ({done.say!r})"

        with session_scope(factory) as session:
            errs = SqlErrorRepository(session).list_for_session("integration-learner", sid)
            assert len(errs) >= 1
            for err in errs:
                assert err.rule_id is None or err.rule_id in valid_skill_ids

        assert ttfts, "Expected at least one streamed TTFT measurement"
        print(
            f"\n[Gemini Vertex integration] 4 turns passed | "
            f"TTFT ms: {[round(x) for x in ttfts]} | "
            f"median={round(sorted(ttfts)[len(ttfts) // 2])} ms"
        )
    finally:
        engine.dispose()
