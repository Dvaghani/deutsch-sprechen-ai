"""Per-session tutor model choice through the live API and the settings endpoint."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.db.engine import create_session_factory
from app.domain.conductor import TUTOR_TURN_PROMPT_ID, TutorTurnReply
from app.main import create_app
from app.ports.llm import LlmChoices
from app.settings import Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText
from tests.unit.test_live_api import parse_sse, seed_a1_akk_01

REPLY = TutorTurnReply(say="Welcome to our accusative lesson!", actions=())


class ClosableFake(FakeLLMClient):
    closed: bool = False

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        audio_cache_dir=tmp_path / "audio",
        audio_settings_path=tmp_path / "audio-settings.json",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


@pytest.fixture
def fakes() -> dict[str, ClosableFake]:
    return {
        "fast": ClosableFake({TUTOR_TURN_PROMPT_ID: REPLY}),
        "big": ClosableFake({TUTOR_TURN_PROMPT_ID: REPLY}),
    }


@pytest.fixture
def client(
    migrated_engine: Engine, settings: Settings, fakes: dict[str, ClosableFake]
) -> Iterator[TestClient]:
    seed_a1_akk_01(create_session_factory(migrated_engine))
    choices = LlmChoices(fakes, {"fast": "Fast model"}, "fast")
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: FakeLLMClient({}),
        live_llm_choices_factory=lambda _s: choices,
    )
    with TestClient(app) as test_client:
        yield test_client


def _opening_turn(client: TestClient, body: dict[str, str]) -> None:
    start = client.post("/api/live/sessions", json={"lesson_id": "A1-akk-01", **body})
    assert start.status_code == 201
    turn = client.post(
        f"/api/live/sessions/{start.json()['session_id']}/turn",
        json={"text": "", "opening": True},
    )
    assert "done" in [name for name, _ in parse_sse(turn.text)]


def _turn_calls(fake: FakeLLMClient) -> int:
    return sum(1 for call in fake.calls if call.prompt_id == TUTOR_TURN_PROMPT_ID)


def test_settings_lists_the_models_and_the_default(client: TestClient) -> None:
    llm = client.get("/api/audio-settings").json()["llm"]
    assert llm == {
        "default": "fast",
        "options": [
            {"value": "fast", "label": "Fast model"},
            {"value": "big", "label": "big"},
        ],
    }


def test_default_model_is_used_when_none_is_given(
    client: TestClient, fakes: dict[str, ClosableFake]
) -> None:
    _opening_turn(client, {})
    assert _turn_calls(fakes["fast"]) == 1
    assert _turn_calls(fakes["big"]) == 0


def test_chosen_model_serves_the_whole_session(
    client: TestClient, fakes: dict[str, ClosableFake]
) -> None:
    _opening_turn(client, {"llm_model": "big"})
    assert _turn_calls(fakes["big"]) == 1
    assert _turn_calls(fakes["fast"]) == 0


def test_unknown_model_is_a_422_with_the_allowed_ids(client: TestClient) -> None:
    response = client.post(
        "/api/live/sessions", json={"lesson_id": "A1-akk-01", "llm_model": "nope"}
    )
    assert response.status_code == 422
    assert "nope" in response.json()["detail"] and "fast, big" in response.json()["detail"]


def test_every_model_client_is_closed_on_shutdown(
    migrated_engine: Engine, settings: Settings, fakes: dict[str, ClosableFake]
) -> None:
    choices = LlmChoices(fakes, {}, "fast")
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: FakeLLMClient({}),
        live_llm_choices_factory=lambda _s: choices,
    )
    with TestClient(app):
        pass
    assert all(fake.closed for fake in fakes.values())
