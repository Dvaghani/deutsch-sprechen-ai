from collections.abc import AsyncIterator, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.db.engine import SessionFactory, create_session_factory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.domain.tutor import TUTOR_ASK_PROMPT_ID, TutorReply
from app.main import create_app
from app.ports.llm import LLMCallError, LLMStreamEvent, LLMTimeoutError, ResponseT
from app.settings import Settings
from tests.content_builders import bundle, skill
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def seed(factory: SessionFactory) -> None:
    skills = [skill("grammar.a", order=10), skill("grammar.b", order=20)]
    bundles = [
        bundle("L-a", skill_ids=("grammar.a",), exercise_count=2, key_points=["der -> den"]),
        bundle("L-b", skill_ids=("grammar.b",), exercise_count=1),
    ]
    with session_scope(factory) as session:
        SqlContentRepository(session).replace_all(skills, bundles)


class ErrorLLMClient:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        raise self._error

    def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        raise self._error


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    return FakeLLMClient(
        {
            TUTOR_ASK_PROMPT_ID: TutorReply(
                reply="Great question! Listen to this example: {de:Ich sehe den Hund.}"
            )
        }
    )


@pytest.fixture
def fake_speaker() -> FakeSpeaker:
    return FakeSpeaker()


@pytest.fixture
def client(
    migrated_engine: Engine,
    settings: Settings,
    fake_llm: FakeLLMClient,
    fake_speaker: FakeSpeaker,
) -> Iterator[TestClient]:
    seed(create_session_factory(migrated_engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: fake_speaker,
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: fake_llm,
    )
    with TestClient(app) as test_client:
        yield test_client


def test_tutor_ask_with_slide_context_calls_llm_once_and_returns_reply(
    client: TestClient, fake_llm: FakeLLMClient
) -> None:
    response = client.post(
        "/api/tutor/ask",
        json={
            "lesson_id": "L-a",
            "slide_index": 0,
            "exercise_id": None,
            "question": "Why does der become den here?",
            "history": [{"role": "learner", "text": "Hi!"}, {"role": "tutor", "text": "Hello!"}],
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "reply": "Great question! Listen to this example: {de:Ich sehe den Hund.}"
    }
    assert len(fake_llm.calls) == 1
    call = fake_llm.calls[0]
    assert call.prompt_id == TUTOR_ASK_PROMPT_ID
    assert "Slide 1 of 6" in call.variables["context"]
    assert "der -> den" in call.variables["context"]
    assert "Learner: Hi!" in call.variables["history"]
    assert call.variables["question"] == "Why does der become den here?"


def test_tutor_ask_with_exercise_context(client: TestClient, fake_llm: FakeLLMClient) -> None:
    response = client.post(
        "/api/tutor/ask",
        json={
            "lesson_id": "L-a",
            "slide_index": None,
            "exercise_id": "L-a-ex-0",
            "question": "Can you give me a hint?",
            "history": [],
        },
    )
    assert response.status_code == 200
    assert "Active exercise" in fake_llm.calls[0].variables["context"]
    assert "Ich habe einen Hund 0." in fake_llm.calls[0].variables["context"]


def test_tutor_ask_validation_and_not_found(client: TestClient) -> None:
    # Unknown lesson -> 404
    assert (
        client.post(
            "/api/tutor/ask",
            json={"lesson_id": "nope", "question": "Hi?"},
        ).status_code
        == 404
    )
    # Out of range slide -> 404
    assert (
        client.post(
            "/api/tutor/ask",
            json={"lesson_id": "L-a", "slide_index": 99, "question": "Hi?"},
        ).status_code
        == 404
    )
    # Exercise from another lesson -> 404
    assert (
        client.post(
            "/api/tutor/ask",
            json={"lesson_id": "L-a", "exercise_id": "L-b-ex-0", "question": "Hi?"},
        ).status_code
        == 404
    )
    # Both slide_index and exercise_id -> 422
    assert (
        client.post(
            "/api/tutor/ask",
            json={
                "lesson_id": "L-a",
                "slide_index": 0,
                "exercise_id": "L-a-ex-0",
                "question": "Hi?",
            },
        ).status_code
        == 422
    )
    # Question over 500 chars -> 422
    assert (
        client.post(
            "/api/tutor/ask",
            json={"lesson_id": "L-a", "question": "x" * 501},
        ).status_code
        == 422
    )
    # More than 6 history turns -> 422
    too_many: list[dict[str, Any]] = [{"role": "learner", "text": f"q{i}"} for i in range(7)]
    assert (
        client.post(
            "/api/tutor/ask",
            json={"lesson_id": "L-a", "question": "Hi?", "history": too_many},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "error",
    [LLMTimeoutError("timed out"), LLMCallError("cli failed")],
)
def test_tutor_ask_returns_503_on_llm_error_or_timeout(
    migrated_engine: Engine, settings: Settings, error: Exception
) -> None:
    seed(create_session_factory(migrated_engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: ErrorLLMClient(error),
    )
    with TestClient(app) as test_client:
        response = test_client.post(
            "/api/tutor/ask",
            json={"lesson_id": "L-a", "slide_index": 0, "question": "Help?"},
        )
        assert response.status_code == 503
        assert "detail" in response.json()


def test_llm_is_built_once_at_startup(migrated_engine: Engine, settings: Settings) -> None:
    seed(create_session_factory(migrated_engine))
    built: list[int] = []

    def factory(_settings: Settings) -> FakeLLMClient:
        built.append(1)
        return FakeLLMClient({TUTOR_ASK_PROMPT_ID: TutorReply(reply="Sure!")})

    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=factory,
    )
    with TestClient(app) as test_client:
        for _ in range(2):
            assert (
                test_client.post(
                    "/api/tutor/ask",
                    json={"lesson_id": "L-a", "slide_index": 0, "question": "Hi?"},
                ).status_code
                == 200
            )
    assert built == [1]


def test_speech_endpoint_synthesises_and_caches_wav(
    client: TestClient, fake_speaker: FakeSpeaker
) -> None:
    markup = "Listen carefully. {de:Ich sehe den Hund.}"
    first = client.post("/api/speech", json={"markup": markup})
    assert first.status_code == 200
    assert first.headers["content-type"] == "audio/wav"
    assert first.content[:4] == b"RIFF"
    assert fake_speaker.calls == [(("en", "Listen carefully."),), (("de", "Ich sehe den Hund."),)]

    second = client.post("/api/speech", json={"markup": markup})
    assert second.status_code == 200
    assert second.content == first.content
    assert len(fake_speaker.calls) == 2  # served from cache

    # Replay button for the German sentence hits the segment cache without any new synthesis.
    say = client.get("/api/say", params={"lang": "de", "text": "Ich sehe den Hund."})
    assert say.status_code == 200
    assert len(fake_speaker.calls) == 2


def test_speech_endpoint_validation_and_503(
    migrated_engine: Engine, settings: Settings, client: TestClient
) -> None:
    assert client.post("/api/speech", json={"markup": ""}).status_code == 422
    assert client.post("/api/speech", json={"markup": "x" * 1501}).status_code == 422
    assert client.post("/api/speech", json={"markup": "{de:unclosed"}).status_code == 422

    seed(create_session_factory(migrated_engine))
    failing = FakeSpeaker(error=RuntimeError("tts down"))
    app = create_app(
        settings,
        speaker_factory=lambda _s: failing,
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: FakeLLMClient({}),
    )
    with TestClient(app) as failing_client:
        resp = failing_client.post("/api/speech", json={"markup": "Hello."})
        assert resp.status_code == 503
        assert "detail" in resp.json()
