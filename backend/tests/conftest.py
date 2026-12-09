from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_audio_settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read or write the developer's real ``data/audio-settings.json`` from a test."""
    monkeypatch.setenv("TUTOR_AUDIO_SETTINGS_PATH", str(tmp_path / "audio-settings.json"))
