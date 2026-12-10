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
    assert settings.whisper_dir == tmp_path / "faster-whisper-small"
    assert settings.phoneme_dir == tmp_path / "wav2vec2-espeak-ctc"


def test_tts_defaults_to_google_with_the_charon_persona(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("BACKEND", "GOOGLE_TTS_VOICE_DE", "GOOGLE_TTS_VOICE_EN"):
        monkeypatch.delenv(f"TUTOR_TTS_{name}", raising=False)
    settings = Settings(_env_file=None)
    assert settings.tts_backend == "google"
    assert settings.google_tts_voice_de == "de-DE-Chirp3-HD-Charon"
    assert settings.google_tts_voice_en == "en-US-Chirp3-HD-Charon"


def test_removed_local_engines_are_not_accepted_for_speech() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, stt_backend="whisper-large")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, tts_backend="local")


def test_stt_threads_defaults_to_four(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUTOR_STT_THREADS", raising=False)
    assert Settings(_env_file=None).stt_threads == 4


@pytest.mark.parametrize("value", [0, -1])
def test_stt_threads_below_one_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, stt_threads=value)


def test_learner_id_defaults_to_me_and_reads_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUTOR_LEARNER_ID", raising=False)
    assert Settings(_env_file=None).learner_id == "me"
    monkeypatch.setenv("TUTOR_LEARNER_ID", "learner-42")
    assert Settings(_env_file=None).learner_id == "learner-42"


@pytest.mark.parametrize("bad_id", ["", " ", "../etc", "user name"])
def test_invalid_learner_id_is_rejected(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, learner_id=bad_id)


def test_drill_checker_defaults_to_phoneme_with_a_two_nat_margin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TUTOR_DRILL_CHECKER", raising=False)
    monkeypatch.delenv("TUTOR_DRILL_UNSURE_MARGIN_NATS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.drill_checker == "phoneme"
    assert settings.drill_unsure_margin_nats == 2.0


def test_drill_checker_settings_are_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_DRILL_CHECKER", "off")
    assert Settings(_env_file=None).drill_checker == "off"
    monkeypatch.setenv("TUTOR_DRILL_CHECKER", "whisper")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("TUTOR_DRILL_CHECKER", "off")
    monkeypatch.setenv("TUTOR_DRILL_UNSURE_MARGIN_NATS", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
