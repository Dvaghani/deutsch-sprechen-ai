from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.content.lexicon_files import write_lexicon
from app.adapters.db.engine import SessionFactory, create_session_factory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.domain.lexicon import FormLink, Lexicon, LexiconEntry
from app.main import create_app
from app.settings import Settings
from tests.content_builders import bundle, skill
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def seed(factory: SessionFactory) -> None:
    with session_scope(factory) as session:
        SqlContentRepository(session).replace_all(
            [skill("grammar.a", order=10)],
            [bundle("L-a", skill_ids=("grammar.a",), exercise_count=2)],
        )


def write_sample_lexicon(content_dir: Path) -> None:
    hund = LexiconEntry(
        lemma_id="Hund_n",
        lemma="Hund",
        pos="noun",
        gender="m",
        plural="Hunde",
        en=("dog",),
        note_en="Masculine noun.",
    )
    gross = LexiconEntry(
        lemma_id="groß_adj",
        lemma="groß",
        pos="adjective",
        en=("big", "tall"),
    )
    write_lexicon(
        content_dir,
        Lexicon(
            entries={"Hund_n": hund, "groß_adj": gross},
            forms={
                "hund": (FormLink(lemma_id="Hund_n"),),
                "hunde": (FormLink(lemma_id="Hund_n", note_en="plural of Hund"),),
                "gross": (FormLink(lemma_id="groß_adj"),),
            },
        ),
    )


@pytest.fixture
def speaker() -> FakeSpeaker:
    return FakeSpeaker()


@pytest.fixture
def settings(db_url: str, tmp_path: Path) -> Settings:
    content_dir = tmp_path / "content"
    write_sample_lexicon(content_dir)
    return Settings(
        _env_file=None,
        database_url=db_url,
        content_dir=content_dir,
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


def test_say_endpoint_returns_immutable_wav_and_shares_cache_with_narration(
    client: TestClient, speaker: FakeSpeaker
) -> None:
    # Step 1 of L-a slide 0 says "{de:Ich sehe den Hund.}"
    narr = client.get("/api/narration/L-a/0/1.wav")
    assert narr.status_code == 200
    assert len(speaker.calls) == 1

    # Replay button requests the exact same German sentence via /api/say -> cache hit!
    say = client.get("/api/say", params={"lang": "de", "text": "Ich sehe den Hund."})
    assert say.status_code == 200
    assert say.headers["content-type"] == "audio/wav"
    assert say.headers["cache-control"] == "private, no-cache"
    assert say.content[:4] == b"RIFF"
    assert len(speaker.calls) == 1

    # Usage was logged only once (on the initial miss).
    usage = client.get("/api/speech/usage")
    assert usage.status_code == 200
    body = usage.json()
    assert body["today"]["total_chars"] == len("Ich sehe den Hund.")
    assert body["today"]["by_backend"] == {"google": len("Ich sehe den Hund.")}
    assert body["month"]["total_chars"] == len("Ich sehe den Hund.")


@pytest.mark.parametrize(
    "params",
    [
        {"lang": "fr", "text": "Bonjour"},
        {"lang": "de", "text": ""},
        {"lang": "de", "text": "   "},
        {"lang": "de", "text": "x" * 301},
        {"text": "Hallo"},
        {"lang": "de"},
    ],
)
def test_say_endpoint_rejects_invalid_params_with_422(
    client: TestClient, speaker: FakeSpeaker, params: dict[str, str]
) -> None:
    assert client.get("/api/say", params=params).status_code == 422
    assert speaker.calls == []


def test_say_endpoint_accepts_300_chars(client: TestClient, speaker: FakeSpeaker) -> None:
    resp = client.get("/api/say", params={"lang": "de", "text": "a" * 300})
    assert resp.status_code == 200
    assert len(speaker.calls) == 1


def test_speech_usage_empty_before_any_synthesis(client: TestClient) -> None:
    resp = client.get("/api/speech/usage")
    assert resp.status_code == 200
    assert resp.json() == {
        "today": {"total_chars": 0, "by_backend": {}},
        "month": {"total_chars": 0, "by_backend": {}},
    }


def test_lexicon_endpoint_returns_entries_forms_etag_and_304(client: TestClient) -> None:
    first = client.get("/api/lexicon")
    assert first.status_code == 200
    assert "etag" in first.headers
    assert "max-age" in first.headers["cache-control"]
    body = first.json()
    assert set(body.keys()) == {"entries", "forms"}
    assert body["entries"]["Hund_n"]["lemma"] == "Hund"
    assert body["entries"]["Hund_n"]["gender"] == "m"
    assert body["entries"]["Hund_n"]["plural"] == "Hunde"
    assert body["forms"]["gross"] == [{"lemma_id": "groß_adj"}]

    etag = first.headers["etag"]
    cached = client.get("/api/lexicon", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    assert cached.content == b""
    assert cached.headers["etag"] == etag

    weak = client.get("/api/lexicon", headers={"If-None-Match": f"W/{etag}"})
    assert weak.status_code == 304


def test_lexicon_endpoint_handles_missing_lexicon_directory(
    migrated_engine: Engine, db_url: str, tmp_path: Path
) -> None:
    seed(create_session_factory(migrated_engine))
    empty_settings = Settings(
        _env_file=None,
        database_url=db_url,
        content_dir=tmp_path / "no-content",
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )
    with TestClient(
        create_app(
            empty_settings,
            speaker_factory=lambda _s: FakeSpeaker(),
            stt_factory=lambda _s: FakeSpeechToText(),
        )
    ) as c:
        resp = c.get("/api/lexicon")
        assert resp.status_code == 200
        assert resp.json() == {"entries": {}, "forms": {}}
