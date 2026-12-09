from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.db.engine import SessionFactory, create_session_factory, session_scope
from app.adapters.db.repositories import (
    SqlContentRepository,
    SqlLearnerRepository,
    SqlProgressRepository,
)
from app.domain.progress import ExerciseResult, LessonProgressRecord
from app.domain.schemas import Learner
from app.main import create_app
from app.ports.repositories import NotFoundError
from app.settings import Settings
from tests.content_builders import bundle, skill
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText

T0 = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def seed_small(factory: SessionFactory) -> None:
    skills = [skill("grammar.a", order=10), skill("grammar.b", order=20)]
    bundles = [
        bundle("L-a", skill_ids=("grammar.a",), exercise_count=2),
        bundle("L-b", skill_ids=("grammar.b",), exercise_count=2),
    ]
    with session_scope(factory) as session:
        SqlContentRepository(session).replace_all(skills, bundles)


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=db_url,
        learner_id="me",
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )


@pytest.fixture
def client(migrated_engine: Engine, settings: Settings) -> Iterator[TestClient]:
    seed_small(create_session_factory(migrated_engine))
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(),
        llm_factory=lambda _s: FakeLLMClient({}),
    )
    with TestClient(app) as test_client:
        yield test_client


def test_progress_repository_isolates_learners_and_requires_learner(
    session_factory: SessionFactory,
) -> None:
    with session_scope(session_factory) as session:
        repo = SqlProgressRepository(session)
        with pytest.raises(NotFoundError):
            repo.save_lesson_progress(
                "ghost",
                LessonProgressRecord(lesson_id="L-a", max_slide_seen=0, updated_at=T0),
            )
        learners = SqlLearnerRepository(session)
        learners.create(Learner(learner_id="alice", native_language="en"), T0)
        learners.create(Learner(learner_id="bob", native_language="en"), T0)

        repo.save_lesson_progress(
            "alice", LessonProgressRecord(lesson_id="L-a", max_slide_seen=3, updated_at=T0)
        )
        repo.save_exercise_result(
            "alice",
            ExerciseResult(
                exercise_id="L-a-ex-0",
                lesson_id="L-a",
                first_try_correct=False,
                latest_correct=True,
                latest_answer="Ich habe einen Hund 0.",
                last_wrong_answer="Ich habe ein Hund 0.",
                attempts=2,
                updated_at=T0,
            ),
        )

    with session_scope(session_factory) as session:
        repo = SqlProgressRepository(session)
        assert repo.get_lesson_progress("bob", "L-a") is None
        assert repo.list_exercise_results("bob", "L-a") == []
        alice_prog = repo.get_lesson_progress("alice", "L-a")
        assert alice_prog is not None
        assert alice_prog.max_slide_seen == 3
        alice_results = repo.list_exercise_results("alice", "L-a")
        assert len(alice_results) == 1
        assert alice_results[0].last_wrong_answer == "Ich habe ein Hund 0."


def test_slide_progress_creates_learner_and_tracks_max_slide(
    client: TestClient, migrated_engine: Engine
) -> None:
    # First slide visit creates the configured learner automatically.
    resp = client.post("/api/progress/L-a/slide", json={"slide_index": 2})
    assert resp.status_code == 200
    assert resp.json() == {
        "slides_seen": 3,
        "exercises_done": 0,
        "exercises_correct": 0,
        "percent": 38,  # 3 / (6 slides + 2 exercises)
        "status": "in_progress",
    }

    with session_scope(create_session_factory(migrated_engine)) as session:
        assert SqlLearnerRepository(session).get("me").learner_id == "me"

    # Visiting an earlier slide does not reduce max_slide_seen.
    earlier = client.post("/api/progress/L-a/slide", json={"slide_index": 0})
    assert earlier.status_code == 200
    assert earlier.json()["slides_seen"] == 3


def test_slide_progress_validation_and_404(client: TestClient) -> None:
    assert client.post("/api/progress/unknown/slide", json={"slide_index": 0}).status_code == 404
    assert client.post("/api/progress/L-a/slide", json={"slide_index": 6}).status_code == 422
    assert client.post("/api/progress/L-a/slide", json={"slide_index": -1}).status_code == 422
    assert (
        client.post("/api/progress/L-a/slide", json={"slide_index": 0, "extra": 1}).status_code
        == 422
    )


def test_exercise_check_records_first_try_and_retry_and_completes_lesson(
    client: TestClient,
) -> None:
    # See all 6 slides (0..5)
    assert client.post("/api/progress/L-a/slide", json={"slide_index": 5}).status_code == 200

    # Exercise 0: wrong first, then right on retry.
    wrong = client.post(
        "/api/exercises/L-a-ex-0/check",
        json={"answer": "Ich habe ein Hund 0.", "source": "typed"},
    )
    assert wrong.status_code == 200
    assert wrong.json()["correct"] is False

    retry = client.post(
        "/api/exercises/L-a-ex-0/check",
        json={"answer": "Ich habe einen Hund 0.", "source": "typed"},
    )
    assert retry.status_code == 200
    assert retry.json()["correct"] is True

    # Exercise 1: right on first try.
    right = client.post(
        "/api/exercises/L-a-ex-1/check",
        json={"answer": "Ich habe einen Hund 1.", "source": "typed"},
    )
    assert right.status_code == 200
    assert right.json()["correct"] is True

    detail = client.get("/api/lessons/L-a/progress")
    assert detail.status_code == 200
    body = detail.json()
    assert body["lesson_id"] == "L-a"
    assert body["max_slide_seen"] == 5
    assert body["slides_seen"] == 6
    assert body["exercise_count"] == 2
    assert body["exercises_attempted"] == 2
    assert body["exercises_correct_first_try"] == 1  # retry on ex-0 was NOT counted as first-try
    assert body["exercises_correct"] == 2
    assert body["percent"] == 100
    assert body["status"] == "done"
    assert body["completed_at"] is not None
    assert len(body["mistakes"]) == 1
    assert body["mistakes"][0]["exercise_id"] == "L-a-ex-0"
    assert body["mistakes"][0]["learner_answer"] == "Ich habe ein Hund 0."
    assert body["mistakes"][0]["expected"] == ["Ich habe einen Hund 0."]
    assert body["mistakes"][0]["corrected_on_retry"] is True

    # Lesson list and level progress reflect the updated state.
    lessons = client.get("/api/lessons?level=A1").json()
    assert lessons[0]["progress"] == {
        "slides_seen": 6,
        "exercises_done": 2,
        "exercises_correct": 2,
        "percent": 100,
        "status": "done",
    }
    assert lessons[1]["progress"]["status"] == "not_started"

    level_prog = client.get("/api/levels/A1/progress")
    assert level_prog.status_code == 200
    assert level_prog.json() == {
        "level": "A1",
        "lesson_count": 2,
        "lessons_done": 1,
        "lessons_in_progress": 0,
        "percent": 50,
    }


def test_lesson_progress_404_and_empty_level_progress(client: TestClient) -> None:
    assert client.get("/api/lessons/nope/progress").status_code == 404
    empty = client.get("/api/levels/B2/progress")
    assert empty.status_code == 200
    assert empty.json() == {
        "level": "B2",
        "lesson_count": 0,
        "lessons_done": 0,
        "lessons_in_progress": 0,
        "percent": 0,
    }
