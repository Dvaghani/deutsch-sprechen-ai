import pytest
from pydantic import ValidationError

from app.adapters.tts.factory import create_speaker, create_tts
from app.ports.speech import SpeechCredentialsError, UnknownBackendError
from app.settings import Settings


def test_unknown_backend_raises_typed_error() -> None:
    settings = Settings.model_construct(tts_backend="coqui")  # type: ignore[arg-type]
    with pytest.raises(UnknownBackendError, match="coqui"):
        create_tts("de", settings)


def test_settings_reject_unknown_tts_backend_and_bad_voice_name() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, tts_backend="coqui")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_tts_voice_en="../evil")


def test_create_speaker_fails_clearly_when_google_has_no_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(SpeechCredentialsError):
        create_speaker(Settings(_env_file=None))
