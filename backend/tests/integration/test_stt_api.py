"""Integration test posting a real learner clip through POST /api/stt with faster-whisper."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import REPO_ROOT, Settings
from tests.fakes.speech import FakeSpeaker

CLIP_PATH = REPO_ROOT / "eval" / "stt_errors" / "01.wav"


@pytest.mark.integration
def test_stt_endpoint_transcribes_real_clip_with_whisper(tmp_path: Path) -> None:
    if not CLIP_PATH.is_file():
        pytest.skip(f"Real learner clip not present locally: {CLIP_PATH}")

    settings = Settings(
        _env_file=None,
        stt_backend="whisper",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )
    if not (settings.whisper_dir / "model.bin").is_file():
        pytest.skip(f"Whisper model not present locally: {settings.whisper_dir}")

    app = create_app(settings, speaker_factory=lambda _s: FakeSpeaker())
    with TestClient(app) as client:
        response = client.post(
            "/api/stt",
            files={"file": ("01.wav", CLIP_PATH.read_bytes(), "audio/wav")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["language"] == "de"
    assert isinstance(body["text"], str) and len(body["text"].strip()) > 0
    assert body["duration_s"] > 0
    assert body["latency_s"] > 0
