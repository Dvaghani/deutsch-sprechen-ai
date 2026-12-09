from pathlib import Path

import pytest
from google.api_core import exceptions as api
from google.auth import exceptions as auth

from app.adapters.google_common import load_google_identity, translate_google_error
from app.ports.speech import (
    SpeechAuthError,
    SpeechCredentialsError,
    SpeechError,
    SpeechNetworkError,
    SpeechQuotaError,
)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (api.PermissionDenied("no"), SpeechAuthError),
        (api.Unauthenticated("no"), SpeechAuthError),
        (auth.RefreshError("bad key"), SpeechAuthError),
        (api.ResourceExhausted("quota"), SpeechQuotaError),
        (api.ServiceUnavailable("down"), SpeechNetworkError),
        (api.DeadlineExceeded("slow"), SpeechNetworkError),
        (auth.TransportError("offline"), SpeechNetworkError),
        (api.InvalidArgument("bad voice"), SpeechError),
    ],
)
def test_google_errors_become_typed_speech_errors(error: Exception, expected: type) -> None:
    translated = translate_google_error(error, "text-to-speech")
    assert type(translated) is expected
    assert "text-to-speech" in str(translated)


def test_missing_credentials_file_names_the_path(tmp_path: Path) -> None:
    with pytest.raises(SpeechCredentialsError, match="not found"):
        load_google_identity(tmp_path / "missing.json")


def test_malformed_credentials_file_is_a_credentials_error(tmp_path: Path) -> None:
    key = tmp_path / "key.json"
    key.write_text("{not json", encoding="utf-8")
    with pytest.raises(SpeechCredentialsError, match="GOOGLE_APPLICATION_CREDENTIALS"):
        load_google_identity(key)


def test_no_credentials_anywhere_is_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path))
    monkeypatch.setenv("GCE_METADATA_HOST", "127.0.0.1:1")  # keep the metadata probe offline
    monkeypatch.setenv("NO_GCE_CHECK", "true")
    with pytest.raises(SpeechCredentialsError):
        load_google_identity(None)
