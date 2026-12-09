import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.db.engine import SessionFactory, create_session_factory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.adapters.tts.audio_cache import voice_configuration
from app.domain.content import LessonBundle
from app.main import create_app
from app.settings import Settings
from tests.content_builders import bundle, skill
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def seed(factory: SessionFactory) -> None:
    skills = [
        skill("grammar.b", order=20),
        skill("grammar.a", order=10),
        skill("grammar.c", order=30, level="A2"),
    ]
    bundles = [
        bundle("L-b", skill_ids=("grammar.b",), exercise_count=20),
        bundle("L-a", skill_ids=("grammar.a",), exercise_count=20),
        bundle("L-c", skill_ids=("grammar.c",), level="A2", exercise_count=20),
    ]
    with session_scope(factory) as session:
        SqlContentRepository(session).replace_all(skills, bundles)


@pytest.fixture
def speaker() -> FakeSpeaker:
    return FakeSpeaker()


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
def client(
    migrated_engine: Engine, settings: Settings, speaker: FakeSpeaker
) -> Iterator[TestClient]:
    seed(create_session_factory(migrated_engine))
    with TestClient(
        create_app(
            settings,
            speaker_factory=lambda _s: speaker,
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as test_client:
        yield test_client


def test_lessons_are_listed_in_curriculum_order(client: TestClient) -> None:
    response = client.get("/api/lessons", params={"level": "A1"})
    assert response.status_code == 200
    body = response.json()
    assert [item["lesson_id"] for item in body] == ["L-a", "L-b"]  # skill order, not id order
    assert body[0] == {
        "lesson_id": "L-a",
        "goal": "Goal",
        "skill_ids": ["grammar.a"],
        "slide_count": 6,
        "exercise_count": 20,
        "picture": None,
        "progress": {
            "slides_seen": 0,
            "exercises_done": 0,
            "exercises_correct": 0,
            "percent": 0,
            "status": "not_started",
        },
    }


def test_other_level_lists_only_its_lessons(client: TestClient) -> None:
    assert [i["lesson_id"] for i in client.get("/api/lessons?level=A2").json()] == ["L-c"]


def test_level_without_lessons_is_an_empty_list(client: TestClient) -> None:
    response = client.get("/api/lessons?level=B2")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("query", ["?level=C1", "?level=a1", "", "?level="])
def test_invalid_or_missing_level_is_422(client: TestClient, query: str) -> None:
    assert client.get(f"/api/lessons{query}").status_code == 422


def test_bundle_has_lesson_exercises_and_narration(client: TestClient) -> None:
    response = client.get("/api/lessons/L-a")
    assert response.status_code == 200
    body = response.json()
    assert body["lesson"]["lesson_id"] == "L-a"
    assert len(body["exercises"]) == 20
    assert body["lesson"]["slides"][0]["narration"]["steps"][0]["say"] == "Look at this sentence."


def test_bundle_round_trips_through_the_domain_model(client: TestClient) -> None:
    body = client.get("/api/lessons/L-a").json()
    assert json.loads(LessonBundle.model_validate(body).model_dump_json()) == body


def test_unknown_lesson_is_404_json(client: TestClient) -> None:
    response = client.get("/api/lessons/nope")
    assert response.status_code == 404
    assert "nope" in response.json()["detail"]


def narration_url(lesson: str = "L-a", slide: Any = 0, step: Any = 0) -> str:
    return f"/api/narration/{lesson}/{slide}/{step}.wav"


def test_narration_step_returns_wav_with_cache_headers(
    client: TestClient, speaker: FakeSpeaker
) -> None:
    response = client.get(narration_url(step=1))
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert "no-cache" in response.headers["cache-control"]
    assert response.content[:4] == b"RIFF"
    assert speaker.calls == [(("de", "Ich sehe den Hund."),)]


def test_second_request_is_served_from_the_cache(client: TestClient, speaker: FakeSpeaker) -> None:
    first = client.get(narration_url())
    second = client.get(narration_url())
    assert first.content == second.content
    assert len(speaker.calls) == 1


def test_identical_text_on_two_slides_shares_one_file(
    client: TestClient, speaker: FakeSpeaker
) -> None:
    client.get(narration_url(slide=0))
    client.get(narration_url(slide=3))
    assert len(speaker.calls) == 1


def test_quick_check_audio(client: TestClient, speaker: FakeSpeaker) -> None:
    response = client.get("/api/narration/L-a/2/check/0.wav")
    assert response.status_code == 200
    assert speaker.calls == [(("en", "How do you say: I see the dog?"),)]


@pytest.mark.parametrize(
    "url",
    [
        "/api/narration/nope/0/0.wav",
        "/api/narration/L-a/6/0.wav",
        "/api/narration/L-a/0/2.wav",
        "/api/narration/L-a/-1/0.wav",
        "/api/narration/L-a/0/x.wav",
        "/api/narration/L-a/0/check/1.wav",
        "/api/narration/L-a/9/check/0.wav",
        "/api/narration/nope/0/check/0.wav",
    ],
)
def test_bad_narration_position_is_404_and_never_synthesises(
    client: TestClient, speaker: FakeSpeaker, url: str
) -> None:
    assert client.get(url).status_code == 404
    assert speaker.calls == []


def test_synthesis_failure_is_503_and_not_cached(
    migrated_engine: Engine, settings: Settings
) -> None:
    seed(create_session_factory(migrated_engine))
    failing = FakeSpeaker(error=RuntimeError("down"))
    with TestClient(
        create_app(
            settings,
            speaker_factory=lambda _s: failing,
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as client:
        response = client.get(narration_url())
        assert response.status_code == 503
        assert "detail" in response.json()
        assert client.get(narration_url()).status_code == 503
        assert len(failing.calls) == 2  # nothing cached, so it tries again


def test_speaker_that_cannot_be_built_gives_503_but_lessons_still_work(
    migrated_engine: Engine, settings: Settings
) -> None:
    seed(create_session_factory(migrated_engine))

    def broken(_settings: Settings) -> FakeSpeaker:
        raise RuntimeError("no model")

    with TestClient(
        create_app(
            settings,
            speaker_factory=broken,
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as client:
        assert client.get(narration_url()).status_code == 503
        assert client.get("/api/lessons/L-a").status_code == 200


def test_changing_the_voice_regenerates_the_audio(
    migrated_engine: Engine, settings: Settings, speaker: FakeSpeaker
) -> None:
    seed(create_session_factory(migrated_engine))
    other = settings.model_copy(update={"google_tts_voice_en": "en-US-Chirp3-HD-Kore"})
    assert voice_configuration(other) != voice_configuration(settings)
    for each in (settings, other):
        with TestClient(
            create_app(
                each,
                speaker_factory=lambda _s: speaker,
                stt_factory=lambda _s: FakeSpeechToText(),
            )
        ) as client:
            assert client.get(narration_url()).status_code == 200
    assert len(speaker.calls) == 2


def test_speaker_is_built_once_at_startup(migrated_engine: Engine, settings: Settings) -> None:
    seed(create_session_factory(migrated_engine))
    built: list[int] = []

    def factory(_settings: Settings) -> FakeSpeaker:
        built.append(1)
        return FakeSpeaker()

    with TestClient(
        create_app(
            settings,
            speaker_factory=factory,
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as client:
        for step in (0, 1):
            client.get(narration_url(step=step))
    assert built == [1]


def test_concurrent_requests_for_one_clip_synthesise_once(
    migrated_engine: Engine, settings: Settings
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    seed(create_session_factory(migrated_engine))
    slow = FakeSpeaker(delay_s=0.3)
    app = create_app(
        settings,
        speaker_factory=lambda _s: slow,
        stt_factory=lambda _s: FakeSpeechToText(),
    )
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda _: client.get(narration_url()).status_code, range(6)))
    assert codes == [200] * 6
    assert len(slow.calls) == 1


def check(client: TestClient, exercise_id: str, body: Any) -> Any:
    return client.post(f"/api/exercises/{exercise_id}/check", json=body)


def test_check_accepts_a_correct_typed_answer(client: TestClient) -> None:
    response = check(client, "L-a-ex-0", {"answer": "ich habe einen hund 0", "source": "typed"})
    assert response.status_code == 200
    assert response.json() == {
        "correct": True,
        "matched": "Ich habe einen Hund 0.",
        "expected": ["Ich habe einen Hund 0."],
    }


def test_check_rejects_a_wrong_answer(client: TestClient) -> None:
    body = check(client, "L-a-ex-0", {"answer": "Ich habe ein Hund 0.", "source": "typed"}).json()
    assert body["correct"] is False
    assert body["matched"] is None


def test_check_unknown_exercise_is_404(client: TestClient) -> None:
    assert check(client, "nope", {"answer": "x", "source": "typed"}).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"answer": "", "source": "typed"},
        {"answer": "   ", "source": "typed"},
        {"answer": "x" * 501, "source": "typed"},
        {"answer": "x", "source": "spoken"},
        {"answer": "x"},
        {"source": "typed"},
        {"answer": 5, "source": "typed"},
        {"answer": "x", "source": "typed", "extra": 1},
    ],
)
def test_check_invalid_body_is_422(client: TestClient, body: dict[str, Any]) -> None:
    assert check(client, "L-a-ex-0", body).status_code == 422


def test_check_accepts_answer_of_exactly_500_characters(client: TestClient) -> None:
    assert check(client, "L-a-ex-0", {"answer": "x" * 500, "source": "typed"}).status_code == 200


def test_frontend_is_served_when_built_and_api_wins(
    migrated_engine: Engine, settings: Settings, speaker: FakeSpeaker, tmp_path: Path
) -> None:
    seed(create_session_factory(migrated_engine))
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (dist / "pictures").mkdir()
    (dist / "pictures" / "dog.svg").write_text("<svg/>", encoding="utf-8")
    built = settings.model_copy(update={"frontend_dist_dir": dist})
    with TestClient(
        create_app(
            built,
            speaker_factory=lambda _s: speaker,
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as client:
        assert client.get("/").text == "<html>app</html>"
        assert client.get("/pictures/dog.svg").status_code == 200
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/lessons?level=A1").status_code == 200


def test_no_static_mount_without_a_build(client: TestClient) -> None:
    assert client.get("/").status_code == 404
