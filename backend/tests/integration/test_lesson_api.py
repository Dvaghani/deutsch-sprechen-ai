"""Real content and real Google Cloud text-to-speech through the HTTP API (billed; skipped
without Google credentials)."""

from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient

from app.adapters.audio.availability import google_credentials_reason
from app.adapters.content.loader import load_content
from app.adapters.db.engine import create_db_engine
from app.main import create_app
from app.settings import Settings
from tests.alembic_helpers import alembic_config

pytestmark = pytest.mark.integration

LESSON_ID = "A1-akk-01"


def test_real_lesson_bundle_and_narration_step_with_google(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'tutor.db'}"
    command.upgrade(alembic_config(db_url), "head")
    real = Settings()
    reason = google_credentials_reason(real)
    if reason is not None:
        pytest.skip(reason)
    engine = create_db_engine(db_url)
    try:
        load_content(real.content_dir, engine)
    finally:
        engine.dispose()
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        models_dir=real.models_dir,
        audio_cache_dir=tmp_path / "audio",
        frontend_dist_dir=tmp_path / "no-dist",
    )
    with TestClient(create_app(settings)) as client:
        bundle = client.get(f"/api/lessons/{LESSON_ID}")
        assert bundle.status_code == 200
        body = bundle.json()
        assert body["lesson"]["lesson_id"] == LESSON_ID
        assert body["exercises"]
        audio = client.get(f"/api/narration/{LESSON_ID}/0/0.wav")
        assert audio.status_code == 200
        assert audio.headers["content-type"] == "audio/wav"
        assert audio.content[:4] == b"RIFF"
        assert len(audio.content) > 10_000
