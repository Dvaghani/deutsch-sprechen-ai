from pathlib import Path

import pytest
from pydantic import ValidationError

from app.settings import Settings, get_settings


def test_defaults_use_vite_dev_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUTOR_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("TUTOR_LOG_LEVEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.log_level == "INFO"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError):
        Settings()


def test_cors_origins_parsed_from_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_CORS_ORIGINS", '["http://a.example","http://b.example"]')
    assert Settings().cors_origins == ["http://a.example", "http://b.example"]


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_models_dir_defaults_to_repo_models_regardless_of_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TUTOR_MODELS_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=None)
    assert settings.models_dir.name == "models"
    assert (settings.models_dir.parent / "pyproject.toml").is_file()


def test_model_paths_are_derived_from_models_dir(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    assert settings.parakeet_dir == tmp_path / "parakeet-tdt-0.6b-v3-onnx"
    assert settings.whisper_dir == tmp_path / "faster-whisper-small"
    assert settings.piper_dir == tmp_path / "piper"
    assert settings.piper_model_path("x-y_z") == tmp_path / "piper" / "x-y_z.onnx"


def test_tts_voice_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("VOICE_DE", "VOICE_EN", "BACKEND_DE", "BACKEND_EN"):
        monkeypatch.delenv(f"TUTOR_TTS_{name}", raising=False)
    settings = Settings(_env_file=None)
    assert settings.tts_voice_de == "de_DE-thorsten-medium"
    assert settings.tts_voice_en == "en_US-mike-medium"
    assert settings.tts_backend_de == settings.tts_backend_en == "piper"


def test_tts_voice_can_be_set_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_TTS_VOICE_EN", "en_US-other-medium")
    assert Settings(_env_file=None).tts_voice_en == "en_US-other-medium"


def test_stt_threads_defaults_to_four(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUTOR_STT_THREADS", raising=False)
    assert Settings(_env_file=None).stt_threads == 4


@pytest.mark.parametrize("value", [0, -1])
def test_stt_threads_below_one_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, stt_threads=value)


def test_accent_phonemizer_defaults_to_mike_and_english_backend_accepts_accented(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TUTOR_TTS_ACCENT_PHONEMIZER", raising=False)
    assert Settings(_env_file=None).tts_accent_phonemizer == "en_US-mike-medium"
    assert Settings(_env_file=None, tts_backend_en="piper_accented").tts_backend_en == (
        "piper_accented"
    )
