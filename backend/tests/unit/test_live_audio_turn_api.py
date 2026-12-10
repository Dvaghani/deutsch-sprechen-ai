"""Unit tests for POST /api/live/sessions/{id}/turn-audio (fake STT, fake phoneme scorer)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.audio.wav import encode_wav_bytes
from app.adapters.db.engine import create_session_factory, session_scope
from app.adapters.db.repositories import SqlErrorRepository, SqlLiveSessionRepository
from app.domain.conductor import TUTOR_TURN_PROMPT_ID, TutorTurnReply
from app.domain.mistake_engine import MISTAKE_CHECK_PROMPT_ID, MistakeCheckReply
from app.main import create_app
from app.ports.speech import (
    STT_SAMPLE_RATE,
    AudioClip,
    CandidateScorer,
    CandidateTokenizationError,
    SpeechError,
)
from app.services.live_session import TURN_LOG_STEPS, format_turn_log
from app.settings import Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeCandidateScorer, FakeSpeaker, FakeSpeechToText
from tests.unit.test_live_api import parse_sse, seed_a1_akk_01

RIGHT = "Ich habe einen Hund."
WRONG = "Ich habe ein Hund."
HEARD_TIMING_KEYS = {"stt", "evaluate", "first_delta", "first_sentence", "total"}


def _wav(duration_s: float = 0.5) -> bytes:
    samples = np.zeros(int(STT_SAMPLE_RATE * duration_s), dtype=np.float32)
    return encode_wav_bytes(AudioClip(samples, STT_SAMPLE_RATE))


def _llm() -> FakeLLMClient:
    return FakeLLMClient(
        {
            TUTOR_TURN_PROMPT_ID: TutorTurnReply(say="Thanks, let us go on.", actions=()),
            MISTAKE_CHECK_PROMPT_ID: MistakeCheckReply(is_correct=False, off_topic=True),
        }
    )


def _mistake_checks(llm: FakeLLMClient) -> int:
    return sum(1 for call in llm.calls if call.prompt_id == MISTAKE_CHECK_PROMPT_ID)


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        drill_checker="phoneme",
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


@contextmanager
def _client(
    engine: Engine,
    settings: Settings,
    llm: FakeLLMClient,
    *,
    stt: FakeSpeechToText | None,
    scorer: CandidateScorer | None,
) -> Iterator[TestClient]:
    seed_a1_akk_01(create_session_factory(engine))

    def build_stt(_s: Settings) -> FakeSpeechToText:
        if stt is None:
            raise RuntimeError("no stt")
        return stt

    def build_scorer(_s: Settings) -> CandidateScorer:
        if scorer is None:
            raise RuntimeError("no model")
        return scorer

    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=build_stt,
        llm_factory=lambda _s: llm,
        live_llm_factory=lambda _s: llm,
        drill_scorer_factory=build_scorer,
    )
    with TestClient(app) as client:
        yield client


def _drill_session(client: TestClient, engine: Engine) -> str:
    """Start the lesson and move the saved session to its first drill item (read aloud)."""
    session_id: str = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01"}).json()[
        "session_id"
    ]
    with session_scope(create_session_factory(engine)) as session:
        repo = SqlLiveSessionRepository(session)
        state = repo.get("me", session_id)
        assert state is not None
        drill = state.model_copy(update={"phase": "drill", "item_index": 0})
        repo.save("me", drill, datetime.now(UTC))
    snapshot = client.get(f"/api/live/sessions/{session_id}").json()
    assert snapshot["active_check"]["kind"] == "drill"
    return session_id


def _speak(client: TestClient, session_id: str) -> list[tuple[str, dict[str, Any]]]:
    response = client.post(
        f"/api/live/sessions/{session_id}/turn-audio",
        files={"file": ("a.wav", _wav(), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


def _evaluation(events: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    evaluation: dict[str, Any] = next(p for n, p in events if n == "actions")["evaluation"]
    return evaluation


def test_phoneme_correct_overrides_the_transcript_and_skips_the_mistake_check(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    scorer = FakeCandidateScorer(RIGHT)  # the learner really said it right; STT heard a mistake
    stt = FakeSpeechToText(WRONG)
    with _client(migrated_engine, settings, llm, stt=stt, scorer=scorer) as client:
        sid = _drill_session(client, migrated_engine)
        checks_before = _mistake_checks(llm)
        events = _speak(client, sid)

        names = [name for name, _ in events]
        assert names[0] == "transcript"
        assert names[-1] == "done"
        transcript = events[0][1]
        assert transcript["text"] == WRONG
        assert transcript["stt_ms"] >= 0
        assert transcript["check_ms"] is not None

        evaluation = _evaluation(events)
        assert (evaluation["kind"], evaluation["correct"]) == ("correct", True)
        assert evaluation["checked_by"] == "phoneme"
        assert (evaluation["heard"], evaluation["target"]) == (RIGHT, RIGHT)
        assert _mistake_checks(llm) == checks_before
        assert scorer.ran_on_event_loop == [False]
        assert set(events[-1][1]["timings_ms"]) >= HEARD_TIMING_KEYS | {"check"}
        snapshot = client.get(f"/api/live/sessions/{sid}").json()
        assert snapshot["messages"][-2]["text"] == WRONG  # the transcript is what is shown


def test_phoneme_incorrect_records_the_heard_sentence_even_if_the_transcript_was_corrected(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    scorer = FakeCandidateScorer(WRONG)
    stt = FakeSpeechToText("Ich sehe den Hund")
    with _client(migrated_engine, settings, llm, stt=stt, scorer=scorer) as client:
        sid = _drill_session(client, migrated_engine)
        events = _speak(client, sid)

        evaluation = _evaluation(events)
        assert (evaluation["kind"], evaluation["correct"]) == ("incorrect", False)
        assert evaluation["checked_by"] == "phoneme"
        assert (evaluation["heard"], evaluation["target"]) == (WRONG, RIGHT)
        assert evaluation["error_count"] == 1
        with session_scope(create_session_factory(migrated_engine)) as session:
            errors = SqlErrorRepository(session).list_for_session("me", sid)
        assert [(e.learner_said, e.correct, e.source) for e in errors] == [(WRONG, RIGHT, "speech")]
        assert errors[0].rule_id == "grammar.accusative.articles"


def test_unsure_verdict_asks_did_you_mean_and_leaves_the_item_alone(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    scorer = FakeCandidateScorer(WRONG, margin=0.5)
    stt = FakeSpeechToText(WRONG)
    with _client(migrated_engine, settings, llm, stt=stt, scorer=scorer) as client:
        sid = _drill_session(client, migrated_engine)
        before = client.get(f"/api/live/sessions/{sid}").json()
        events = _speak(client, sid)

        evaluation = _evaluation(events)
        assert (evaluation["kind"], evaluation["correct"]) == ("unsure", None)
        assert evaluation["checked_by"] == "phoneme"
        assert (evaluation["heard"], evaluation["target"]) == (WRONG, RIGHT)
        assert evaluation["error_count"] == 0
        after = client.get(f"/api/live/sessions/{sid}").json()
        assert after["active_check"]["item_id"] == before["active_check"]["item_id"]
        assert after["stats"]["errors"] == before["stats"]["errors"]
        last = [c for c in llm.calls if c.prompt_id == TUTOR_TURN_PROMPT_ID][-1].variables
        assert "Result: unsure" in last["evaluation"]


def test_scorer_failure_falls_back_to_the_transcript(
    migrated_engine: Engine, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    llm = _llm()
    scorer = FakeCandidateScorer(RIGHT, error=CandidateTokenizationError("no tokens"))
    stt = FakeSpeechToText(WRONG)
    with _client(migrated_engine, settings, llm, stt=stt, scorer=scorer) as client:
        sid = _drill_session(client, migrated_engine)
        with caplog.at_level("WARNING"):
            events = _speak(client, sid)

        assert events[0][1]["check_ms"] is None
        evaluation = _evaluation(events)
        assert (evaluation["kind"], evaluation["checked_by"]) == ("incorrect", "code")
        assert "check" not in events[-1][1]["timings_ms"]
        warnings = [r.getMessage() for r in caplog.records if "drill checker failed" in r.message]
        assert len(warnings) == 1
        assert sid in warnings[0]


def test_without_a_loaded_scorer_the_transcript_is_graded(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    stt = FakeSpeechToText(WRONG)
    with _client(migrated_engine, settings, llm, stt=stt, scorer=None) as client:
        sid = _drill_session(client, migrated_engine)
        events = _speak(client, sid)
        assert events[0][1]["check_ms"] is None
        assert _evaluation(events)["checked_by"] == "code"


def test_a_side_remark_is_not_scored_as_an_answer(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    scorer = FakeCandidateScorer(RIGHT)
    stt = FakeSpeechToText("Can you repeat that?")
    with _client(migrated_engine, settings, llm, stt=stt, scorer=scorer) as client:
        sid = _drill_session(client, migrated_engine)
        checks_before = _mistake_checks(llm)
        events = _speak(client, sid)

        evaluation = _evaluation(events)
        assert evaluation["checked_by"] == "llm"
        assert evaluation["kind"] == "off_topic"
        assert _mistake_checks(llm) == checks_before + 1


def test_silence_yields_no_speech_and_saves_nothing(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    with _client(
        migrated_engine,
        settings,
        llm,
        stt=FakeSpeechToText("  "),
        scorer=FakeCandidateScorer(RIGHT),
    ) as client:
        sid = _drill_session(client, migrated_engine)
        before = client.get(f"/api/live/sessions/{sid}").json()
        events = _speak(client, sid)

        assert [name for name, _ in events] == ["transcript", "no_speech"]
        assert events[1][1] == {}
        after = client.get(f"/api/live/sessions/{sid}").json()
        assert after["messages"] == before["messages"]
        assert after["stats"] == before["stats"]


def test_speech_recognition_failure_is_an_error_event(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    stt = FakeSpeechToText(error=SpeechError("boom"))
    with _client(
        migrated_engine, settings, llm, stt=stt, scorer=FakeCandidateScorer(RIGHT)
    ) as client:
        sid = _drill_session(client, migrated_engine)
        events = _speak(client, sid)
        assert [name for name, _ in events] == ["error"]
        assert (
            events[0][1]["detail"] == "Speech recognition failed. Please try again or type instead."
        )


def test_audio_upload_and_session_are_validated_before_the_stream_opens(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    with _client(
        migrated_engine,
        settings,
        llm,
        stt=FakeSpeechToText(RIGHT),
        scorer=FakeCandidateScorer(RIGHT),
    ) as client:
        sid = _drill_session(client, migrated_engine)
        url = f"/api/live/sessions/{sid}/turn-audio"
        bad = client.post(url, files={"file": ("a.wav", b"not a wav at all", "audio/wav")})
        assert bad.status_code == 422
        wrong_type = client.post(url, files={"file": ("a.mp3", _wav(), "audio/mpeg")})
        assert wrong_type.status_code == 422
        missing = client.post(
            "/api/live/sessions/live-nope/turn-audio",
            files={"file": ("a.wav", _wav(), "audio/wav")},
        )
        assert missing.status_code == 404
        assert client.post(f"/api/live/sessions/{sid}/end").status_code == 200
        done = client.post(url, files={"file": ("a.wav", _wav(), "audio/wav")})
        assert done.status_code == 409


def test_audio_turn_is_503_when_speech_recognition_is_unavailable(
    migrated_engine: Engine, settings: Settings
) -> None:
    with _client(migrated_engine, settings, _llm(), stt=None, scorer=None) as client:
        response = client.post(
            "/api/live/sessions/live-any/turn-audio",
            files={"file": ("a.wav", _wav(), "audio/wav")},
        )
        assert response.status_code == 503
        assert "type instead" in response.json()["detail"]


def test_a_failing_scorer_load_leaves_the_app_working(
    migrated_engine: Engine, settings: Settings
) -> None:
    with _client(
        migrated_engine, settings, _llm(), stt=FakeSpeechToText(RIGHT), scorer=None
    ) as client:
        assert client.get("/api/health").status_code == 200


def test_text_turns_report_timings_and_no_transcript_event(
    migrated_engine: Engine, settings: Settings
) -> None:
    llm = _llm()
    with _client(
        migrated_engine,
        settings,
        llm,
        stt=FakeSpeechToText(RIGHT),
        scorer=FakeCandidateScorer(RIGHT),
    ) as client:
        sid = _drill_session(client, migrated_engine)
        response = client.post(f"/api/live/sessions/{sid}/turn", json={"text": WRONG})
        events = parse_sse(response.text)

        names = [name for name, _ in events]
        assert "transcript" not in names
        assert names[-1] == "done"
        timings = events[-1][1]["timings_ms"]
        assert set(timings) == HEARD_TIMING_KEYS - {"stt"}
        assert _evaluation(events)["checked_by"] == "code"


def test_turn_log_line_has_ids_and_numbers_only() -> None:
    line = format_turn_log("live-1", "speech", "phoneme", {"stt": 640.4, "total": 2100.6})
    assert line.startswith("live_turn session=live-1 source=speech checked_by=phoneme ")
    assert "stt_ms=640" in line
    assert "total_ms=2101" in line
    assert "check_ms=-" in line
    assert all(f"{step}_ms=" in line for step in TURN_LOG_STEPS)


def test_drill_checker_off_never_builds_the_scorer(
    migrated_engine: Engine, settings: Settings
) -> None:
    built: list[str] = []

    def build_scorer(_s: Settings) -> CandidateScorer:
        built.append("scorer")
        return FakeCandidateScorer(RIGHT)

    app = create_app(
        settings.model_copy(update={"drill_checker": "off"}),
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(WRONG),
        drill_scorer_factory=build_scorer,
    )
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
    assert built == []
