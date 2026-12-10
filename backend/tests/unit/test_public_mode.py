"""Public mode: per-browser learner ids, locked settings and daily limits."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.audio.wav import encode_wav_bytes
from app.adapters.db.engine import create_session_factory, session_scope
from app.adapters.db.repositories import SqlLearnerRepository
from app.api.audio_settings import PUBLIC_SETTINGS_LOCKED_DETAIL
from app.domain.conductor import TUTOR_TURN_PROMPT_ID, TutorTurnReply
from app.domain.quota import (
    DAILY_AI_QUOTA_MESSAGE,
    DAILY_LIMIT_MESSAGE,
    DAILY_VOICE_BUDGET_MESSAGE,
)
from app.main import create_app
from app.ports.llm import LLMRateLimitError
from app.ports.speech import STT_SAMPLE_RATE, AudioClip
from app.settings import Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText
from tests.unit.test_live_api import parse_sse, seed_a1_akk_01
from tests.unit.test_tutor_api import ErrorLLMClient, seed

LEARNER_A = "web-" + "a" * 32
LEARNER_B = "web-" + "b" * 32
HEADER = "X-Learner-Id"
NO_WAV_BYTES = b"RIFF"


def _wav() -> bytes:
    return encode_wav_bytes(AudioClip(np.zeros(STT_SAMPLE_RATE // 2, dtype=np.float32), 16_000))


def _settings(db_url: str, tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
        **overrides,
    )


def _client(
    engine: Engine,
    settings: Settings,
    llm: Any = None,
    *,
    seed_live: bool = False,
    seed_tutor: bool = False,
) -> Iterator[TestClient]:
    factory = create_session_factory(engine)
    if seed_live:
        seed_a1_akk_01(factory)
    if seed_tutor:
        seed(factory)
    llm = llm if llm is not None else FakeLLMClient({})
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: llm,
        live_llm_factory=lambda _s: llm,
    )
    with TestClient(app) as client:
        yield client


class RateLimitedLLM(ErrorLLMClient):
    def __init__(self, retry_after_s: float | None) -> None:
        super().__init__(LLMRateLimitError("Groq rate limit reached", retry_after_s))


# --- learner identity ------------------------------------------------------------------------


@pytest.fixture
def public_client(migrated_engine: Engine, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    yield from _client(migrated_engine, _settings(db_url, tmp_path, public_mode=True))


@pytest.fixture
def local_client(migrated_engine: Engine, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    yield from _client(migrated_engine, _settings(db_url, tmp_path))


def test_public_mode_requires_the_learner_header(public_client: TestClient) -> None:
    response = public_client.get("/api/levels/A1/progress")
    assert response.status_code == 400
    assert HEADER in response.json()["detail"]


@pytest.mark.parametrize(
    "value",
    [
        "me",
        "web-" + "A" * 32,
        "web-" + "a" * 31,
        "web-" + "a" * 33,
        "web-" + "g" * 32,
        "x" + "a" * 32,
    ],
)
def test_public_mode_rejects_malformed_learner_ids(public_client: TestClient, value: str) -> None:
    response = public_client.get("/api/levels/A1/progress", headers={HEADER: value})
    assert response.status_code == 400


def test_public_mode_accepts_a_browser_id_and_creates_the_learner(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    gen = _client(migrated_engine, _settings(db_url, tmp_path, public_mode=True), seed_live=True)
    client = next(gen)
    started = client.post(
        "/api/live/sessions", json={"lesson_id": "A1-akk-01"}, headers={HEADER: LEARNER_A}
    )
    assert started.status_code == 201
    session_id = started.json()["session_id"]
    with session_scope(create_session_factory(migrated_engine)) as session:
        assert SqlLearnerRepository(session).get(LEARNER_A).learner_id == LEARNER_A
    # Another browser cannot see that session.
    other = client.get(f"/api/live/sessions/{session_id}", headers={HEADER: LEARNER_B})
    assert other.status_code == 404
    mine = client.get(f"/api/live/sessions/{session_id}", headers={HEADER: LEARNER_A})
    assert mine.status_code == 200


def test_local_mode_ignores_the_learner_header(local_client: TestClient) -> None:
    assert local_client.get("/api/levels/A1/progress").status_code == 200
    ignored = local_client.get("/api/levels/A1/progress", headers={HEADER: "garbage"})
    assert ignored.status_code == 200


# --- locked settings -------------------------------------------------------------------------


def test_public_mode_locks_audio_settings(public_client: TestClient) -> None:
    got = public_client.get("/api/audio-settings")
    assert got.status_code == 200
    assert got.json()["public_mode"] is True
    put = public_client.put("/api/audio-settings", json={"stt": "google"})
    assert put.status_code == 403
    assert put.json()["detail"] == PUBLIC_SETTINGS_LOCKED_DETAIL


def test_local_mode_reports_public_mode_off(local_client: TestClient) -> None:
    assert local_client.get("/api/audio-settings").json()["public_mode"] is False


# --- daily limits ----------------------------------------------------------------------------


def test_live_sessions_are_limited_per_learner(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True, daily_live_sessions_per_learner=1)
    client = next(_client(migrated_engine, settings, seed_live=True))
    body = {"lesson_id": "A1-akk-01"}
    assert (
        client.post("/api/live/sessions", json=body, headers={HEADER: LEARNER_A}).status_code == 201
    )
    over = client.post("/api/live/sessions", json=body, headers={HEADER: LEARNER_A})
    assert over.status_code == 429
    assert over.json() == {"detail": DAILY_LIMIT_MESSAGE}
    assert (
        client.post("/api/live/sessions", json=body, headers={HEADER: LEARNER_B}).status_code == 201
    )


def test_live_turns_are_limited_per_learner(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True, daily_live_turns_per_learner=1)
    llm = FakeLLMClient({TUTOR_TURN_PROMPT_ID: TutorTurnReply(say="Hallo! Welcome.", actions=())})
    client = next(_client(migrated_engine, settings, llm, seed_live=True))
    headers = {HEADER: LEARNER_A}
    session_id = client.post(
        "/api/live/sessions", json={"lesson_id": "A1-akk-01"}, headers=headers
    ).json()["session_id"]
    turn = f"/api/live/sessions/{session_id}/turn"
    assert client.post(turn, json={"opening": True}, headers=headers).status_code == 200
    over = client.post(turn, json={"text": "Hallo"}, headers=headers)
    assert over.status_code == 429
    assert over.json()["detail"] == DAILY_LIMIT_MESSAGE
    audio = client.post(
        f"/api/live/sessions/{session_id}/turn-audio",
        files={"file": ("t.wav", _wav(), "audio/wav")},
        headers=headers,
    )
    assert audio.status_code == 429


def test_tutor_asks_are_limited_per_learner(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    from app.domain.tutor import TUTOR_ASK_PROMPT_ID, TutorReply

    settings = _settings(db_url, tmp_path, public_mode=True, daily_tutor_asks_per_learner=1)
    llm = FakeLLMClient({TUTOR_ASK_PROMPT_ID: TutorReply(reply="Because.")})
    client = next(_client(migrated_engine, settings, llm, seed_tutor=True))
    body = {"lesson_id": "L-a", "question": "Why?"}
    assert client.post("/api/tutor/ask", json=body, headers={HEADER: LEARNER_A}).status_code == 200
    over = client.post("/api/tutor/ask", json=body, headers={HEADER: LEARNER_A})
    assert over.status_code == 429
    assert over.json()["detail"] == DAILY_LIMIT_MESSAGE
    assert client.post("/api/tutor/ask", json=body, headers={HEADER: LEARNER_B}).status_code == 200


def test_stt_requests_are_limited_per_learner(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True, daily_stt_per_learner=1)
    client = next(_client(migrated_engine, settings))
    files = {"file": ("t.wav", _wav(), "audio/wav")}
    assert client.post("/api/stt", files=files, headers={HEADER: LEARNER_A}).status_code == 200
    over = client.post("/api/stt", files=files, headers={HEADER: LEARNER_A})
    assert over.status_code == 429
    assert over.json()["detail"] == DAILY_LIMIT_MESSAGE


def test_limits_are_not_enforced_outside_public_mode(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, daily_stt_per_learner=1)
    client = next(_client(migrated_engine, settings))
    files = {"file": ("t.wav", _wav(), "audio/wav")}
    for _ in range(3):
        assert client.post("/api/stt", files=files).status_code == 200


def test_tts_global_budget_blocks_new_synthesis_but_not_cached_audio(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True, daily_tts_chars_global=5)
    client = next(_client(migrated_engine, settings))
    first = client.get("/api/say", params={"lang": "de", "text": "Hallo Welt"})
    assert first.status_code == 200
    repeat = client.get("/api/say", params={"lang": "de", "text": "Hallo Welt"})
    assert repeat.status_code == 200
    fresh = client.get("/api/say", params={"lang": "de", "text": "Guten Tag"})
    assert fresh.status_code == 503
    assert fresh.json()["detail"] == DAILY_VOICE_BUDGET_MESSAGE
    speech = client.post("/api/speech", json={"markup": "{de:Guten Abend}"})
    assert speech.status_code == 503


# --- LLM daily quota -------------------------------------------------------------------------


def _open_session(client: TestClient) -> str:
    started = client.post(
        "/api/live/sessions", json={"lesson_id": "A1-akk-01"}, headers={HEADER: LEARNER_A}
    )
    return str(started.json()["session_id"])


@pytest.mark.parametrize("retry_after_s", [None, 120.0])
def test_long_rate_limit_ends_the_live_turn_with_the_quota_message(
    migrated_engine: Engine, db_url: str, tmp_path: Path, retry_after_s: float | None
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True)
    client = next(_client(migrated_engine, settings, RateLimitedLLM(retry_after_s), seed_live=True))
    session_id = _open_session(client)
    response = client.post(
        f"/api/live/sessions/{session_id}/turn",
        json={"opening": True},
        headers={HEADER: LEARNER_A},
    )
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["detail"] == DAILY_AI_QUOTA_MESSAGE


def test_short_rate_limit_still_falls_back_to_a_scripted_line(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True)
    client = next(_client(migrated_engine, settings, RateLimitedLLM(5.0), seed_live=True))
    session_id = _open_session(client)
    response = client.post(
        f"/api/live/sessions/{session_id}/turn",
        json={"opening": True},
        headers={HEADER: LEARNER_A},
    )
    events = parse_sse(response.text)
    assert events[-1][0] == "done"
    assert events[-1][1]["used_fallback"] is True


@pytest.mark.parametrize(
    ("retry_after_s", "status", "detail"),
    [
        (None, 429, DAILY_AI_QUOTA_MESSAGE),
        (3600.0, 429, DAILY_AI_QUOTA_MESSAGE),
        (5.0, 503, "The tutor could not answer right now. Please try again."),
    ],
)
def test_tutor_ask_maps_rate_limits(
    migrated_engine: Engine,
    db_url: str,
    tmp_path: Path,
    retry_after_s: float | None,
    status: int,
    detail: str,
) -> None:
    settings = _settings(db_url, tmp_path, public_mode=True)
    client = next(
        _client(migrated_engine, settings, RateLimitedLLM(retry_after_s), seed_tutor=True)
    )
    response = client.post(
        "/api/tutor/ask",
        json={"lesson_id": "L-a", "question": "Why?"},
        headers={HEADER: LEARNER_A},
    )
    assert response.status_code == status
    assert response.json()["detail"] == detail
