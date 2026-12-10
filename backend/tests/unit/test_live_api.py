"""Unit tests for the live conversational tutor SSE API and memory persistence."""

import json
from collections.abc import Iterator, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.content.files import read_content_dir
from app.adapters.db.engine import SessionFactory, create_session_factory, session_scope
from app.adapters.db.repositories import (
    SqlContentRepository,
    SqlErrorRepository,
    SqlPatternRepository,
    SqlSessionSummaryRepository,
    SqlSkillStateRepository,
)
from app.domain.conductor import (
    SESSION_SUMMARY_PROMPT_ID,
    TUTOR_REWRITE_PROMPT_ID,
    TUTOR_TURN_PROMPT_ID,
    AskCheckAction,
    ShowBlockAction,
    TutorTurnReply,
)
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.mistake_engine import (
    MISTAKE_CHECK_PROMPT_ID,
    DetectedError,
    MistakeCheckReply,
)
from app.main import create_app
from app.services.live_session import (
    SessionSummaryDraft,
    TutorRewriteReply,
)
from app.settings import REPO_ROOT, Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


@lru_cache(maxsize=1)
def _load_a1_akk_01_content() -> tuple[tuple[SkillItemSpec, ...], tuple[LessonBundle, ...]]:
    report = read_content_dir(REPO_ROOT / "content")
    a1_bundles = tuple(b.item for b in report.bundles if b.item.lesson.lesson_id == "A1-akk-01")
    skills = tuple(s.item for s in report.skills)
    return skills, a1_bundles


def seed_a1_akk_01(factory: SessionFactory) -> None:
    """Seed the real A1-akk-01 lesson and its prerequisite skills from content/."""
    skills, a1_bundles = _load_a1_akk_01_content()
    assert len(a1_bundles) == 1
    with session_scope(factory) as session:
        SqlContentRepository(session).replace_all(skills, a1_bundles)


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    current_event = "message"
    data_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if data_lines:
                events.append((current_event, json.loads("\n".join(data_lines))))
                current_event = "message"
                data_lines = []
            continue
        if line.startswith("event:"):
            current_event = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            data_lines.append(line.removeprefix("data:").strip())
    if data_lines:
        events.append((current_event, json.loads("\n".join(data_lines))))
    return events


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


def _make_client(
    engine: Engine, settings: Settings, fake_llm: FakeLLMClient
) -> Iterator[TestClient]:
    seed_a1_akk_01(create_session_factory(engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
        live_llm_factory=lambda _s: fake_llm,
    )
    with TestClient(app) as client:
        yield client


def test_live_session_start_stream_opening_and_board_block(
    migrated_engine: Engine, settings: Settings
) -> None:
    fake_llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: TutorTurnReply(
                say=(
                    "Welcome to our accusative lesson! Listen to this example: "
                    "{de:Ich sehe den Hund.}"
                ),
                actions=(ShowBlockAction(slide_index=0, block_index=0),),
            )
        }
    )
    with next(_make_client_ctx(migrated_engine, settings, fake_llm)) as client:
        start = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"})
        assert start.status_code == 201
        data = start.json()
        session_id = data["session_id"]
        assert data["lesson_id"] == "A1-akk-01"
        assert data["phase"] == "warmup"
        assert len(data["phases"]) == 6

        turn = client.post(
            f"/api/live/sessions/{session_id}/turn",
            json={"text": "", "opening": True},
        )
        assert turn.status_code == 200
        assert turn.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(turn.text)
        event_names = [name for name, _ in events]
        assert "delta" in event_names
        assert "sentence" in event_names
        assert "actions" in event_names
        assert event_names[-1] == "done"

        actions_payload = next(p for n, p in events if n == "actions")
        assert len(actions_payload["board"]) == 1
        assert actions_payload["board"][0]["block"]["type"] == "word_order"

        # GET /api/live/sessions/{id} reflects persisted board and tutor message.
        fetched = client.get(f"/api/live/sessions/{session_id}")
        assert fetched.status_code == 200
        snap = fetched.json()
        assert len(snap["messages"]) == 1
        assert snap["messages"][0]["role"] == "tutor"
        assert len(snap["board"]) == 1


