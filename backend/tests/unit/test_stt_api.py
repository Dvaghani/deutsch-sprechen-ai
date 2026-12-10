"""Unit tests for POST /api/stt and STT startup lifecycle."""

import io
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.audio.wav import encode_wav_bytes
from app.api.audio_upload import MAX_STT_UPLOAD_BYTES
from app.main import create_app
from app.ports.speech import STT_SAMPLE_RATE, AudioClip, SpeechError
from app.settings import Settings
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def _make_wav(duration_s: float = 0.5, sample_rate: int = STT_SAMPLE_RATE) -> bytes:
    samples = np.zeros(int(sample_rate * duration_s), dtype=np.float32)
    return encode_wav_bytes(AudioClip(samples, sample_rate))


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
def fake_stt() -> FakeSpeechToText:
    return FakeSpeechToText("Ich habe ein Hund.")


@pytest.fixture
def client(
    migrated_engine: Engine, settings: Settings, fake_stt: FakeSpeechToText
) -> Iterator[TestClient]:
    _ = migrated_engine
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: fake_stt,
    )
    with TestClient(app) as test_client:
        yield test_client


def test_stt_transcribes_wav_and_keeps_raw_transcript(
    client: TestClient, fake_stt: FakeSpeechToText
) -> None:
    wav_data = _make_wav(duration_s=1.25)
    response = client.post(
        "/api/stt",
        files={"file": ("turn.wav", wav_data, "audio/wav")},
    )
    assert response.status_code == 200
    body = response.json()
    # Raw learner transcript is preserved verbatim (no grammar cleanup).
    assert body["text"] == "Ich habe ein Hund."
    assert body["language"] == "de"
    assert body["duration_s"] == pytest.approx(1.25, abs=0.01)
    assert isinstance(body["latency_s"], float)
    assert body["latency_s"] >= 0.0
    assert len(fake_stt.calls) == 1
    assert fake_stt.calls[0].sample_rate == STT_SAMPLE_RATE


def test_stt_resamples_non_16khz_wav(client: TestClient, fake_stt: FakeSpeechToText) -> None:
    wav_data = _make_wav(duration_s=0.4, sample_rate=8_000)
    response = client.post(
        "/api/stt",
        files={"file": ("turn.wav", wav_data, "audio/wav")},
    )
    assert response.status_code == 200
    assert len(fake_stt.calls) == 1
    assert fake_stt.calls[0].sample_rate == STT_SAMPLE_RATE


def test_stt_rejects_wrong_content_type_with_422(client: TestClient) -> None:
    wav_data = _make_wav(0.3)
    response = client.post(
        "/api/stt",
        files={"file": ("clip.mp3", wav_data, "audio/mpeg")},
    )
    assert response.status_code == 422


def test_stt_rejects_non_wav_payload_with_422(client: TestClient) -> None:
    response = client.post(
        "/api/stt",
        files={"file": ("fake.wav", b"not a wav file at all", "audio/wav")},
    )
    assert response.status_code == 422


def test_stt_rejects_empty_file_with_422(client: TestClient) -> None:
    response = client.post(
        "/api/stt",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )
    assert response.status_code == 422


def test_stt_rejects_oversized_upload_with_422(client: TestClient) -> None:
    too_big = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * (MAX_STT_UPLOAD_BYTES + 10)
    response = client.post(
        "/api/stt",
        files={"file": ("huge.wav", too_big, "audio/wav")},
    )
    assert response.status_code == 422


def test_stt_rejects_audio_longer_than_20_seconds_with_422(client: TestClient) -> None:
    # 8 kHz mono 16-bit for 21 s is ~336 KB (< 1 MB) so it specifically exercises duration limit.
    too_long = _make_wav(duration_s=21.0, sample_rate=8_000)
    assert len(too_long) < MAX_STT_UPLOAD_BYTES
    response = client.post(
        "/api/stt",
        files={"file": ("long.wav", too_long, "audio/wav")},
    )
    assert response.status_code == 422


def test_stt_rejects_non_16bit_wav_with_422(client: TestClient) -> None:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(1)  # 8-bit PCM
        handle.setframerate(STT_SAMPLE_RATE)
        handle.writeframes(b"\x80" * 1600)
    response = client.post(
        "/api/stt",
        files={"file": ("8bit.wav", buf.getvalue(), "audio/wav")},
    )
    assert response.status_code == 422


def test_stt_model_loaded_once_at_startup(migrated_engine: Engine, settings: Settings) -> None:
    _ = migrated_engine
    built: list[str] = []

    def factory(cfg: Settings) -> FakeSpeechToText:
        built.append(cfg.stt_backend)
        return FakeSpeechToText("Hallo.")

    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=factory,
    )
    with TestClient(app) as test_client:
        wav_data = _make_wav(0.2)
        for _ in range(3):
            resp = test_client.post("/api/stt", files={"file": ("a.wav", wav_data, "audio/wav")})
            assert resp.status_code == 200
    assert built == ["whisper"]


def test_stt_startup_failure_returns_503_but_app_stays_healthy(
    migrated_engine: Engine, settings: Settings
) -> None:
    _ = migrated_engine

    def broken(_settings: Settings) -> FakeSpeechToText:
        raise RuntimeError("missing whisper weights")

    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=broken,
    )
    with TestClient(app) as test_client:
        assert test_client.get("/api/health").status_code == 200
        resp = test_client.post("/api/stt", files={"file": ("a.wav", _make_wav(0.2), "audio/wav")})
        assert resp.status_code == 503
        assert "detail" in resp.json()


def test_stt_transcribe_error_returns_503(migrated_engine: Engine, settings: Settings) -> None:
    _ = migrated_engine
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText(error=SpeechError("boom")),
    )
    with TestClient(app) as test_client:
        resp = test_client.post("/api/stt", files={"file": ("a.wav", _make_wav(0.2), "audio/wav")})
        assert resp.status_code == 503
        assert "detail" in resp.json()
