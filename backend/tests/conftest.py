from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_audio_settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read or write the developer's real ``data/audio-settings.json`` from a test."""
    monkeypatch.setenv("TUTOR_AUDIO_SETTINGS_PATH", str(tmp_path / "audio-settings.json"))


@pytest.fixture(autouse=True)
def no_phoneme_model_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never load the 600 MB phoneme model by accident; a test that wants the drill checker
    passes ``drill_checker="phoneme"`` and a fake ``drill_scorer_factory`` explicitly."""
    monkeypatch.setenv("TUTOR_DRILL_CHECKER", "off")