def _make_client_ctx(
    engine: Engine, settings: Settings, fake_llm: FakeLLMClient
) -> Iterator[TestClient]:
    seed_a1_akk_01(create_session_factory(engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
        live_llm_factory=lambda _s: fake_llm,
    )
    yield TestClient(app)


def test_mistake_stored_and_reappears_in_next_session_warmup(
    migrated_engine: Engine, settings: Settings
) -> None:
    factory = create_session_factory(migrated_engine)

    def reply_for(variables: Mapping[str, str]) -> TutorTurnReply:
        if "incorrect" in variables["evaluation"]:
            return TutorTurnReply(
                say="Not quite yet. Check the masculine article for Hund and try again!",
                actions=(AskCheckAction(item_id="ex-1"),),
            )
        return TutorTurnReply(
            say="Good! Let us keep going. {de:Ich sehe den Hund.}",
            actions=(),
        )

    fake_llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: reply_for,
            MISTAKE_CHECK_PROMPT_ID: MistakeCheckReply(
                is_correct=False,
                errors=(
                    DetectedError(
                        learner_said="Ich sehe der Hund.",
                        correct="Ich sehe den Hund.",
                        category="grammar",
                        subtype="accusative.articles",
                        span_wrong="der",
                        span_right="den",
                        rule_id="grammar.accusative.articles",
                        severity="meaning_ok",
                    ),
                ),
            ),
            SESSION_SUMMARY_PROMPT_ID: SessionSummaryDraft(
                wins=("Practised accusative articles",),
                mood="steady",
                next_time="Warm up on der vs den for masculine objects.",
            ),
        }
    )

    seed_a1_akk_01(factory)
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
        live_llm_factory=lambda _s: fake_llm,
    )

    with TestClient(app) as client:
        # Session 1: advance from warmup -> present -> guided_practice -> make a mistake!
        s1 = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"}).json()
        sid1 = s1["session_id"]

        # Warmup (1 turn advances to present)
        r = client.post(f"/api/live/sessions/{sid1}/turn", json={"text": "Ready!"})
        assert parse_sse(r.text)[-1][1]["phase"] == "present"

        # Present (8 slides -> 8 turns advances to guided_practice)
        for _ in range(8):
            r = client.post(f"/api/live/sessions/{sid1}/turn", json={"text": "Got it."})
        assert parse_sse(r.text)[-1][1]["phase"] == "guided_practice"

        # In guided_practice item 0 ("Ich sehe den Hund."), learner makes the classic der/den error.
        wrong_resp = client.post(
            f"/api/live/sessions/{sid1}/turn",
            json={"text": "Ich sehe der Hund.", "source": "speech"},
        )
        events = parse_sse(wrong_resp.text)
        actions_ev = next(p for n, p in events if n == "actions")
        assert actions_ev["evaluation"]["kind"] == "incorrect"
        assert actions_ev["evaluation"]["error_count"] == 1
        # Must NOT have called mistake_check LLM because "Ich sehe der Hund." or common_errors
        # caught it in code OR LLM checked it cleanly — let's verify error + pattern persisted!

        # End session 1 -> writes SessionSummary.
        ended = client.post(f"/api/live/sessions/{sid1}/end")
        assert ended.status_code == 200
        assert ended.json()["completed"] is True
        assert ended.json()["summary"]["session_id"] == sid1

        # Sending another turn to a completed session returns 409.
        again = client.post(f"/api/live/sessions/{sid1}/turn", json={"text": "Hi"})
        assert again.status_code == 409

        # Verify DB state: error record, active pattern, skill state, and summary all persisted.
        with session_scope(factory) as session:
            errs = SqlErrorRepository(session).list_for_session("me", sid1)
            pats = SqlPatternRepository(session).list_all("me")
            skills = SqlSkillStateRepository(session).list_all("me")
            sums = SqlSessionSummaryRepository(session).list_recent("me", limit=5)
            assert len(errs) == 1
            assert errs[0].rule_id == "grammar.accusative.articles"
            assert len(pats) == 1
            assert pats[0].count == 1
            assert pats[0].status == "active"
            assert len(skills) == 1
            assert len(sums) == 1

        # Session 2: warm-up MUST bring back the stored pattern and resume note!
        s2 = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"}).json()
        assert len(s2["active_patterns"]) == 1
        assert s2["active_patterns"][0]["rule_id"] == "grammar.accusative.articles"
        assert s2["resume_note"] is not None
        assert "A1-akk-01" in s2["resume_note"]


def test_level_guard_rewrites_once_then_falls_back_cleanly(
    migrated_engine: Engine, settings: Settings
) -> None:
    # 1. First turn: LLM emits markdown + untaught C1 word; rewrite fixes it!
    # 2. Second turn: both LLM and rewrite violate level guard -> scripted fallback!
    fake_llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: [
                TutorTurnReply(
                    say="**Fast richtig!** {de:Ich übernehme Verantwortung.}",
                    actions=(),
                ),
                TutorTurnReply(
                    say="Try **this**: {de:Die Entscheidung ist schwierig.}",
                    actions=(),
                ),
            ],
            TUTOR_REWRITE_PROMPT_ID: [
                TutorRewriteReply(say="Listen closely. {de:Ich sehe den Hund.}"),
                TutorRewriteReply(say="Still **bad** {de:Verantwortung}."),
            ],
        }
    )
    seed_a1_akk_01(create_session_factory(migrated_engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
        live_llm_factory=lambda _s: fake_llm,
    )

    with TestClient(app) as client:
        sid = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"}).json()[
            "session_id"
        ]

        # Turn 1: rewrite succeeds, emits replace + clean sentence.
        ev1 = parse_sse(
            client.post(f"/api/live/sessions/{sid}/turn", json={"text": "", "opening": True}).text
        )
        done1 = ev1[-1][1]
        assert done1["guard_rewrote"] is True
        assert done1["used_fallback"] is False
        assert done1["say"] == "Listen closely. {de:Ich sehe den Hund.}"
        assert "**" not in done1["say"]

        # Turn 2: rewrite fails too -> scripted fallback used.
        ev2 = parse_sse(client.post(f"/api/live/sessions/{sid}/turn", json={"text": "Ready!"}).text)
        done2 = ev2[-1][1]
        assert done2["used_fallback"] is True
        assert "**" not in done2["say"]
        assert "Verantwortung" not in done2["say"]


def test_live_api_404_for_unknown_lesson_or_session(
    migrated_engine: Engine, settings: Settings
) -> None:
    seed_a1_akk_01(create_session_factory(migrated_engine))
    fake_llm = FakeLLMClient({})
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
        live_llm_factory=lambda _s: fake_llm,
    )
    with TestClient(app) as client:
        assert client.post("/api/live/sessions", json={"lesson_id": "nope"}).status_code == 404
        assert client.get("/api/live/sessions/live-missing").status_code == 404
        assert (
            client.post("/api/live/sessions/live-missing/turn", json={"text": "hi"}).status_code
            == 404
        )
        assert client.post("/api/live/sessions/live-missing/end").status_code == 404
