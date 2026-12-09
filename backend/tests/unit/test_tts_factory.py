from pathlib import Path

import pytest
from pydantic import ValidationError

from app.adapters.tts.factory import create_speaker, create_tts
from app.ports.speech import InvalidVoiceNameError, ModelNotFoundError, UnknownBackendError
from app.settings import Settings


def test_missing_voice_files_raise_model_not_found(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    with pytest.raises(ModelNotFoundError, match="make models"):
        create_tts("de", settings)
    with pytest.raises(ModelNotFoundError, match="en_US-mike-medium"):
        create_tts("en", settings)


def test_unknown_voice_name_points_at_missing_model(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path, tts_voice_en="no-such-voice")
    with pytest.raises(ModelNotFoundError, match="no-such-voice"):
        create_tts("en", settings)


def test_unknown_backend_raises_typed_error(tmp_path: Path) -> None:
    settings = Settings.model_construct(
        models_dir=tmp_path,
        tts_backend_de="coqui",  # type: ignore[arg-type]
        tts_voice_de="x",
    )
    with pytest.raises(UnknownBackendError, match="coqui"):
        create_tts("de", settings)


def test_settings_reject_unknown_backend_and_path_like_voice() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, tts_backend_en="coqui")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, tts_voice_en="../evil")


def test_factory_rejects_path_like_voice_that_bypassed_settings(tmp_path: Path) -> None:
    settings = Settings.model_construct(
        models_dir=tmp_path, tts_backend_en="piper", tts_voice_en="../evil"
    )
    with pytest.raises(InvalidVoiceNameError):
        create_tts("en", settings)


def test_create_speaker_fails_clearly_when_models_missing(tmp_path: Path) -> None:
    with pytest.raises(ModelNotFoundError):
        create_speaker(Settings(_env_file=None, models_dir=tmp_path))


def test_accented_backend_reports_missing_models(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        models_dir=tmp_path,
        tts_backend_en="piper_accented",
        tts_voice_en="de_DE-thorsten-medium",
    )
    with pytest.raises(ModelNotFoundError, match="thorsten"):
        create_tts("en", settings)


def test_accented_phonemizer_name_is_checked(tmp_path: Path) -> None:
    settings = Settings.model_construct(
        models_dir=tmp_path,
        tts_backend_en="piper_accented",
        tts_voice_en="de_DE-thorsten-medium",
        tts_accent_phonemizer="../evil",
    )
    with pytest.raises(InvalidVoiceNameError):
        create_tts("en", settings)
