"""A sentence the learner has already heard is never taken back by a later guard failure."""

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.db.engine import create_session_factory
from app.domain.conductor import TUTOR_REWRITE_PROMPT_ID, TUTOR_TURN_PROMPT_ID, TutorTurnReply
from app.domain.level_guard import SpeechGuardResult, check_tutor_speech
from app.main import create_app
from app.ports.llm import LLMCallError, LLMStreamEvent, ResponseT
from app.services.live_session import TutorRewriteReply
from app.settings import Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText
from tests.unit.test_live_api import parse_sse, seed_a1_akk_01

GOOD_FIRST = "Welcome to our lesson!"
BAD_SECOND = "{de:Ich übernehme Verantwortung.}"
GOOD_REWRITE = "Listen closely. {de:Ich sehe den Hund.}"


@dataclass
class DyingMidStreamLLM(FakeLLMClient):
    """Streams one finished sentence and the start of another, then the backend fails."""

    async def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        yield LLMStreamEvent(text_delta=f"{GOOD_FIRST} Now we")
        raise LLMCallError("connection lost")


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


def _opening_events(
    engine: Engine, settings: Settings, llm: FakeLLMClient
) -> list[tuple[str, dict[str, Any]]]:
    seed_a1_akk_01(create_session_factory(engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: llm,
        live_llm_factory=lambda _s: llm,
    )
    with TestClient(app) as client:
        sid = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"}).json()[
            "session_id"
        ]
        response = client.post(f"/api/live/sessions/{sid}/turn", json={"text": "", "opening": True})
        return parse_sse(response.text)


def _sentences(events: list[tuple[str, dict[str, Any]]]) -> list[tuple[int, str]]:
    return [(p["index"], p["markup"]) for n, p in events if n == "sentence"]


def _names(events: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [n for n, _ in events]


def test_later_bad_sentence_keeps_the_spoken_one_and_continues_after_it(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: TutorTurnReply(say=f"{GOOD_FIRST} {BAD_SECOND}", actions=()),
            TUTOR_REWRITE_PROMPT_ID: TutorRewriteReply(say=GOOD_REWRITE),
        }
    )

    events = _opening_events(migrated_engine, settings, llm)

    assert "replace" not in _names(events)
    sentences = _sentences(events)
    assert sentences[0] == (0, GOOD_FIRST)
    assert [idx for idx, _ in sentences] == list(range(len(sentences)))
    assert sum(1 for _, text in sentences if text == GOOD_FIRST) == 1
    done = events[-1][1]
    assert done["say"].startswith(GOOD_FIRST)
    assert "Verantwortung" not in done["say"]
    assert done["say"] == " ".join(text for _, text in sentences)
    assert done["guard_rewrote"] is True
    # The rewrite saw only the unspoken remainder, not the sentence already heard.
    rewrite_call = next(c for c in llm.calls if c.prompt_id == TUTOR_REWRITE_PROMPT_ID)
    assert GOOD_FIRST not in rewrite_call.variables["original_say"]


def test_failed_rewrite_of_the_remainder_uses_a_scripted_continuation(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: TutorTurnReply(say=f"{GOOD_FIRST} {BAD_SECOND}", actions=()),
            TUTOR_REWRITE_PROMPT_ID: TutorRewriteReply(say=BAD_SECOND),
        }
    )

    events = _opening_events(migrated_engine, settings, llm)

    assert "replace" not in _names(events)
    done = events[-1][1]
    assert done["say"].startswith(GOOD_FIRST)
    assert "Verantwortung" not in done["say"]
    assert done["used_fallback"] is True
    assert len(_sentences(events)) > 1


def test_bad_first_sentence_is_still_rewritten_and_replaces_the_streamed_text(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: TutorTurnReply(say=f"{BAD_SECOND} {GOOD_FIRST}", actions=()),
            TUTOR_REWRITE_PROMPT_ID: TutorRewriteReply(say=GOOD_REWRITE),
        }
    )

    events = _opening_events(migrated_engine, settings, llm)

    assert "replace" in _names(events)
    assert _sentences(events)[0] == (0, "Listen closely.")
    done = events[-1][1]
    assert done["say"] == GOOD_REWRITE
    assert done["guard_rewrote"] is True


def test_llm_error_after_a_spoken_sentence_keeps_it_and_adds_a_scripted_continuation(
    migrated_engine: Engine, settings: Settings
) -> None:
    events = _opening_events(migrated_engine, settings, DyingMidStreamLLM({}))

    assert "replace" not in _names(events)
    sentences = _sentences(events)
    assert sentences[0] == (0, GOOD_FIRST)
    assert [idx for idx, _ in sentences] == list(range(len(sentences)))
    assert len(sentences) > 1
    done = events[-1][1]
    assert done["say"].startswith(GOOD_FIRST)
    assert done["used_fallback"] is True


def test_cross_sentence_failure_after_everything_was_spoken_keeps_the_reply(
    migrated_engine: Engine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    real_check = check_tutor_speech

    def check(text: str, *args: Any, **kwargs: Any) -> SpeechGuardResult:
        result = real_check(text, *args, **kwargs)
        # Fail only the whole-reply check, never a single sentence.
        if text.startswith(GOOD_FIRST) and "hello" in text:
            return SpeechGuardResult(ok=False, issues=("cross-sentence",), disallowed_words=())
        return result

    monkeypatch.setattr("app.services.live_session.check_tutor_speech", check)
    reply = f"{GOOD_FIRST} Please say hello! "
    llm = FakeLLMClient({TUTOR_TURN_PROMPT_ID: TutorTurnReply(say=reply, actions=())})

    with caplog.at_level("INFO", logger="app.services.live_session"):
        events = _opening_events(migrated_engine, settings, llm)

    done = events[-1][1]
    assert done["say"] == f"{GOOD_FIRST} Please say hello!"
    assert done["used_fallback"] is False
    assert done["guard_rewrote"] is False
    assert [idx for idx, _ in _sentences(events)] == [0, 1]
    assert "replace" not in _names(events)
    assert "reply already spoken" in caplog.text
